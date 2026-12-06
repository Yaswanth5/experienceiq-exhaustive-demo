"""Metric families, hand-checked, and how missing data changes eligibility."""

from typing import Any

from backend.analysis.metrics import build_metrics
from backend.analysis.models import Metric
from backend.analysis.reader import SessionData
from tests.analysis_helpers import Ev, cid, click, end, mem_session, response, start, view


def metric(sessions: list[SessionData], metric_id: str, no_events: tuple[str, ...] = ()) -> Metric:
    return next(m for m in build_metrics(sessions, no_events) if m.metric_id == metric_id)


def ev(kind: str, mono: float, page: str = "financials", **props: Any) -> Ev:
    return Ev(kind, props, mono, page)


def sid(n: int) -> str:
    return f"SES-AAAAAA{n:02d}"


def test_navigation_counts_transitions_entries_and_journeys() -> None:
    a = mem_session([start(page="home"), view("home", 0), view("financials", 100, "home"), end(200)], sid(1))
    b = mem_session([start(page="financials"), view("financials", 0), end(100)], sid(2))
    assert metric([a, b], "MET-NAV-PAGE-VIEWS").breakdown == {"financials": 2, "home": 1}
    assert metric([a, b], "MET-NAV-TRANSITIONS").breakdown == {"home>financials": 1}
    assert metric([a, b], "MET-NAV-ENTRY-PAGES").breakdown == {"financials": 1, "home": 1}
    journeys = metric([a, b], "MET-NAV-JOURNEYS")
    assert journeys.breakdown == {"financials": 1, "home>financials": 1} and journeys.unknown_sessions == 0
    loads = metric([a, b], "MET-NAV-PAGE-LOAD-MS").distribution
    assert loads is not None and loads.n == 3 and loads.median == 100


def test_gapped_sessions_count_in_descriptive_counts_but_not_in_journeys() -> None:
    gapped = mem_session([start(), view("financials", 0), Ev("session_end", {"reason": "left", "dropped_count": 1},
                                                             50, seq=4)], sid(1))  # fmt: skip
    assert gapped.quality.quality == "incomplete"
    views = metric([gapped], "MET-NAV-PAGE-VIEWS")
    assert views.count == 1 and views.lower_bound is True
    journeys = metric([gapped], "MET-NAV-JOURNEYS")
    assert journeys.status == "unknown" and journeys.excluded_sessions == {"has_gaps_or_no_recorded_end": 1}


def test_interaction_metrics() -> None:
    s = mem_session([start(), click(100, kind="tab"), response(cid(sid(1), 2), 200, 100), click(300, kind="button",
                     enabled=False), ev("tab_change", 350, from_tab="income_statement", to_tab="cash_flow"),
                     end(5000)], sid(1))  # fmt: skip
    assert metric([s], "MET-INT-CLICKS").breakdown == {"button": 1, "tab": 1}
    disabled = metric([s], "MET-INT-DISABLED-CLICK-SHARE")
    assert (disabled.numerator, disabled.denominator, disabled.value) == (1, 2, 0.5)
    rate = metric([s], "MET-INT-CLICK-RESPONSE-RATE")
    assert (rate.numerator, rate.denominator, rate.value) == (1, 2, 0.5)
    assert metric([s], "MET-INT-UI-RESPONSES").breakdown == {"content_change": 1}
    assert metric([s], "MET-INT-TAB-CHANGES").breakdown == {"income_statement>cash_flow": 1}


def test_click_response_rate_leaves_out_clicks_whose_follow_up_is_unknowable() -> None:
    s = mem_session([start(), click(100), click(300)], sid(1))  # no recorded end
    rate = metric([s], "MET-INT-CLICK-RESPONSE-RATE")
    assert rate.status == "unknown" and rate.denominator == 0 and rate.value is None
    assert rate.excluded_sessions == {"follow_up_unknowable_events": 2}


def test_search_metrics_use_tokens_and_lengths_only() -> None:
    s = mem_session([start(page="search"), ev("search_submit", 10, "search", query_token="q_004", query_length=7),
                     ev("search_result", 20, "search", result_count=0, latency_ms=30),
                     ev("search_submit", 30, "search", query_token="unlisted", query_length=12),
                     ev("search_result", 40, "search", result_count=3, latency_ms=50),
                     ev("result_open", 50, "search", rank=1, company_id="AVL7"), end(60)], sid(1))  # fmt: skip
    assert metric([s], "MET-SEARCH-SUBMITS").breakdown == {"q_004": 1, "unlisted": 1}
    zero = metric([s], "MET-SEARCH-ZERO-RESULT-RATE")
    assert (zero.numerator, zero.denominator, zero.value) == (1, 2, 0.5)
    opens = metric([s], "MET-SEARCH-RESULT-OPEN-RATE")
    assert (opens.numerator, opens.denominator) == (1, 1)
    latency = metric([s], "MET-SEARCH-LATENCY-MS").distribution
    assert latency is not None and latency.median == 40


def test_form_metrics() -> None:
    s = mem_session([start(page="register"), ev("form_start", 1, "register", form_id="register"),
                     ev("field_error", 2, "register", form_id="register", field_id="pass_rule", error_code="too_short"),
                     ev("form_submit", 3, "register", form_id="register", result="failure"),
                     ev("form_submit", 4, "register", form_id="register", result="success"), end(5)], sid(1))  # fmt: skip
    assert metric([s], "MET-FORM-FIELD-ERRORS").breakdown == {"register:pass_rule:too_short": 1}
    success = metric([s], "MET-FORM-SUBMIT-SUCCESS-RATE")
    assert (success.numerator, success.denominator) == (1, 2)
    flow = metric([s], "MET-FORM-START-TO-SUBMIT-RATE")
    assert (flow.numerator, flow.denominator) == (1, 1)


def test_technical_metrics_and_direct_symptoms() -> None:
    s = mem_session([start(), ev("request_end", 1, route_id="quote.get", status=500, duration_ms=10),
                     ev("request_end", 2, route_id="quote.get", status=200, duration_ms=30),
                     ev("client_error", 3, error_code="render_failed", component="chart"),
                     ev("layout_shift", 4, score=0.25, nearby_element="fin.table"),
                     ev("viewport_cover", 5, cover_id="notice.banner", target_id="fin.next", cover_ratio=0.8),
                     ev("state_loss", 6, state_kind="filters", before_count=2, after_count=0)], sid(1))  # fmt: skip
    failures = metric([s], "MET-TECH-REQUEST-FAILURE-RATE")
    assert (failures.numerator, failures.denominator) == (1, 2)
    assert metric([s], "MET-TECH-CLIENT-ERRORS").breakdown == {"render_failed:chart": 1}
    covers, losses = metric([s], "MET-TECH-VIEWPORT-COVERS"), metric([s], "MET-TECH-STATE-LOSS")
    assert covers.direct_symptom and losses.direct_symptom and covers.count == losses.count == 1


def test_missing_end_and_no_event_sessions_are_unknown_outcomes() -> None:
    ended = mem_session([start(), ev("goal_visible", 5, goal_type="statement_opened"), end(10, "left")], sid(1))
    open_ended = mem_session([start(), view("financials", 5)], sid(2))
    reasons = metric([ended, open_ended], "MET-OUT-END-REASONS", no_events=("SES-NOEVENTS1",))
    assert reasons.breakdown == {"left": 1, "unknown_no_events": 1, "unknown_no_recorded_end": 1}
    assert reasons.unknown_sessions == 2
    goal = metric([ended, open_ended], "MET-OUT-SESSIONS-WITH-GOAL-STATEMENT-OPENED", no_events=("SES-NOEVENTS1",))
    assert (goal.numerator, goal.denominator, goal.unknown_sessions) == (1, 1, 2)
    other = metric([ended, open_ended], "MET-OUT-SESSIONS-WITH-GOAL-PERIODS-COMPARED")
    assert (other.numerator, other.denominator, other.unknown_sessions) == (0, 1, 1)  # 'no' only when fully observed


def test_empty_view_says_not_observed() -> None:
    for m in build_metrics([], ()):
        assert m.status in ("not_observed", "unknown") and m.value is None, m.metric_id


def test_small_samples_are_marked() -> None:
    s = mem_session([start(), view("financials", 1), end(2)], sid(1))
    assert metric([s], "MET-NAV-PAGE-VIEWS").small_sample is True
