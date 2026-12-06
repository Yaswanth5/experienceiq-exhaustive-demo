"""M4c Phase 3: the workflow end to end, with fake agents only (no model, no network, no key)."""

import asyncio
import hashlib
import json
from decimal import Decimal
from typing import Any

import pytest

from backend.analysis.access import EvidenceAccess
from backend.analysis.hashing import pack_hash
from backend.analysis.models import EvidencePack
from backend.orchestration.agents import AgentCallError, AgentReply
from backend.orchestration.contracts import (
    CauseTask,
    DetectionTask,
    JourneyTask,
    Limits,
    RecommendationTask,
    RunRequest,
    WorkflowResult,
)
from backend.orchestration.tools import TOOLS_BY_ROLE, BindingError, ToolError
from backend.orchestration.workflow import MAX_METRIC_IDS, STAGES, run_workflow
from tests import orchestration_fakes as f
from tests.test_analysis_access import FORBIDDEN_KEYS, keys

A = "SES-AAAAAA01"
ROLES = ("detection", "journey", "root_cause", "recommendation")


def go(limits: Limits | None = None, req: dict[str, Any] | None = None, **scripts: Any) -> tuple[WorkflowResult, Any]:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents(**scripts)
    result = f.run(run_workflow(f.request(service, **(req or {})), service, fakes, evidence,
                                limits or f.fast_limits()))  # fmt: skip
    return result, fakes


def every_seen(fakes: Any) -> list[Any]:
    return [s for role in ROLES for s in getattr(fakes, role).seen]


# --- Sequence, tasks and permissions ---


def test_agent_1_runs_first_then_each_issue_runs_agents_2_3_4_in_order() -> None:
    result, _ = go()
    assert result.calls[0].role == "detection"
    for issue_id in ("ISS-001", "ISS-002"):
        assert [c.role for c in result.calls if c.issue_id == issue_id] == ["journey", "root_cause", "recommendation"]
    assert [i.status for i in result.issues] == ["complete", "complete"]
    assert result.status == "awaiting_review" and result.failures == []


def test_each_agent_gets_its_own_role_tools_and_task_type() -> None:
    _, fakes = go()
    types = {"detection": DetectionTask, "journey": JourneyTask, "root_cause": CauseTask,
             "recommendation": RecommendationTask}  # fmt: skip
    for role in ROLES:
        for seen in getattr(fakes, role).seen:
            assert isinstance(seen.task, types[role])
            assert seen.tools.role == role and seen.tools.permitted_tools == TOOLS_BY_ROLE[role]


def test_role_limits_hold_inside_a_real_call() -> None:
    probes: dict[str, list[str]] = {}

    def probe(*attempts: tuple[str, str, dict[str, Any]]) -> Any:
        async def step(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
            codes = []
            for _name, tool, kwargs in attempts:
                try:
                    getattr(tools, tool)(**kwargs)
                    codes.append("ok")
                except ToolError as error:
                    codes.append(error.code)
            probes[agent.role] = codes
            return agent.valid(task, tools)

        return step

    elsewhere = {"session_id": "SES-BBBBBB01"}  # a session in the view, but not in this issue's task
    go(f.fast_limits(max_parallel=1),
       journey=[probe(("own", "get_session_timeline", {"session_id": A}),
                      ("other", "get_session_timeline", elsewhere),
                      ("clusters", "get_signal_clusters", {}),
                      ("run", "get_metric", {"metric_id": "MET-INT-CLICKS", "run_id": "RUN-OTHER"}))],
       root_cause=[probe(("other", "get_session_timeline", elsewhere))],
       recommendation=[probe(("timeline", "get_session_timeline", {"session_id": A}),
                             ("metric", "get_metric", {"metric_id": "MET-INT-CLICKS"}))])  # fmt: skip
    assert probes["journey"] == ["ok", "session_not_in_task", "tool_not_permitted", "invalid_request"]
    assert probes["root_cause"] == ["session_not_in_task"]
    assert probes["recommendation"] == ["tool_not_permitted", "ok"]


def test_agent_1_sees_every_cluster_and_the_views_metric_ids() -> None:
    result, fakes = go()
    task = fakes.detection.seen[0].task
    assert task.cluster_ids == ["CL-financials-unknown-S02", "CL-financials-unknown-S12"]
    assert task.metric_ids == sorted(f.metric_ids(f.pack())) and task.max_issues == 12


def test_later_agents_get_only_validated_results_with_orchestrator_ids() -> None:
    result, fakes = go()
    cause = fakes.root_cause.seen[0].task
    assert [j.journey_id for j in cause.journeys] == ["JRN-001"]
    assert cause.component == cause.issue.component == "unknown"
    rec = fakes.recommendation.seen[0].task
    assert [h.hypothesis_id for h in rec.hypotheses] == ["HYP-001", "HYP-002"]
    first, second = result.issues
    assert [j.journey_id for j in second.journeys] == ["JRN-010"]
    assert [h.hypothesis_id for h in second.hypotheses] == ["HYP-005", "HYP-006"]
    assert [r.recommendation_id for r in first.recommendations + second.recommendations] == ["REC-001", "REC-006"]


def test_no_hidden_data_or_trusted_facts_reach_any_agent() -> None:
    _, fakes = go()
    for seen in every_seen(fakes):
        dumped = seen.task.model_dump(mode="json")
        assert not keys(dumped) & FORBIDDEN_KEYS
        text = json.dumps(dumped)
        assert "quality" not in text and "pack_sha256" not in text and "evidence" not in text.replace(
            "evidence_ids", "").replace("supporting_evidence", "").replace("opposing_evidence", "").replace(
            "breakpoint_evidence_id", "").replace("missing_evidence", "")  # fmt: skip
        for name in ("access", "pack", "session_facts", "_pack", "database", "events"):
            assert not hasattr(seen.tools, name)


# --- Validation between agents ---


def test_an_invalid_journey_is_never_passed_on() -> None:
    result, fakes = go(f.fast_limits(max_parallel=1), journey=[f.invalid(), f.invalid()])
    first = result.issues[0]
    assert first.journeys == [] and first.status == "not_run"
    assert [(g.stage, g.code) for g in first.gaps] == [("journey", "agent_failed"), ("root_cause", "upstream_failed"),
                                                       ("recommendation", "upstream_failed")]  # fmt: skip
    assert [s.task.issue.issue_id for s in fakes.root_cause.seen] == ["ISS-002"]
    assert [(x.stage, x.code, x.attempt) for x in result.failures if x.issue_id == "ISS-001"] == [
        ("journey", "invalid_output", 1), ("journey", "invalid_output", 2)]  # fmt: skip


def test_a_reply_citing_unserved_evidence_is_rejected_then_corrected() -> None:
    async def unserved(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        output = f.BUILDERS[agent.role](task, tools)
        output["claims"][0]["evidence_ids"] = ["EV:SES-AAAAAA01:000099"]  # never served to this call
        return AgentReply(output=output, cost_usd=f.COST)

    result, fakes = go(f.fast_limits(max_parallel=1), root_cause=[unserved])
    assert fakes.root_cause.seen[1].correction == ("unserved_reference",)
    assert result.issues[0].status == "complete"
    assert [c.outcome for c in result.calls if c.role == "root_cause" and c.issue_id == "ISS-001"] == [
        "unserved_reference", "valid"]  # fmt: skip


def test_detection_must_cover_every_cluster() -> None:
    async def drops_one(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        output = f.BUILDERS[agent.role](task, tools)
        output["issues"] = output["issues"][:1]
        output["claims"] = output["claims"][:1]
        return AgentReply(output=output, cost_usd=f.COST)

    result, _ = go(detection=[drops_one, drops_one])
    assert result.status == "failed" and result.issues == []
    assert [x.code for x in result.failures] == ["coverage_error", "coverage_error"]


# --- Refused before any call ---


@pytest.mark.parametrize(("change", "code"), [
    ({"run_id": "RUN-OTHER"}, "wrong_run"),
    ({"pack_sha256": "0" * 64}, "pack_mismatch"),
])  # fmt: skip
def test_a_wrong_run_or_pack_is_refused_before_any_agent_call(change: dict[str, str], code: str) -> None:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents()
    req = RunRequest(**(f.request(service).model_dump() | change))
    with pytest.raises(BindingError) as caught:
        f.run(run_workflow(req, service, fakes, evidence))
    assert caught.value.code == code
    assert every_seen(fakes) == []


def test_an_unknown_view_is_refused_before_any_agent_call() -> None:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents()
    req = RunRequest.model_construct(run_id=f.RUN, pack_sha256=service.pack_sha256, view="everything", max_issues=12)
    with pytest.raises(BindingError):
        f.run(run_workflow(req, service, fakes, evidence))
    assert every_seen(fakes) == []


# --- The metric list: complete, from the bound pack, checked before any call ---


def rebuilt(evidence: EvidencePack, change: Any) -> EvidencePack:
    """A pack with changed content and a correctly recomputed hash: internally consistent."""
    content = evidence.model_dump()
    change(content["views"][0]["metrics"])  # views[0] is all_observed
    content["pack_sha256"] = pack_hash(content)
    return EvidencePack.model_validate(content)


def refused(service: EvidenceAccess, given: Any) -> str:
    fakes = f.agents()
    with pytest.raises(BindingError) as caught:
        f.run(run_workflow(f.request(service), service, fakes, given))
    assert every_seen(fakes) == []  # refused before Agent 1 (or any agent) runs
    return caught.value.code


@pytest.mark.parametrize("view", ["all_observed", "without_direct_symptoms", "valid_only"])
def test_agent_1_gets_the_complete_metric_list_of_the_bound_view(view: str) -> None:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents()
    f.run(run_workflow(f.request(service, view=view), service, fakes, evidence))
    expected = [m.metric_id for v in evidence.views if v.view == view for m in v.metrics]
    assert len(expected) == 41  # build_metrics always emits its fixed catalogue
    assert fakes.detection.seen[0].task.metric_ids == sorted(expected)


@pytest.mark.parametrize("given", [None, [], ["MET-INT-CLICKS"], "MET-INT-CLICKS", {"views": []}])
def test_anything_but_an_evidence_pack_is_refused(given: Any) -> None:
    assert refused(f.access(), given) == "invalid_request"


def test_another_runs_or_another_content_pack_is_refused() -> None:
    service = f.access()
    assert refused(service, f.make_pack("RUN-OTHER")) == "pack_mismatch"
    assert refused(service, f.make_pack(extra=("SES-ZZZZZZ01",))) == "pack_mismatch"


def test_an_incomplete_metric_list_is_refused() -> None:
    evidence = f.pack()
    service = f.access(evidence)
    # Dropped metric, old hash kept: the content no longer matches its stated hash.
    content = evidence.model_dump()
    content["views"][0]["metrics"].pop()
    assert refused(service, EvidencePack.model_validate(content)) == "pack_mismatch"
    # Dropped metric, hash recomputed: consistent with itself, but not the pack access was built from.
    assert refused(service, rebuilt(evidence, lambda metrics: metrics.pop())) == "pack_mismatch"


def test_a_view_that_repeats_a_metric_id_is_refused_not_deduplicated() -> None:
    evidence = rebuilt(f.pack(), lambda metrics: metrics.append(dict(metrics[0])))
    service = f.access(evidence)  # the access service accepts it; the workflow must not
    assert refused(service, evidence) == "invalid_request"


def extra_metrics(count: int) -> Any:
    def change(metrics: list[dict[str, Any]]) -> None:
        for n in range(count):
            metrics.append(dict(metrics[0]) | {"metric_id": f"MET-EXTRA-{n:03d}"})

    return change


def test_the_task_contract_bound_is_reached_without_cutting_and_passed_only_loudly() -> None:
    assert MAX_METRIC_IDS == 200  # the Agent 1 task contract's bound, read from contracts.py
    at_bound = rebuilt(f.pack(), extra_metrics(200 - 41))
    service = f.access(at_bound)
    fakes = f.agents()
    f.run(run_workflow(f.request(service), service, fakes, at_bound))
    assert len(fakes.detection.seen[0].task.metric_ids) == 200  # all of them, none cut

    over = rebuilt(f.pack(), extra_metrics(201 - 41))
    assert refused(f.access(over), over) == "invalid_request"  # refused, never truncated


def test_wrong_argument_types_are_refused() -> None:
    evidence = f.pack()
    service = f.access(evidence)
    with pytest.raises(TypeError):
        f.run(run_workflow(f.request(service), service, object(), evidence))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        f.run(run_workflow(f.request(service), service, f.agents(), evidence, limits={}))  # type: ignore[arg-type]


# --- Partial results, failures and ordering ---


def test_a_failed_recommendation_keeps_the_journeys_and_hypotheses() -> None:
    result, _ = go(f.fast_limits(max_parallel=1), recommendation=[AgentCallError("error", Decimal("0.01"))])
    first = result.issues[0]
    assert first.status == "partial" and first.journeys and first.hypotheses and not first.recommendations
    assert [(g.stage, g.code) for g in first.gaps] == [("recommendation", "agent_failed")]
    assert result.issues[1].status == "complete"
    assert result.status == "awaiting_review"


def test_an_agent_exception_is_an_agent_error_and_not_retried() -> None:
    result, _ = go(f.fast_limits(max_parallel=1), journey=[RuntimeError("bug in the agent")])
    assert [(c.outcome, c.attempt_kind) for c in result.calls if c.issue_id == "ISS-001"] == [("agent_error", "normal")]
    assert result.issues[0].gaps[0].code == "agent_failed"


def test_a_failed_detection_fails_the_workflow() -> None:
    result, fakes = go(detection=[AgentCallError("refusal", Decimal("0.01"))])
    assert result.status == "failed" and result.issues == [] and fakes.journey.seen == []
    assert result.review_required is True


def test_issue_order_is_fixed_whatever_order_the_pipelines_finish() -> None:
    result, _ = go(journey=[f.valid_after(0.1), f.valid_after(0)])  # issue 1 finishes last
    finished = [c.issue_id for c in result.calls if c.role == "recommendation"]
    assert finished == ["ISS-002", "ISS-001"]  # really finished in the other order
    assert [i.issue.issue_id for i in result.issues] == ["ISS-001", "ISS-002"]
    assert [j.journey_id for i in result.issues for j in i.journeys] == ["JRN-001", "JRN-010"]
    assert [c.call_index for c in result.calls] == list(range(1, 8))


@pytest.mark.parametrize(("parallel", "peak"), [(1, 1), (2, 2)])
def test_at_most_max_parallel_pipelines_run_at_once(parallel: int, peak: int) -> None:
    running = [0]
    highest = [0]

    def tracked() -> Any:
        async def step(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
            running[0] += 1
            highest[0] = max(highest[0], running[0])
            await asyncio.sleep(0.02)
            running[0] -= 1
            return agent.valid(task, tools)

        return step

    scripts = {role: [tracked() for _ in range(2)] for role in ("journey", "root_cause", "recommendation")}
    result, _ = go(f.fast_limits(max_parallel=parallel), **scripts)
    assert highest[0] == peak and result.status == "awaiting_review"


def test_max_issues_limits_admission_and_the_rest_is_dismissed() -> None:
    result, fakes = go(req={"max_issues": 1})
    assert fakes.detection.seen[0].task.max_issues == 1
    assert [i.issue.issue_id for i in result.issues] == ["ISS-001"]
    assert [d.cluster_id for d in result.dismissed] == ["CL-financials-unknown-S12"]


# --- Review semantics ---


def test_every_result_needs_review_and_recommendations_stay_proposed() -> None:
    result, _ = go()
    assert result.review_required is True and result.status == "awaiting_review"
    assert all(r.status == "proposed" for i in result.issues for r in i.recommendations)
    assert "uncalibrated_scores" in result.limitations and "unverified_agent_output" in result.limitations
    dumped = json.dumps(result.model_dump(mode="json"))
    assert "approved" not in dumped


def test_costs_are_synthetic_and_come_only_from_the_fakes() -> None:
    result, _ = go(detection=[f.reply_with(Decimal("0.37"))])
    assert result.cost.cost_source == "synthetic"
    assert result.cost.reported_usd == Decimal("0.37") + Decimal("0.10") * 6
    assert sum((c.cost_usd for c in result.calls), Decimal(0)) == result.cost.reported_usd


# --- M4d Phase 1: pending stored outputs and integrity failures ---


def key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def stored(limits: Limits | None = None, metering: str = "not_metered", **scripts: Any) -> tuple[WorkflowResult, Any]:
    """A run of 'stored-output' fakes: no cost on any reply (a stored output has none)."""
    evidence = f.pack()
    service = f.access(evidence)
    cost = None if metering == "not_metered" else f.COST
    fakes = f.agents(**{role: f.FakeAgent(role, scripts.get(role), cost=cost) for role in ROLES})
    result = f.run(run_workflow(f.request(service), service, fakes, evidence, limits or f.fast_limits(),
                                metering=metering))  # fmt: skip
    return result, fakes


def pending(ref: str | None = None) -> AgentCallError:
    return AgentCallError("pending", ref=ref)


def per_issue(kind: str, after: float = 0.0) -> Any:
    """Raises pending or integrity with a key derived from the task's own issue, after reading
    evidence through this call's own facade (as a stored-output agent does)."""

    async def step(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        served = [r.evidence_id for s in sorted(task.session_ids) for r in tools.get_session_timeline(s).records]
        await asyncio.sleep(after)  # the other pipeline runs meanwhile
        agent.served = getattr(agent, "served", {}) | {task.issue.issue_id: served}
        raise AgentCallError(kind, ref=key(task.issue.issue_id))  # type: ignore[arg-type]

    return step


def codes(result: WorkflowResult, issue: int) -> list[tuple[str, str]]:
    return [(g.stage, g.code) for g in result.issues[issue].gaps]


def test_a_pending_detection_leaves_the_run_incomplete_not_failed() -> None:
    result, fakes = stored(detection=[pending(key("detection"))])
    assert result.status == "incomplete" and result.issues == [] and result.failures == []
    assert [(p.role, p.issue_id, p.attempt_kind, p.ref) for p in result.pending] == \
        [("detection", None, "normal", key("detection"))]  # fmt: skip
    assert [(c.outcome, c.cost_kind, c.cost_usd) for c in result.calls] == [("output_pending", "not_metered", None)]
    assert len(fakes.detection.seen) == 1  # never retried


@pytest.mark.parametrize(("stage", "kept"), [("journey", (0, 0)), ("root_cause", (1, 0)), ("recommendation", (1, 2))])
def test_a_pending_downstream_output_stops_only_its_pipeline(stage: str, kept: tuple[int, int]) -> None:
    result, fakes = stored(**{stage: [pending(key(stage))]})  # the first call of this stage (ISS-001)
    assert result.status == "incomplete" and result.failures == []
    first, second = result.issues
    assert (len(first.journeys), len(first.hypotheses), first.recommendations) == (*kept, [])
    later = STAGES[STAGES.index(stage) + 1:]
    assert codes(result, 0) == [(stage, "output_pending"), *((s, "upstream_pending") for s in later)]
    assert second.status == "complete" and second.gaps == []  # the other issue's validated results are kept
    assert [(p.role, p.issue_id, p.attempt_kind) for p in result.pending] == [(stage, "ISS-001", "normal")]
    assert len(getattr(fakes, stage).seen) == 2  # one call per issue: the pending one was never repeated
    assert [c.outcome for c in result.calls].count("output_pending") == 1


def test_a_pending_correction_is_reported_as_the_correction() -> None:
    # The stored first output is rejected; the correction (a different task key) is not stored yet.
    async def step(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        if task.issue.issue_id != "ISS-001":
            return agent.valid(task, tools)
        if correction is None:
            return f.invalid(None)
        raise pending(key("correction"))

    result, fakes = stored(journey=[step] * 3)  # ISS-001 normal, ISS-002 normal, ISS-001 correction
    assert result.status == "incomplete"
    assert [(p.role, p.issue_id, p.attempt_kind, p.ref) for p in result.pending] == \
        [("journey", "ISS-001", "correction", key("correction"))]  # fmt: skip
    journey_calls = [(c.issue_id, c.attempt_kind, c.outcome) for c in result.calls if c.role == "journey"]
    assert ("ISS-001", "normal", "invalid_output") in journey_calls
    assert ("ISS-001", "correction", "output_pending") in journey_calls
    assert [(x.stage, x.code) for x in result.failures] == [("journey", "invalid_output")]  # the real rejection only
    assert [s.correction for s in fakes.journey.seen if s.task.issue.issue_id == "ISS-001"] ==         [None, ("invalid_output",)]  # fmt: skip
    assert codes(result, 0)[0] == ("journey", "output_pending")


@pytest.mark.parametrize("repeats", [1, 3])
def test_pending_is_never_retried_or_corrected(repeats: int) -> None:
    result, fakes = stored(root_cause=[pending()] * repeats)
    ours = [c for c in result.calls if c.role == "root_cause" and c.issue_id == "ISS-001"]
    assert [(c.attempt_kind, c.outcome) for c in ours] == [("normal", "output_pending")]
    assert all(s.correction is None for s in fakes.root_cause.seen)
    assert "retry" not in {c.attempt_kind for c in result.calls} and "correction" not in {c.attempt_kind for c in result.calls}


def test_concurrent_pending_pipelines_keep_their_own_work() -> None:
    result, fakes = stored(journey=[per_issue("pending", after=0.02), per_issue("pending")])
    assert result.status == "incomplete"
    assert sorted((p.issue_id, p.ref) for p in result.pending) == [(i, key(i)) for i in ("ISS-001", "ISS-002")]
    served = fakes.journey.served
    for seen in fakes.journey.seen:  # each call read only its own sessions, through its own facade
        issue_id = seen.task.issue.issue_id
        assert served[issue_id] and {e.split(":")[1] for e in served[issue_id]} <= seen.task.session_ids
    assert fakes.journey.seen[0].tools is not fakes.journey.seen[1].tools
    assert {codes(result, n)[0] for n in (0, 1)} == {("journey", "output_pending")}


def test_pending_in_a_synthetic_run_is_an_ordinary_agent_error() -> None:
    # With a reported cost, so the synthetic O1 rule (an unknown cost halts new calls) stays out of the way.
    result, fakes = stored(metering="synthetic", journey=[AgentCallError("pending", f.COST, ref=key("x"))])
    assert result.status == "awaiting_review" and result.pending == []
    assert ("journey", "ISS-001", "agent_error") in [(x.stage, x.issue_id, x.code) for x in result.failures]
    assert codes(result, 0)[0] == ("journey", "agent_failed")
    assert {c.cost_kind for c in result.calls} == {"reported"} and "precomputed_outputs" not in result.limitations
    assert len(fakes.journey.seen) == 2


def test_an_integrity_failure_fails_the_run_and_keeps_validated_results() -> None:
    result, fakes = stored(recommendation=[AgentCallError("integrity", ref=key("rec"))])
    assert result.status == "failed"
    failure = [x for x in result.failures if x.code == "integrity_error"]
    assert [(x.stage, x.issue_id, x.ref) for x in failure] == [("recommendation", "ISS-001", key("rec"))]
    assert "agent_error" not in {x.code for x in result.failures}  # never reported as an ordinary agent failure
    first = result.issues[0]
    assert len(first.journeys) == 1 and len(first.hypotheses) == 2  # validated partial results are kept
    assert codes(result, 0) == [("recommendation", "integrity_failure")]
    assert ("recommendation", "ISS-001", "integrity_error") in [(c.role, c.issue_id, c.outcome) for c in result.calls]
    ours = [c for c in result.calls if c.role == "recommendation" and c.issue_id == "ISS-001"]
    assert len(ours) == 1  # never retried or corrected


def test_no_new_call_starts_after_an_integrity_failure() -> None:
    # ISS-001's journey fails integrity at once; ISS-002's journey, already running, finishes.
    result, _ = stored(journey=[AgentCallError("integrity"), f.valid_after(0.02)])
    assert result.status == "failed"
    assert [c.role for c in result.calls] == ["detection", "journey", "journey"]
    second = result.issues[1]
    assert len(second.journeys) == 1  # the call already running was validated and kept
    assert codes(result, 1) == [("root_cause", "integrity_failure"), ("recommendation", "upstream_failed")]


def test_an_integrity_failure_at_detection_fails_and_is_not_pending() -> None:
    result, fakes = stored(detection=[AgentCallError("integrity", ref=key("d"))])
    assert result.status == "failed" and result.pending == [] and result.issues == []
    assert [(x.stage, x.code, x.ref) for x in result.failures] == [("detection", "integrity_error", key("d"))]
    assert len(fakes.detection.seen) == 1


def test_integrity_outranks_pending() -> None:
    result, _ = stored(journey=[per_issue("integrity", after=0.02), per_issue("pending")])
    assert result.status == "failed"
    assert [p.issue_id for p in result.pending] == ["ISS-002"]  # still named, so the work is not lost
    assert {codes(result, 0)[0], codes(result, 1)[0]} == {("journey", "integrity_failure"), ("journey", "output_pending")}


@pytest.mark.parametrize("cost", [None, f.COST])
def test_an_integrity_failure_is_distinct_in_a_synthetic_run_too(cost: Any) -> None:
    result, fakes = stored(metering="synthetic", journey=[AgentCallError("integrity", cost)])
    assert result.status == "failed" and "integrity_error" in {x.code for x in result.failures}
    assert len([s for s in fakes.journey.seen if s.task.issue.issue_id == "ISS-001"]) == 1  # no transient retry
    assert codes(result, 0)[0] == ("journey", "integrity_failure")
