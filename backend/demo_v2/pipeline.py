"""One command per release: new database, API and site, the run, then its evidence pack.

    python -m backend.demo_v2.pipeline --label release-1.0 --release 1.0
    python -m backend.demo_v2.pipeline --label release-1.1 --release 1.1 --from-decisions

Every run uses a new SQLite file under output/demo_v2/ (ignored by Git). The baseline database
and the frozen V1 demo are never opened. The API and the site listen on 127.0.0.1 only, and both
are stopped when the run ends, whatever happens.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx

from backend.config import PROJECT_ROOT
from backend.demo_v2.plan import DEMO_DIR

PYTHON = sys.executable
SITE_DIR = PROJECT_ROOT / "frontend" / "site"
VITE = SITE_DIR / "node_modules" / "vite" / "bin" / "vite.js"
DB_DIR = PROJECT_ROOT / "output" / "demo_v2"
EVIDENCE_DIR = DEMO_DIR / "evidence"
RUNS_DIR = DEMO_DIR / "simulation" / "runs"
PROTECTED_DATABASES = {"experienceiq.sqlite", "m4d_synthetic_v1.sqlite", "m4d_synthetic_v2.sqlite"}


class _StayAwake:
    """Asks Windows not to sleep while a run is in progress. A per-process request that ends with
    the run (or the process); no power setting is changed. Does nothing on other systems."""

    def __enter__(self) -> None:
        self._set(0x80000000 | 0x00000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

    def __exit__(self, *_exc: object) -> None:
        self._set(0x80000000)  # ES_CONTINUOUS: back to normal

    @staticmethod
    def _set(flags: int) -> None:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(flags)  # type: ignore[attr-defined]


def _env(database: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("EIQ_")}
    env["EIQ_DATABASE_PATH"] = str(database)
    env["PYTHONUTF8"] = "1"
    return env


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _wait_for(url: str, seconds: float = 60) -> None:
    end = time.monotonic() + seconds
    with httpx.Client(trust_env=False, timeout=2) as client:
        while time.monotonic() < end:
            try:
                if client.get(url).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
    raise RuntimeError(f"{url} did not answer within {seconds:.0f} s")


def _stop(process: subprocess.Popen[bytes] | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=15)


def build_site() -> None:
    subprocess.run(["node", str(VITE), "build", "--logLevel", "warn"], cwd=SITE_DIR, check=True)


def new_database(label: str) -> Path:
    database = DB_DIR / f"{label}.sqlite"
    if database.name in PROTECTED_DATABASES or database.exists():
        raise RuntimeError(f"{database} already exists: each run needs a new database")
    DB_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=PROJECT_ROOT, env=_env(database),
                   check=True, capture_output=True)  # fmt: skip
    return database


def run_release(label: str, release: str, improvements: Sequence[str], smoke: bool = False,
                headed: bool = False) -> dict[str, object]:  # fmt: skip
    for port in (8000, 5174):
        if not _port_free(port):
            raise RuntimeError(f"port {port} is busy: stop the other API or site first")
    database = new_database(label)
    env = _env(database)
    logs = DB_DIR / f"{label}.logs"
    logs.mkdir(exist_ok=True)
    api = site = None
    try:
        with _StayAwake(), (logs / "api.log").open("wb") as api_log, (logs / "site.log").open("wb") as site_log:
            api = subprocess.Popen([PYTHON, "-m", "backend"], cwd=PROJECT_ROOT, env=env,
                                   stdout=api_log, stderr=subprocess.STDOUT)  # fmt: skip
            site = subprocess.Popen(["node", str(VITE), "preview"], cwd=SITE_DIR, env=env,
                                    stdout=site_log, stderr=subprocess.STDOUT)  # fmt: skip
            _wait_for("http://127.0.0.1:8000/health")
            _wait_for("http://127.0.0.1:5174/home")
            command = [PYTHON, "-m", "backend.demo_v2.runner", "--label", label, "--release", release]
            if improvements:
                command += ["--improvements", ",".join(improvements)]
            if smoke:
                command.append("--smoke")
            if headed:
                command.append("--headed")
            runner = subprocess.run(command, cwd=PROJECT_ROOT, env=env, check=False)
    finally:
        _stop(api)
        _stop(site)
    reports = sorted(RUNS_DIR.glob(f"{label}-RUN-*.json"))
    if not reports:
        raise RuntimeError("the runner wrote no report")
    report = json.loads(reports[-1].read_text(encoding="utf-8"))
    pack_path = write_pack(str(report["run_id"]), database)
    return {"label": label, "run_id": report["run_id"], "ok": report["ok"] and runner.returncode == 0,
            "report": str(reports[-1].relative_to(PROJECT_ROOT)), "pack": str(pack_path.relative_to(PROJECT_ROOT)),
            "database": str(database.relative_to(PROJECT_ROOT))}  # fmt: skip


_PACK = """
import json, sys
from pathlib import Path
from backend.analysis.pack import analyse
pack = analyse(sys.argv[1])
folder = Path(sys.argv[2]); folder.mkdir(parents=True, exist_ok=True)
stamp = pack.generated_at.replace("-", "").replace(":", "")
path = folder / f"{pack.run.run_id}-{stamp}.json"
with path.open("x", encoding="utf-8", newline="\\n") as file:
    file.write(json.dumps(pack.model_dump(), indent=2, sort_keys=False) + "\\n")
print(path)
"""


def write_pack(run_id: str, database: Path, folder: Path = EVIDENCE_DIR) -> Path:
    """The existing pack builder, unchanged, writing a copy under demo/v2/evidence/."""
    done = subprocess.run([PYTHON, "-c", _PACK, run_id, str(folder)], cwd=PROJECT_ROOT, env=_env(database),
                          check=True, capture_output=True, text=True)  # fmt: skip
    return Path(done.stdout.strip().splitlines()[-1])


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.pipeline")
    parser.add_argument("--label", required=True, help="a new name, such as release-1.0")
    parser.add_argument("--release", choices=("1.0", "1.1"), required=True)
    parser.add_argument("--improvements", default="", help="comma-separated, release 1.1 only")
    parser.add_argument("--from-decisions", action="store_true",
                        help="release 1.1: switch on exactly the improvements approved in the review log")  # fmt: skip
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--no-build", action="store_true")
    options = parser.parse_args(arguments)
    fixes = [x for x in options.improvements.split(",") if x]
    if options.from_decisions:
        from backend.demo_v2.review import approved_improvements

        fixes = approved_improvements()
        print(f"Approved improvements from the review log: {fixes or 'none'}")
    if not options.no_build:
        build_site()
    started = datetime.now(UTC)
    result = run_release(options.label, options.release, fixes, options.smoke, options.headed)
    minutes = (datetime.now(UTC) - started).total_seconds() / 60
    print(json.dumps(result | {"minutes": round(minutes, 1)}, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
