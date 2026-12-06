"""M4c Phase 2: the four agents' output validators. Synthetic data only; no model, no database."""

import copy
from typing import Any

import pytest

from backend.analysis.models import Cluster, Metric
from backend.orchestration import contracts as c
from backend.orchestration.tools import Served
from backend.orchestration.validation import (
    CallContext,
    OutputRejected,
    validate_causes,
    validate_detection,
    validate_journey,
    validate_recommendations,
)

RUN = "RUN-ACCESS"
A, A2, SUP, CON, OTHER = "SES-AAAAAA01", "SES-AAAAAA02", "SES-BBBBBB01", "SES-CCCCCC01", "SES-DDDDDD01"
CL1, CL2, CL3 = "CL-financials-unknown-S02", "CL-financials-unknown-S12", "CL-home-unknown-S01"
MET = "MET-INT-CLICK-RESPONSE-RATE"
SECRET = "SECRET-MODEL-TEXT-7f3a"


def ev(session: str, seq: int) -> str:
    return f"EV:{session}:{seq:06d}"


def empty() -> dict[str, frozenset[str]]:
    return {k: frozenset() for k in ("evidence_ids", "metric_ids", "cluster_ids", "session_ids", "element_ids",
                                     "rule_ids", "issue_ids", "journey_ids", "hypothesis_ids")}  # fmt: skip


def served(**ids: set[str]) -> Served:
    return Served(**(empty() | {k: frozenset(v) for k, v in ids.items()}))


METRIC = Metric.model_validate({
    "metric_id": MET, "category": "interaction", "definition": "d", "population": "p", "status": "observed",
    "count": 3, "numerator": 3, "denominator": 12, "value": 0.25, "eligible_sessions": 12, "excluded_sessions": {},
    "lower_bound": False, "small_sample": True, "evidence_ids": [ev(A, 3)]})  # fmt: skip


def cluster(cluster_id: str, page: str) -> Cluster:
    return Cluster.model_validate({
        "cluster_id": cluster_id, "page_id": page, "component": "unknown", "rule_id": cluster_id[-3:],
        "direct_symptom": False, "hit_count": 1, "not_assessable_count": 0, "session_count": 1, "element_ids": {},
        "sessions_by_severity": {"low": 1}, "hits": []})  # fmt: skip


CLUSTERS = {CL1: cluster(CL1, "financials"), CL2: cluster(CL2, "financials"), CL3: cluster(CL3, "home")}


def claim(claim_id: str, text: str, evidence: list[str] | None = None, metrics: list[str] | None = None) -> dict[str, Any]:
    return {"claim_id": claim_id, "text": text, "evidence_ids": evidence or [], "metric_refs": metrics or []}


def base(claims: list[dict[str, Any]], **fields: Any) -> dict[str, Any]:
    return {"schema_version": "1.0", "run_id": RUN, "limitations": [], "claims": claims} | fields


def rejected(call: Any) -> tuple[str, ...]:
    with pytest.raises(OutputRejected) as caught:
        call()
    return caught.value.codes


# --- Agent 1 fixtures ---

D_TASK = c.DetectionTask(run_id=RUN, cluster_ids=[CL1, CL2, CL3], metric_ids=[MET], max_issues=12)
D_CTX = CallContext(run_id=RUN, served=served(cluster_ids={CL1, CL2, CL3}, metric_ids={MET},
                                              evidence_ids={ev(A, 3)}, rule_ids={"S02"}),
                    metrics={MET: METRIC}, clusters=CLUSTERS)  # fmt: skip


def detection(**issue_over: Any) -> dict[str, Any]:
    issue = {"title": "Tabs often need another click", "cluster_ids": [CL1, CL2], "page_id": "financials",
             "harmless_explanations": ["Expert users may switch quickly"],
             "why_flagged": "Repeated clicks lacked a page response", "claim_ids": ["C1"]} | issue_over  # fmt: skip
    return base([claim("C1", "Clicks under rule S02 repeated in 3 of 12 sessions (25%).", [ev(A, 3)], [MET])],
                issues=[issue], dismissed=[{"cluster_id": CL3, "reason": "A single weak signal"}])  # fmt: skip


def test_valid_detection_passes() -> None:
    parsed = validate_detection(detection(), D_TASK, D_CTX)
    assert parsed.issues[0].cluster_ids == [CL1, CL2]


@pytest.mark.parametrize(
    ("change", "code"),
    [(lambda o: o["dismissed"].clear(), "coverage_error"),  # CL3 not placed
     (lambda o: o["dismissed"].append({"cluster_id": CL1, "reason": "Again"}), "coverage_error"),  # twice
     (lambda o: o["issues"][0].update(cluster_ids=[CL1, CL2, "CL-chart-unknown-S03"]), "unserved_reference"),
     (lambda o: o["issues"][0].update(page_id="home"), "invalid_output"),  # not the clusters' page
     (lambda o: o["issues"][0].update(cluster_ids=[CL1, CL3], page_id="financials")
      or o["dismissed"].__setitem__(0, {"cluster_id": CL2, "reason": "Weak"}), "invalid_output"),
     (lambda o: o["issues"][0].update(why_flagged="Probably caused by slow loading"), "forbidden_content"),
     (lambda o: o["issues"][0].update(title="A performance problem"), "forbidden_content"),
     (lambda o: o["issues"][0].update(why_flagged="Control response was poor"), "forbidden_content")],
)  # fmt: skip
def test_detection_rules(change: Any, code: str) -> None:
    out = detection()
    change(out)
    assert rejected(lambda: validate_detection(out, D_TASK, D_CTX)) == (code,)


def test_detection_multi_page_issue_must_say_multiple() -> None:
    out = detection(cluster_ids=[CL1, CL3], page_id="multiple")
    out["dismissed"] = [{"cluster_id": CL2, "reason": "A single weak signal"}]
    assert validate_detection(out, D_TASK, D_CTX).issues[0].page_id == "multiple"


def test_detection_respects_the_tasks_issue_limit() -> None:
    task = c.DetectionTask(run_id=RUN, cluster_ids=[CL1, CL2, CL3], metric_ids=[MET], max_issues=1)
    out = detection()
    out["issues"].append(out["issues"][0] | {"cluster_ids": [CL3], "page_id": "home"})
    out["dismissed"] = []
    assert rejected(lambda: validate_detection(out, task, D_CTX)) == ("invalid_output",)
    assert validate_detection(out, D_TASK, D_CTX)  # allowed with the normal limit


def test_detection_cannot_supply_component_or_severity() -> None:
    assert rejected(lambda: validate_detection(detection(component="tabs"), D_TASK, D_CTX)) == ("invalid_output",)
    assert rejected(lambda: validate_detection(detection(severity="high"), D_TASK, D_CTX)) == ("invalid_output",)


def test_detection_missing_cluster_facts_fail_closed() -> None:
    ctx = CallContext(run_id=RUN, served=D_CTX.served, metrics={MET: METRIC}, clusters={})
    assert rejected(lambda: validate_detection(detection(), D_TASK, ctx)) == ("coverage_error",)


# --- Shared stages, tested through Agent 1 ---


def test_stage_order_size_then_schema_then_run() -> None:
    small = CallContext(run_id=RUN, served=D_CTX.served, metrics={MET: METRIC}, clusters=CLUSTERS, max_reply_bytes=200)
    wrong_run = detection() | {"run_id": "RUN-OTHER"}
    assert rejected(lambda: validate_detection(wrong_run, D_TASK, small)) == ("reply_too_large",)
    assert rejected(lambda: validate_detection(wrong_run | {"extra": 1}, D_TASK, D_CTX)) == ("invalid_output",)
    assert rejected(lambda: validate_detection(wrong_run, D_TASK, D_CTX)) == ("wrong_run",)


@pytest.mark.parametrize("bad", [None, [], "text", {"a": {1, 2}}, {"a": float("nan")}, {"a": object()}])
def test_malformed_replies(bad: Any) -> None:
    assert rejected(lambda: validate_detection(bad, D_TASK, D_CTX)) == ("invalid_output",)


def test_oversized_reply_is_measured_in_bytes() -> None:
    out = detection()
    out["limitations"] = ["é" * 400]  # 400 characters, 800 bytes
    size = len(str(out).encode("utf-8"))
    ctx = CallContext(run_id=RUN, served=D_CTX.served, metrics={MET: METRIC}, clusters=CLUSTERS,
                      max_reply_bytes=size - 300)  # fmt: skip
    assert rejected(lambda: validate_detection(out, D_TASK, ctx)) == ("reply_too_large",)


@pytest.mark.parametrize(
    "claims",
    [[claim("C1", "3 sessions.", [ev(A, 4)], [MET])],  # evidence not served to this call
     [claim("C1", "3 sessions.", [ev(A, 3)], ["MET-NAV-PAGE-VIEWS"])],  # metric not served
     [claim("C1", "3 sessions.", ["EV:SES-ZZZZZZ99:000001"], [MET])]],  # invented
)  # fmt: skip
def test_references_must_be_served_to_this_call(claims: list[dict[str, Any]]) -> None:
    out = detection()
    out["claims"] = claims
    assert rejected(lambda: validate_detection(out, D_TASK, D_CTX)) == ("unserved_reference",)


def test_a_served_metric_without_stored_facts_is_refused() -> None:
    ctx = CallContext(run_id=RUN, served=D_CTX.served, metrics={}, clusters=CLUSTERS)
    assert rejected(lambda: validate_detection(detection(), D_TASK, ctx)) == ("unserved_reference",)


def test_ids_served_to_another_call_are_refused() -> None:
    other_call = CallContext(run_id=RUN, served=served(cluster_ids={CL1, CL2, CL3}, metric_ids={MET}),
                             metrics={MET: METRIC}, clusters=CLUSTERS)  # fmt: skip
    assert rejected(lambda: validate_detection(detection(), D_TASK, other_call)) == ("unserved_reference",)


@pytest.mark.parametrize(
    "change",
    [lambda o: o["claims"].append(claim("C1", "Again 3.", [ev(A, 3)], [MET])),  # duplicate claim ID
     lambda o: o["issues"][0].update(claim_ids=["C9"]),  # cites a missing claim
     lambda o: o["claims"].append(claim("C2", "Unused 3.", [ev(A, 3)], [MET]))],  # a claim nobody cites
)  # fmt: skip
def test_claim_structure(change: Any) -> None:
    out = detection()
    change(out)
    assert rejected(lambda: validate_detection(out, D_TASK, D_CTX)) == ("invalid_output",)


@pytest.mark.parametrize(
    ("text", "code"),
    [("Clicks repeated in 26% of sessions.", "number_mismatch"),
     ("Clicks repeated in 3 of 12 sessions (26%).", "number_mismatch"),  # one bad number of three
     ("Clicks repeated in -25% of sessions.", "unsupported_number_format"),
     ("Clicks repeated in ２５% of sessions.", "unsupported_number_format"),
     ("Clicks repeated in three sessions.", "unsupported_number_format")],
)  # fmt: skip
def test_numbers_in_claims(text: str, code: str) -> None:
    out = detection()
    out["claims"][0]["text"] = text
    assert rejected(lambda: validate_detection(out, D_TASK, D_CTX)) == (code,)


def test_lookalike_rule_id_in_a_claim() -> None:
    out = detection()
    out["claims"][0]["text"] = "Rule S13 repeated in 3 sessions."
    assert "unknown_identifier" in rejected(lambda: validate_detection(out, D_TASK, D_CTX))


def test_numbers_outside_claims() -> None:
    for field, value in (("title", "Tabs need 3 clicks"), ("why_flagged", "Seen in 25% of visits"),
                         ("harmless_explanations", ["Users may click 2 tabs"])):  # fmt: skip
        assert rejected(lambda: validate_detection(detection(**{field: value}), D_TASK, D_CTX)) == ("number_outside_claim",)
    out = detection()
    out["dismissed"][0]["reason"] = "Seen once in 1 session"
    assert "number_outside_claim" in rejected(lambda: validate_detection(out, D_TASK, D_CTX))
    out = detection()
    out["limitations"] = ["Only 3 sessions"]
    assert rejected(lambda: validate_detection(out, D_TASK, D_CTX)) == ("number_outside_claim",)
    assert validate_detection(detection(why_flagged=f"Repeated clicks under rule S02 on {CL1}"), D_TASK, D_CTX)


@pytest.mark.parametrize(
    "text",
    ["This proves the tab is slow", "The pattern was verified", "Matched visits behaved better",
     "A control group would differ", "Revenue fell", "Use `onClick` instead", "Wrap it in <div>",
     "It costs £ more"],
)  # fmt: skip
def test_word_lists(text: str) -> None:
    assert rejected(lambda: validate_detection(detection(why_flagged=text), D_TASK, D_CTX)) == ("forbidden_content",)


def test_rejections_never_leak_the_reply() -> None:
    attempts = [detection(title=SECRET), detection(why_flagged=SECRET + " 99"), detection(extra=SECRET),
                detection() | {"run_id": SECRET}, detection(page_id=SECRET)]  # fmt: skip
    for out in attempts:
        with pytest.raises(OutputRejected) as caught:
            validate_detection(out, D_TASK, D_CTX)
        error = caught.value
        assert SECRET not in str(error) and SECRET not in repr(error) and SECRET not in repr(error.codes)
        assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)
        assert set(error.codes) <= set(c.FailureCode.__args__)  # type: ignore[attr-defined]


def test_validation_does_not_change_the_reply() -> None:
    out = detection()
    before = copy.deepcopy(out)
    validate_detection(out, D_TASK, D_CTX)
    assert out == before


def test_wrong_task_type_is_a_programming_error() -> None:
    with pytest.raises(TypeError):
        validate_detection(detection(), J_TASK, D_CTX)  # type: ignore[arg-type]


def test_call_context_is_read_only() -> None:
    with pytest.raises(TypeError):
        D_CTX.metrics["MET-NEW"] = METRIC  # type: ignore[index]
    with pytest.raises(ValueError):
        CallContext(run_id=RUN, served=D_CTX.served, max_reply_bytes=65537)
    with pytest.raises(TypeError):
        CallContext(run_id=RUN, served={})  # type: ignore[arg-type]


# --- Agent 2 fixtures ---

ISSUE = c.DerivedIssue(issue_id="ISS-001", title="Tabs often need another click", cluster_ids=[CL1],
                       page_id="financials", component="unknown", components=["unknown"], severity="low",
                       severity_status="complete", why_flagged="Repeated clicks lacked a page response")  # fmt: skip
J_TASK = c.JourneyTask(issue=ISSUE, primary_session_ids=[A], supplementary_incomplete_session_ids=[SUP],
                       contrast_session_ids=[CON])  # fmt: skip
J_EVIDENCE = {ev(A, 3), ev(A, 4), ev(A, 5), ev(SUP, 2), ev(SUP, 6), ev(CON, 7), ev(OTHER, 1)}
J_CTX = CallContext(run_id=RUN, served=served(session_ids={A, SUP, CON}, evidence_ids=J_EVIDENCE, metric_ids={MET},
                                              issue_ids={"ISS-001"}, cluster_ids={CL1}),
                    metrics={MET: METRIC})  # fmt: skip


def journey_output() -> dict[str, Any]:
    primary = {"session_id": A, "sample": "primary", "inferred_goal": "Open the balance sheet",
               "goal_certainty": "medium", "visible_outcome": "goal_visible",
               "steps": [{"evidence_ids": [ev(A, 3)], "label": "Clicked the tab"},
                         {"evidence_ids": [ev(A, 4), ev(A, 5)], "label": "Clicked again and the tab changed"}],
               "breakpoint_evidence_id": ev(A, 4), "recovered": True, "claim_ids": ["C1"]}  # fmt: skip
    supplementary = {"session_id": SUP, "sample": "supplementary_incomplete", "inferred_goal": "Open the tab",
                     "goal_certainty": "low", "visible_outcome": "unknown",
                     "steps": [{"evidence_ids": [ev(SUP, 2)], "label": "Clicked the tab"}],
                     "breakpoint_evidence_id": None, "recovered": None, "claim_ids": ["C2"]}  # fmt: skip
    claims = [claim("C1", "The tab changed after another click.", [ev(A, 3), ev(A, 5)]),
              claim("C2", "A recorded click with no recorded change.", [ev(SUP, 2)]),
              claim("C3", "Clicks repeated in 3 of 12 sessions.", [ev(A, 4)], [MET])]  # fmt: skip
    return base(claims, journeys=[primary, supplementary], shared_pattern="The second click often worked",
                counterexamples=[CON], claim_ids=["C3"])  # fmt: skip


def test_valid_journey_passes() -> None:
    assert len(validate_journey(journey_output(), J_TASK, J_CTX).journeys) == 2


def test_contrast_may_be_a_journey_instead_of_a_counterexample() -> None:
    out = journey_output()
    out["counterexamples"] = []
    out["journeys"].append({"session_id": CON, "sample": "contrast", "inferred_goal": "Open the tab",
                            "goal_certainty": "low", "visible_outcome": "unknown", "steps": [],
                            "breakpoint_evidence_id": None, "recovered": None, "claim_ids": ["C1"]})  # fmt: skip
    assert validate_journey(out, J_TASK, J_CTX)


def jset(index: int, **fields: Any) -> Any:
    return lambda o: o["journeys"][index].update(**fields)


@pytest.mark.parametrize(
    ("change", "code"),
    [(jset(0, sample="contrast"), "invalid_output"),  # wrong sample label
     (jset(1, sample="primary"), "invalid_output"),
     (jset(0, session_id=OTHER), "unserved_reference"),  # never served to this call
     (lambda o: o["journeys"].pop(1) and o["claims"].pop(1), "coverage_error"),  # a struggling session without a journey
     (lambda o: o.update(counterexamples=[]), "coverage_error"),  # contrast not accounted for
     (lambda o: o.update(counterexamples=[CON, SUP]), "invalid_output"),  # supplementary as a counterexample
     (lambda o: o["journeys"].append(dict(o["journeys"][0])), "invalid_output"),  # duplicate journey
     (jset(0, steps=[{"evidence_ids": [ev(A, 4)], "label": "Later"}, {"evidence_ids": [ev(A, 3)], "label": "Earlier"}],
           breakpoint_evidence_id=ev(A, 4)), "invalid_output"),  # out of order
     (jset(0, steps=[{"evidence_ids": [ev(A, 3), ev(A, 3)], "label": "Repeated"}], breakpoint_evidence_id=ev(A, 3)),
      "invalid_output"),  # not strictly increasing
     (jset(0, steps=[{"evidence_ids": [ev(A, 3), ev(SUP, 6)], "label": "Mixed"}], breakpoint_evidence_id=ev(A, 3)),
      "invalid_output"),  # another session's evidence
     (jset(0, breakpoint_evidence_id=ev(CON, 7)),
      "invalid_output"),  # breakpoint not one of the steps
     (jset(1, recovered=False), "forbidden_status"),  # incomplete: no conclusion from absence
     (jset(1, visible_outcome="not_observed"), "forbidden_status"),
     (lambda o: o["claims"][2].update(evidence_ids=[ev(SUP, 6)]), "invalid_output"),  # pattern without primary evidence
     (lambda o: o.update(shared_pattern="Users clearly proved the tab is broken"), "forbidden_content"),
     (lambda o: o.update(shared_pattern="Seen in 3 visits"), "number_outside_claim"),
     (jset(0, inferred_goal="Open tab 2"), "number_outside_claim")],
)  # fmt: skip
def test_journey_rules(change: Any, code: str) -> None:
    out = journey_output()
    change(out)
    assert rejected(lambda: validate_journey(out, J_TASK, J_CTX)) == (code,)


def test_primary_journey_may_conclude_from_absence() -> None:
    out = journey_output()
    out["journeys"][0].update(recovered=False, visible_outcome="not_observed")
    assert validate_journey(out, J_TASK, J_CTX)


# --- Agent 3 fixtures ---

JOURNEY = c.ValidatedJourney(journey_id="JRN-001", journey=c.Journey.model_validate(journey_output()["journeys"][0]))
C_TASK = c.CauseTask(issue=ISSUE, journeys=[JOURNEY], metric_ids=[MET], component="unknown")
C_EVIDENCE = {ev(A, 3), ev(A, 4), ev(A, 5), ev(A, 6)}
TYPES = {ev(A, 3): "click", ev(A, 4): "click", ev(A, 5): "content_change", ev(A, 6): "click"}
C_CTX = CallContext(run_id=RUN, served=served(evidence_ids=C_EVIDENCE, metric_ids={MET}, session_ids={A},
                                              journey_ids={"JRN-001"}, issue_ids={"ISS-001"}),
                    metrics={MET: METRIC}, evidence_types=TYPES)  # fmt: skip


def cause_output(**first: Any) -> dict[str, Any]:
    h1 = {"cause_category": "control_response", "statement": "The first click may be ignored",
          "status": "supported", "confidence": "medium", "supporting_evidence": [ev(A, 3), ev(A, 5)],
          "opposing_evidence": [], "would_disprove": "First clicks respond normally in other visits",
          "missing_evidence": ["A controlled test"], "claim_ids": ["C1"]} | first  # fmt: skip
    h2 = {"cause_category": "performance", "statement": "The page may respond slowly", "status": "inconclusive",
          "confidence": "low", "supporting_evidence": [], "opposing_evidence": [],
          "would_disprove": "Fast responses in the same visits", "missing_evidence": [], "claim_ids": ["C2"]}  # fmt: skip
    return base([claim("C1", "A click and a later change were recorded.", [ev(A, 3), ev(A, 5)]),
                 claim("C2", "Response delay is not stored.", metrics=[MET])], hypotheses=[h1, h2])  # fmt: skip


def test_valid_causes_pass() -> None:
    assert len(validate_causes(cause_output(), C_TASK, C_CTX).hypotheses) == 2


@pytest.mark.parametrize(
    ("first", "code"),
    [({"supporting_evidence": [ev(A, 3)]}, "forbidden_status"),  # one record
     ({"supporting_evidence": [ev(A, 3), ev(A, 4)]}, "forbidden_status"),  # two records, one event type
     ({"supporting_evidence": [ev(A, 3), ev(A, 3)]}, "forbidden_status"),  # the same record twice
     ({"status": "hypothesis", "supporting_evidence": []}, "forbidden_status"),  # §8.8 minimum
     ({"status": "weakened", "opposing_evidence": []}, "forbidden_status"),
     ({"status": "verified"}, "invalid_output"), ({"status": "refuted"}, "invalid_output"),
     ({"component": "tabs"}, "invalid_output"),  # O4
     ({"supporting_evidence": [ev(A, 3), "EV:SES-AAAAAA01:000099"]}, "unserved_reference"),
     ({"statement": "This proves the click is ignored"}, "forbidden_content"),
     ({"would_disprove": "Responses within 300 ms"}, "number_outside_claim")],
)  # fmt: skip
def test_cause_rules(first: dict[str, Any], code: str) -> None:
    assert rejected(lambda: validate_causes(cause_output(**first), C_TASK, C_CTX)) == (code,)


def test_supported_needs_known_event_types() -> None:
    ctx = CallContext(run_id=RUN, served=C_CTX.served, metrics={MET: METRIC}, evidence_types={ev(A, 3): "click"})
    assert rejected(lambda: validate_causes(cause_output(), C_TASK, ctx)) == ("forbidden_status",)


def test_weakened_with_opposing_evidence_passes() -> None:
    out = cause_output(status="weakened", opposing_evidence=[ev(A, 6)])
    assert validate_causes(out, C_TASK, C_CTX).hypotheses[0].status == "weakened"


def test_alternatives_or_a_reason() -> None:
    single = cause_output()
    single["hypotheses"].pop()
    single["claims"].pop()
    assert rejected(lambda: validate_causes(single, C_TASK, C_CTX)) == ("invalid_output",)
    single["why_no_alternatives"] = "Only control behaviour is recorded in this evidence"
    assert validate_causes(single, C_TASK, C_CTX)


# --- Agent 4 fixtures ---

HYPOTHESIS = c.ValidatedHypothesis(hypothesis_id="HYP-001", component="unknown",
                                   hypothesis=c.Hypothesis.model_validate(cause_output()["hypotheses"][0]))  # fmt: skip
R_TASK = c.RecommendationTask(issue=ISSUE, journeys=[JOURNEY], hypotheses=[HYPOTHESIS], metric_ids=[MET])
R_CTX = CallContext(run_id=RUN, served=served(evidence_ids={ev(A, 3), ev(A, 5)}, metric_ids={MET},
                                              hypothesis_ids={"HYP-001"}, journey_ids={"JRN-001"}),
                    metrics={MET: METRIC})  # fmt: skip


def recommendation_output(**over: Any) -> dict[str, Any]:
    rec = {"title": "Respond to the first click", "problem": "Some visits needed repeated clicks",
           "change": "Make the first click visibly change the tab", "depends_on_hypothesis": "HYP-001",
           "hypothesis_status": "supported", "impact_level": 3, "effort_level": 2,
           "risks": ["Slow loading may be the real cause"], "success_measure": "Fewer repeated clicks",
           "test_plan": "Compare the old and revised tab in new simulated runs", "claim_ids": ["C1"]} | over  # fmt: skip
    return base([claim("C1", "Clicks repeated in 3 of 12 sessions.", [ev(A, 3)], [MET])], recommendations=[rec])


def test_valid_recommendations_pass() -> None:
    assert validate_recommendations(recommendation_output(), R_TASK, R_CTX).recommendations[0].impact_level == 3


@pytest.mark.parametrize(
    ("over", "code"),
    [({"hypothesis_status": "hypothesis"}, "invalid_output"),  # differs from the stored status
     ({"hypothesis_status": "verified"}, "invalid_output"),
     ({"depends_on_hypothesis": "HYP-002"}, "unserved_reference"),
     ({"impact_level": 6}, "invalid_output"), ({"risks": []}, "invalid_output"),
     ({"change": "Add `aria-pressed` to the tab"}, "forbidden_content"),
     ({"problem": "Lost sales on the page"}, "forbidden_content"),
     ({"success_measure": "Revenue rises"}, "forbidden_content"),
     ({"test_plan": "Run a statistically significant comparison"}, "forbidden_content"),
     ({"success_measure": "Under 2 clicks"}, "number_outside_claim")],
)  # fmt: skip
def test_recommendation_rules(over: dict[str, Any], code: str) -> None:
    assert rejected(lambda: validate_recommendations(recommendation_output(**over), R_TASK, R_CTX)) == (code,)


def test_hypothesis_status_must_match_when_served_but_absent_from_task() -> None:
    # Served (e.g. by an earlier step) but not in this task: still refused.
    ctx = CallContext(run_id=RUN, served=served(evidence_ids={ev(A, 3)}, metric_ids={MET},
                                                hypothesis_ids={"HYP-001", "HYP-002"}), metrics={MET: METRIC})  # fmt: skip
    out = recommendation_output(depends_on_hypothesis="HYP-002")
    assert rejected(lambda: validate_recommendations(out, R_TASK, ctx)) == ("unserved_reference",)
