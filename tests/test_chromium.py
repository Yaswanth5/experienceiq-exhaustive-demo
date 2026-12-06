"""Real Chromium talking to the real server. Temporary data, local addresses only."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.config import PROJECT_ROOT
from backend.database.engine import create_database_engine, create_session_factory
from backend.tracking.runs import NewRun, create_run
from tests.event_helpers import make_batch, make_event, migrate
from tests.test_startup import free_port, wait_for_health

sync_api = pytest.importorskip("playwright.sync_api")

SITE_PORT = 5174

SEND = """async ([url, token, body, keepalive]) => {
  const headers = {"Content-Type": "application/json"};
  if (token) headers["X-Run-Token"] = token;
  try {
    const reply = await fetch(url, {method: "POST", headers, body, keepalive, credentials: "omit"});
    return {status: reply.status, body: await reply.json()};
  } catch (error) { return {failed: error.name}; }
}"""

SEND_WHEN_HIDDEN = """([url, token, body]) => {
  addEventListener("pagehide", () => {
    fetch(url, {method: "POST", keepalive: true, credentials: "omit", body,
      headers: {"Content-Type": "application/json", "X-Run-Token": token}});
  });
}"""


class Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"<!doctype html><title>Simulated test page</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None: ...


def serve(port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@dataclass
class Setup:
    url: str
    database: Path
    log: Path
    run: NewRun
    other_site: str

    def batch(self, session: int, *numbers: int) -> dict[str, Any]:
        ids = {"run_id": self.run.run_id, "session_id": self.run.session_ids[session]}
        return make_batch(*(make_event(n, **ids) for n in numbers), **ids)

    def event_count(self, session: int) -> int:
        engine = create_database_engine(self.database)
        try:
            with engine.connect() as db:
                return db.exec_driver_sql(
                    "SELECT count(*) FROM event WHERE session_id = ?",
                    (self.run.session_ids[session],),
                ).scalar_one()
        finally:
            engine.dispose()

    def wait_for(self, session: int, wanted: int) -> bool:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.event_count(session) == wanted:
                return True
            time.sleep(0.05)
        return False


@pytest.fixture(scope="module")
def setup(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Setup]:
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", SITE_PORT)) == 0:
            pytest.skip("port 5174 is in use")
    folder = tmp_path_factory.mktemp("chromium")
    database, log_path, port = folder / "main.sqlite", folder / "server.txt", free_port()
    migrate(database)
    engine = create_database_engine(database)
    run = create_run(create_session_factory(engine), 8, timedelta(hours=1), datetime.now(UTC))
    engine.dispose()
    env = {n: v for n, v in os.environ.items() if not n.upper().startswith(("EIQ_", "ANTHROPIC_"))}
    env |= {"EIQ_PORT": str(port), "EIQ_DATABASE_PATH": str(database), "EIQ_LOG_LEVEL": "DEBUG"}
    site, other = serve(SITE_PORT), serve(0)
    with log_path.open("wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "backend"], cwd=PROJECT_ROOT, env=env, stdout=log, stderr=log
        )
        try:
            base = f"http://127.0.0.1:{port}"
            with httpx.Client(base_url=base, trust_env=False) as client:
                assert wait_for_health(client, server, log_path).status_code == 200
            other_site = f"http://127.0.0.1:{other.server_port}"
            yield Setup(f"{base}/api/v1/events", database, log_path, run, other_site)
        finally:
            server.terminate()
            server.wait(timeout=10)
            for web in (site, other):
                web.shutdown()
                web.server_close()


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("Chromium is not installed")
        yield browser
        browser.close()


@pytest.fixture
def page(setup: Setup, browser: Any) -> Iterator[Any]:
    context = browser.new_context(service_workers="block")
    page = context.new_page()
    page.goto(f"http://127.0.0.1:{SITE_PORT}/")
    yield page
    context.close()


@pytest.mark.parametrize(("session", "keepalive"), [(0, False), (1, True)])
def test_page_sends_events_and_reads_the_reply(
    setup: Setup, page: Any, session: int, keepalive: bool
) -> None:
    body = json.dumps(setup.batch(session, 1, 2))
    reply = page.evaluate(SEND, [setup.url, setup.run.token, body, keepalive])
    assert (reply["status"], reply["body"]["accepted"]) == (202, 2)
    assert setup.run.token not in json.dumps(reply)
    assert setup.event_count(session) == 2


def test_page_can_read_a_refusal(setup: Setup, page: Any) -> None:
    body = json.dumps(setup.batch(2, 1))
    for token in (None, "wrong"):
        reply = page.evaluate(SEND, [setup.url, token, body, False])
        assert (reply["status"], reply["body"]["error"]["code"]) == (401, "NOT_SIGNED_IN")
    assert setup.event_count(2) == 0


def test_other_page_is_blocked_and_stores_nothing(setup: Setup, page: Any) -> None:
    page.goto(setup.other_site)
    body = json.dumps(setup.batch(3, 1))
    reply = page.evaluate(SEND, [setup.url, setup.run.token, body, False])
    assert reply == {"failed": "TypeError"}  # what a browser reports for a CORS block
    assert setup.event_count(3) == 0


@pytest.mark.parametrize(
    ("session", "leave"),
    [
        (4, lambda page: page.goto("about:blank")),
        (5, lambda page: page.reload()),
        (6, lambda page: page.close(run_before_unload=True)),
    ],
    ids=["navigate", "reload", "close"],
)
def test_final_batch_survives_leaving_the_page(
    setup: Setup, page: Any, session: int, leave: Any
) -> None:
    # The page has already sent a batch, so the browser remembers the preflight.
    first = json.dumps(setup.batch(session, 1))
    assert page.evaluate(SEND, [setup.url, setup.run.token, first, False])["status"] == 202
    final = json.dumps(setup.batch(session, 2))
    page.evaluate(SEND_WHEN_HIDDEN, [setup.url, setup.run.token, final])
    leave(page)
    assert setup.wait_for(session, 2)


def test_final_batch_without_an_earlier_preflight(setup: Setup, page: Any) -> None:
    final = json.dumps(setup.batch(7, 1))
    page.evaluate(SEND_WHEN_HIDDEN, [setup.url, setup.run.token, final])
    page.goto("about:blank")
    assert setup.wait_for(7, 1)


def test_chromium_refuses_a_keepalive_body_over_64_kb(setup: Setup, page: Any) -> None:
    reply = page.evaluate(SEND, [setup.url, setup.run.token, "x" * 65_537, True])
    assert reply == {"failed": "TypeError"}


def test_token_is_not_in_the_server_log_or_database(setup: Setup) -> None:
    secret = setup.run.token.encode()
    log = setup.log.read_bytes()
    assert b"Request finished" in log and secret not in log
    for file in setup.database.parent.iterdir():
        assert secret not in file.read_bytes(), file
