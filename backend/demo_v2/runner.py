"""Plays the demo-v1 plan in a real browser against the local site and API.

Run the API and the site first, with the same EIQ_DATABASE_PATH (a new database per run), or use
backend.demo_v2.pipeline, which does all of that. The run report holds hidden plan data (roles and
pairs), so it is written under demo/v2/simulation/runs/ for people and the scorer, never for agents.

Synthetic visitors react only to what the page shows: a selected tab, a result link, a message,
a loading notice, or a change of address. They never read the plan's roles or the answer key;
the only role-dependent parts are the causes the test applies (switches and network routes).
"""

import argparse
import json
import random
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from backend.config import get_settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.demo_v2.plan import DEMO_DIR, PLAN_FILE, Unit, load_plan, smoke_units
from backend.simulation.runner import (
    _F03_SWITCH,
    _HANDOFF,
    SITE_ORIGIN,
    STEP_TIMEOUT_MS,
    TRACKER_READY,
    VIEWPORTS,
    PlaywrightSite,
    RunnerConfig,
    RunnerError,
    _launch,
    _safe,
    check_database,
    check_servers,
    tracker_problems,
    verify_database,
)
from backend.tracking.runs import create_run

RUNS_DIR = DEMO_DIR / "simulation" / "runs"
RELEASES = ("1.0", "1.1")
IMPROVEMENTS = ("loading_feedback", "keep_selection", "name_search", "notice_in_flow")
TOKEN_LIFE = timedelta(hours=4)
STATEMENTS_ROUTE = "**/data/zvq7.json"
EXPORT_ROUTE = "**/data/zvq7-statements.csv"
SLOW_STATEMENTS_MS = 6500
FAILED_EXPORTS = 2
PERSONAS = {  # copied from the persona catalogue: patience and reading speed only
    "P01": {"patience": 0.6, "wpm": 180},
    "P02": {"patience": 0.2, "wpm": 300},
    "P05": {"patience": 0.7, "wpm": 230},
    "P10": {"patience": 0.25, "wpm": 280},
}
ROW_FOR = {"Income statement": "Revenue", "Balance sheet": "Cash", "Cash flow": "Net income"}

_DEMO_SWITCH = """if (location.origin === %s) {
  window.__veridaneDemo = {version: 2, release: %s, stressors: %s, improvements: %s};
}"""


# --- Causes the test applies (never seen by the visitor) ---


class Routes:
    """Holds paused requests and lets them go when their time comes. Call pump() while waiting."""

    def __init__(self) -> None:
        self.held: list[tuple[float, Any]] = []
        self.export_failures = 0
        self.statement_requests = 0

    def slow_statements(self, route: Any) -> None:
        self.statement_requests += 1
        self.held.append((time.monotonic() + SLOW_STATEMENTS_MS / 1000, route))

    def failing_export(self, route: Any) -> None:
        if self.export_failures < FAILED_EXPORTS:
            self.export_failures += 1
            route.fulfill(status=503, body="")
        else:
            route.continue_()

    def drop_all(self) -> None:
        """Before the visit closes: abort what is still held (the tracker has already recorded it)."""
        held, self.held = self.held, []
        for _, route in held:
            try:
                route.abort()
            except Exception:  # the page may already be gone
                pass

    def pump(self) -> None:
        now = time.monotonic()
        due = [r for at, r in self.held if at <= now]
        self.held = [(at, r) for at, r in self.held if at > now]
        for route in due:
            try:
                route.continue_()
            except Exception:  # the page may already be gone
                pass


def init_scripts(unit: Unit, release: str, improvements: Sequence[str], run_id: str, session_id: str,
                 token: str) -> list[str]:  # fmt: skip
    origin = json.dumps(SITE_ORIGIN)
    stressors = ["mobile_notice"] if unit.scenario == "P5" and unit.role == "problem" else []
    fixes = list(improvements) if release == "1.1" else []
    scripts = [_HANDOFF % tuple(json.dumps(v) for v in (SITE_ORIGIN, run_id, session_id, token)),
               _DEMO_SWITCH % (origin, json.dumps(release), json.dumps(stressors), json.dumps(fixes))]  # fmt: skip
    if unit.scenario == "P2" and unit.role == "problem":
        scripts.append(_F03_SWITCH % origin)
    return scripts


# --- The page ---


class DemoSite(PlaywrightSite):
    """The page, with the V2 controls."""

    def press_track(self, track_id: str) -> None:
        self._press(self.page.locator(f'[data-track-id="{track_id}"]').first)

    def tap_centre(self, track_id: str) -> None:
        """A touch at the centre of a control, wherever it is drawn, even if something lies over it."""
        box = self.page.locator(f'[data-track-id="{track_id}"]').first.bounding_box()
        if box is None:
            raise RunnerError(f"{track_id} is not on screen")
        self.page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def visible_text(self, text: str) -> bool:
        return self.page.get_by_text(text, exact=False).first.is_visible()

    def statements_shown(self) -> bool:
        return self.page.get_by_role("tablist", name="Statement").is_visible()

    def type_search(self, words: str, delay_ms: float) -> None:
        box = self.page.get_by_role("searchbox", name="Company name or ticker")
        self._press(box)
        box.fill("")
        box.press_sequentially(words, delay=delay_ms)

    def scroll_by(self, pixels: int) -> None:
        self.page.evaluate("y => window.scrollBy(0, y)", pixels)


# --- One synthetic visitor ---


@dataclass
class Visit:
    site: DemoSite
    routes: Routes
    unit: Unit
    rng: random.Random
    seen: dict[str, Any] = field(default_factory=dict)
    reason: str = "completed"

    @property
    def mobile(self) -> bool:
        return self.unit.device == "mobile"

    @property
    def persona(self) -> dict[str, float]:
        return PERSONAS[self.unit.persona]

    def wait(self, ms: float) -> None:
        end = time.monotonic() + ms / 1000
        while (left := end - time.monotonic()) > 0:
            self.routes.pump()
            self.site.page.wait_for_timeout(min(100, max(1, left * 1000)))
        self.routes.pump()

    def read(self, base_ms: float) -> None:
        """Reading time scales with the persona's reading speed, with a little seeded variation."""
        self.wait(base_ms * 250 / self.persona["wpm"] * self.rng.uniform(0.9, 1.1))

    def go(self, track_id: str) -> None:
        self.site.follow_link(track_id)

    def wait_statements(self) -> bool:
        """Waits for the statements as long as this visitor would. A visible loading notice makes
        visitors wait longer; a blank area does not. Returns False if the visitor gave up."""
        patience = 4500 + 2000 * self.persona["patience"]
        started = time.monotonic()
        while True:
            if self.site.statements_shown():
                self.seen["statements_wait_ms"] = round((time.monotonic() - started) * 1000)
                return True
            feedback = self.site.visible_text("Loading statements")
            self.seen["loading_feedback_seen"] = self.seen.get("loading_feedback_seen", False) or feedback
            limit = patience * (3 if feedback else 1)
            if (time.monotonic() - started) * 1000 > limit:
                self.seen["gave_up_waiting_ms"] = round((time.monotonic() - started) * 1000)
                return False
            self.wait(100)

    def tab(self, label: str) -> bool:
        self.site.click_tab(label)
        return self.site.wait_tab(label, 1500)

    def look_at(self, statement: str) -> None:
        self.site.reveal(ROW_FOR[statement], 1)

    def search(self, words: str) -> bool:
        self.site.type_search(words, 60_000 / 200 / 5 * self.rng.uniform(0.8, 1.2))
        self.site.press_track("home.search.submit")
        self.wait(400)
        found = self.site.page.locator('[data-track-id="home.search.result"]').is_visible()
        self.seen.setdefault("searches", []).append({"found": found})
        return found

    def download(self) -> bool:
        self.site.press_track("fin.download")
        for _ in range(30):
            self.wait(100)
            if self.site.visible_text("Download started"):
                return True
        return False


# --- Journeys: one per scenario. Problem and normal visits run the same steps. ---


def open_financials_from_home(v: Visit) -> None:
    v.site.open("/home")
    v.read(2000)
    v.site.press_track("home.cta.financials")
    v.site.page.wait_for_url("**/financials")


def baseline(v: Visit) -> None:
    if v.rng.random() < 0.5:
        open_financials_from_home(v)
        if not v.wait_statements():
            raise RunnerError("statements did not load in a baseline visit")
        v.read(2500)
        v.tab("Balance sheet")
        v.look_at("Balance sheet")
        v.read(3000)
    else:
        v.site.open("/home")
        v.read(2500)
        v.go("nav.help")
        v.read(3000)
        v.site.scroll_by(400)
        v.read(3000)
        v.go("nav.financials")
        if not v.wait_statements():
            raise RunnerError("statements did not load in a baseline visit")
        v.site.click_period("Quarterly")
        v.look_at("Income statement")
        v.read(3000)


def p1_slow_statements(v: Visit) -> None:
    open_financials_from_home(v)
    if not v.wait_statements():
        v.reason = "left"
        v.seen["goal"] = False
        return
    task_start = time.monotonic()
    v.site.click_period("Quarterly")
    v.look_at("Income statement")
    v.read(4000)
    v.tab("Balance sheet")
    v.look_at("Balance sheet")
    v.read(4000)
    # Everyone does the same 12.5-second task once the figures are there.
    v.wait(max(0.0, 12_500 - (time.monotonic() - task_start) * 1000))
    v.seen["goal"] = True


def p2_first_click(v: Visit) -> None:
    open_financials_from_home(v)
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.read(1500)
    worked = v.tab("Balance sheet")
    v.seen["first_click_worked"] = worked
    if not worked:
        v.read(1200)  # notices nothing changed, then tries again
        if not v.tab("Balance sheet"):
            raise RunnerError("the second tab click did not work either")
    v.site.click_period("Quarterly")
    v.look_at("Balance sheet")
    v.read(3000)
    v.seen["goal"] = True


def p3_choices_after_support(v: Visit) -> None:
    v.site.open("/financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.read(1500)
    v.tab("Balance sheet")
    v.site.click_period("Quarterly")
    v.look_at("Balance sheet")
    v.read(3000)
    if v.unit.role == "problem":  # the journey: a word needs explaining, so off to Support
        v.go("nav.help")
        v.read(3000)
        v.site.scroll_by(500)
        v.read(3500)
        v.site.scroll_by(400)
        v.read(3000)
        v.go("nav.financials")
        if not v.wait_statements():
            raise RunnerError("statements did not load on return")
        kept = v.site.selected_tab() == "Balance sheet" and v.site.pressed_period() == "Quarterly"
        v.seen["choices_kept"] = kept
        if not kept:  # chooses again what was lost
            v.read(1200)
            v.tab("Balance sheet")
            v.site.click_period("Quarterly")
        v.look_at("Balance sheet")
        v.read(3000)
    else:
        v.read(8000)
    v.seen["goal"] = True


def p4_search(v: Visit) -> None:
    v.site.open("/home")
    v.read(2000)
    tries = ["Zorvalune Works", "Zorvalune", "Zorvalune Works Ltd"] if v.unit.role == "problem" else []
    tries.append("ZVQ7")  # the ticker is printed under "Featured company"
    for words in tries:
        if v.search(words):
            v.read(1000)
            v.site.press_track("home.search.result")
            v.site.page.wait_for_url("**/financials")
            if not v.wait_statements():
                raise RunnerError("statements did not load")
            v.look_at("Income statement")
            v.read(3000)
            v.seen["goal"] = True
            return
        v.read(2500)  # reads "No companies found", thinks, tries other words
    raise RunnerError("no search found the company")


def p5_covered_button(v: Visit) -> None:
    v.site.open("/home")
    v.read(2500)
    taps = 0
    for pause in (900, 450, 1200):
        v.site.tap_centre("home.cta.financials")
        taps += 1
        v.wait(pause)
        if v.site.path() == "/financials":
            break
    v.seen["taps_on_button"] = taps
    if v.site.path() != "/financials":
        v.seen["recovered_by_menu"] = True
        v.go("nav.financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.look_at("Income statement")
    v.read(3000)
    v.seen["goal"] = True


def p6_export(v: Visit) -> None:
    v.site.open("/financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.read(2000)
    attempts = 0
    while attempts < 3:
        attempts += 1
        if v.download():
            break
        v.read(1500)  # nothing happened; tries again
    v.seen["download_attempts"] = attempts
    v.seen["goal"] = v.site.visible_text("Download started")
    v.read(2500)


def l1_cycle(v: Visit) -> None:
    v.site.open("/financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    for label in ("Balance sheet", "Cash flow", "Income statement"):
        v.read(2000)
        if not v.tab(label):
            raise RunnerError(f"tab {label} did not open")
        v.look_at(label)
    v.site.click_period("Quarterly")
    v.read(2500)


def l2_reclick(v: Visit) -> None:
    v.site.open("/financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.read(1500)
    v.site.click_tab("Income statement")  # already on show: nothing changes, as designed
    v.read(1800)
    v.tab("Balance sheet")
    v.look_at("Balance sheet")
    v.read(3000)


def l3_explorer(v: Visit) -> None:
    v.site.open("/home")
    v.read(1500)
    for round_ in range(2):
        if not v.search("ZVQ7" if round_ == 0 else "zvq7"):
            raise RunnerError("ticker search found nothing")
        v.site.press_track("home.search.result")
        v.site.page.wait_for_url("**/financials")
        if not v.wait_statements():
            raise RunnerError("statements did not load")
        v.read(3000)
        v.tab("Cash flow" if round_ == 0 else "Balance sheet")
        v.read(6000)
        if round_ == 0:
            v.site.page.go_back()
            v.site.page.locator("h1").wait_for()
            v.read(1500)


def l4_quick_look(v: Visit) -> None:
    v.site.open("/home")
    v.read(2500)
    v.site.scroll_by(450)
    v.read(4000)
    v.reason = "left"


def l5_long_read(v: Visit) -> None:
    v.site.open("/support")
    for pixels in (400, 400, 300):
        v.read(6000)
        v.site.scroll_by(pixels)
    v.read(5000)
    v.reason = "left"


def l6_two_downloads(v: Visit) -> None:
    v.site.open("/financials")
    if not v.wait_statements():
        raise RunnerError("statements did not load")
    v.read(2000)
    if not v.download():
        raise RunnerError("download failed")
    v.read(3000)
    v.site.click_period("Quarterly")
    v.read(1500)
    if not v.download():
        raise RunnerError("download failed")
    v.read(2000)


JOURNEYS: dict[str, Callable[[Visit], None]] = {
    "B": baseline, "P1": p1_slow_statements, "P2": p2_first_click, "P3": p3_choices_after_support,
    "P4": p4_search, "P5": p5_covered_button, "P6": p6_export, "L1": l1_cycle, "L2": l2_reclick,
    "L3": l3_explorer, "L4": l4_quick_look, "L5": l5_long_read, "L6": l6_two_downloads,
}  # fmt: skip


# --- One session ---


@dataclass
class UnitResult:
    unit_id: str
    session_id: str
    device: str
    status: str = "failed"
    seen: dict[str, Any] = field(default_factory=dict)
    end_reason: str | None = None
    tracker: dict[str, Any] | None = None
    failure: str | None = None
    seconds: float = 0.0


def run_unit(browser: Any, unit: Unit, release: str, improvements: Sequence[str], run_id: str,
             session_id: str, token: str) -> UnitResult:  # fmt: skip
    result = UnitResult(unit.unit_id, session_id, unit.device)
    started = time.monotonic()
    width, height = VIEWPORTS[unit.device]
    mobile = unit.device == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, service_workers="block")  # fmt: skip
    routes = Routes()
    try:
        for script in init_scripts(unit, release, improvements, run_id, session_id, token):
            context.add_init_script(script)
        if unit.role == "problem" and unit.scenario == "P1":
            context.route(STATEMENTS_ROUTE, routes.slow_statements)
        if unit.role == "problem" and unit.scenario == "P6":
            context.route(EXPORT_ROUTE, routes.failing_export)
        page = context.new_page()
        site = DemoSite(page, unit.device, SITE_ORIGIN)
        visit = Visit(site, routes, unit, random.Random(unit.seed))
        original_open = site.open

        def open_and_wait(path: str) -> None:
            original_open(path)
            page.wait_for_function(TRACKER_READY, timeout=STEP_TIMEOUT_MS)

        site.open = open_and_wait  # type: ignore[method-assign]
        JOURNEYS[unit.scenario](visit)
        visit.wait(200)  # let the last goals be checked
        result.seen = visit.seen | {"stressor_requests_held": routes.statement_requests,
                                    "export_failures_served": routes.export_failures}  # fmt: skip
        result.end_reason = visit.reason
        result.tracker = page.evaluate("r => window.__eiqRunnerTracker.finish(r)", visit.reason)
        problems = tracker_problems(result.tracker)
        if problems:
            raise RunnerError("; ".join(problems))
        result.status = "completed"
    except Exception as error:
        result.failure = _safe(error, token)
    finally:
        routes.drop_all()
        try:
            context.close()
        except Exception as error:
            result.failure = result.failure or _safe(error, token)
            result.status = "failed"
        result.seconds = round(time.monotonic() - started, 1)
    return result


# --- The whole run ---


def run_plan(units: Sequence[Unit], plan: dict[str, Any], release: str, improvements: Sequence[str],
             label: str, headless: bool = True, progress: Callable[[str], None] = print) -> dict[str, Any]:  # fmt: skip
    if release not in RELEASES:
        raise RunnerError(f"release must be one of {RELEASES}")
    unknown = set(improvements) - set(IMPROVEMENTS)
    if unknown or (release == "1.0" and improvements):
        raise RunnerError("release 1.0 has no improvements; 1.1 takes only known improvement names")
    settings = get_settings()
    check_database(settings.database_path)
    config = RunnerConfig(headless=headless)
    with httpx.Client(trust_env=False, timeout=5) as client:
        check_servers(config, client)
    engine = create_database_engine(settings.database_path)
    results: list[UnitResult] = []
    failures: list[str] = []
    database: dict[str, Any] | None = None
    run_id: str | None = None
    try:
        factory = create_session_factory(engine)
        run = create_run(factory, len(units), TOKEN_LIFE, datetime.now(UTC))
        run_id = run.run_id
        with _launch(headless) as browser:
            for n, (unit, session_id) in enumerate(zip(units, run.session_ids, strict=True), start=1):
                result = run_unit(browser, unit, release, improvements, run.run_id, session_id, run.token)
                results.append(result)
                progress(f"  [{n}/{len(units)}] {result.status:9} {result.seconds:5.1f}s")
                if result.failure:
                    failures.append(f"{unit.unit_id}: {result.failure}")
        database, found = verify_database(factory, run.run_id, results,  # type: ignore[arg-type]
                                          timedelta(seconds=settings.late_after_seconds))  # fmt: skip
        failures += found
    except Exception as error:
        failures.append(_safe(error, ""))
    finally:
        engine.dispose()
    by_unit = {u.unit_id: u for u in units}
    return {
        "about": "Private demo V2 run report. Holds hidden plan data: never give it to agents.",
        "data_class": "simulated",
        "label": label,
        "run_id": run_id,
        "release": release,
        "improvements": sorted(improvements) if release == "1.1" else [],
        "plan_version": plan["plan_version"],
        "plan_sha256": plan["plan_sha256"],
        "sessions_total": len(units),
        "sessions_completed": sum(r.status == "completed" for r in results),
        "devices": dict(Counter(u.device for u in units)),
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "units": [
            {"unit_id": r.unit_id, "scenario": by_unit[r.unit_id].scenario, "role": by_unit[r.unit_id].role,
             "pair_id": by_unit[r.unit_id].pair_id, "device": r.device, "persona": by_unit[r.unit_id].persona,
             "session_id": r.session_id, "status": r.status, "end_reason": r.end_reason, "seen": r.seen,
             "events_accepted": (r.tracker or {}).get("accepted"), "failure": r.failure, "seconds": r.seconds}
            for r in results
        ],  # fmt: skip
        "database": database,
        "failures": failures,
        "ok": not failures and bool(results) and all(r.status == "completed" for r in results),
    }


def write_report(report: dict[str, Any], folder: Path = RUNS_DIR) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{report['label']}-{report['run_id'] or 'no-run'}.json"
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(report, indent=2) + "\n")
    return path


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.runner")
    parser.add_argument("--release", choices=RELEASES, default="1.0")
    parser.add_argument("--improvements", default="", help="comma-separated, release 1.1 only")
    parser.add_argument("--smoke", action="store_true", help="the 14-visit development subset")
    parser.add_argument("--label", required=True)
    parser.add_argument("--headed", action="store_true")
    options = parser.parse_args(arguments)
    plan, units = load_plan(PLAN_FILE)
    if options.smoke:
        units = smoke_units(units)
    fixes = [x for x in options.improvements.split(",") if x]
    try:
        report = run_plan(units, plan, options.release, fixes, options.label, not options.headed)
    except RunnerError as error:
        print(f"Run not started: {error}", file=sys.stderr)
        return 1
    path = write_report(report)
    print(f"Run {report['run_id']}: {report['sessions_completed']} of {report['sessions_total']} completed. "
          f"Report: {path}")  # fmt: skip
    for failure in report["failures"]:
        print(f"  FAILED {failure}", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
