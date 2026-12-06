"""The tracker in the built site, in real Chromium, with the real API and a temporary database."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from backend.config import PROJECT_ROOT, Settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.tracking import vocabulary
from backend.tracking.runs import NewRun, create_run
from backend.tracking.schemas import EVENT_PROPERTIES, Event, PageId
from tests.event_helpers import make_event, migrate
from tests.test_site_navigation import (  # the fixtures start the built site
    DESKTOP,
    ORIGIN,
    SITE,
    browser,  # noqa: F401
    link,
    site,  # noqa: F401
    sync_api,
)
from tests.test_startup import wait_for_health

API = "http://127.0.0.1:8000"
EVENTS = API + "/api/v1/events"
CONTRACT = json.loads((SITE / "src" / "tracker" / "contract.json").read_text(encoding="utf-8"))
HANDOFF = """
if (location.origin === "http://127.0.0.1:5174") {
  window.__veridaneRun = {run_id: %s, session_id: %s, run_token: %s,
    ready: (control) => { window.testControl = control; }};
}"""


# --- The tracker's word list against the real API rules (no browser needed) ---


def samples(rule: dict[str, Any]) -> list[Any]:
    found: list[Any] = [None] if rule.get("empty") else []
    if rule.get("page"):
        found += CONTRACT["pages"]
    if rule.get("element"):
        found += CONTRACT["elements"]
    if rule.get("yes_no"):
        found += [True, False]
    if rule.get("uuid"):
        found.append(str(uuid4()))
    return found + rule.get("words", []) + rule.get("number", []) + rule.get("whole", [])


def test_contract_uses_only_words_the_api_knows() -> None:
    assert set(CONTRACT["pages"]) <= set(get_args(PageId))
    assert set(CONTRACT["elements"]) <= vocabulary.ELEMENTS
    assert set(CONTRACT["events"]) <= set(EVENT_PROPERTIES)
    # Demo V2: the tracker reports its own data requests (route word, status, duration) only.
    assert set(CONTRACT["events"]["request_end"]["route_id"]["words"]) <= vocabulary.ROUTES


@pytest.mark.parametrize("kind", CONTRACT["events"])
def test_every_value_the_tracker_allows_is_accepted_by_the_api(kind: str) -> None:
    rules = CONTRACT["events"][kind]
    assert set(rules) == set(EVENT_PROPERTIES[kind].model_fields)
    good = {name: samples(rule)[0] for name, rule in rules.items()}
    for name, rule in rules.items():
        assert samples(rule), name
        for value in samples(rule):
            Event.model_validate_json(json.dumps(make_event(2, kind, good | {name: value})))
    with pytest.raises(ValidationError):
        Event.model_validate_json(json.dumps(make_event(2, kind, good | {"extra": 1})))


def test_limits_fit_inside_the_api_limits() -> None:
    settings = Settings(_env_file=None)
    text = (SITE / "src" / "tracker" / "sender.ts").read_text(encoding="utf-8")

    def limit(name: str) -> int:
        return int(text.split(f"  {name}: ")[1].split(",")[0].replace("_", ""))

    assert limit("events") <= settings.max_batch_events
    assert limit("exitEvents") <= settings.max_batch_events
    assert limit("totalBytes") < 65_536 < settings.max_batch_bytes
    assert max(limit("bytes"), limit("exitBytes")) < limit("totalBytes")
    assert limit("eventBytes") <= settings.max_event_bytes


# --- Real browser, real server ---


@dataclass
class Api:
    database: Path
    log: Path
    run: NewRun
    unused: list[str] = field(default_factory=list)

    def query(self, sql: str, *values: Any) -> list[Any]:
        engine = create_database_engine(self.database)
        try:
            with engine.connect() as db:
                return list(db.exec_driver_sql(sql, values).all())
        finally:
            engine.dispose()

    def events(self, session: str) -> list[dict[str, Any]]:
        rows = self.query(
            "SELECT seq, type, page_id, element_id, payload_json, event_id, page_load_id, mono_ms,"
            " device FROM event WHERE session_id = ? ORDER BY seq",
            session,
        )
        names = ("seq", "type", "page", "element", "data", "id", "load", "mono", "device")
        return [dict(zip(names, r, strict=True)) | {"data": json.loads(r[4])} for r in rows]

    def refused(self, session: str) -> list[Any]:
        sql = "SELECT reason_code, count FROM rejection_count WHERE session_id = ?"
        return self.query(sql, session)


@pytest.fixture(scope="module")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8000)) == 0:
            pytest.skip("port 8000 is in use")
    folder = tmp_path_factory.mktemp("tracker")
    database, log_path = folder / "main.sqlite", folder / "server.txt"
    migrate(database)
    engine = create_database_engine(database)
    run = create_run(create_session_factory(engine), 60, timedelta(hours=1), datetime.now(UTC))
    engine.dispose()
    env = {n: v for n, v in os.environ.items() if not n.upper().startswith(("EIQ_", "ANTHROPIC_"))}
    env |= {"EIQ_DATABASE_PATH": str(database), "EIQ_LOG_LEVEL": "DEBUG"}
    with log_path.open("wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "backend"], cwd=PROJECT_ROOT, env=env, stdout=log, stderr=log
        )
        try:
            with httpx.Client(base_url=API, trust_env=False) as client:
                assert wait_for_health(client, server, log_path).status_code == 200
            yield Api(database, log_path, run, list(run.session_ids))
        finally:
            server.terminate()
            server.wait(timeout=10)


class Visit:
    """One browser tab with its own session."""

    def __init__(self, api: Api, browser: Any, size: tuple[int, int] = DESKTOP, **run: Any) -> None:
        self.api = api
        self.session = api.unused.pop()
        given = {"run_id": api.run.run_id, "session_id": self.session, "token": api.run.token} | run
        self.context = browser.new_context(
            viewport={"width": size[0], "height": size[1]}, service_workers="block"
        )
        self.context.add_init_script(HANDOFF % tuple(json.dumps(v) for v in given.values()))
        self.page = self.context.new_page()
        self.page.set_default_timeout(5000)
        self.seen: list[str] = []  # everything the browser shows or requests
        self.bodies: list[str] = []
        self.page.on("console", lambda m: self.seen.append(m.text))
        self.page.on("pageerror", lambda e: self.seen.append(str(e)))
        self.page.on("request", self._request)

    def _request(self, request: Any) -> None:
        self.seen.append(request.url)
        if request.method == "POST":
            self.bodies.append(request.post_data)

    def go(self, path: str) -> None:
        self.page.goto(ORIGIN + path)
        self.page.wait_for_selector("h1")
        self.settle()

    def settle(self) -> None:
        self.page.wait_for_timeout(120)  # let drawing finish

    def tab(self, name: str) -> Any:
        return self.page.get_by_role("tab", name=name)

    def period(self, name: str) -> Any:
        return self.page.get_by_role("group", name="Period").get_by_role("button", name=name)

    def report(self) -> dict[str, Any]:
        return self.page.evaluate("testControl.report()")

    def finish(self, reason: str = "completed") -> dict[str, Any]:
        self.settle()
        return self.page.evaluate("reason => testControl.finish(reason)", reason)

    def stored(self) -> str:
        return self.page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")

    def events(self) -> list[dict[str, Any]]:
        return self.api.events(self.session)

    def types(self) -> list[str]:
        return [event["type"] for event in self.events()]

    def wait_for_events(self, count: int) -> list[dict[str, Any]]:
        deadline = time.monotonic() + 8
        while len(self.events()) < count and time.monotonic() < deadline:
            try:
                self.page.wait_for_timeout(50)  # lets Playwright handle requests meanwhile
            except sync_api.Error:  # the tab is closed
                time.sleep(0.05)
        return self.events()


@pytest.fixture
def visit(site: None, api: Api, browser: Any) -> Iterator[Any]:  # noqa: F811
    opened: list[Visit] = []

    def start(**options: Any) -> Visit:
        opened.append(Visit(api, browser, **options))
        return opened[-1]

    yield start
    for item in opened:
        item.context.close()


def numbers(events: list[dict[str, Any]]) -> list[int]:
    return [event["seq"] for event in events]


def assert_complete(events: list[dict[str, Any]]) -> None:
    assert numbers(events) == list(range(1, len(events) + 1))
    assert [e["type"] for e in events].count("session_start") == 1


# --- Recording ---


def test_full_visit_is_stored_and_confirmed(visit: Any) -> None:
    v = visit()
    v.go("/home")
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.settle()
    v.tab("Balance sheet").click()
    v.settle()
    v.period("Quarterly").click()
    v.settle()
    report = v.finish()
    events = v.events()
    assert_complete(events)
    # The statements request may end before or after the page view, and the table arriving may
    # shift the layout: both are checked on their own below.
    assert [t for t in v.types() if t not in ("request_end", "layout_shift")] == [
        "session_start", "page_view", "click", "page_view", "ui_response",
        "goal_visible", "goal_visible",
        "click", "tab_change", "ui_response", "goal_visible", "goal_visible",
        "click", "filter_change", "ui_response", "goal_visible",
        "session_end",
    ]  # fmt: skip
    assert report == {
        "recording": False, "ended": True, "stopped": None, "accepted": len(events),
        "duplicates": 0, "refused": {}, "unconfirmed": 0, "dropped": 0,
    }  # fmt: skip
    goals = [e["data"]["goal_type"] for e in events if e["type"] == "goal_visible"]
    opened = ["statement_opened", "periods_compared"]
    assert goals == [*opened, *opened, "period_changed"]
    [request] = [e for e in events if e["type"] == "request_end"]
    assert request["data"]["route_id"] == "financials.get" and request["data"]["status"] == 200
    assert events[-1]["data"] == {"reason": "completed", "dropped_count": 0}
    assert [e["mono"] for e in events] == sorted(e["mono"] for e in events)
    assert v.api.refused(v.session) == []


def test_each_response_names_the_click_that_caused_it(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Cash flow").click()
    v.settle()
    v.period("Quarterly").click()
    v.settle()
    link(v.page, "Support").click()
    v.page.wait_for_url(ORIGIN + "/support")
    v.finish()
    events = v.events()
    clicks = {e["id"]: e for e in events if e["type"] == "click"}
    responses = [e for e in events if e["type"] == "ui_response"]
    assert [(r["element"], r["data"]["response_kind"]) for r in responses] == [
        ("fin.tab.cash_flow", "content_change"),
        ("fin.period.quarterly", "content_change"),
        ("nav.help", "navigation"),
    ]
    for response in responses:
        cause = clicks[response["data"]["cause_event_id"]]
        assert cause["element"] == response["element"] and cause["seq"] < response["seq"]
    assert [e["data"] for e in events if e["type"] == "help_open"] == [{"source_page": "financials"}]


def test_click_that_changes_nothing_gets_no_response(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    for _ in range(3):
        v.tab("Income statement").click()  # already chosen
        v.period("Annual").click()
    link(v.page, "Financials").click()  # already here
    v.settle()
    v.page.locator(".table-scroll").click()
    v.finish()
    assert v.types().count("click") == 8
    assert not {"ui_response", "tab_change", "filter_change"} & set(v.types())


def test_ignored_click_gets_no_response_and_the_next_one_does(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    # The page ignores one click. The tracker still sees that it happened.
    v.page.evaluate(
        """() => document.querySelector('#tab-cash_flow').addEventListener(
            'click', e => e.stopPropagation(), {once: true})"""
    )
    v.tab("Cash flow").click()
    v.settle()
    v.tab("Cash flow").click()
    v.finish()
    events = v.events()
    clicks = [e for e in events if e["type"] == "click"]
    (response,) = [e for e in events if e["type"] == "ui_response"]
    assert len(clicks) == 2
    assert response["data"]["cause_event_id"] == clicks[1]["id"]


def test_old_ignored_click_is_not_credited_for_a_later_keyboard_change(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.page.evaluate(
        """() => document.querySelector('#tab-balance_sheet').addEventListener(
            'click', e => e.stopPropagation(), {once: true})"""
    )
    v.tab("Balance sheet").click()
    v.settle()
    v.tab("Income statement").focus()
    v.page.keyboard.press("ArrowRight")
    v.finish()
    assert "tab_change" in v.types() and "ui_response" not in v.types()


def test_fast_clicks_never_invent_a_response(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    for _ in range(4):
        for name in ("Balance sheet", "Cash flow", "Income statement"):
            v.tab(name).click(no_wait_after=True)
    v.finish()
    events = v.events()
    assert_complete(events)
    clicks = [e for e in events if e["type"] == "click"]
    causes = [e["data"]["cause_event_id"] for e in events if e["type"] == "ui_response"]
    assert len(clicks) == 12 and len(causes) == len(set(causes)) <= 12
    assert set(causes) <= {c["id"] for c in clicks}


def test_scripted_clicks_and_unknown_elements_are_not_recorded(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.page.evaluate("document.querySelector('[data-track-id]').click()")
    v.page.get_by_role("heading", name="Featured company").click()
    v.page.evaluate("document.querySelector('h1').setAttribute('data-track-id', 'f03.secret')")
    v.page.locator("h1").click()
    v.finish()
    assert "click" not in v.types()
    assert "f03" not in "".join(v.bodies)


def test_scroll_error_and_mobile_device(visit: Any) -> None:
    v = visit(size=(390, 844))
    v.go("/support")
    v.page.mouse.wheel(0, 400)
    v.page.wait_for_timeout(700)
    v.page.evaluate("setTimeout(() => { throw new Error('private words') })")
    v.finish()
    events = v.events()
    scrolls = [e["data"] for e in events if e["type"] == "scroll_sample"]
    assert scrolls and scrolls[0]["from_y"] == 0 and scrolls[-1]["to_y"] > 100
    (error,) = [e["data"] for e in events if e["type"] == "client_error"]
    assert error == {"error_code": "script_error", "component": "app"}
    assert {e["device"] for e in events} == {"mobile"}
    assert "private words" not in "".join(v.bodies)


def test_reports_its_data_request_by_route_word_only(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Cash flow").click()
    v.finish()
    requests = [e["data"] for e in v.events() if e["type"] == "request_end"]
    assert [(r["route_id"], r["status"]) for r in requests] == [("financials.get", 200)]
    assert 0 <= requests[0]["duration_ms"] < 5000
    assert "zvq7.json" not in "".join(v.bodies) and "/data/" not in "".join(v.bodies)


def test_addresses_the_api_does_not_accept_are_not_recorded(visit: Any) -> None:
    v = visit()
    v.go("/nothing?secret=private")
    link(v.page, "Home").click()
    v.page.wait_for_url(ORIGIN + "/home")
    v.finish()
    events = v.events()
    assert_complete(events)
    assert {e["page"] for e in events} == {"home"}
    assert "private" not in "".join(v.bodies)


# --- Reloading and leaving ---


def test_reload_continues_the_numbers_and_is_not_an_end(visit: Any) -> None:
    v = visit()
    v.go("/home")
    for _ in range(2):
        v.page.reload()
        v.page.wait_for_selector("h1")
        v.settle()
    report = v.finish()
    events = v.events()
    assert_complete(events)
    assert v.types().count("session_end") == 1 and events[-1]["type"] == "session_end"
    assert v.types().count("page_view") == 3
    assert len({e["load"] for e in events}) == 3
    assert (report["refused"], report["unconfirmed"], report["dropped"]) == ({}, 0, 0)
    assert report["accepted"] + report["duplicates"] >= len(events)


def test_reload_by_itself_never_sends_an_end(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.page.reload()
    v.page.wait_for_selector("h1")
    v.wait_for_events(6)
    assert "session_end" not in v.types()
    assert v.report()["ended"] is False


def test_back_and_forward_between_pages(visit: Any) -> None:
    v = visit()
    v.go("/home")
    link(v.page, "Support").click()
    v.page.wait_for_url(ORIGIN + "/support")
    v.settle()
    v.page.go_back()
    v.page.wait_for_url(ORIGIN + "/home")
    v.finish()
    events = v.events()
    assert_complete(events)
    views = [(e["page"], e["data"]["from_page"]) for e in events if e["type"] == "page_view"]
    assert views == [("home", None), ("support", "home"), ("home", "support")]
    assert v.types().count("ui_response") == 1  # Back was not a click on the page


def test_back_is_not_credited_to_an_earlier_ignored_click(visit: Any) -> None:
    v = visit()
    v.go("/support")
    link(v.page, "Home").click()
    v.page.wait_for_url(ORIGIN + "/home")
    v.settle()
    v.page.evaluate(
        """() => document.querySelector('[data-track-id="nav.help"]').addEventListener(
            'click', e => { e.preventDefault(); e.stopPropagation(); }, {once: true})"""
    )
    link(v.page, "Support").click()
    v.page.go_back()
    v.page.wait_for_url(ORIGIN + "/support")
    v.finish()
    responses = [e["element"] for e in v.events() if e["type"] == "ui_response"]
    assert v.types().count("click") == 2 and responses == ["nav.home"]


def test_leaving_for_another_address_and_coming_back(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.page.goto("about:blank")
    v.page.go_back()
    v.page.wait_for_selector("h1")
    v.settle()
    v.finish()
    assert_complete(v.events())
    assert v.api.refused(v.session) == []


@pytest.mark.parametrize("leave", ["navigate", "close"])
def test_last_events_arrive_after_leaving_but_without_an_end(visit: Any, leave: str) -> None:
    v = visit()
    v.go("/home")
    assert v.report()["accepted"] == 0  # nothing sent yet, so nothing is claimed
    if leave == "navigate":
        v.page.goto("about:blank")
    else:
        v.page.close(run_before_unload=True)
    events = v.wait_for_events(3)
    assert_complete(events)
    assert v.types() == ["session_start", "page_view", "page_hidden"]


def test_unanswered_last_batch_is_uncertain_then_sent_again(visit: Any) -> None:
    """The server stores the batch, but the page never hears back."""
    v = visit()

    def lose_reply(route: Any) -> None:
        if route.request.method == "POST":
            route.fetch()
        route.abort()

    v.go("/home")
    v.page.route(EVENTS, lose_reply)
    v.page.evaluate("dispatchEvent(new Event('pagehide'))")
    events = v.wait_for_events(2)
    assert len(events) == 2
    report = v.report()
    assert (report["accepted"], report["unconfirmed"]) == (0, 2)
    v.page.unroute(EVENTS)
    report = v.finish()
    assert (report["duplicates"], report["unconfirmed"], report["refused"]) == (2, 0, {})
    assert_complete(v.events())


# --- Failures ---


def test_temporary_failure_is_retried_with_the_same_body(visit: Any) -> None:
    v = visit()
    v.go("/home")
    left = [503, 500]

    def fail(route: Any) -> None:
        if route.request.method == "POST" and left:
            headers = {"Access-Control-Allow-Origin": ORIGIN}
            route.fulfill(status=left.pop(), body="{}", headers=headers)
        else:
            route.continue_()

    v.page.route(EVENTS, fail)
    report = v.finish()
    assert len(v.bodies) == 3 and len(set(v.bodies)) == 1
    assert (report["unconfirmed"], report["refused"], report["duplicates"]) == (0, {}, 0)
    assert_complete(v.events())


@pytest.mark.parametrize("problem", ["wrong token", "other run", "session not issued"])
def test_permanent_refusal_is_sent_once_even_after_a_reload(
    visit: Any, api: Api, problem: str
) -> None:
    changes = {
        "wrong token": {"token": "eiq_rt_" + "x" * 43},
        "other run": {"run_id": "RUN-NOT-THIS-ONE"},
        "session not issued": {"session_id": "SES-ZZZZZZZZ"},
    }[problem]
    v = visit(**changes)
    v.go("/home")
    report = v.finish()
    assert report["stopped"] == ("http_401" if problem == "wrong token" else "http_403")
    assert (report["accepted"], report["recording"]) == (0, False)
    assert report["unconfirmed"] > 0
    v.page.reload()
    v.page.wait_for_selector("h1")
    v.page.wait_for_timeout(2500)
    assert len(v.bodies) == 1
    assert v.page.inner_text("h1") == "Home"  # the site still works
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.tab("Cash flow").click()
    sync_api.expect(v.page.locator("caption")).to_have_text("Cash flow, annual")
    assert v.events() == []


@pytest.mark.parametrize("token", ["", "eiq_rt_short", "x" * 50])
def test_unusable_token_turns_tracking_off(visit: Any, token: str) -> None:
    v = visit(token=token)
    v.go("/financials")
    v.tab("Cash flow").click()
    v.page.wait_for_timeout(2500)
    assert v.bodies == []
    assert v.stored() == "[{},{}]"
    assert v.page.evaluate("[typeof __veridaneRun, typeof testControl]") == ["undefined"] * 2
    sync_api.expect(v.page.locator("caption")).to_have_text("Cash flow, annual")


def test_site_works_while_the_api_is_unreachable(visit: Any) -> None:
    v = visit()
    v.page.route(EVENTS, lambda route: route.abort())
    v.go("/financials")
    v.tab("Balance sheet").click()
    v.page.wait_for_timeout(2500)
    report = v.report()
    assert (report["accepted"], report["stopped"]) == (0, None)
    assert report["unconfirmed"] >= 6
    sync_api.expect(v.page.locator("caption")).to_have_text("Balance sheet, annual")


def test_full_queue_drops_events_and_says_so(visit: Any) -> None:
    v = visit()
    v.page.route(EVENTS, lambda route: route.abort())
    v.go("/home")
    v.page.evaluate(
        """() => {
          const state = JSON.parse(sessionStorage.getItem("veridane.tracker"));
          const event = JSON.parse(state.queue[0]);
          while (state.queue.length < 500) {
            state.queue.push(JSON.stringify({...event, event_id: crypto.randomUUID(),
              event_type: "page_view", event_properties: {from_page: null, load_ms: 1},
              sequence_number: state.nextSequence++}));
          }
          window.full = JSON.stringify(state);
          // Runs before the tracker, so the old page cannot add an event with a used number.
          addEventListener("visibilitychange", (e) => {
            e.stopImmediatePropagation();
            sessionStorage.setItem("veridane.tracker", full);
          }, true);
        }"""
    )
    v.page.reload()
    v.page.wait_for_selector("h1")
    v.settle()
    report = v.report()
    assert report["dropped"] >= 1 and report["unconfirmed"] == 500
    dropped = report["dropped"]
    v.page.unroute(EVENTS)
    report = v.finish()
    assert (report["unconfirmed"], report["refused"]) == (0, {})
    events = v.events()
    assert len(events) == 501
    assert events[-1]["data"]["dropped_count"] == dropped
    assert events[-1]["seq"] == 501 + dropped  # the gap is visible


def test_damaged_saved_state_stops_recording_instead_of_restarting(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.page.evaluate(
        """() => document.addEventListener('visibilitychange',
            () => sessionStorage.setItem('veridane.tracker', '{'))"""
    )
    v.page.reload()
    v.page.wait_for_selector("h1")
    v.settle()
    assert v.page.evaluate("typeof testControl") == "undefined"
    assert numbers(v.wait_for_events(3)) == [1, 2, 3]


def test_tracker_fault_does_not_break_the_site_and_is_reported(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.page.evaluate("() => { crypto.randomUUID = () => { throw new Error('broken') } }")
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    sync_api.expect(v.page.locator("h1")).to_have_text("Financials")
    report = v.report()
    assert (report["recording"], report["stopped"]) == (False, "tracker_fault")


def test_nothing_is_recorded_after_the_end(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.finish("left")
    before = len(v.events())
    link(v.page, "Support").click()
    v.page.wait_for_url(ORIGIN + "/support")
    v.page.reload()
    v.page.wait_for_selector("h1")
    again = v.finish()
    v.page.wait_for_timeout(2500)
    assert len(v.events()) == before and v.types().count("session_end") == 1
    assert again["ended"] is True


def test_server_refusals_are_reported(visit: Any) -> None:
    """The browser adds an unapproved word on the way, so the server refuses one event."""
    v = visit()
    v.go("/home")

    def spoil(route: Any) -> None:
        body = route.request.post_data_json
        body["events"][1]["element_id"] = "nav.unknown"
        route.continue_(post_data=json.dumps(body))

    v.page.route(EVENTS, lambda r: spoil(r) if r.request.method == "POST" else r.continue_())
    report = v.finish()
    assert report["refused"] == {"UNKNOWN_ELEMENT": 1}
    assert report["accepted"] == 2 and report["unconfirmed"] == 0
    assert numbers(v.events()) == [1, 3]
    assert v.api.refused(v.session) == [("UNKNOWN_ELEMENT", 1)]


# --- Privacy and the token ---


def test_typed_password_is_in_no_record(visit: Any) -> None:
    """T06. The site has no forms, so this adds one for the test only."""
    secret = "Correct-Horse-Battery-93"
    v = visit()
    v.go("/support")
    v.page.evaluate(
        """() => {
          const box = document.createElement("input");
          box.type = "password"; box.id = "secret-box"; box.setAttribute("data-track-id", "fin.table");
          document.querySelector("main").prepend(box);
        }"""
    )
    v.page.locator("#secret-box").click()
    v.page.keyboard.type(secret)
    v.page.keyboard.press("Enter")
    saved = v.stored()
    v.finish()
    assert "click" in v.types()
    everything = "".join(v.bodies) + saved + v.stored() + " ".join(v.seen)
    files = b"".join(f.read_bytes() for f in v.api.database.parent.iterdir())
    for piece in (secret, "Horse", "secret-box"):
        assert piece not in everything and piece.encode() not in files


def test_token_is_only_in_the_request_header(visit: Any, api: Api) -> None:
    v = visit()
    headers: list[dict[str, str]] = []
    v.page.on("request", lambda r: r.method == "POST" and headers.append(r.headers))
    v.go("/home")
    v.page.reload()
    v.page.wait_for_selector("h1")
    v.settle()
    saved = v.stored()
    page_text = v.page.content()
    reachable = v.page.evaluate(
        """() => JSON.stringify([Object.keys(window), document.cookie, location.href, history.state,
          typeof window.__veridaneRun, Object.keys(testControl)])"""
    )
    v.finish()
    token = api.run.token
    assert headers and all(h["x-run-token"] == token for h in headers)
    secret_free = [*v.bodies, *v.seen, saved, v.stored(), page_text, reachable]
    assert all(token not in text for text in secret_free)
    assert json.loads(reachable)[4:] == ["undefined", ["report", "finish"]]
    assert "veridane.tracker" in saved
    assert all("eiq_rt_" not in text for text in (saved, v.stored()))


def test_token_is_in_no_server_file_or_built_file(visit: Any, api: Api) -> None:
    v = visit()
    v.go("/home")
    v.finish()
    secret = api.run.token.encode()
    assert b"Request finished" in api.log.read_bytes()
    for file in api.database.parent.iterdir():
        assert secret not in file.read_bytes(), file.name
    with httpx.Client(trust_env=False) as client:
        html = client.get(ORIGIN + "/home").text
        names = [part.split('"')[0] for part in html.split('="')[1:] if part.startswith("/assets")]
        built = html + "".join(client.get(ORIGIN + name).text for name in names)
    assert len(names) == 2 and "X-Run-Token" in built
    assert api.run.token not in built
    assert not re.search(r"eiq_rt_[A-Za-z0-9_-]{20,}", built)


def test_every_body_is_small_and_has_only_approved_fields(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    for _ in range(8):
        for name in ("Balance sheet", "Cash flow", "Income statement"):
            v.tab(name).click()
            v.page.wait_for_timeout(40)
    v.finish()
    events = v.events()
    assert_complete(events)
    assert len(events) > 80
    for body in v.bodies:
        assert len(body.encode()) == len(body) <= 32_000
        batch = json.loads(body)
        assert set(batch) == {"run_id", "session_id", "events"} and len(batch["events"]) <= 50
        for event in batch["events"]:
            Event.model_validate_json(json.dumps(event))
            assert event["event_type"] in CONTRACT["events"]
            assert event["element_id"] in [None, *CONTRACT["elements"]]
            assert len(json.dumps(event)) < 1_000
