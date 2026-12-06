"""M4c Phase 1b: strict contracts. Shape only; the validators come in a later phase."""

import json
from decimal import Decimal
from typing import Any, get_args

import pytest
from pydantic import BaseModel, ValidationError

from backend.orchestration import contracts as c
from backend.orchestration.agents import AgentCallError, AgentReply, AgentSet

EV = "EV:SES-AAAAAA01:000007"
CL = "CL-financials-unknown-S02"
MET = "MET-INT-CLICKS"
SHA = "a" * 64


def claim(**over: Any) -> dict[str, Any]:
    return {"claim_id": "C1", "text": "Repeated clicks lacked a page response", "evidence_ids": [EV],
            "metric_refs": [MET]} | over  # fmt: skip


def base(**over: Any) -> dict[str, Any]:
    return {"schema_version": "1.0", "run_id": "RUN-ACCESS", "limitations": [], "claims": [claim()]} | over


def detection(**issue_over: Any) -> dict[str, Any]:
    issue = {"title": "Tabs often need another click", "cluster_ids": [CL], "page_id": "financials",
             "harmless_explanations": [], "why_flagged": "Repeated clicks lacked a page response",
             "claim_ids": ["C1"]} | issue_over  # fmt: skip
    return base(issues=[issue], dismissed=[])


def journey(**over: Any) -> dict[str, Any]:
    return {"session_id": "SES-AAAAAA01", "sample": "primary", "inferred_goal": "Open the balance sheet",
            "goal_certainty": "medium", "visible_outcome": "unknown",
            "steps": [{"evidence_ids": [EV], "label": "Clicked the tab"}],
            "breakpoint_evidence_id": EV, "recovered": None, "claim_ids": ["C1"]} | over  # fmt: skip


def hypothesis(**over: Any) -> dict[str, Any]:
    return {"cause_category": "control_response", "statement": "The first click may be ignored",
            "status": "hypothesis", "confidence": "low", "supporting_evidence": [EV], "opposing_evidence": [],
            "would_disprove": "First clicks respond normally", "missing_evidence": [], "claim_ids": ["C1"]} | over  # fmt: skip


def recommendation(**over: Any) -> dict[str, Any]:
    return {"title": "Respond to the first click", "problem": "Some visits needed repeated clicks",
            "change": "Make the first click visibly change the tab", "depends_on_hypothesis": "HYP-001",
            "hypothesis_status": "hypothesis", "impact_level": 3, "effort_level": 2,
            "risks": ["Slow loading may be the real cause"], "success_measure": "Fewer repeated clicks",
            "test_plan": "Compare old and revised controls", "claim_ids": ["C1"]} | over  # fmt: skip


def issue(**over: Any) -> dict[str, Any]:
    return {"issue_id": "ISS-001", "title": "Tabs often need another click", "cluster_ids": [CL],
            "page_id": "financials", "component": "unknown", "components": ["unknown"], "severity": "low",
            "severity_status": "complete", "harmless_explanations": [],
            "why_flagged": "Repeated clicks lacked a page response"} | over  # fmt: skip


def cost(**over: Any) -> dict[str, Any]:
    return {"reported_usd": Decimal("1.50"), "estimated_unreported_usd": Decimal("0"),
            "reported_plus_estimated_usd": Decimal("1.50"), "total_is_complete": True, "cost_uncertain": False,
            "alert_reached": False, "ceiling_exceeded": False, "calls_over_reserve": 0,
            "cost_source": "synthetic"} | over  # fmt: skip


def result(**over: Any) -> dict[str, Any]:
    return {"status": "awaiting_review", "run_id": "RUN-ACCESS", "pack_sha256": SHA, "view": "all_observed",
            "cost": c.CostReport.model_validate(cost()), "limitations": list(c.ALWAYS_LIMITATIONS)} | over  # fmt: skip


# --- Requests and limits ---


def test_run_request_is_strict() -> None:
    ok = c.RunRequest(run_id="RUN-ACCESS", pack_sha256=SHA, view="all_observed")
    assert ok.max_issues == 12
    for bad in ({"view": "everything"}, {"pack_sha256": "A" * 64}, {"pack_sha256": "a" * 63},
                {"run_id": "run-access"}, {"max_issues": 13}, {"max_issues": 0}, {"max_issues": True},
                {"max_issues": "3"}, {"extra": 1}):  # fmt: skip
        with pytest.raises(ValidationError):
            c.RunRequest.model_validate({"run_id": "RUN-ACCESS", "pack_sha256": SHA, "view": "all_observed"} | bad)


def test_limits_default_to_the_approved_values() -> None:
    limits = c.Limits()
    assert (limits.max_issues, limits.max_calls, limits.max_parallel, limits.max_transient_retries) == (12, 37, 2, 2)
    assert (limits.call_timeout_s, limits.run_deadline_s, limits.cancel_grace_s) == (180.0, 2700.0, 5.0)
    assert (limits.max_tool_calls_per_call, limits.max_reply_bytes) == (40, 65536)
    assert (limits.cost_reserve_usd, limits.cost_alert_usd, limits.cost_ceiling_usd, limits.cost_buffer_usd) == (
        Decimal("0.50"), Decimal("15"), Decimal("20"), Decimal("1"))  # fmt: skip


@pytest.mark.parametrize(
    "loosened",
    [{"max_issues": 13}, {"max_calls": 38}, {"max_parallel": 3}, {"max_transient_retries": 3},
     {"call_timeout_s": 181.0}, {"run_deadline_s": 2701.0}, {"cancel_grace_s": 5.1},
     {"max_tool_calls_per_call": 41}, {"max_reply_bytes": 65537}, {"cost_reserve_usd": Decimal("0.49")},
     {"cost_alert_usd": Decimal("16")}, {"cost_ceiling_usd": Decimal("21")}, {"cost_buffer_usd": Decimal("0.5")},
     {"cost_ceiling_usd": Decimal("10")}],  # alert 15 would sit above ceiling 10 minus buffer 1
)  # fmt: skip
def test_limits_can_only_be_tightened(loosened: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        c.Limits.model_validate(loosened)


def test_tightened_limits_are_accepted() -> None:
    tight = c.Limits(max_calls=10, max_parallel=1, call_timeout_s=0.05, cancel_grace_s=0.01, run_deadline_s=1,
                     cost_reserve_usd=Decimal("1"), cost_alert_usd=Decimal("5"), cost_ceiling_usd=Decimal("8"))  # fmt: skip
    assert tight.max_calls == 10 and tight.cost_reserve_usd == Decimal("1")


# --- Agent outputs ---


def test_valid_outputs_parse() -> None:
    c.DetectionOutput.model_validate(detection())
    c.JourneyOutput.model_validate(base(journeys=[journey()], shared_pattern="The second click often worked",
                                        counterexamples=[], claim_ids=["C1"]))  # fmt: skip
    c.CauseOutput.model_validate(base(hypotheses=[hypothesis()]))
    c.RecommendationOutput.model_validate(base(recommendations=[recommendation()]))


@pytest.mark.parametrize(
    "bad",
    [base(schema_version="2.0", issues=[], dismissed=[]), detection() | {"extra": True},
     base(claims=[claim(evidence_ids=[], metric_refs=[])], issues=[], dismissed=[]),
     base(claims=[claim(evidence_ids=["EV-000101"])], issues=[], dismissed=[]),
     base(claims=[claim(claim_id="1")], issues=[], dismissed=[]),
     base(claims=[claim(text="")], issues=[], dismissed=[]),
     base(claims=[claim(text="x" * 501)], issues=[], dismissed=[]),
     detection(claim_ids=[]), detection(page_id="../x"), detection(cluster_ids=["CL-03"])],
)  # fmt: skip
def test_malformed_outputs_are_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        c.DetectionOutput.model_validate(bad)


def test_agents_cannot_supply_derived_values() -> None:
    with pytest.raises(ValidationError, match="component"):
        c.DetectionOutput.model_validate(detection(component="financial_tabs"))  # D5
    with pytest.raises(ValidationError, match="severity"):
        c.DetectionOutput.model_validate(detection(severity="high"))  # D5
    with pytest.raises(ValidationError, match="component"):
        c.CauseOutput.model_validate(base(hypotheses=[hypothesis(component="financial_tabs")]))  # O4


def test_more_than_twelve_issues_is_refused() -> None:
    many = detection()
    many["issues"] = many["issues"] * 13
    with pytest.raises(ValidationError):
        c.DetectionOutput.model_validate(many)


def test_verified_refuted_and_approved_are_impossible() -> None:
    for status in ("verified", "refuted", "approved"):
        with pytest.raises(ValidationError):
            c.CauseOutput.model_validate(base(hypotheses=[hypothesis(status=status)]))
        with pytest.raises(ValidationError):
            c.Recommendation.model_validate(recommendation(hypothesis_status=status))
        with pytest.raises(ValidationError):
            c.ProposedRecommendation.model_validate({"recommendation_id": "REC-001", "status": status,
                                                     "recommendation": recommendation()})  # fmt: skip
        with pytest.raises(ValidationError):
            c.WorkflowResult.model_validate(result(status=status))
    with pytest.raises(ValidationError):
        c.WorkflowResult.model_validate(result(review_required=False))


def test_the_schemas_hold_no_approval_states() -> None:
    schemas = json.dumps([m.model_json_schema() for m in (c.WorkflowResult, c.ProposedRecommendation,
                                                          c.CauseOutput, c.RecommendationOutput)])  # fmt: skip
    for word in ('"approved"', '"verified"', '"refuted"'):
        assert word not in schemas
    assert c.ProposedRecommendation.model_json_schema()["properties"]["status"]["const"] == "proposed"


def test_scores_are_one_to_five() -> None:
    for level in (0, 6, 2.5, True):
        with pytest.raises(ValidationError):
            c.Recommendation.model_validate(recommendation(impact_level=level))


# --- Tasks ---


def test_recommendation_task_has_no_scoring_guide() -> None:
    derived = c.DerivedIssue.model_validate(issue())
    j = c.ValidatedJourney(journey_id="JRN-001", journey=c.Journey.model_validate(journey()))
    h = c.ValidatedHypothesis(hypothesis_id="HYP-001", component="unknown",
                              hypothesis=c.Hypothesis.model_validate(hypothesis()))  # fmt: skip
    fields = {"issue": derived, "journeys": [j], "hypotheses": [h], "metric_ids": [MET]}
    c.RecommendationTask.model_validate(fields)
    with pytest.raises(ValidationError, match="scoring_guide_version"):
        c.RecommendationTask.model_validate(fields | {"scoring_guide_version": "1.0"})  # O5


def test_journey_task_samples() -> None:
    derived = c.DerivedIssue.model_validate(issue())
    ok = c.JourneyTask(issue=derived, primary_session_ids=["SES-AAAAAA01"],
                       supplementary_incomplete_session_ids=["SES-BBBBBB01", "SES-BBBBBB02"],
                       contrast_session_ids=["SES-CCCCCC01"])  # fmt: skip
    assert ok.session_ids == {"SES-AAAAAA01", "SES-BBBBBB01", "SES-BBBBBB02", "SES-CCCCCC01"}
    for bad in ({"primary_session_ids": []},  # no valid primary: Agent 2 is never given a task
                {"primary_session_ids": [f"SES-AAAAAA0{i}" for i in range(1, 8)]},
                {"primary_session_ids": ["SES-AAAAAA01", "SES-AAAAAA02", "SES-AAAAAA03"],
                 "supplementary_incomplete_session_ids": ["SES-BBBBBB01"]},
                {"primary_session_ids": ["SES-AAAAAA01"], "contrast_session_ids": ["SES-AAAAAA01"]}):  # fmt: skip
        with pytest.raises(ValidationError):
            c.JourneyTask.model_validate({"issue": derived, "primary_session_ids": ["SES-AAAAAA01"]} | bad)


def test_cause_task_component_comes_from_the_issue() -> None:
    derived = c.DerivedIssue.model_validate(issue())
    j = c.ValidatedJourney(journey_id="JRN-001", journey=c.Journey.model_validate(journey()))
    assert c.CauseTask(issue=derived, journeys=[j], component="unknown").session_ids == {"SES-AAAAAA01"}
    with pytest.raises(ValidationError):
        c.CauseTask(issue=derived, journeys=[j], component="financial_tabs")


# --- Derived issue labels (O6) ---


def test_derived_component_label() -> None:
    assert c.DerivedIssue.model_validate(issue()).component == "unknown"
    mixed = c.DerivedIssue.model_validate(issue(component=c.MULTIPLE_COMPONENTS, components=["a", "unknown"]))
    assert mixed.component == "multiple_components"
    for bad in (issue(component="multiple_components"), issue(component="a", components=["a", "b"]),
                issue(components=["unknown", "a"], component=c.MULTIPLE_COMPONENTS),
                issue(components=[])):  # fmt: skip
        with pytest.raises(ValidationError):
            c.DerivedIssue.model_validate(bad)


def test_page_label_reuses_the_pack_value_multiple() -> None:
    assert c.DerivedIssue.model_validate(issue(page_id="multiple")).page_id == "multiple"
    assert "multiple" in get_args(c.PageLabel) and "multiple_components" not in get_args(c.PageLabel)


# --- Cost report (O3) ---


def test_cost_report_keeps_three_separate_figures() -> None:
    unknown = c.CostReport.model_validate(cost(estimated_unreported_usd=Decimal("0.50"),
                                               reported_plus_estimated_usd=Decimal("2.00"),
                                               total_is_complete=False, cost_uncertain=True))  # fmt: skip
    assert unknown.reported_usd == Decimal("1.50")  # the lower bound: reported costs only
    for bad in (cost(reported_plus_estimated_usd=Decimal("2.00")),  # not the sum
                cost(estimated_unreported_usd=Decimal("0.50"), reported_plus_estimated_usd=Decimal("2.00")),  # says complete
                cost(cost_uncertain=True),  # uncertain although complete
                cost(cost_source="provider"), cost(reported_usd=Decimal("-1")), cost(reported_usd=1.5)):  # fmt: skip
        with pytest.raises(ValidationError):
            c.CostReport.model_validate(bad)
    with pytest.raises(ValidationError, match="cost_source"):
        c.CostReport.model_validate({k: v for k, v in cost().items() if k != "cost_source"})


def test_result_invariants() -> None:
    c.WorkflowResult.model_validate(result())
    with pytest.raises(ValidationError):
        c.WorkflowResult.model_validate(result(limitations=["partial_timeline"]))  # fixed limitations missing
    over = c.CostReport.model_validate(cost(reported_usd=Decimal("21"), reported_plus_estimated_usd=Decimal("21"),
                                            ceiling_exceeded=True))  # fmt: skip
    with pytest.raises(ValidationError):
        c.WorkflowResult.model_validate(result(cost=over))
    assert c.WorkflowResult.model_validate(result(cost=over, status="failed")).status == "failed"
    with pytest.raises(ValidationError):
        c.WorkflowResult.model_validate(result(unterminated_tasks=1))
    uncertain = c.CostReport.model_validate(cost(estimated_unreported_usd=Decimal("0.5"),
                                                 reported_plus_estimated_usd=Decimal("2.0"),
                                                 total_is_complete=False, cost_uncertain=True))  # fmt: skip
    assert c.WorkflowResult.model_validate(result(cost=uncertain)).status == "awaiting_review"  # O1


def test_every_limitation_has_fixed_text() -> None:
    assert set(c.LIMITATION_TEXT) == set(get_args(c.LimitationCode))
    assert set(c.ALWAYS_LIMITATIONS) <= set(c.LIMITATION_TEXT)


def test_failures_and_calls_hold_codes_only() -> None:
    assert set(c.Failure.model_fields) == {"stage", "issue_id", "code", "attempt", "ref"}
    with pytest.raises(ValidationError):
        c.Failure(stage="journey", code="the model said something")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):  # ref is a task key only, never free text
        c.Failure(stage="journey", code="integrity_error", ref="the stored output was edited")
    record = {"call_index": 1, "role": "detection", "attempt_kind": "normal", "outcome": "valid",
              "cost_kind": "estimated", "cost_usd": Decimal("0.50"), "reserve_usd": Decimal("0.50")}  # fmt: skip
    c.CallRecord.model_validate(record)
    for bad in ({"call_index": 38}, {"cost_kind": "actual"}, {"outcome": "great"}, {"prompt": "secret"}):
        with pytest.raises(ValidationError):
            c.CallRecord.model_validate(record | bad)


def test_errors_never_echo_the_input() -> None:
    secret = "SECRET-MODEL-TEXT-7f3a"
    with pytest.raises(ValidationError) as caught:
        c.DetectionOutput.model_validate(detection(page_id=secret, extra_field=secret))
    assert secret not in str(caught.value)


def test_every_contract_is_strict_and_frozen() -> None:
    models = [v for v in vars(c).values() if isinstance(v, type) and issubclass(v, BaseModel) and v is not BaseModel]
    assert len(models) > 20
    for model in [*models, AgentReply]:
        config = model.model_config
        assert config.get("extra") == "forbid" and config.get("strict") and config.get("frozen"), model.__name__


# --- Agent reply and errors ---


def test_agent_reply_cost() -> None:
    assert AgentReply(output={"a": 1}).cost_usd is None  # not reported
    assert AgentReply(output={}, cost_usd=Decimal("0.12")).cost_usd == Decimal("0.12")
    for bad in (Decimal("-0.01"), Decimal("NaN"), Decimal("Infinity"), 0.12, "0.12"):
        with pytest.raises(ValidationError):
            AgentReply(output={}, cost_usd=bad)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        AgentReply(output={}, provider="x")  # type: ignore[call-arg]


def test_agent_call_error() -> None:
    assert AgentCallError("transient").cost_usd is None
    assert AgentCallError("error", Decimal("0")).cost_usd == Decimal("0")
    for kind, money in (("timeout", None), ("error", Decimal("-1")), ("error", Decimal("NaN")), ("error", 1)):
        with pytest.raises(ValueError):
            AgentCallError(kind, money)  # type: ignore[arg-type]


# --- The agent set ---


class Stub:
    def __init__(self, role: str) -> None:
        self.role = role
        self.calls = 0

    async def run(self, task: Any, tools: Any, correction_codes: Any) -> AgentReply:
        self.calls += 1
        return AgentReply(output={})


class SyncStub(Stub):
    def run(self, task: Any, tools: Any, correction_codes: Any) -> AgentReply:  # type: ignore[override]
        return AgentReply(output={})


def four() -> dict[str, Any]:
    return {r: Stub(r) for r in c.ROLES}


def test_agent_set_holds_exactly_four_distinct_agents() -> None:
    agents = AgentSet(**four())
    assert [agents.for_role(r).role for r in c.ROLES] == list(c.ROLES)
    with pytest.raises(ValueError):
        agents.for_role("orchestrator")  # type: ignore[arg-type]


@pytest.mark.parametrize("change", ["wrong_role", "missing", "duplicate", "sync"])
def test_agent_set_refuses_bad_agents(change: str) -> None:
    agents = four()
    if change == "wrong_role":
        agents["journey"] = Stub("root_cause")
    elif change == "missing":
        agents["recommendation"] = None
    elif change == "duplicate":
        agents["root_cause"] = agents["journey"]  # also the wrong role for that slot
    else:
        agents["detection"] = SyncStub("detection")
    with pytest.raises((ValueError, TypeError)):
        AgentSet(**agents)
    with pytest.raises(TypeError):
        AgentSet(**four(), fifth=Stub("detection"))  # type: ignore[call-arg]


class Chameleon(Stub):
    """Reports whichever role is asked about next: only the identity check can catch it."""

    def __init__(self) -> None:
        super().__init__("detection")
        self._turn = 0

    @property  # type: ignore[override]
    def role(self) -> str:
        value = c.ROLES[self._turn % len(c.ROLES)]
        self._turn += 1
        return value

    @role.setter
    def role(self, value: str) -> None:
        pass


def test_one_object_cannot_fill_two_roles_even_if_it_lies_about_its_role() -> None:
    chameleon = Chameleon()
    with pytest.raises(ValueError, match="two roles"):
        AgentSet(detection=chameleon, journey=chameleon, root_cause=chameleon, recommendation=chameleon)


# --- M4d Phase 1: pending, integrity and not-metered contracts ---

KEY = "ab" * 32
NOT_METERED = {"reported_usd": None, "estimated_unreported_usd": None, "reported_plus_estimated_usd": None,
               "total_is_complete": None, "cost_uncertain": None, "alert_reached": None, "ceiling_exceeded": None,
               "calls_over_reserve": None, "cost_source": "not_metered"}  # fmt: skip


def unmetered_result(**over: Any) -> dict[str, Any]:
    return result(cost=c.CostReport.model_validate(NOT_METERED),
                  limitations=[*c.ALWAYS_LIMITATIONS, "precomputed_outputs"]) | over  # fmt: skip


def pending_call(**over: Any) -> c.PendingCall:
    return c.PendingCall.model_validate({"role": "journey", "issue_id": "ISS-001", "attempt_kind": "normal",
                                         "ref": KEY} | over)  # fmt: skip


def test_a_not_metered_call_has_null_amounts_never_zero() -> None:
    record = {"call_index": 1, "role": "journey", "attempt_kind": "normal", "outcome": "output_pending",
              "cost_kind": "not_metered", "cost_usd": None, "reserve_usd": None}  # fmt: skip
    assert c.CallRecord.model_validate(record).cost_usd is None
    for bad in ({"cost_usd": Decimal("0")}, {"reserve_usd": Decimal("0")}, {"cost_kind": "reported"},
                {"cost_kind": "estimated"}):  # fmt: skip
        with pytest.raises(ValidationError):
            c.CallRecord.model_validate(record | bad)
    synthetic = record | {"cost_kind": "reported", "cost_usd": Decimal("0.1"), "reserve_usd": Decimal("0.5")}
    c.CallRecord.model_validate(synthetic)
    with pytest.raises(ValidationError):  # a metered call always has both amounts
        c.CallRecord.model_validate(synthetic | {"reserve_usd": None})


def test_a_not_metered_cost_report_holds_no_amounts_and_no_flags() -> None:
    report = c.CostReport.model_validate(NOT_METERED)
    assert all(v is None for k, v in report.model_dump().items() if k != "cost_source")
    for field in NOT_METERED:
        if field == "cost_source":
            continue
        zero: Any = 0 if field == "calls_over_reserve" else (False if "usd" not in field else Decimal("0"))
        with pytest.raises(ValidationError):  # zero or false would claim a measurement
            c.CostReport.model_validate(NOT_METERED | {field: zero})
        with pytest.raises(ValidationError):  # a synthetic report keeps every amount and flag
            c.CostReport.model_validate(cost(**{field: None}))


def test_pending_calls_hold_only_codes_and_a_task_key() -> None:
    assert set(c.PendingCall.model_fields) == {"role", "issue_id", "attempt_kind", "ref"}
    assert pending_call(ref=None).ref is None
    for bad in ({"ref": "not a key"}, {"ref": KEY.upper()}, {"attempt_kind": "pending"}, {"note": "x"}):
        with pytest.raises(ValidationError):
            pending_call(**bad)


def test_incomplete_and_pending_invariants() -> None:
    assert c.WorkflowResult.model_validate(unmetered_result()).status == "awaiting_review"
    one = [pending_call()]
    assert c.WorkflowResult.model_validate(unmetered_result(status="incomplete", pending=one)).status == "incomplete"
    assert c.WorkflowResult.model_validate(unmetered_result(status="failed", pending=one)).status == "failed"
    for bad in (unmetered_result(status="incomplete"),             # incomplete names what is pending
                unmetered_result(pending=one),                     # pending is never ready for review
                result(status="incomplete", pending=one),          # only a not-metered run has pending outputs
                unmetered_result(limitations=list(c.ALWAYS_LIMITATIONS)),  # must say it was precomputed
                result(limitations=[*c.ALWAYS_LIMITATIONS, "precomputed_outputs"])):  # fmt: skip
        with pytest.raises(ValidationError):
            c.WorkflowResult.model_validate(bad)


def test_calls_and_cost_source_must_agree() -> None:
    nm = c.CallRecord(call_index=1, role="detection", attempt_kind="normal", outcome="valid",
                      cost_kind="not_metered", cost_usd=None, reserve_usd=None)  # fmt: skip
    metered = c.CallRecord(call_index=1, role="detection", attempt_kind="normal", outcome="valid",
                           cost_kind="reported", cost_usd=Decimal("0.1"), reserve_usd=Decimal("0.5"))  # fmt: skip
    c.WorkflowResult.model_validate(unmetered_result(calls=[nm]))
    c.WorkflowResult.model_validate(result(calls=[metered]))
    for bad in (unmetered_result(calls=[metered]), result(calls=[nm])):
        with pytest.raises(ValidationError):
            c.WorkflowResult.model_validate(bad)


def test_an_integrity_failure_always_fails_the_result() -> None:
    failure = c.Failure(stage="journey", issue_id="ISS-001", code="integrity_error", ref=KEY)
    for status in ("awaiting_review", "incomplete"):
        with pytest.raises(ValidationError):
            c.WorkflowResult.model_validate(unmetered_result(status=status, failures=[failure],
                                                             pending=[pending_call()]))  # fmt: skip
    assert c.WorkflowResult.model_validate(unmetered_result(status="failed", failures=[failure])).status == "failed"


def test_the_precomputed_limitation_says_not_live_and_not_measured() -> None:
    text = c.LIMITATION_TEXT["precomputed_outputs"]
    assert "not generated live" in text and "does not measure" in text and "not correctness" in text
    assert "precomputed_outputs" not in c.ALWAYS_LIMITATIONS


def test_pending_and_integrity_errors_carry_only_a_task_key() -> None:
    assert AgentCallError("pending", ref=KEY).ref == KEY
    assert AgentCallError("integrity").ref is None
    for args in ({"kind": "transient", "ref": KEY}, {"kind": "error", "ref": KEY}, {"kind": "pending", "ref": "x"},
                 {"kind": "pending", "ref": KEY.upper()}, {"kind": "missing"}):  # fmt: skip
        with pytest.raises(ValueError):
            AgentCallError(**args)
