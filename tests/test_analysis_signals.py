"""Rules S01-S12 at their thresholds and just past them, absence checks, and severity."""

from typing import Any

import pytest

from backend.analysis import signals
from backend.analysis.models import Hit
from backend.analysis.reader import SessionData
from backend.analysis.signals import session_hits, severity
from tests.analysis_helpers import Ev, cid, click, end, mem_session, response, start, view

SID = "SES-AAAAAA01"


def results(session: SessionData, rule: str) -> list[Hit]:
    return [h for h in session_hits(session) if h.rule_id == rule]


def statuses(session: SessionData, rule: str) -> list[str]:
    return [h.status for h in results(session, rule)]


def ev(kind: str, mono: float, page: str = "financials", **props: Any) -> Ev:
    return Ev(kind, props, mono, page)


# --- S01 rage click ---


def burst(times: list[float], *extra: Ev, end_at: float | None = 20_000) -> list[Ev]:
    events = [start(), view("financials", 10), *[click(t) for t in times], *extra]
    return events + ([end(end_at)] if end_at is not None else [])


def test_s01_three_clicks_within_2_s_without_a_useful_change() -> None:
    s = mem_session(burst([1000, 1500, 3000]))
    (hit,) = results(s, "S01")
    assert hit.status == "hit" and hit.element_ids == ["fin.tab.cash_flow"] and hit.component == "unknown"
    assert statuses(mem_session(burst([1000, 1500, 3000.1])), "S01") == []


def test_s01_a_linked_useful_response_prevents_it() -> None:
    linked = response(cid(SID, 4), 3100, 1600)  # answers the second click (seq 4)
    assert statuses(mem_session(burst([1000, 1500, 3000], linked)), "S01") == []


def test_s01_message_responses_and_page_views_are_not_useful() -> None:
    message = response(cid(SID, 4), 3100, 1600, kind="message")
    assert statuses(mem_session(burst([1000, 1500, 3000], message)), "S01") == ["hit"]
    events = [start(), view("financials", 10), click(1000), view("financials", 1200, load="L2"),
              click(1500, load="L2"), click(2000, load="L2"), end(20_000)]  # fmt: skip
    assert statuses(mem_session(events), "S01") == ["hit"]  # a reload alone is not a useful change


def test_s01_without_a_recorded_end_is_not_assessable() -> None:
    assert statuses(mem_session(burst([1000, 1500, 3000], end_at=None)), "S01") == ["not_assessable"]


# --- S02 dead click ---


def dead(*extra: Ev, end_at: float | None = 10_000, end_seq: int | None = None) -> SessionData:
    events = [start(), view("financials", 10), click(1000), *extra]
    if end_at is not None:
        events.append(Ev("session_end", {"reason": "completed", "dropped_count": 0}, end_at, seq=end_seq))
    return mem_session(events)


def test_s02_no_response_or_request_is_a_dead_click() -> None:
    assert statuses(dead(), "S02") == ["hit"]


def test_s02_linked_response_at_exactly_1500_ms_is_in_time() -> None:
    assert statuses(dead(response(cid(SID, 3), 2500, 1500)), "S02") == []
    assert statuses(dead(response(cid(SID, 3), 2500.1, 1500.1)), "S02") == ["hit"]


def test_s02_a_request_starting_in_the_window_counts_even_if_it_ends_later() -> None:
    finished_late = ev("request_end", 6000, route_id="quote.get", status=200, duration_ms=3500)  # started at 2500
    assert statuses(dead(finished_late), "S02") == []
    too_late = ev("request_end", 6000, route_id="quote.get", status=200, duration_ms=3499.9)  # started at 2500.1
    assert statuses(dead(too_late), "S02") == ["hit"]


def test_s02_needs_a_recorded_end() -> None:
    assert statuses(dead(end_at=None), "S02") == ["not_assessable"]


def test_s02_an_end_inside_the_window_cuts_it_short() -> None:
    assert statuses(dead(end_at=2499), "S02") == ["not_assessable"]
    assert statuses(dead(end_at=2500), "S02") == ["hit"]


def test_s02_only_gaps_after_the_click_matter() -> None:
    assert statuses(dead(end_seq=6), "S02") == ["not_assessable"]  # seq 4-5 missing after the click
    before = mem_session([start(), Ev("page_view", {"from_page": None, "load_ms": 1}, 10, seq=3),
                          Ev("click", {"x": 1, "y": 1, "target_kind": "tab", "enabled": True}, 1000,
                             element="fin.tab.cash_flow", seq=4),
                          Ev("session_end", {"reason": "left", "dropped_count": 0}, 9000, seq=5)])  # fmt: skip
    assert statuses(before, "S02") == ["hit"]  # seq 2 is missing, but before the click


def test_s02_unknown_position_losses_block_a_negative_conclusion() -> None:
    events = [start(), view("financials", 10), click(1000), end(10_000)]
    assert statuses(mem_session(events, invalid_sequence_count=1), "S02") == ["not_assessable"]


def test_s02_reports_disabled_clicks_without_exempting_them() -> None:
    s = mem_session([start(), click(1000, enabled=False), end(10_000)])
    (hit,) = results(s, "S02")
    assert hit.status == "hit" and hit.detail == {"enabled": False}


# --- S03 repeated search ---


def search(mono: float, token: str, length: int = 5) -> Ev:
    return ev("search_submit", mono, "search", query_token=token, query_length=length)


def test_s03_three_edited_searches_within_60_s() -> None:
    base = [start(), search(0, "q_001"), search(30_000, "q_002"), search(60_000, "q_003"), end(70_000)]
    assert statuses(mem_session(base), "S03") == ["hit"]
    late = [start(), search(0, "q_001"), search(30_000, "q_002"), search(60_000.1, "q_003"), end(70_000)]
    assert statuses(mem_session(late), "S03") == []


def test_s03_needs_each_search_to_differ_from_the_one_before() -> None:
    same = [start(), search(0, "q_001"), search(10, "q_001"), search(20, "q_002"), end(100)]
    assert statuses(mem_session(same), "S03") == []
    by_length = [start(), search(0, "unlisted", 4), search(10, "unlisted", 5), search(20, "unlisted", 6), end(100)]
    assert statuses(mem_session(by_length), "S03") == ["hit"]


def test_s03_a_result_open_between_the_searches_prevents_it() -> None:
    opened = [start(), search(0, "q_001"), ev("result_open", 5, "search", rank=1, company_id="AVL7"),
              search(10, "q_002"), search(20, "q_003"), end(100)]  # fmt: skip
    assert statuses(mem_session(opened), "S03") == []


def test_s03_a_gap_between_the_searches_is_not_assessable() -> None:
    gapped = [start(), search(0, "q_001"), Ev("search_submit", {"query_token": "q_002", "query_length": 5}, 10,
              "search", seq=4), Ev("search_submit", {"query_token": "q_003", "query_length": 5}, 20, "search", seq=5)]  # fmt: skip
    assert statuses(mem_session(gapped), "S03") == ["not_assessable"]


# --- S04 zero results ---


def test_s04_zero_results_only() -> None:
    s = mem_session([start(), ev("search_result", 10, "search", result_count=0, latency_ms=5),
                     ev("search_result", 20, "search", result_count=1, latency_ms=5)])  # fmt: skip
    assert statuses(s, "S04") == ["hit"]


# --- S05 quick return ---


def quick(back_at: float, clicks: int = 1) -> SessionData:
    events = [start(page="home"), view("home", 0), view("financials", 1000, "home")]
    events += [click(1500 + i) for i in range(clicks)]
    return mem_session([*events, view("home", back_at, "financials"), end(back_at + 100, page="home")])


def test_s05_return_within_8_s_with_under_2_interactions() -> None:
    (hit,) = results(quick(9000), "S05")
    assert hit.status == "hit" and hit.page_id == "financials" and hit.detail["interactions"] == 1
    assert statuses(quick(9000.1), "S05") == []
    assert statuses(quick(5000, clicks=2), "S05") == []


def test_s05_scrolling_is_not_an_interaction_but_tab_changes_are() -> None:
    scroll = ev("scroll_sample", 1600, from_y=0, to_y=500)
    tab = ev("tab_change", 1700, from_tab="income_statement", to_tab="cash_flow")
    base = [start(page="home"), view("home", 0), view("financials", 1000, "home"), click(1500)]
    tail = [view("home", 5000, "financials"), end(5100, page="home")]
    assert statuses(mem_session([*base, scroll, *tail]), "S05") == ["hit"]
    assert statuses(mem_session([*base, tab, *tail]), "S05") == []


# --- S06 path loop ---


def loop(views: int, last_at: float) -> SessionData:
    pages = ["home", "financials"]
    times = [0.0] + [1000 + (last_at - 1000) * i / (views - 2) for i in range(views - 1)]
    events = [start(page="home")]
    for i in range(views):
        events.append(view(pages[i % 2], times[i], pages[(i + 1) % 2] if i else None))
    return mem_session([*events, end(last_at + 10)])


def test_s06_three_round_trips_within_3_min() -> None:
    (hit,) = results(loop(7, 181_000), "S06")  # moves from 1000 to 181000: 180 s
    assert hit.status == "hit" and hit.pages == ["financials", "home"] and hit.page_id == "multiple"
    assert statuses(loop(7, 181_000.1), "S06") == []
    assert statuses(loop(6, 100_000), "S06") == []  # two and a half round trips


# --- S07, S10, S12 ---


def test_s07_same_field_twice() -> None:
    error = {"form_id": "register", "field_id": "pass_rule", "error_code": "too_short"}
    assert statuses(mem_session([start(), Ev("field_error", error, 1), Ev("field_error", error, 2)]), "S07") == ["hit"]
    assert statuses(mem_session([start(), Ev("field_error", error, 1)]), "S07") == []


def test_s10_repeated_failures_of_the_same_action() -> None:
    fail = {"form_id": "alert", "result": "failure"}
    assert statuses(mem_session([start(), Ev("form_submit", fail, 1), Ev("form_submit", fail, 2)]), "S10") == ["hit"]
    req = [Ev("request_end", {"route_id": "quote.get", "status": s, "duration_ms": 5}, i) for i, s in enumerate((500, 0))]
    assert statuses(mem_session([start(), *req]), "S10") == ["hit"]
    other = [Ev("request_end", {"route_id": r, "status": 500, "duration_ms": 5}, 1) for r in ("quote.get", "financials.get")]
    assert statuses(mem_session([start(), *other]), "S10") == []
    ok = [Ev("request_end", {"route_id": "quote.get", "status": s, "duration_ms": 5}, 1) for s in (399, 500)]
    assert statuses(mem_session([start(), *ok]), "S10") == []


def test_s12_only_when_choices_drop() -> None:
    lost = mem_session([start(), ev("state_loss", 1, state_kind="filters", before_count=3, after_count=0)])
    kept = mem_session([start(), ev("state_loss", 1, state_kind="filters", before_count=3, after_count=3)])
    assert statuses(lost, "S12") == ["hit"] and statuses(kept, "S12") == []
    assert signals.DIRECT_SYMPTOM_RULES == {"S12"}


# --- S08 long-wait exit ---


def wait_then_end(load_ms: float, end_at: float | None) -> SessionData:
    events = [start(), view("financials", 1000, load_ms=load_ms)]
    return mem_session(events + ([end(end_at, reason="left")] if end_at is not None else []))


def test_s08_end_within_10_s_after_a_wait_over_4_s() -> None:
    (hit,) = results(wait_then_end(4001, 11_000), "S08")
    assert hit.status == "hit" and hit.detail["end_reason"] == "left"
    assert statuses(wait_then_end(4000, 11_000), "S08") == []
    assert statuses(wait_then_end(4001, 11_000.1), "S08") == []
    assert statuses(wait_then_end(4001, None), "S08") == ["not_assessable"]


# --- S09 scroll thrash ---


def thrash(px: float, last_change_at: float) -> SessionData:
    times = [0.0, 1000.0, 2000.0, 3000.0, 1000 + last_change_at]
    samples = [ev("scroll_sample", t, from_y=0, to_y=px if i % 2 == 0 else -px) for i, t in enumerate(times)]
    return mem_session([start(), *samples])


def test_s09_four_changes_within_5_s_with_segments_over_300_px() -> None:
    assert statuses(thrash(301, 5000), "S09") == ["hit"]  # changes at 1000 ... 6000
    assert statuses(thrash(301, 5000.1), "S09") == []
    assert statuses(thrash(300, 5000), "S09") == []


def test_s09_300_px_applies_to_accumulated_segments() -> None:
    samples = []
    t = 0.0
    for way in (1, -1, 1, -1, 1):
        for _ in range(2):  # two samples of 160 px each way: 320 px per segment
            samples.append(ev("scroll_sample", t, from_y=0, to_y=160 * way))
            t += 200
    assert statuses(mem_session([start(), *samples]), "S09") == ["hit"]


# --- S11 help escape ---


def test_s11_help_within_15_s_after_an_error() -> None:
    error = ev("client_error", 1000, error_code="render_failed", component="financial_table")
    def helped(at: float) -> SessionData:
        return mem_session([start(), error, ev("help_open", at, source_page="financials")])
    assert statuses(helped(16_000), "S11") == ["hit"]
    assert statuses(helped(16_000.1), "S11") == []


def test_s11_only_assessable_dead_clicks_trigger_it() -> None:
    help_open = ev("help_open", 3000, source_page="financials")
    with_end = mem_session([start(), click(1000), help_open, end(9000)])
    assert statuses(with_end, "S02") == ["hit"] and statuses(with_end, "S11") == ["hit"]
    without_end = mem_session([start(), click(1000), help_open])
    assert statuses(without_end, "S02") == ["not_assessable"] and statuses(without_end, "S11") == []


# --- Severity: component_architecture.md section 3.4 ---


def hits(*rules: str, status: str = "hit") -> list[Hit]:
    return [Hit(rule_id=r, status=status, session_id=SID, page_id="financials", component="unknown",  # type: ignore[arg-type]
                element_ids=[], detail={}, evidence_ids=[f"EV:{SID}:000001"]) for r in rules]  # fmt: skip


@pytest.mark.parametrize(
    ("rules", "level", "status"),
    [((), "none", "complete"), (("S02",), "low", "complete"), (("S05", "S09"), "low", "complete"),
     (("S02", "S07"), "medium", "partial"), (("S05", "S02"), "medium", "partial"),
     (("S01", "S02", "S07"), "high", "complete"), (("S05", "S09", "S04"), "high", "complete")],  # fmt: skip
)
def test_severity_follows_the_table(rules: tuple[str, ...], level: str, status: str) -> None:
    result = severity(SID, hits(*rules))
    assert (result.severity, result.severity_status) == (level, status)


def test_two_types_leave_the_unmet_goal_condition_not_assessable() -> None:
    assert severity(SID, hits("S02", "S07")).unassessed == [signals.HIGH_B]
    assert severity(SID, hits("S05", "S09")).unassessed == []  # S05 and S09 alone always stay low


def test_not_assessable_results_never_raise_severity() -> None:
    result = severity(SID, hits("S02") + hits("S01", "S03", status="not_assessable"))
    assert result.severity == "low" and result.signal_types == ["S02"]
    assert result.severity_status == "partial"
    assert result.unassessed == ["rule_not_assessable:S01", "rule_not_assessable:S03"]


def test_clusters_group_by_page_component_and_rule() -> None:
    s = mem_session([start(), click(1000), click(5000, element="fin.tab.balance_sheet"), end(10_000)])
    found = session_hits(s)
    level = {SID: severity(SID, found)}
    (cluster,) = signals.clusters(found, level)
    assert cluster.cluster_id == "CL-financials-unknown-S02" and cluster.hit_count == 2
    assert cluster.element_ids == {"fin.tab.balance_sheet": 1, "fin.tab.cash_flow": 1}
    assert cluster.sessions_by_severity == {"low": 1}


def test_every_rule_documents_source_text_and_absence_needs() -> None:
    assert [r.rule_id for r in signals.RULES] == [f"S{i:02d}" for i in range(1, 13)]
    source = {"S01": "3+ clicks on one target in 2 s, with no useful page change",
              "S05": "Returns within 8 s, with under 2 interactions",
              "S09": "4+ direction changes in 5 s, each over 300 px"}  # fmt: skip
    from backend.config import PROJECT_ROOT

    doc = (PROJECT_ROOT / "docs" / "component_architecture.md").read_text(encoding="utf-8")
    for rule in signals.RULES:
        assert f"| {rule.rule_id} | {rule.name} | {rule.source_text} |" in doc, rule.rule_id
        assert source.get(rule.rule_id, rule.source_text) == rule.source_text
