"""M4c Phase 3: session selection and derived issue values, from stored facts only."""

from typing import Any

import pytest

from backend.analysis.access import SessionFacts
from backend.analysis.models import Cluster, Hit
from backend.orchestration.contracts import MULTIPLE_COMPONENTS, DetectedIssue, JourneyTask
from backend.orchestration.selection import (
    MAX_CONTRAST,
    MAX_PRIMARY,
    Selection,
    derive_issue,
    journey_limitations,
    select_sessions,
)
from backend.orchestration.workflow import run_workflow
from tests import orchestration_fakes as f

CL = "CL-financials-unknown-S02"
CL2 = "CL-financials-unknown-S12"


def sid(n: int) -> str:
    return f"SES-{n:08d}"


def hit(session: str, status: str = "hit", rule: str = "S02", component: str = "unknown") -> Hit:
    return Hit(rule_id=rule, status=status, session_id=session, page_id="financials", component=component,  # type: ignore[arg-type]
               element_ids=[], detail={}, evidence_ids=[])  # fmt: skip


def cluster(cluster_id: str, hits: list[Hit], severity: dict[str, int] | None = None,
            component: str = "unknown") -> Cluster:  # fmt: skip
    return Cluster(cluster_id=cluster_id, page_id=cluster_id.split("-")[1], component=component,
                   rule_id=cluster_id.rsplit("-", 1)[1], direct_symptom=False,
                   hit_count=sum(h.status == "hit" for h in hits),
                   not_assessable_count=sum(h.status == "not_assessable" for h in hits),
                   session_count=len({h.session_id for h in hits if h.status == "hit"}), element_ids={},
                   sessions_by_severity=severity or {"low": 1}, hits=hits)  # fmt: skip


def fact(session: str, quality: str = "valid", severity: str = "low", status: str = "complete") -> SessionFacts:
    return SessionFacts(session_id=session, quality=quality, severity=severity, severity_status=status)  # type: ignore[arg-type]


def select(hits: list[Hit], facts: list[SessionFacts], *extra: Cluster) -> Selection:
    clusters = {CL: cluster(CL, hits), **{c.cluster_id: c for c in extra}}
    return select_sessions([CL, *(c.cluster_id for c in extra)], clusters, facts)


# --- Primary ---


def test_primary_is_ordered_by_hits_then_severity_then_session_id() -> None:
    hits = [hit(sid(5)), hit(sid(5)), hit(sid(5)),  # 3 hits
            hit(sid(4)), hit(sid(4)),  # 2 hits, low
            hit(sid(3)), hit(sid(3)),  # 2 hits, high
            hit(sid(2)), hit(sid(1))]  # 1 hit each, same severity: by ID  # fmt: skip
    facts = [fact(sid(5)), fact(sid(4), severity="low"), fact(sid(3), severity="high"), fact(sid(2)), fact(sid(1))]
    assert select(hits, facts).primary == (sid(5), sid(3), sid(4), sid(1), sid(2))


def test_hits_are_counted_across_all_of_the_issues_clusters() -> None:
    other = cluster(CL2, [hit(sid(2), rule="S12"), hit(sid(2), rule="S12")])
    facts = [fact(sid(1)), fact(sid(2))]
    assert select([hit(sid(1)), hit(sid(1)), hit(sid(2))], facts, other).primary == (sid(2), sid(1))


def test_primary_holds_at_most_six_sessions() -> None:
    hits = [hit(sid(n)) for n in range(1, 10)]
    selection = select(hits, [fact(sid(n)) for n in range(1, 10)])
    assert MAX_PRIMARY == 6
    assert selection.primary == tuple(sid(n) for n in range(1, 7))
    assert selection.supplementary == ()


def test_invalid_sessions_are_never_selected() -> None:
    hits = [hit(sid(1)), hit(sid(1)), hit(sid(2))]
    facts = [fact(sid(1), quality="invalid", severity="high"), fact(sid(2)), fact(sid(3), quality="invalid", severity="none")]
    selection = select(hits, facts)
    assert selection.primary == (sid(2),)
    assert sid(1) not in selection.supplementary + selection.contrast
    assert sid(3) not in selection.contrast  # invalid sessions are never contrasts either


def test_sessions_outside_the_view_are_never_selected() -> None:
    selection = select([hit(sid(1)), hit(sid(9))], [fact(sid(1))])  # sid(9) has a hit but no facts in this view
    assert selection.primary == (sid(1),)


def test_not_assessable_results_do_not_make_a_session_primary() -> None:
    selection = select([hit(sid(1), status="not_assessable")], [fact(sid(1))])
    assert selection.primary == () and not selection.has_primary


# --- Supplementary ---


@pytest.mark.parametrize(("valid", "expected"), [(1, 2), (2, 1), (3, 0), (0, 0)])
def test_incomplete_sessions_only_top_up_one_or_two_primary_sessions_to_three(valid: int, expected: int) -> None:
    valid_ids = [sid(n) for n in range(1, valid + 1)]
    incomplete_ids = [sid(n) for n in range(11, 15)]
    hits = [hit(s) for s in valid_ids + incomplete_ids]
    facts = [fact(s) for s in valid_ids] + [fact(s, quality="incomplete") for s in incomplete_ids]
    selection = select(hits, facts)
    assert len(selection.supplementary) == expected
    assert set(selection.supplementary) <= set(incomplete_ids)
    assert not set(selection.supplementary) & set(selection.primary)


def test_supplementary_sessions_use_the_same_ordering() -> None:
    hits = [hit(sid(1)), hit(sid(12)), hit(sid(13)), hit(sid(13)), hit(sid(11))]
    facts = [fact(sid(1)), fact(sid(11), "incomplete", "low"), fact(sid(12), "incomplete", "high"),
             fact(sid(13), "incomplete", "none")]  # fmt: skip
    assert select(hits, facts).supplementary == (sid(13), sid(12))  # 2 hits first; then high before low


def test_supplementary_sessions_are_labelled_and_restricted_in_the_journey_task() -> None:
    selection = Selection((sid(1),), (sid(11), sid(12)), ())
    assert journey_limitations(selection) == ["partial_timeline", "unmatched_contrasts", "incomplete_supplementary"]
    assert "incomplete_supplementary" not in journey_limitations(Selection((sid(1),), (), ()))
    issue = derive_issue("ISS-001", detected([CL]), {CL: cluster(CL, [hit(sid(1))])}, [fact(sid(1))])
    with pytest.raises(ValueError):  # the task contract refuses a top-up beyond three
        JourneyTask(issue=issue, primary_session_ids=[sid(1), sid(2)],
                    supplementary_incomplete_session_ids=[sid(11), sid(12)])  # fmt: skip


# --- Contrast ---


def test_contrast_sessions_are_valid_complete_and_unaffected_by_id_order() -> None:
    facts = [fact(sid(1)),  # struggling
             fact(sid(9), severity="none"), fact(sid(7), severity="none"), fact(sid(8), severity="none"),
             fact(sid(6), severity="none"),  # four eligible: the first three by ID
             fact(sid(2), severity="none", status="partial"),  # severity not complete
             fact(sid(3), severity="low"),  # severity not none
             fact(sid(4), quality="incomplete", severity="none"),  # not valid
             fact(sid(5), severity="none")]  # a not-assessable result for this issue  # fmt: skip
    selection = select([hit(sid(1)), hit(sid(5), status="not_assessable")], facts)
    assert MAX_CONTRAST == 3
    assert selection.contrast == (sid(6), sid(7), sid(8))


def test_selection_is_deterministic_whatever_the_input_order() -> None:
    hits = [hit(sid(n)) for n in (4, 2, 3, 1)]
    facts = [fact(sid(n)) for n in (4, 2, 3, 1)] + [fact(sid(n), severity="none") for n in (9, 8)]
    first = select(hits, facts)
    assert select(list(reversed(hits)), list(reversed(facts))) == first


def test_samples_never_overlap() -> None:
    hits = [hit(sid(1)), hit(sid(11))]
    facts = [fact(sid(1)), fact(sid(11), "incomplete", "none"), fact(sid(21), severity="none")]
    s = select(hits, facts)
    everything = [*s.primary, *s.supplementary, *s.contrast]
    assert len(everything) == len(set(everything)) == 3


def test_an_issue_citing_a_cluster_not_in_the_view_is_refused() -> None:
    with pytest.raises(ValueError):
        select_sessions(["CL-financials-unknown-S09"], {}, [])


# --- Derived issue values (D5, O6) ---


def detected(cluster_ids: list[str]) -> DetectedIssue:
    return DetectedIssue(title="Repeated clicks", cluster_ids=cluster_ids, page_id="financials",
                         why_flagged="Stored rule hits.", claim_ids=["C1"])  # fmt: skip


def test_component_and_severity_come_from_the_stored_clusters() -> None:
    clusters = {CL: cluster(CL, [hit(sid(1))], {"low": 1, "high": 0}),
                CL2: cluster(CL2, [hit(sid(2), rule="S12")], {"medium": 2})}  # fmt: skip
    issue = derive_issue("ISS-001", detected([CL, CL2]), clusters, [fact(sid(1)), fact(sid(2))])
    assert issue.component == "unknown" and issue.components == ["unknown"]
    assert issue.severity == "medium" and issue.severity_status == "complete"


def test_different_components_are_labelled_multiple() -> None:
    clusters = {CL: cluster(CL, [hit(sid(1))], component="table"),
                CL2: cluster(CL2, [hit(sid(2), rule="S12")], component="chart")}  # fmt: skip
    issue = derive_issue("ISS-001", detected([CL, CL2]), clusters, [])
    assert issue.component == MULTIPLE_COMPONENTS and issue.components == ["chart", "table"]


def test_a_partial_severity_of_a_contributing_session_makes_the_issue_partial() -> None:
    clusters = {CL: cluster(CL, [hit(sid(1)), hit(sid(2), status="not_assessable")])}
    facts = [fact(sid(1), status="complete"), fact(sid(2), status="partial")]
    assert derive_issue("ISS-001", detected([CL]), clusters, facts).severity_status == "complete"
    facts[0] = fact(sid(1), status="partial")
    assert derive_issue("ISS-001", detected([CL]), clusters, facts).severity_status == "partial"


# --- In the workflow ---


def test_the_workflow_gives_agent_2_the_selected_samples() -> None:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents()
    result = f.run(run_workflow(f.request(service), service, fakes, evidence))
    tasks = [s.task for s in fakes.journey.seen]  # type: ignore[attr-defined]
    # The fixture: A is valid with hits; B is incomplete with only a not-assessable result; C is invalid.
    assert [t.primary_session_ids for t in tasks] == [["SES-AAAAAA01"], ["SES-AAAAAA01"]]
    assert all(t.supplementary_incomplete_session_ids == [] and t.contrast_session_ids == [] for t in tasks)
    assert all("SES-CCCCCC01" not in t.session_ids for t in tasks)
    assert result.status == "awaiting_review"


def no_primary_result() -> tuple[Any, Any]:
    """A run whose only struggling session is incomplete: B, with a hit, and no valid hit."""
    from backend.analysis.access import EvidenceAccess
    from backend.analysis.pack import build_pack
    from backend.analysis.reader import RunSnapshot
    from tests.analysis_helpers import T0, click, end, mem_session, start, view
    from tests.test_analysis_access import NOW

    incomplete = mem_session([start(), view("financials", 10), click(1000), click(1100), click(1200),
                              click(1300), click(1400),
                              end(4000, reason="left", dropped=1)], "SES-BBBBBB01")  # fmt: skip
    snapshot = RunSnapshot(run_id=f.RUN, data_class="simulated", created_at=T0, issued_session_ids=("SES-BBBBBB01",),
                           sessions=(incomplete,), no_event_session_ids=(), run_rejections={})  # fmt: skip
    evidence = build_pack(snapshot, NOW)
    service = EvidenceAccess(evidence)
    fakes = f.agents()
    return run_workflow(f.request(service), service, fakes, evidence), fakes


def test_an_issue_with_only_incomplete_struggling_sessions_skips_agents_2_to_4() -> None:
    coro, fakes = no_primary_result()
    result = f.run(coro)
    assert len(result.issues) == 2  # S01 and S02, both hit only by the incomplete session
    assert fakes.journey.seen == fakes.root_cause.seen == fakes.recommendation.seen == []  # type: ignore[attr-defined]
    for issue in result.issues:
        assert issue.status == "not_run"
        assert [(g.stage, g.code) for g in issue.gaps] == [("journey", "no_valid_struggling_sessions"),
                                                          ("root_cause", "upstream_failed"),
                                                          ("recommendation", "upstream_failed")]  # fmt: skip
    assert result.status == "awaiting_review"
    assert [c.role for c in result.calls] == ["detection"]
    assert "incomplete_supplementary" not in result.limitations  # nothing was topped up: no primary
