"""The smoke runner, without a browser: configuration, steps, F03, cleanup and reports.

The real 20-session browser run is not part of this suite. See docs/smoke_runner.md.
"""

import json
import re
from pathlib import Path
from typing import Any, get_args
from unittest.mock import MagicMock

import httpx
import pytest

from backend.config import PROJECT_ROOT
from backend.simulation import runner
from backend.simulation.catalogue import (
    ChoosePeriod,
    ChooseStatement,
    ComparePeriods,
    FindFigure,
    GoTo,
    Step,
    load_catalogue,
)
from backend.simulation.plan import SMOKE_VERSION, HiddenPlan, HiddenSession, build_plan
from backend.simulation.runner import (
    Driver,
    RunnerConfig,
    RunnerError,
    SessionResult,
    check_origin,
)
from backend.simulation.seeds import MasterSeed
from backend.analysis.reader import SessionData
from backend.analysis.signals import S02_WINDOW_MS, session_hits
from tests.analysis_helpers import Ev, cid, click, end, mem_session, response, start, view

TOKEN = "eiq_rt_" + "T" * 43
RUN_ID = "RUN-ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SESSION_ID = "SES-ABCDEFGHIJKLMNOPQRSTUVWX"
FINANCIALS_TS = PROJECT_ROOT / "frontend" / "site" / "src" / "data" / "financials.ts"


@pytest.fixture(scope="module")
def smoke() -> HiddenPlan:
    return build_plan(MasterSeed.for_tests(1), SMOKE_VERSION)


@pytest.fixture(scope="module")
def scenarios() -> dict[str, Any]:
    return {s.scenario_id: s for s in load_catalogue().scenarios}


def one(plan: HiddenPlan, role: str) -> HiddenSession:
    return next(s for s in plan.sessions if s.role == role)


# --- A fake page that behaves like the site, F03 included ---


class FakeSite:
    """Statement tabs, period buttons and a table, as the real site shows them."""

    ENDS = {"annual": ["2026-06-30", "2025-06-30", "2024-06-30"],
            "quarterly": ["2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30"]}  # fmt: skip

    def __init__(self, f03_on: bool = False, ignore_always: bool = False) -> None:
        self.f03_on, self.ignore_always = f03_on, ignore_always
        self.at = "/home"
        self.statement, self.period = "Income statement", "Annual"
        self.clicks: list[str] = []
        self.revealed: list[tuple[str, int]] = []

    def open(self, path: str) -> None:
        self.at = path

    def path(self) -> str:
        return self.at

    def follow_link(self, track_id: str) -> None:
        self.at = {"nav.financials": "/financials", "nav.home": "/home"}[track_id]
        self.statement, self.period = "Income statement", "Annual"

    def click_tab(self, label: str) -> None:
        self.clicks.append(label)
        if label != self.statement and (self.ignore_always or self.f03_on):
            self.f03_on = False
            return  # ignored, as firstTabClick.ts does
        self.statement = label

    def wait_tab(self, label: str, timeout_ms: int) -> bool:
        return self.statement == label

    def selected_tab(self) -> str:
        return self.statement

    def click_period(self, label: str) -> None:
        self.period = label

    def pressed_period(self) -> str:
        return self.period

    def caption(self) -> str:
        return f"{self.statement}, {self.period.lower()}"

    def status(self) -> str:
        return f"Showing {self.caption()}"

    def row(self, label: str) -> list[tuple[str | None, str]]:
        statement = next(k for k, v in runner.STATEMENT_LABELS.items() if v == self.statement)
        if label not in runner.LINE_LABELS[statement].values():
            return []
        return [(end, "−1,234" if i else "5,678") for i, end in enumerate(self.ENDS[self.period.lower()])]

    def reveal(self, label: str, index: int) -> None:
        self.revealed.append((label, index))

    def pause(self, ms: int) -> None:
        pass


# --- Configuration and addresses ---


@pytest.mark.parametrize("origin", ["http://127.0.0.1:5174", "http://127.0.0.1:8000"])
def test_local_origins_are_accepted(origin: str) -> None:
    assert check_origin(origin) == origin


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:5174", "https://127.0.0.1:5174", "http://127.0.0.1:5174/home",
     "http://127.0.0.1", "http://10.0.0.1:5174", "http://127.0.0.1:99999", "http://127.0.0.1:0",
     "http://127.0.0.1:5174@evil.example"],  # fmt: skip
)
def test_other_origins_are_refused(origin: str) -> None:
    with pytest.raises(RunnerError):
        check_origin(origin)


def test_config_accepts_only_the_addresses_the_site_and_api_use() -> None:
    config = RunnerConfig()
    assert (config.site_origin, config.api_origin) == ("http://127.0.0.1:5174", "http://127.0.0.1:8000")
    with pytest.raises(RunnerError, match="the site must be"):
        RunnerConfig(site_origin="http://127.0.0.1:5175")
    with pytest.raises(RunnerError, match="the site must be"):
        RunnerConfig(api_origin="http://127.0.0.1:8001")


def test_site_and_api_addresses_match_the_site_code() -> None:
    sender = (PROJECT_ROOT / "frontend" / "site" / "src" / "tracker" / "sender.ts").read_text(encoding="utf-8")
    assert f'const API = "{runner.API_ORIGIN}/api/v1/events";' in sender
    vite = (PROJECT_ROOT / "frontend" / "site" / "vite.config.ts").read_text(encoding="utf-8")
    assert 'host: "127.0.0.1", port: 5174' in vite and runner.SITE_ORIGIN.endswith(":5174")


def test_report_folder_is_ignored_by_git() -> None:
    import subprocess

    target = runner.REPORT_DIR.relative_to(PROJECT_ROOT).as_posix() + "/RUN-X.json"
    assert subprocess.run(["git", "check-ignore", "-q", target], cwd=PROJECT_ROOT).returncode == 0


# --- What the site shows: labels match the site's own code ---


def test_labels_match_the_site() -> None:
    source = FINANCIALS_TS.read_text(encoding="utf-8")
    blocks = re.split(r'\n  \{\n    id: "', source.split("export const STATEMENTS")[1])[1:]
    found: dict[str, dict[str, str]] = {}
    for block in blocks:
        statement = block.split('"')[0]
        label = re.search(r'label: "([^"]+)",\n    lines', block)
        assert label and runner.STATEMENT_LABELS[statement] == label.group(1)
        found[statement] = dict(re.findall(r'\{ id: "(\w+)", label: "([^"]+)"', block))
    assert found == runner.LINE_LABELS
    for period, label in runner.PERIOD_LABELS.items():
        assert f'{{ id: "{period}", label: "{label}" }}' in source


# --- Every supported step type ---


def test_every_catalogue_step_type_has_a_handler() -> None:
    kinds = {get_args(model.model_fields["do"].annotation)[0] for model in get_args(get_args(Step)[0])}
    assert kinds == set(runner.STEP_HANDLERS) == {
        "go_to", "choose_statement", "choose_period", "find_figure", "compare_periods"
    }  # fmt: skip


def test_go_to_follows_the_menu_link_and_checks_the_page() -> None:
    site = FakeSite()
    driver = Driver(site, f03_on=False)
    driver.start("home")
    driver.run([GoTo(do="go_to", page="financials", via="nav.financials")])
    assert site.at == "/financials" and driver.seen.steps_done == 1


def test_choose_statement_and_period_check_tab_status_and_caption() -> None:
    site = FakeSite()
    driver = Driver(site, f03_on=False)
    driver.start("financials")
    driver.run([ChooseStatement(do="choose_statement", statement="balance_sheet", input="eligible"),
                ChoosePeriod(do="choose_period", period="quarterly")])  # fmt: skip
    assert site.caption() == "Balance sheet, quarterly"
    assert (driver.statement, driver.period) == ("balance_sheet", "quarterly")


def test_find_figure_reads_the_newest_column_and_reveals_it() -> None:
    site = FakeSite()
    driver = Driver(site, f03_on=False)
    driver.start("financials")
    driver.run([ChooseStatement(do="choose_statement", statement="balance_sheet", input="eligible"),
                ChoosePeriod(do="choose_period", period="quarterly"),
                FindFigure(do="find_figure", line="cash", period="latest")])  # fmt: skip
    assert driver.seen.figures == [{"statement": "balance_sheet", "period": "quarterly", "line": "cash",
                                    "which": "latest", "period_end": "2026-06-30", "shown": "5,678"}]  # fmt: skip
    assert site.revealed == [("Cash", 0)]


def test_compare_periods_reads_both_columns() -> None:
    site = FakeSite()
    driver = Driver(site, f03_on=False)
    driver.start("financials")
    driver.run([ChooseStatement(do="choose_statement", statement="cash_flow", input="eligible"),
                ComparePeriods(do="compare_periods", line="operatingCash", periods=("latest", "previous"))])  # fmt: skip
    assert [f["period_end"] for f in driver.seen.figures] == ["2026-06-30", "2025-06-30"]
    assert [f["shown"] for f in driver.seen.figures] == ["5,678", "−1,234"]


def test_a_line_the_statement_lacks_fails() -> None:
    driver = Driver(FakeSite(), f03_on=False)
    driver.start("financials")
    with pytest.raises(RunnerError, match="has no line"):
        driver.run([FindFigure(do="find_figure", line="cash", period="latest")])  # income statement


def test_a_page_that_shows_the_wrong_view_fails() -> None:
    site = FakeSite()
    site.period = "Quarterly"  # the page did not open on its defaults
    with pytest.raises(RunnerError, match="pressed period"):
        Driver(site, f03_on=False).start("financials")


def test_every_runnable_scenario_runs_on_the_fake_site(scenarios: dict[str, Any]) -> None:
    for scenario in load_catalogue().runnable():
        driver = Driver(FakeSite(), f03_on=False)
        driver.start(scenario.start_page)
        assert driver.run(scenario.steps).steps_done == len(scenario.steps), scenario.scenario_id


# --- F03 versus control ---


def test_f03_session_sees_the_first_click_ignored_then_the_second_work() -> None:
    site = FakeSite(f03_on=True)
    driver = Driver(site, f03_on=True)
    driver.start("financials")
    seen = driver.run([ChooseStatement(do="choose_statement", statement="cash_flow", input="eligible")])
    assert seen.f03_first_click_ignored and site.clicks == ["Cash flow", "Cash flow"]
    assert site.selected_tab() == "Cash flow"


def test_control_session_sees_the_first_click_work() -> None:
    site = FakeSite()
    seen = Driver(site, f03_on=False)
    seen.start("financials")
    result = seen.run([ChooseStatement(do="choose_statement", statement="cash_flow", input="eligible")])
    assert not result.f03_first_click_ignored and site.clicks == ["Cash flow"]


def test_fault_session_whose_click_is_not_ignored_fails() -> None:
    driver = Driver(FakeSite(f03_on=False), f03_on=True)
    driver.start("financials")
    with pytest.raises(RunnerError, match="not ignored"):
        driver.run([ChooseStatement(do="choose_statement", statement="cash_flow", input="eligible")])


def test_control_session_whose_click_is_ignored_fails() -> None:
    driver = Driver(FakeSite(f03_on=True), f03_on=False)
    driver.start("financials")
    with pytest.raises(RunnerError, match="did not select"):
        driver.run([ChooseStatement(do="choose_statement", statement="cash_flow", input="eligible")])


def test_only_f03_fault_sessions_get_the_switch(smoke: HiddenPlan) -> None:
    for session in smoke.sessions:
        scripts = runner.init_scripts(session, RUN_ID, SESSION_ID, TOKEN)
        has_switch = any("__veridaneBehavior" in s for s in scripts)
        assert has_switch == (session.role == "fault"), session.role
        assert len(scripts) == (2 if session.role == "fault" else 1)


def test_the_switch_is_exactly_what_the_site_expects(smoke: HiddenPlan) -> None:
    scripts = runner.init_scripts(one(smoke, "fault"), RUN_ID, SESSION_ID, TOKEN)
    assert '{version: 1, first_tab_click: "ignore"}' in scripts[1]
    site = (PROJECT_ROOT / "frontend" / "site" / "src" / "behavior" / "firstTabClick.ts").read_text(encoding="utf-8")
    assert 'const NAME = "__veridaneBehavior";' in site and 'first_tab_click === "ignore"' in site


def test_a_fault_the_site_cannot_switch_on_is_refused(smoke: HiddenPlan) -> None:
    other = one(smoke, "fault").model_copy(update={"fault_code": "F04"})
    with pytest.raises(RunnerError, match="no switch for fault F04"):
        runner.init_scripts(other, RUN_ID, SESSION_ID, TOKEN)


# --- Nothing hidden reaches the page ---


def test_page_scripts_hold_only_the_handoff_fields(smoke: HiddenPlan) -> None:
    for session in smoke.sessions:
        text = "\n".join(runner.init_scripts(session, RUN_ID, SESSION_ID, TOKEN))
        hidden = [session.scenario_id, session.run_code, session.family_id, session.persona_id,
                  session.behaviour_seed, session.role, smoke.plan_sha256, smoke.plan_version,
                  "PAIR-", "F03", "medium", "persona", "scenario"]  # fmt: skip
        for value in hidden:
            assert value not in text, value
        handoff = re.search(r"window.__veridaneRun = \{(.*?)\};", text, re.DOTALL)
        assert handoff is not None
        keys = re.findall(r"(\w+):", handoff.group(1).split("ready:")[0])
        assert keys == ["run_id", "session_id", "run_token"] and "ready: (tracker)" in handoff.group(1)


def test_handoff_values_are_safely_quoted() -> None:
    session = HiddenSession.model_validate(
        {"slot": 0, "scenario_id": "J03-62DW", "run_code": "J03-AAAA", "family_id": "J03",
         "role": "control", "fault_code": None, "intensity": None, "pair_id": "PAIR-001",
         "persona_id": "P01", "device": "desktop", "behaviour_seed": "a" * 64}  # fmt: skip
    )
    script = runner.init_scripts(session, 'RUN-"};alert(1);//', SESSION_ID, TOKEN)[0]
    assert '"RUN-\\"};alert(1);//"' in script


# --- Failures and cleanup ---


def test_a_session_that_fails_still_closes_its_context(smoke: HiddenPlan, scenarios: dict[str, Any]) -> None:
    browser = MagicMock()
    context = browser.new_context.return_value
    context.new_page.return_value.goto.side_effect = RuntimeError(f"boom with {TOKEN}")
    session = one(smoke, "control")
    result = runner.run_session(browser, RunnerConfig(), session, scenarios[session.scenario_id],
                                RUN_ID, SESSION_ID, TOKEN)  # fmt: skip
    context.close.assert_called_once()
    assert result.status == "failed" and result.failure and TOKEN not in result.failure
    assert "[token]" in result.failure


def test_device_settings_follow_the_plan(smoke: HiddenPlan, scenarios: dict[str, Any]) -> None:
    for device in ("desktop", "mobile"):
        browser = MagicMock()
        browser.new_context.return_value.new_page.return_value.goto.side_effect = RuntimeError("stop")
        session = next(s for s in smoke.sessions if s.device == device)
        runner.run_session(browser, RunnerConfig(), session, scenarios[session.scenario_id],
                           RUN_ID, SESSION_ID, TOKEN)  # fmt: skip
        options = browser.new_context.call_args.kwargs
        width, height = runner.VIEWPORTS[device]
        assert options["viewport"] == {"width": width, "height": height}
        assert options["is_mobile"] is options["has_touch"] is (device == "mobile")
        assert options["service_workers"] == "block"


def test_browser_is_closed_when_starting_it_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    playwright = MagicMock()
    playwright.chromium.launch.side_effect = RuntimeError("no browser")
    starter = MagicMock()
    starter.return_value.start.return_value = playwright
    monkeypatch.setattr("playwright.sync_api.sync_playwright", starter)
    with pytest.raises(RuntimeError), runner._launch(True):
        pass
    playwright.stop.assert_called_once()


def test_browser_and_playwright_are_closed_after_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    playwright = MagicMock()
    starter = MagicMock()
    starter.return_value.start.return_value = playwright
    monkeypatch.setattr("playwright.sync_api.sync_playwright", starter)
    with pytest.raises(ValueError), runner._launch(True):
        raise ValueError("a session crashed")
    playwright.chromium.launch.return_value.close.assert_called_once()
    playwright.stop.assert_called_once()


def test_missing_database_is_refused_and_not_created(tmp_path: Path) -> None:
    path = tmp_path / "none.sqlite"
    with pytest.raises(RunnerError, match="no database"):
        runner.check_database(path)
    assert not path.exists()


def test_unmigrated_database_is_refused(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "empty.sqlite"
    sqlite3.connect(path).close()
    with pytest.raises(RunnerError, match="not migrated"):
        runner.check_database(path)


def test_older_migration_is_refused(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE alembic_version (version_num TEXT)")
        db.execute("INSERT INTO alembic_version VALUES ('0001')")
    with pytest.raises(RunnerError, match="at migration 0001"):
        runner.check_database(path)


def servers(api: int | None, site: int | None, page: str = '<div id="root"></div>') -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        status = api if request.url.port == 8000 else site
        if status is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(status, text=page)

    return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.mark.parametrize(
    ("api", "site", "message"),
    [(None, 200, "API is not reachable"), (503, 200, "not healthy"),
     (200, None, "site is not reachable"), (200, 404, "did not serve")],  # fmt: skip
)
def test_unreachable_servers_are_reported(api: int | None, site: int | None, message: str) -> None:
    with servers(api, site) as client, pytest.raises(RunnerError, match=message):
        runner.check_servers(RunnerConfig(), client)


def test_reachable_servers_pass() -> None:
    with servers(200, 200) as client:
        runner.check_servers(RunnerConfig(), client)


def test_plan_uses_a_new_real_seed_and_the_smoke_version() -> None:
    seed, plan = runner.prepare_plan(load_catalogue())
    assert seed.origin == "generated" and plan.plan_version == SMOKE_VERSION and len(plan.sessions) == 20


def test_runnable_gate_failure_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "runnable_problems", lambda plan, catalogue: ["J03-X: needs future pages"])
    with pytest.raises(RunnerError, match="cannot run"):
        runner.prepare_plan(load_catalogue())


# --- Tracker reports and the run report ---

GOOD = {"recording": False, "ended": True, "stopped": None, "accepted": 12, "duplicates": 0,
        "refused": {}, "unconfirmed": 0, "dropped": 0}  # fmt: skip


def test_a_fully_confirmed_tracker_report_passes() -> None:
    assert runner.tracker_problems(GOOD) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [({"ended": False}, "session_end"), ({"stopped": "http_401"}, "stopped"),
     ({"unconfirmed": 3}, "not confirmed"), ({"dropped": 1}, "dropped"),
     ({"refused": {"SCHEMA": 1}}, "refused"), ({"accepted": 1}, "fewer than 2")],  # fmt: skip
)
def test_incomplete_delivery_is_a_failure(change: dict[str, Any], message: str) -> None:
    problems = runner.tracker_problems(GOOD | change)
    assert any(message in p for p in problems), problems


def test_no_tracker_report_is_a_failure() -> None:
    assert runner.tracker_problems(None) == ["no tracker report"]


def result(slot: int, role: str, ignored: bool, pair: str | None = None, device: str = "desktop") -> SessionResult:
    r = SessionResult(slot, f"SES-{slot:026d}", device, role, pair, status="completed", tracker=GOOD)
    r.observations.f03_first_click_ignored = ignored
    return r


def test_pair_problems_check_f03_against_the_role() -> None:
    good = [result(0, "fault", True, "PAIR-001"), result(1, "control", False, "PAIR-001")]
    assert runner.pair_problems(good) == []
    bad = [result(0, "fault", False, "PAIR-001"), result(1, "control", True, "PAIR-001")]
    assert len(runner.pair_problems(bad)) == 2
    assert runner.pair_problems([result(0, "fault", True, "PAIR-002")]) == [
        "PAIR-002: needs one fault and one control session"
    ]


def test_report_counts_and_holds_no_token(smoke: HiddenPlan, tmp_path: Path) -> None:
    results = [result(0, "fault", True, "PAIR-001", "mobile"), result(1, "control", False, "PAIR-001", "mobile"),
               result(2, "baseline", False)]  # fmt: skip
    report = runner.build_report(smoke, RUN_ID, results, {"ok": True}, [])
    assert report["sessions_completed"] == 3 and report["sessions_total"] == 20
    assert report["devices"] == {"mobile": 2, "desktop": 1}
    assert report["pairs"] == {"fault_control_pairs": 1, "mobile_pairs": 1, "f03_ignored_in_fault_halves": 1}
    assert report["delivery"] == {"accepted": 36, "duplicates": 0, "unconfirmed": 0, "dropped": 0, "refused": 0}
    assert report["plan_sha256"] == smoke.plan_sha256 and report["ok"] is True
    path = runner.write_report(report, tmp_path, runner.datetime(2026, 12, 4, tzinfo=runner.UTC))
    text = path.read_text(encoding="utf-8")
    assert "eiq_rt_" not in text and json.loads(text)["run_id"] == RUN_ID


def test_any_failure_makes_the_report_fail(smoke: HiddenPlan) -> None:
    results = [result(0, "control", False)]
    assert runner.build_report(smoke, RUN_ID, results, None, ["slot 0: broke"])["ok"] is False
    results[0].status = "failed"
    assert runner.build_report(smoke, RUN_ID, results, None, [])["ok"] is False
    assert runner.build_report(None, None, [], None, [])["ok"] is False


def test_end_reason_follows_the_role(smoke: HiddenPlan) -> None:
    assert runner.end_reason(one(smoke, "chose_to_leave")) == "left"
    for role in ("fault", "control", "look_alike", "baseline"):
        assert runner.end_reason(one(smoke, role)) == "completed"


def test_cli_reports_a_refusal_without_starting(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(config: RunnerConfig) -> dict[str, Any]:
        raise RunnerError("the API is not reachable at http://127.0.0.1:8000. Start it first.")

    monkeypatch.setattr(runner, "run_smoke", refuse)
    assert runner.main([]) == 1
    assert "not reachable" in capsys.readouterr().err


def test_runner_never_prints_or_reveals_a_seed_or_token() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "export_for_answer_key" not in source and "._key(" not in source
    assert not re.search(r"print\([^)]*token", source)


# --- F03: the ignored click must stay assessable by the S02 dead-click rule ---


class TimedSite(FakeSite):
    """FakeSite with a virtual clock that records the events the tracker would send.

    Actions take no time; only the runner's own pauses move the clock. So a session that ends
    the moment its last step finishes is the worst case for an observation window."""

    PAGES = {"/home": "home", "/financials": "financials", "/support": "support"}

    def __init__(self, f03_on: bool) -> None:
        super().__init__(f03_on=f03_on)
        self.clock = 0.0
        self.events: list[Ev] = []
        self.ignored_seq: int | None = None

    def _add(self, event: Ev) -> int:
        self.events.append(event)
        return len(self.events)  # mem_session numbers events from 1, in this order

    def open(self, path: str) -> None:
        super().open(path)
        self._add(start(self.clock, self.PAGES[path]))
        self._add(view(self.PAGES[path], self.clock))

    def follow_link(self, track_id: str) -> None:
        before = self.PAGES[self.at]
        super().follow_link(track_id)
        self._add(view(self.PAGES[self.at], self.clock, from_page=before))

    def _clicked(self, element: str, changed: bool) -> None:
        seq = self._add(click(self.clock, element=element, page=self.PAGES[self.at]))
        if changed:
            self.clock += 20
            self._add(response(cid(SID_T, seq), self.clock, 20, page=self.PAGES[self.at]))
        elif self.ignored_seq is None:
            self.ignored_seq = seq

    def click_tab(self, label: str) -> None:
        before = self.statement
        super().click_tab(label)
        self._clicked("fin.tab.statement", changed=self.statement == label or before == label)

    def click_period(self, label: str) -> None:
        super().click_period(label)
        self._clicked("fin.period", changed=True)

    def pause(self, ms: int) -> None:
        self.clock += ms

    def end_now(self) -> SessionData:
        self._add(end(self.clock, page=self.PAGES[self.at]))
        return mem_session(self.events, SID_T)


SID_T = "SES-AAAAAA01"


def fault_runs(plan: HiddenPlan, scenarios: dict[str, Any]) -> list[TimedSite]:
    runs = []
    for session in (s for s in plan.sessions if s.role == "fault"):
        scenario = scenarios[session.scenario_id]
        site = TimedSite(f03_on=True)
        driver = Driver(site, f03_on=True)
        driver.start(scenario.start_page)
        assert driver.run(scenario.steps).f03_first_click_ignored
        runs.append(site)
    assert runs
    return runs


def test_the_ignored_click_has_a_complete_s02_window_before_session_end(smoke: HiddenPlan,
                                                                        scenarios: dict[str, Any]) -> None:  # fmt: skip
    for site in fault_runs(smoke, scenarios):
        session = site.end_now()  # ends the moment the last step finishes: the worst case
        events = list(session.events)
        assert [e.seq for e in events] == sorted(e.seq for e in events)
        assert [e.mono_ms for e in events] == sorted(e.mono_ms for e in events)  # time never runs backwards
        ignored = next(e for e in events if e.seq == site.ignored_seq)
        assert ignored.type == "click"
        assert not any(e.type == "ui_response" and e.props["cause_event_id"] == ignored.event_id for e in events)
        ended = next(e for e in events if e.type == "session_end")
        assert ended.mono_ms - ignored.mono_ms >= S02_WINDOW_MS  # the whole window is observed
        dead = [h for h in session_hits(session) if h.rule_id == "S02"]
        assert [(h.status, h.evidence_ids) for h in dead] == [("hit", [ignored.evidence_id])]  # the real rule


def test_the_old_500_ms_wait_left_the_ignored_click_not_assessable(smoke: HiddenPlan, scenarios: dict[str, Any],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """The regression this guards: with the earlier wait, a quick visit ended inside the window."""
    monkeypatch.setattr(runner, "F03_WAIT_MS", 500)
    statuses = {h.status for site in fault_runs(smoke, scenarios)
                for h in session_hits(site.end_now()) if h.rule_id == "S02"}  # fmt: skip
    assert statuses == {"not_assessable"}


def test_the_f03_wait_is_longer_than_the_s02_window() -> None:
    assert runner.F03_WAIT_MS > S02_WINDOW_MS
