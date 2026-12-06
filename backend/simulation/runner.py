"""The 20-session smoke runner: plays the smoke plan in real Chromium on the local site.

Start the API and the site first (see docs/smoke_runner.md), then:

    python -m backend.simulation.runner

Hidden data: agents must never import this module or read its reports. The browser page
gets only the run ID, the session ID, the run token and a ready callback, plus the F03
switch on F03 fault sessions. Nothing else from the plan reaches the page.

The run token is kept in memory only. It is never printed, logged or written to the report.
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.config import PROJECT_ROOT, get_settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.database.models import (
    EventRow,
    IssuedSessionRow,
    RejectedEventRow,
    RejectionCountRow,
    SessionRow,
)
from backend.simulation.catalogue import (
    FIRST_PERIOD,
    FIRST_STATEMENT,
    Catalogue,
    ChoosePeriod,
    ChooseStatement,
    ComparePeriods,
    FindFigure,
    GoTo,
    Scenario,
    load_catalogue,
)
from backend.simulation.plan import (
    SMOKE_VERSION,
    HiddenPlan,
    HiddenSession,
    bind,
    build_plan,
    runnable_problems,
)
from backend.simulation.seeds import MasterSeed, SeedLedger
from backend.tracking.intake import load_session_quality
from backend.tracking.runs import NewRun, create_run

SITE_ORIGIN = "http://127.0.0.1:5174"  # the only origin the API accepts events from
API_ORIGIN = "http://127.0.0.1:8000"  # the tracker sends events here; it is fixed in the site
REPORT_DIR = PROJECT_ROOT / "output" / "smoke_runs"  # ignored by Git
TOKEN_LIFE = timedelta(hours=1)

VIEWPORTS = {"desktop": (1440, 900), "mobile": (390, 844)}  # as the site's browser tests
PAGE_PATHS = {"home": "/home", "financials": "/financials", "support": "/support"}
F03_CODE = "F03"
# How long an ignored click is watched for a late change, before the visitor tries again. Longer
# than the S02 dead-click window (1.5 s), so the session cannot end inside that window and the
# click stays assessable. A real visitor also waits a moment before clicking again.
F03_WAIT_MS = 2000
STEP_TIMEOUT_MS = 10_000

# What the site shows. A test compares these with frontend/site/src/data/financials.ts.
STATEMENT_LABELS = {
    "income_statement": "Income statement",
    "balance_sheet": "Balance sheet",
    "cash_flow": "Cash flow",
}
PERIOD_LABELS = {"annual": "Annual", "quarterly": "Quarterly"}
LINE_LABELS = {
    "income_statement": {
        "revenue": "Revenue", "costOfSales": "Cost of sales", "grossProfit": "Gross profit",
        "operatingCosts": "Operating costs", "operatingProfit": "Operating profit",
        "interest": "Interest", "profitBeforeTax": "Profit before tax", "tax": "Tax",
        "netIncome": "Net income",
    },
    "balance_sheet": {
        "cash": "Cash", "receivables": "Owed by customers", "inventory": "Inventory",
        "equipment": "Equipment", "totalAssets": "Total assets", "payables": "Owed to suppliers",
        "borrowings": "Borrowings", "totalLiabilities": "Total liabilities",
        "shareCapital": "Share capital", "retainedEarnings": "Retained earnings",
        "totalEquity": "Total equity",
        "totalLiabilitiesAndEquity": "Total liabilities and equity",
    },
    "cash_flow": {
        "netIncome": "Net income", "depreciation": "Depreciation",
        "receivablesChange": "Change in owed by customers",
        "inventoryChange": "Change in inventory", "payablesChange": "Change in owed to suppliers",
        "operatingCash": "Cash from operations", "equipmentPurchases": "Equipment bought",
        "investingCash": "Cash used for investing", "borrowingChange": "Change in borrowings",
        "dividends": "Dividends paid", "financingCash": "Cash from financing",
        "netCashChange": "Net change in cash", "openingCash": "Opening cash",
        "closingCash": "Closing cash",
    },
}  # fmt: skip
WHICH_COLUMN = {"latest": 0, "previous": 1}  # the site lists the newest period first
AMOUNT = re.compile(r"^−?\d{1,3}(,\d{3})*$")  # as formatAmount writes it

_HANDOFF = """if (location.origin === %s) {
  window.__veridaneRun = {run_id: %s, session_id: %s, run_token: %s,
    ready: (tracker) => { window.__eiqRunnerTracker = tracker; }};
}"""
_F03_SWITCH = """if (location.origin === %s) {
  window.__veridaneBehavior = {version: 1, first_tab_click: "ignore"};
}"""


class RunnerError(Exception):
    """The smoke run cannot start or go on. The message never holds the token."""


# --- Configuration ---


def check_origin(origin: str) -> str:
    """Only plain local addresses, like http://127.0.0.1:5174, with no path."""
    if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin):
        raise RunnerError(f"not a local address of the form http://127.0.0.1:PORT: {origin!r}")
    if int(origin.rsplit(":", 1)[1]) > 65535:
        raise RunnerError(f"port out of range: {origin!r}")
    return origin


@dataclass(frozen=True)
class RunnerConfig:
    site_origin: str = SITE_ORIGIN
    api_origin: str = API_ORIGIN
    report_dir: Path = REPORT_DIR
    headless: bool = True

    def __post_init__(self) -> None:
        check_origin(self.site_origin)
        check_origin(self.api_origin)
        # The built site sends events to one fixed address and the API accepts one origin.
        if self.site_origin != SITE_ORIGIN or self.api_origin != API_ORIGIN:
            raise RunnerError(f"the site must be {SITE_ORIGIN} and the API {API_ORIGIN}")


# --- Before anything is created ---


def check_database(path: Path) -> None:
    """The database must exist and be at the newest migration. Nothing is created here."""
    if not path.is_file():  # opening a missing file would create it
        raise RunnerError(f"no database at {path}. Run the migrations first; nothing was created.")
    head = ScriptDirectory.from_config(Config(str(PROJECT_ROOT / "alembic.ini"))).get_current_head()
    engine = create_database_engine(path)
    try:
        with engine.connect() as db:
            current = db.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one_or_none()
    except SQLAlchemyError:
        raise RunnerError("the database is not migrated (no migration record)") from None
    finally:
        engine.dispose()
    if current != head:
        raise RunnerError(f"the database is at migration {current}, not {head}. Run the migrations.")


def check_servers(config: RunnerConfig, client: httpx.Client) -> None:
    """The API must report healthy, and the site must serve its page."""
    try:
        health = client.get(config.api_origin + "/health")
    except httpx.HTTPError:
        raise RunnerError(f"the API is not reachable at {config.api_origin}. Start it first.") from None
    if health.status_code != 200:
        raise RunnerError(f"the API at {config.api_origin} is not healthy ({health.status_code})")
    try:
        page = client.get(config.site_origin + "/home")
    except httpx.HTTPError:
        raise RunnerError(f"the site is not reachable at {config.site_origin}. Start it first.") from None
    if page.status_code != 200 or 'id="root"' not in page.text:
        raise RunnerError(f"the site at {config.site_origin} did not serve its page")


def prepare_plan(catalogue: Catalogue) -> tuple[MasterSeed, HiddenPlan]:
    """A new real seed, the smoke plan, and the runnable gate. Raises if any fails."""
    seed = MasterSeed.generate()
    SeedLedger().check(seed)  # in memory only: the seed_use table does not exist yet
    plan = build_plan(seed, SMOKE_VERSION)  # build_plan refuses any plan check_plan rejects
    problems = runnable_problems(plan, catalogue)
    if problems:
        raise RunnerError("the plan has scenarios the site cannot run: " + "; ".join(problems))
    return seed, plan


# --- What the page receives ---


def init_scripts(session: HiddenSession, run_id: str, session_id: str, token: str,
                 origin: str = SITE_ORIGIN) -> list[str]:  # fmt: skip
    """The handoff, and the F03 switch only for F03 fault sessions. Nothing else."""
    scripts = [_HANDOFF % tuple(json.dumps(v) for v in (origin, run_id, session_id, token))]
    if session.role == "fault":
        if session.fault_code != F03_CODE:
            raise RunnerError(f"the site has no switch for fault {session.fault_code}")
        scripts.append(_F03_SWITCH % json.dumps(origin))
    return scripts


# --- Driving the page ---


class Site(Protocol):
    """What the driver needs from the page. PlaywrightSite is the real one."""

    def open(self, path: str) -> None: ...
    def path(self) -> str: ...
    def follow_link(self, track_id: str) -> None: ...
    def click_tab(self, label: str) -> None: ...
    def wait_tab(self, label: str, timeout_ms: int) -> bool: ...
    def selected_tab(self) -> str: ...
    def click_period(self, label: str) -> None: ...
    def pressed_period(self) -> str: ...
    def status(self) -> str: ...
    def caption(self) -> str: ...
    def row(self, label: str) -> list[tuple[str | None, str]]: ...
    def reveal(self, label: str, index: int) -> None: ...
    def pause(self, ms: int) -> None: ...


@dataclass
class Observations:
    """What the runner saw. Kept in the private report, never in events."""

    steps_done: int = 0
    tab_clicks: int = 0
    f03_first_click_ignored: bool = False
    figures: list[dict[str, str]] = field(default_factory=list)


class Driver:
    """Runs one scenario's steps on the page and checks what the page shows."""

    def __init__(self, site: Site, f03_on: bool) -> None:
        self.site = site
        self.f03_waiting = f03_on  # the site ignores at most one tab click per page load
        self.statement = FIRST_STATEMENT
        self.period = FIRST_PERIOD
        self.seen = Observations()

    def start(self, page: str) -> None:
        self.site.open(PAGE_PATHS[page])
        self._arrived(page)

    def run(self, steps: Iterable[Any]) -> Observations:
        for step in steps:
            handler = STEP_HANDLERS.get(step.do)
            if handler is None:
                raise RunnerError(f"step {step.do!r} is not supported")
            handler(self, step)
            self.seen.steps_done += 1
        return self.seen

    def _arrived(self, page: str) -> None:
        if self.site.path() != PAGE_PATHS[page]:
            raise RunnerError(f"expected {PAGE_PATHS[page]}, the page is at {self.site.path()}")
        if page == "financials":  # each visit to the page starts from its defaults
            self.statement, self.period = FIRST_STATEMENT, FIRST_PERIOD
            self._check_view()

    def _check_view(self) -> None:
        statement, period = STATEMENT_LABELS[self.statement], PERIOD_LABELS[self.period]
        if self.site.selected_tab() != statement:
            raise RunnerError(f"selected tab is {self.site.selected_tab()!r}, expected {statement!r}")
        if self.site.pressed_period() != period:
            raise RunnerError(f"pressed period is {self.site.pressed_period()!r}, expected {period!r}")
        caption = f"{statement}, {period.lower()}"
        if self.site.status() != f"Showing {caption}":
            raise RunnerError(f"status says {self.site.status()!r}, expected 'Showing {caption}'")
        if self.site.caption() != caption:
            raise RunnerError(f"table caption is {self.site.caption()!r}, expected {caption!r}")

    # One method per step type.

    def go_to(self, step: GoTo) -> None:
        self.site.follow_link(step.via)
        self._arrived(step.page)

    def choose_statement(self, step: ChooseStatement) -> None:
        target = STATEMENT_LABELS[step.statement]
        changes = step.statement != self.statement
        self.site.click_tab(target)
        self.seen.tab_clicks += 1
        if changes and self.f03_waiting:
            # F03: this first click must do nothing. The site decides; the runner only checks.
            self.site.pause(F03_WAIT_MS)
            if self.site.selected_tab() != STATEMENT_LABELS[self.statement]:
                raise RunnerError("F03 session: the first tab click was not ignored")
            self.f03_waiting = False
            self.seen.f03_first_click_ignored = True
            self.site.click_tab(target)
            self.seen.tab_clicks += 1
        if not self.site.wait_tab(target, STEP_TIMEOUT_MS):
            raise RunnerError(f"clicking {target!r} did not select it")
        self.statement = step.statement
        self._check_view()

    def choose_period(self, step: ChoosePeriod) -> None:
        self.site.click_period(PERIOD_LABELS[step.period])
        self.period = step.period
        self._check_view()

    def find_figure(self, step: FindFigure) -> None:
        self._figure(step.line, step.period)

    def compare_periods(self, step: ComparePeriods) -> None:
        if step.periods[0] == step.periods[1]:
            raise RunnerError("comparing a period with itself")
        for which in step.periods:
            self._figure(step.line, which)

    def _figure(self, line: str, which: str) -> None:
        self._check_view()
        label = LINE_LABELS[self.statement].get(line)
        if label is None:
            raise RunnerError(f"{STATEMENT_LABELS[self.statement]} has no line {line!r}")
        cells = self.site.row(label)
        index = WHICH_COLUMN[which]
        if len(cells) <= index:
            raise RunnerError(f"row {label!r} has no {which} column")
        period_end, text = cells[index]
        ends = sorted((end for end, _ in cells if end is not None), reverse=True)
        if period_end is None or len(ends) <= index or ends[index] != period_end:
            raise RunnerError(f"row {label!r}: the {which} column has no figure")
        if not AMOUNT.fullmatch(text):
            raise RunnerError(f"row {label!r}: {text!r} is not an amount")
        self.site.reveal(label, index)
        self.seen.figures.append(
            {"statement": self.statement, "period": self.period, "line": line,
             "which": which, "period_end": period_end, "shown": text}  # fmt: skip
        )


STEP_HANDLERS: dict[str, Callable[[Driver, Any], None]] = {
    "go_to": Driver.go_to,
    "choose_statement": Driver.choose_statement,
    "choose_period": Driver.choose_period,
    "find_figure": Driver.find_figure,
    "compare_periods": Driver.compare_periods,
}


class PlaywrightSite:
    """The real page. Desktop visits click with the mouse; mobile visits tap."""

    def __init__(self, page: Any, device: str, origin: str) -> None:
        self.page, self.mobile, self.origin = page, device == "mobile", origin
        page.set_default_timeout(STEP_TIMEOUT_MS)

    def _press(self, target: Any) -> None:
        if self.mobile:
            target.tap()
        else:
            target.click()

    def open(self, path: str) -> None:
        self.page.goto(self.origin + path)
        self.page.locator("h1").wait_for()

    def path(self) -> str:
        return self.page.evaluate("location.pathname")

    def follow_link(self, track_id: str) -> None:
        nav = self.page.get_by_role("navigation", name="Primary")
        link = nav.locator(f'[data-track-id="{track_id}"]')
        menu = nav.get_by_role("button", name="Menu")
        before = self.path()  # read before the click: afterwards it has already changed
        if not link.is_visible() and menu.is_visible():  # on a phone the links sit in a menu
            self._press(menu)
        self._press(link)
        self.page.wait_for_function("p => location.pathname !== p", arg=before)
        self.page.locator("h1").wait_for()

    def _tab(self, label: str) -> Any:
        return self.page.get_by_role("tab", name=label, exact=True)

    def click_tab(self, label: str) -> None:
        self._press(self._tab(label))

    def wait_tab(self, label: str, timeout_ms: int) -> bool:
        try:
            self._tab(label).and_(self.page.locator('[aria-selected="true"]')).wait_for(
                timeout=timeout_ms
            )
        except Exception:  # Playwright's timeout error
            return False
        return True

    def selected_tab(self) -> str:
        return self.page.locator('[role="tab"][aria-selected="true"]').inner_text().strip()

    def click_period(self, label: str) -> None:
        group = self.page.get_by_role("group", name="Period")
        button = group.get_by_role("button", name=label, exact=True)
        self._press(button)
        button.and_(self.page.locator('[aria-pressed="true"]')).wait_for()

    def pressed_period(self) -> str:
        group = self.page.get_by_role("group", name="Period")
        return group.locator('[aria-pressed="true"]').inner_text().strip()

    def status(self) -> str:
        text = self.page.get_by_role("status").text_content() or ""  # the page has only one
        return " ".join(text.split())

    def caption(self) -> str:
        return self.page.locator("#statement-panel caption").inner_text().strip()

    def _row(self, label: str) -> Any:
        header = self.page.get_by_role("rowheader", name=label, exact=True)
        return self.page.locator("#statement-panel tbody tr").filter(has=header)

    def row(self, label: str) -> list[tuple[str | None, str]]:
        cells = self._row(label).locator("td")
        return [
            (cells.nth(i).get_attribute("data-period"), cells.nth(i).inner_text().strip())
            for i in range(cells.count())
        ]

    def reveal(self, label: str, index: int) -> None:
        self._row(label).locator("td").nth(index).scroll_into_view_if_needed()
        self.pause(150)  # let the tracker check what is now on screen

    def pause(self, ms: int) -> None:
        self.page.wait_for_timeout(ms)


# --- One session ---

TRACKER_READY = "() => window.__eiqRunnerTracker !== undefined"


@dataclass
class SessionResult:
    slot: int
    session_id: str
    device: str
    role: str
    pair_id: str | None
    status: str = "failed"
    observations: Observations = field(default_factory=Observations)
    tracker: dict[str, Any] | None = None
    failure: str | None = None


def tracker_problems(report: dict[str, Any] | None) -> list[str]:
    """Anything short of 'every event confirmed by the server' is a problem."""
    if report is None:
        return ["no tracker report"]
    problems = []
    if not report.get("ended"):
        problems.append("session_end was not recorded")
    if report.get("stopped") is not None:
        problems.append(f"tracker stopped: {report['stopped']}")
    if report.get("unconfirmed", 0):
        problems.append(f"{report['unconfirmed']} events not confirmed by the server")
    if report.get("dropped", 0):
        problems.append(f"{report['dropped']} events dropped")
    if report.get("refused"):
        problems.append(f"events refused: {report['refused']}")
    if report.get("accepted", 0) < 2:
        problems.append("fewer than 2 events accepted")
    return problems


def end_reason(session: HiddenSession) -> str:
    """A chose-to-leave visit ends by leaving; every other visit completes its steps."""
    return "left" if session.role == "chose_to_leave" else "completed"


def run_session(browser: Any, config: RunnerConfig, session: HiddenSession, scenario: Scenario,
                run_id: str, session_id: str, token: str) -> SessionResult:  # fmt: skip
    result = SessionResult(session.slot, session_id, session.device, session.role, session.pair_id)
    width, height = VIEWPORTS[session.device]
    mobile = session.device == "mobile"
    context = browser.new_context(
        viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile,
        service_workers="block",
    )  # fmt: skip
    try:
        for script in init_scripts(session, run_id, session_id, token, config.site_origin):
            context.add_init_script(script)
        page = context.new_page()
        site = PlaywrightSite(page, session.device, config.site_origin)
        driver = Driver(site, f03_on=session.role == "fault")
        driver.start(scenario.start_page)
        page.wait_for_function(TRACKER_READY, timeout=STEP_TIMEOUT_MS)
        result.observations = driver.run(scenario.steps)
        if session.role == "fault" and not result.observations.f03_first_click_ignored:
            raise RunnerError("F03 session never met an ignored first tab click")
        site.pause(200)  # let the last goals be checked
        result.tracker = page.evaluate("r => window.__eiqRunnerTracker.finish(r)", end_reason(session))
        problems = tracker_problems(result.tracker)
        if problems:
            raise RunnerError("; ".join(problems))
        result.status = "completed"
    except Exception as error:  # every failure is recorded; the run goes on to the next session
        result.failure = _safe(error, token)
    finally:
        try:
            context.close()
        except Exception as error:
            result.failure = result.failure or _safe(error, token)
            result.status = "failed"
    return result


def _safe(error: BaseException, token: str) -> str:
    """A one-line reason with the token removed, in case any message ever held it."""
    text = f"{type(error).__name__}: {error}".splitlines()[0][:300]
    return text.replace(token, "[token]") if token else text


# --- After the run: what the database holds ---


def verify_database(factory: sessionmaker[Session], run_id: str, results: Sequence[SessionResult],
                    late_after: timedelta) -> tuple[dict[str, Any], list[str]]:  # fmt: skip
    problems: list[str] = []
    wanted = {r.session_id: r for r in results}
    with factory() as db:
        issued = set(db.scalars(select(IssuedSessionRow.session_id).where(IssuedSessionRow.run_id == run_id)))
        if issued != set(wanted):
            problems.append(f"issued sessions for the run: {len(issued)}, expected {len(wanted)}")
        stored = {row.session_id: row for row in db.scalars(select(SessionRow).where(SessionRow.run_id == run_id))}
        if set(stored) - issued:
            problems.append("the run has sessions it never issued")
        rejected = db.scalar(select(RejectionCountRow.count).where(RejectionCountRow.run_id == run_id).limit(1))
        details = db.scalar(select(RejectedEventRow.id).where(RejectedEventRow.run_id == run_id).limit(1))
        if rejected is not None or details is not None:
            problems.append("the run has rejected events")
        qualities: Counter[str] = Counter()
        events_total = 0
        for session_id, result in wanted.items():
            where = f"session {session_id}"
            if session_id not in stored:
                problems.append(f"{where}: no stored session for this run")
                continue
            rows = db.execute(
                select(EventRow.seq, EventRow.type, EventRow.device)
                .where(EventRow.session_id == session_id).order_by(EventRow.seq)
            ).all()
            events_total += len(rows)
            types = [row.type for row in rows]
            if types.count("session_start") != 1 or types.count("session_end") != 1:
                problems.append(f"{where}: needs one session_start and one session_end")
            if [row.seq for row in rows] != list(range(1, len(rows) + 1)):
                problems.append(f"{where}: sequence numbers have gaps")
            if {row.device for row in rows} != {result.device}:
                problems.append(f"{where}: events are not all on {result.device}")
            accepted = (result.tracker or {}).get("accepted")
            if accepted != len(rows):
                problems.append(f"{where}: tracker says {accepted} accepted, database holds {len(rows)}")
            quality = load_session_quality(db, session_id, late_after)
            qualities[quality.quality if quality else "unknown"] += 1
            if quality is None or quality.quality != "valid":
                problems.append(f"{where}: quality is {quality.quality if quality else 'unknown'}")
    summary = {
        "issued_sessions": len(issued),
        "stored_sessions": len(stored),
        "events_stored": events_total,
        "rejected_events": 0 if rejected is None and details is None else "some",
        "quality": dict(qualities),
        "ok": not problems,
    }
    return summary, problems


def pair_problems(results: Sequence[SessionResult]) -> list[str]:
    """F03 must show in every fault half and in no other session."""
    problems = []
    for r in results:
        ignored = r.observations.f03_first_click_ignored
        if r.status == "completed" and ignored != (r.role == "fault"):
            problems.append(f"slot {r.slot}: role {r.role} but first click ignored = {ignored}")
    halves: dict[str, list[SessionResult]] = {}
    for r in results:
        if r.pair_id is not None:
            halves.setdefault(r.pair_id, []).append(r)
    for pair_id, members in sorted(halves.items()):
        if sorted(m.role for m in members) != ["control", "fault"]:
            problems.append(f"{pair_id}: needs one fault and one control session")
    return problems


# --- The report ---


def build_report(plan: HiddenPlan | None, run_id: str | None, results: Sequence[SessionResult],
                 database: dict[str, Any] | None, failures: list[str]) -> dict[str, Any]:  # fmt: skip
    completed = [r for r in results if r.status == "completed"]
    reports = [r.tracker or {} for r in results]
    pairs = {r.pair_id for r in results if r.pair_id}
    return {
        "about": "Private smoke-run report. Holds hidden plan data: never give it to agents.",
        "data_class": "simulated",
        "run_id": run_id,
        "plan_version": plan.plan_version if plan else None,
        "plan_sha256": plan.plan_sha256 if plan else None,
        "sessions_total": len(plan.sessions) if plan else 0,
        "sessions_completed": len(completed),
        "devices": dict(Counter(r.device for r in results)),
        "pairs": {
            "fault_control_pairs": len(pairs),
            "mobile_pairs": len({r.pair_id for r in results if r.pair_id and r.device == "mobile"}),
            "f03_ignored_in_fault_halves": sum(
                r.observations.f03_first_click_ignored for r in results if r.role == "fault"
            ),
        },
        "delivery": {
            name: sum(int(rep.get(name, 0)) for rep in reports)
            for name in ("accepted", "duplicates", "unconfirmed", "dropped")
        } | {"refused": sum(sum(rep.get("refused", {}).values()) for rep in reports)},
        "sessions": [
            {
                "slot": r.slot, "session_id": r.session_id, "device": r.device, "role": r.role,
                "pair_id": r.pair_id, "status": r.status,
                "steps_done": r.observations.steps_done,
                "tab_clicks": r.observations.tab_clicks,
                "f03_first_click_ignored": r.observations.f03_first_click_ignored,
                "figures": r.observations.figures, "tracker": r.tracker, "failure": r.failure,
            }  # fmt: skip
            for r in results
        ],
        "database": database,
        "failures": failures,
        "ok": not failures and len(completed) == len(results) and bool(results),
    }


def write_report(report: dict[str, Any], folder: Path, now: datetime) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{report['run_id'] or 'no-run'}-{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    path = folder / name
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


# --- The whole run ---


def run_smoke(config: RunnerConfig, launch: Callable[[bool], Any] | None = None) -> dict[str, Any]:
    """Check, plan, create the run, play every session, verify, and return the report."""
    settings = get_settings()
    check_database(settings.database_path)
    with httpx.Client(trust_env=False, timeout=5) as client:
        check_servers(config, client)
    catalogue = load_catalogue()
    _seed, plan = prepare_plan(catalogue)
    scenarios = {s.scenario_id: s for s in catalogue.scenarios}

    engine = create_database_engine(settings.database_path)
    results: list[SessionResult] = []
    failures: list[str] = []
    database: dict[str, Any] | None = None
    run: NewRun | None = None
    try:
        factory = create_session_factory(engine)
        now = datetime.now(UTC)
        run = create_run(factory, len(plan.sessions), TOKEN_LIFE, now)
        record = bind(plan, run.run_id, list(run.session_ids), now)
        with (launch or _launch)(config.headless) as browser:
            for slot, session_id in enumerate(record.session_ids):
                session = plan.sessions[slot]
                result = run_session(browser, config, session, scenarios[session.scenario_id],
                                     record.run_id, session_id, run.token)  # fmt: skip
                results.append(result)
                if result.failure:
                    failures.append(f"slot {slot}: {result.failure}")
        failures += pair_problems(results)
        database, found = verify_database(factory, run.run_id, results,
                                          timedelta(seconds=settings.late_after_seconds))  # fmt: skip
        failures += found
    except Exception as error:
        failures.append(_safe(error, run.token if run else ""))
    finally:
        engine.dispose()
    return build_report(plan, run.run_id if run else None, results, database, failures)


class _launch:
    """Starts Playwright and Chromium, and always closes both."""

    def __init__(self, headless: bool) -> None:
        self.headless = headless

    def __enter__(self) -> Any:
        from playwright.sync_api import sync_playwright  # only needed for a real run

        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch(headless=self.headless)
        except Exception:
            self._playwright.stop()
            raise
        return self._browser

    def __exit__(self, *_exc: object) -> None:
        try:
            self._browser.close()
        finally:
            self._playwright.stop()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.simulation.runner")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--report-dir", type=Path, default=REPORT_DIR)
    options = parser.parse_args(arguments)
    try:
        config = RunnerConfig(report_dir=options.report_dir, headless=not options.headed)
        report = run_smoke(config)
    except RunnerError as error:
        print(f"Smoke run not started: {error}", file=sys.stderr)
        return 1
    path = write_report(report, config.report_dir, datetime.now(UTC))
    print(f"Run {report['run_id']}: {report['sessions_completed']} of {report['sessions_total']} "
          f"sessions completed. Report: {path}")  # fmt: skip
    for failure in report["failures"]:
        print(f"  FAILED {failure}", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
