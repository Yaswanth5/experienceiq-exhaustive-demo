"""Start the real server in its own process, with no Claude credentials."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from backend.config import PROJECT_ROOT


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_health(
    client: httpx.Client, server: subprocess.Popen[bytes], log_path: Path
) -> httpx.Response:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and server.poll() is None:
        try:
            return client.get("/health")
        except httpx.TransportError:
            time.sleep(0.1)
    pytest.fail(f"Server did not start:\n{log_path.read_text(errors='replace')}")


def test_server_starts_without_claude_credentials(tmp_path: Path) -> None:
    port = free_port()
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith(("EIQ_", "ANTHROPIC_", "CLAUDE"))
    }
    env |= {"EIQ_PORT": str(port), "EIQ_DATABASE_PATH": str(tmp_path / "test.sqlite")}
    log_path = tmp_path / "server.txt"

    with log_path.open("wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "backend"], cwd=PROJECT_ROOT, env=env, stdout=log, stderr=log
        )
        try:
            # trust_env=False: never send local requests through a proxy.
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                response = wait_for_health(client, server, log_path)
                assert response.status_code == 200
                assert response.json() == {"data_class": "simulated", "status": "ok"}
                assert client.get("/api/v1/health").status_code == 200
                assert "server" not in response.headers
        finally:
            server.terminate()
            server.wait(timeout=10)
