"""M4c Phase 3: synthetic cost accounting (O1, O2, O3, O8). Every cost here is made up."""

import asyncio
from decimal import Decimal
from typing import Any

import pytest

from backend.orchestration.agents import AgentCallError, AgentReply
from backend.orchestration.budget import CostLedger, UnmeteredLedger
from backend.orchestration.contracts import Limits, WorkflowResult
from backend.orchestration.workflow import run_workflow
from tests import orchestration_fakes as f

D = Decimal


# --- The ledger ---


def test_costs_are_summed_exactly_as_decimals() -> None:
    ledger = CostLedger(Limits())
    for _ in range(3):
        ledger.record(D("0.1"), ledger.reserve())
    ledger.record(D("0.333"), ledger.reserve())
    assert ledger.reported == D("0.633")  # no float drift (0.1 * 3 in float is not 0.3)
    assert isinstance(ledger.report().reported_usd, Decimal)


@pytest.mark.parametrize("bad", [0.1, 1, D("NaN"), D("Infinity"), D("-0.01"), "0.10", None])
def test_anything_but_a_finite_non_negative_decimal_counts_as_unknown(bad: Any) -> None:
    ledger = CostLedger(Limits())
    kind, amount = ledger.record(bad, D("0.50"))
    assert (kind, amount) == ("estimated", D("0.50"))
    assert ledger.reported == 0 and ledger.unknown and not ledger.may_start()


def test_estimates_are_never_counted_as_reported() -> None:
    ledger = CostLedger(Limits())
    ledger.record(D("2"), ledger.reserve())
    ledger.record(None, ledger.reserve())  # estimated at the reserve, which is now 2
    report = ledger.report()
    assert report.reported_usd == D("2")
    assert report.estimated_unreported_usd == D("2")
    assert report.reported_plus_estimated_usd == D("4")  # an estimate, not a bound
    assert not report.total_is_complete and report.cost_uncertain
    assert report.cost_source == "synthetic"
    assert ledger.largest_reported == D("2")  # an estimate never raises the reserve


def test_the_reserve_is_at_least_the_minimum_and_follows_the_largest_reported_cost() -> None:
    ledger = CostLedger(Limits())
    assert ledger.reserve() == D("0.50")
    ledger.record(D("0.20"), ledger.reserve())
    assert ledger.reserve() == D("0.50")
    ledger.record(D("3.25"), ledger.reserve())
    assert ledger.reserve() == D("3.25") and ledger.over_reserve == 1  # 3.25 was above its 0.50 reserve
    ledger.record(D("1"), ledger.reserve())
    assert ledger.reserve() == D("3.25")  # never falls


def test_admission_needs_reported_plus_reserve_within_ceiling_minus_buffer() -> None:
    ledger = CostLedger(Limits())
    ledger.record(D("18.50"), D("0.50"))  # reserve becomes 18.50: 37 > 19
    assert not ledger.may_start()
    ledger = CostLedger(Limits())
    for _ in range(37):  # 37 x 0.50 = 18.50; reserve 0.50: 19.00 <= 19, the exact boundary
        ledger.record(D("0.50"), ledger.reserve())
    assert ledger.reported == D("18.50") and ledger.may_start()
    ledger.record(D("0.01"), ledger.reserve())  # 18.51 + 0.50 > 19
    assert not ledger.may_start()


def test_alert_at_15_and_ceiling_above_20() -> None:
    ledger = CostLedger(Limits())
    ledger.record(D("14.99"), D("0.50"))
    assert not ledger.report().alert_reached
    ledger.record(D("0.01"), D("0.50"))
    assert ledger.report().alert_reached and not ledger.ceiling_exceeded
    ledger.record(D("5"), D("0.50"))
    assert ledger.reported == D("20") and not ledger.ceiling_exceeded  # exactly the ceiling is allowed
    ledger.record(D("0.01"), D("0.50"))
    assert ledger.ceiling_exceeded and ledger.report().ceiling_exceeded


def test_limits_cannot_raise_the_ceiling_or_alert_or_cut_the_buffer() -> None:
    for fields in ({"cost_ceiling_usd": D("20.01")}, {"cost_alert_usd": D("15.01")}, {"cost_buffer_usd": D("0.99")},
                   {"cost_reserve_usd": D("0.49")}):  # fmt: skip
        with pytest.raises(ValueError):
            Limits(**fields)  # type: ignore[arg-type]


# --- In the workflow ---


def workflow(limits: Limits | None = None, **scripts: Any) -> tuple[WorkflowResult, Any]:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents(**scripts)
    return f.run(run_workflow(f.request(service), service, fakes, evidence,
                              limits or f.fast_limits())), fakes  # fmt: skip


def test_a_normal_run_reports_only_synthetic_reported_costs() -> None:
    result, _ = workflow()
    assert result.cost.reported_usd == D("0.10") * 7 == D("0.70")
    assert result.cost.total_is_complete and not result.cost.cost_uncertain
    assert result.cost.cost_source == "synthetic"
    assert all(c.cost_kind == "reported" and c.reserve_usd == D("0.50") for c in result.calls)


def test_an_unknown_cost_stops_new_calls_but_keeps_the_valid_output() -> None:
    result, fakes = workflow(f.fast_limits(max_parallel=1), journey=[f.reply_with(None)])
    assert [(c.role, c.issue_id, c.cost_kind) for c in result.calls] == [
        ("detection", None, "reported"), ("journey", "ISS-001", "estimated")]  # fmt: skip
    first, second = result.issues
    assert first.journeys and first.status == "partial"  # the validated output is kept
    assert [(g.stage, g.code) for g in first.gaps] == [("root_cause", "cost_unknown"),
                                                       ("recommendation", "upstream_failed")]  # fmt: skip
    assert second.status == "not_run" and second.gaps[0].code == "cost_unknown"
    assert result.status == "awaiting_review"  # O1: unknown cost needs review, it does not fail the run
    assert result.cost.estimated_unreported_usd == D("0.50") and result.cost.cost_uncertain
    assert ("workflow", "cost_unknown") in [(x.stage, x.code) for x in result.failures]


def test_a_transient_error_without_a_reported_cost_is_not_retried() -> None:
    result, _ = workflow(f.fast_limits(max_parallel=1), journey=[AgentCallError("transient")])
    assert [c.attempt_kind for c in result.calls if c.role == "journey"] == ["normal"]
    assert result.calls[1].cost_kind == "estimated"


def test_a_transient_error_with_a_reported_cost_is_retried_and_charged() -> None:
    result, _ = workflow(f.fast_limits(max_parallel=1), journey=[AgentCallError("transient", D("0.05"))])
    journey = [c for c in result.calls if c.role == "journey" and c.issue_id == "ISS-001"]
    assert [(c.attempt_kind, c.outcome, c.cost_usd) for c in journey] == [
        ("normal", "transient_error", D("0.05")), ("retry", "valid", D("0.10"))]  # fmt: skip
    assert result.cost.reported_usd == D("0.75") and result.cost.total_is_complete


def test_refusals_are_charged_and_not_retried() -> None:
    result, _ = workflow(f.fast_limits(max_parallel=1),
                         journey=[AgentReply(output={}, cost_usd=D("0.02"), refused=True)])  # fmt: skip
    journey = [c for c in result.calls if c.role == "journey" and c.issue_id == "ISS-001"]
    assert [(c.outcome, c.cost_usd) for c in journey] == [("refusal", D("0.02"))]


def test_a_timeout_stops_every_later_call_and_is_not_retried() -> None:
    result, _ = workflow(f.fast_limits(max_parallel=1), journey=[f.hang()])
    assert [(c.role, c.outcome, c.cost_kind) for c in result.calls] == [
        ("detection", "valid", "reported"), ("journey", "timeout", "estimated")]  # fmt: skip
    assert result.issues[1].gaps[0].code == "cost_unknown"
    assert result.status == "awaiting_review" and result.cost.cost_uncertain


def test_the_admission_buffer_stops_new_calls_before_the_ceiling() -> None:
    expensive = f.reply_with(D("9"))  # reserve becomes 9: 9 + 9 = 18 <= 19, then 18 + 9 > 19
    result, _ = workflow(f.fast_limits(max_parallel=1), detection=[expensive], journey=[expensive])
    assert [c.role for c in result.calls] == ["detection", "journey"]
    assert result.cost.reported_usd == D("18") and not result.cost.ceiling_exceeded
    assert result.status == "awaiting_review"
    assert result.cost.alert_reached
    assert result.issues[0].gaps[0].code == "cost_budget_exhausted"
    assert ("workflow", "cost_budget_exhausted") in [(x.stage, x.code) for x in result.failures]


# --- O2: two pipelines at once ---


def concurrent_journeys(first_cost: D | None, second_cost: D | None) -> tuple[Any, Any]:
    """Issue 1's journey call ends first, while issue 2's is still running; issue 2's ends after."""
    second_started = asyncio.Event()
    first_done = asyncio.Event()

    async def first(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        await second_started.wait()
        first_done.set()
        return AgentReply(output=f.BUILDERS[agent.role](task, tools), cost_usd=first_cost)

    async def second(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
        second_started.set()
        await first_done.wait()
        await asyncio.sleep(0.02)  # let the workflow account for the first call and stop
        return AgentReply(output=f.BUILDERS[agent.role](task, tools), cost_usd=second_cost)

    return first, second


def test_o2_an_unknown_cost_lets_the_other_running_call_finish_and_keeps_its_output() -> None:
    first, second = concurrent_journeys(None, D("0.10"))
    result, fakes = workflow(journey=[first, second])
    journeys = [(c.issue_id, c.outcome, c.cost_kind) for c in result.calls if c.role == "journey"]
    assert journeys == [("ISS-001", "valid", "estimated"), ("ISS-002", "valid", "reported")]
    assert [c.role for c in result.calls].count("root_cause") == 0  # no new call after the stop
    assert all(i.journeys and i.status == "partial" for i in result.issues)
    assert all(i.gaps[0].code == "cost_unknown" for i in result.issues)
    assert result.cost.reported_usd == D("0.20") and result.cost.estimated_unreported_usd == D("0.50")
    assert result.status == "awaiting_review"


def test_o2_the_ceiling_is_rechecked_after_running_calls_finish() -> None:
    first, second = concurrent_journeys(D("15"), D("6"))  # 0.10 + 15 stops admission; then 6 more lands
    result, _ = workflow(journey=[first, second])
    assert result.cost.reported_usd == D("21.10") and result.cost.ceiling_exceeded
    assert result.status == "failed"  # the final reported total is above $20
    assert all(i.journeys for i in result.issues)  # validated partial work is still returned
    codes = [x.code for x in result.failures if x.stage == "workflow"]
    assert "cost_ceiling_exceeded" in codes and "cost_budget_exhausted" in codes
    assert [c.role for c in result.calls] == ["detection", "journey", "journey"]


def test_o2_the_run_deadline_stops_new_calls_and_lets_running_calls_finish() -> None:
    result, _ = workflow(f.fast_limits(run_deadline_s=0.05), journey=[f.valid_after(0.1), f.valid_after(0.1)])
    assert [(c.role, c.outcome) for c in result.calls] == [("detection", "valid"), ("journey", "valid"),
                                                           ("journey", "valid")]  # fmt: skip
    assert all(i.gaps[0].code == "run_deadline" for i in result.issues)
    assert result.status == "awaiting_review" and result.cost.total_is_complete


# --- Cost reconciliation when the workflow aborts ---


def test_abort_keeps_every_reported_cost_and_never_counts_estimates_as_reported() -> None:
    from backend.orchestration.supervisor import WorkflowAborted

    async def scenario() -> None:
        release = asyncio.Event()
        root_started = asyncio.Event()
        evidence = f.pack()
        service = f.access(evidence)
        # Issue 1: its journey call ignores cancellation (unresponsive at 0.2 + 0.05 s).
        # Issue 2: journey valid at a reported 0.23; its root-cause call (which would report
        # 0.41) is still in progress when the workflow aborts.
        async def journey_after_a_pause(agent: Any, task: Any, tools: Any, correction: Any) -> AgentReply:
            await asyncio.sleep(0.1)  # issue 2 root-cause call starts at 0.1 s: inside its timeout at the abort
            return AgentReply(output=f.BUILDERS[agent.role](task, tools), cost_usd=D("0.23"))

        fakes = f.agents(
            detection=[f.reply_with(D("0.11"))],
            journey=[f.swallow_cancel(release), journey_after_a_pause],
            root_cause=[f.wait_for(asyncio.Event(), then=f.reply_with(D("0.41")), started=root_started)],
        )
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(f.request(service), service, fakes, evidence, f.fast_limits())
        assert root_started.is_set()  # issue 2's call really was in progress at the abort
        result = caught.value.result

        reported_calls = [c for c in result.calls if c.cost_kind == "reported"]
        estimated_calls = [c for c in result.calls if c.cost_kind == "estimated"]
        assert [(c.role, c.issue_id, c.cost_usd) for c in reported_calls] == [
            ("detection", None, D("0.11")), ("journey", "ISS-002", D("0.23"))]  # fmt: skip
        assert [(c.role, c.issue_id, c.outcome) for c in estimated_calls] == [
            ("journey", "ISS-001", "agent_unresponsive"), ("root_cause", "ISS-002", "upstream_failed")]  # fmt: skip
        assert result.cost.reported_usd == D("0.34") == sum((c.cost_usd for c in reported_calls), D(0))
        assert result.cost.estimated_unreported_usd == D("1.00")  # two calls at the 0.50 reserve
        assert result.cost.reported_plus_estimated_usd == D("1.34")
        assert not result.cost.total_is_complete and result.cost.cost_uncertain
        assert D("0.41") not in [c.cost_usd for c in result.calls]  # never reported, so never counted

        second = result.issues[1]
        assert second.status == "partial" and [j.journey_id for j in second.journeys] == ["JRN-010"]
        assert second.journeys[0].journey.session_id == "SES-AAAAAA01"
        assert result.status == "failed" and result.unterminated_tasks == 1

        seen_at_abort = {r: len(getattr(fakes, r).seen) for r in ("detection", "journey", "root_cause",
                                                                   "recommendation")}  # fmt: skip
        await asyncio.sleep(0.3)  # longer than any timeout: nothing new may start
        assert {r: len(getattr(fakes, r).seen) for r in seen_at_abort} == seen_at_abort
        assert fakes.recommendation.seen == []
        assert len(result.calls) == 4

        release.set()
        await asyncio.gather(*caught.value.unterminated, return_exceptions=True)

    f.run(scenario())


# --- M4d Phase 1: not-metered runs (stored outputs). Nothing is measured, so nothing is zero. ---


def unmetered(limits: Limits | None = None, **scripts: Any) -> tuple[WorkflowResult, Any]:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents(**{role: f.FakeAgent(role, scripts.get(role), cost=None)
                        for role in ("detection", "journey", "root_cause", "recommendation")})  # fmt: skip
    result = f.run(run_workflow(f.request(service), service, fakes, evidence, limits or f.fast_limits(),
                                metering="not_metered"))  # fmt: skip
    return result, fakes


def no_zero_money(result: WorkflowResult) -> None:
    dumped = result.model_dump()
    assert all(v is None for k, v in dumped["cost"].items() if k != "cost_source")
    assert all(c["cost_usd"] is None and c["reserve_usd"] is None for c in dumped["calls"])
    assert "Decimal" not in repr(dumped["cost"]) and "Decimal" not in repr(dumped["calls"])


def test_the_unmetered_ledger_records_nothing_and_admits_every_call() -> None:
    ledger = UnmeteredLedger()
    assert ledger.reserve() is None and ledger.may_start() and not ledger.ceiling_exceeded
    assert ledger.record(None, None) == ("not_metered", None)
    for cost, reserve in ((D("0"), None), (None, D("0.5"))):
        with pytest.raises(ValueError):
            ledger.record(cost, reserve)
    report = ledger.report()
    assert report.cost_source == "not_metered" and report.reported_usd is None and report.total_is_complete is None


def test_a_not_metered_run_reports_null_amounts_and_says_it_was_precomputed() -> None:
    result, _ = unmetered()
    assert result.status == "awaiting_review" and len(result.calls) == 7
    assert {c.cost_kind for c in result.calls} == {"not_metered"}
    assert "precomputed_outputs" in result.limitations
    no_zero_money(result)


def test_an_unknown_cost_never_stops_a_not_metered_run() -> None:
    # In a synthetic run a timeout estimates the cost and halts new calls (cost_unknown). Here no
    # cost exists, so the other issue still runs to the end.
    result, _ = unmetered(journey=[f.hang()])
    assert "cost_unknown" not in {x.code for x in result.failures}
    assert result.calls[1].outcome == "timeout" and result.calls[1].cost_kind == "not_metered"
    assert [i.status for i in result.issues] == ["not_run", "complete"]
    no_zero_money(result)


@pytest.mark.parametrize("step", [f.reply_with(D("0")), f.reply_with(D("0.10")),
                                  AgentCallError("transient", D("0.10")), AgentCallError("refusal", D("0"))])
def test_a_reported_cost_is_refused_in_a_not_metered_run(step: Any) -> None:
    result, fakes = unmetered(journey=[step])
    first = result.calls[1]
    assert (first.outcome, first.cost_usd, first.attempt_kind) == ("agent_error", None, "normal")
    assert len(fakes.journey.seen) == 2  # one per issue: never retried or corrected
    assert result.issues[0].gaps[0].code == "agent_failed"
    no_zero_money(result)


def test_metering_must_be_named() -> None:
    evidence = f.pack()
    service = f.access(evidence)
    with pytest.raises(ValueError):
        f.run(run_workflow(f.request(service), service, f.agents(), evidence, metering="free"))
