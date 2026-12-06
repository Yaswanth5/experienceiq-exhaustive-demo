"""M4c Phase 3: task ownership, timeouts, cancellation grace and WorkflowAborted.

Timeouts are real but tiny (fast_limits: 0.2 s per call, 0.05 s grace), so the tests run in
milliseconds; the production defaults (180 s, 5 s, 45 min) are checked separately.
"""

import asyncio
import time
from decimal import Decimal
from typing import Any

import pytest

from backend.orchestration import supervisor as supervisor_module
from backend.orchestration.contracts import Limits
from backend.orchestration.supervisor import AgentUnresponsive, TaskSupervisor, WorkflowAborted
from backend.orchestration.tools import ToolError
from backend.orchestration.workflow import run_workflow
from tests import orchestration_fakes as f

D = Decimal

# --- Defaults ---


def test_production_limits_are_180_s_per_call_5_s_grace_and_45_min_per_run() -> None:
    limits = Limits()
    assert (limits.call_timeout_s, limits.cancel_grace_s, limits.run_deadline_s) == (180.0, 5.0, 2700.0)
    for fields in ({"call_timeout_s": 180.01}, {"cancel_grace_s": 5.01}, {"run_deadline_s": 2700.01}):
        with pytest.raises(ValueError):
            Limits(**fields)  # type: ignore[arg-type]


def test_the_workflow_gives_every_call_the_configured_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    original = TaskSupervisor.run_call

    async def recording(self: TaskSupervisor, coro: Any, timeout_s: float, name: str) -> Any:
        seen.append(timeout_s)
        return await original(self, coro, timeout_s, name)

    monkeypatch.setattr(TaskSupervisor, "run_call", recording)
    evidence = f.pack()
    service = f.access(evidence)
    f.run(run_workflow(f.request(service), service, f.agents(), evidence))  # default Limits
    assert seen == [180.0] * 7


# --- The supervisor on its own ---


async def quick() -> str:
    await asyncio.sleep(0)
    return "ok"


async def failing() -> None:
    await asyncio.sleep(0)
    raise ValueError("boom")


def test_run_call_returns_a_value_or_the_raised_error() -> None:
    async def scenario() -> None:
        s = TaskSupervisor(0.05)
        assert (await s.run_call(quick(), 1, "q")).value == "ok"
        outcome = await s.run_call(failing(), 1, "f")
        assert outcome.kind == "raised" and isinstance(outcome.error, ValueError)
        assert s.alive() == ()

    f.run(scenario())


def test_a_cooperative_call_is_cancelled_at_its_timeout() -> None:
    async def scenario() -> None:
        s = TaskSupervisor(0.05)
        started = time.monotonic()
        outcome = await s.run_call(asyncio.Event().wait(), 0.05, "hang")
        assert outcome.kind == "timeout"
        assert time.monotonic() - started < 1
        assert all(t.cancelled() for t in s.tasks) and s.alive() == ()

    f.run(scenario())


def test_a_call_that_swallows_cancellation_is_unresponsive_after_the_grace() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        swallowed: list[int] = []

        async def stubborn() -> str:
            while not release.is_set():
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    swallowed.append(1)
            return "late"

        s = TaskSupervisor(0.05)
        started = time.monotonic()
        with pytest.raises(AgentUnresponsive) as caught:
            await s.run_call(stubborn(), 0.05, "stubborn")
        assert 0.09 <= time.monotonic() - started < 1  # the timeout, then the grace; never indefinitely
        assert swallowed == [1] and not caught.value.task.done()
        assert await s.cancel_all() == (caught.value.task,)  # cancelled again, still alive: handed back
        release.set()
        assert await caught.value.task == "late"  # the test cleans up the handle it was given

    f.run(scenario())


def test_cancelling_the_caller_of_run_call_cancels_the_call() -> None:
    async def scenario() -> None:
        s = TaskSupervisor(0.05)
        outer = asyncio.get_running_loop().create_task(s.run_call(asyncio.Event().wait(), 10, "inner"))
        await asyncio.sleep(0.01)
        outer.cancel()
        with pytest.raises(asyncio.CancelledError):
            await outer
        await asyncio.sleep(0)
        assert all(t.done() for t in s.tasks)

    f.run(scenario())


def test_the_grace_must_be_positive() -> None:
    with pytest.raises(ValueError):
        TaskSupervisor(0)


# --- In the workflow ---


def setup(**scripts: Any) -> tuple[Any, Any, Any, Any]:
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents(**scripts)
    return evidence, service, fakes, f.request(service)


def test_an_unresponsive_agent_aborts_the_workflow_and_cancels_the_other_pipeline() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        # Issue 1's journey ignores cancellation. Issue 2's journey succeeds at 0.1 s and its
        # root-cause call then waits; it is cancelled by the abort, well before its own timeout.
        evidence, service, fakes, req = setup(journey=[f.swallow_cancel(release), f.valid_after(0.1)],
                                              root_cause=[f.hang()])  # fmt: skip
        started = time.monotonic()
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(req, service, fakes, evidence, f.fast_limits())
        elapsed = time.monotonic() - started
        aborted = caught.value
        assert elapsed < 1.5  # timeout 0.2 + grace 0.05 + cancel grace 0.05: never an indefinite wait

        result = aborted.result
        assert result.status == "failed" and result.unterminated_tasks == 1 == len(aborted.unterminated)
        assert [t.get_name() for t in aborted.unterminated] == ["journey-ISS-001-2"]
        calls = [(c.role, c.issue_id, c.outcome, c.cost_kind) for c in result.calls]
        assert calls == [("detection", None, "valid", "reported"),
                         ("journey", "ISS-001", "agent_unresponsive", "estimated"),
                         ("journey", "ISS-002", "valid", "reported"),
                         ("root_cause", "ISS-002", "upstream_failed", "estimated")]  # fmt: skip
        first, second = result.issues
        assert second.journeys and second.status == "partial"  # validated partial work is kept
        assert [(g.stage, g.code) for g in second.gaps] == [("root_cause", "workflow_stopped"),
                                                            ("recommendation", "upstream_failed")]  # fmt: skip
        assert first.gaps[0].code == "workflow_stopped" and not first.journeys
        assert ("journey", "agent_unresponsive") in [(x.stage, x.code) for x in result.failures]
        assert result.cost.reported_usd == Decimal("0.20")  # every reported cost is kept
        assert result.cost.cost_uncertain

        # Cleanup with the explicit handle. The facade was closed when the call was given up,
        # so the late agent cannot read evidence any more.
        release.set()
        outcomes = await asyncio.gather(*aborted.unterminated, return_exceptions=True)
        assert isinstance(outcomes[0], ToolError) and outcomes[0].code == "tools_closed"

    f.run(scenario())


def test_two_unresponsive_agents_are_both_handed_back() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        evidence, service, fakes, req = setup(journey=[f.swallow_cancel(release), f.swallow_cancel(release)])
        started = time.monotonic()
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(req, service, fakes, evidence, f.fast_limits())
        assert time.monotonic() - started < 1.5
        assert len(caught.value.unterminated) == caught.value.result.unterminated_tasks == 2
        assert all(not t.done() for t in caught.value.unterminated)
        release.set()
        await asyncio.gather(*caught.value.unterminated, return_exceptions=True)

    f.run(scenario())


def test_an_unresponsive_detection_agent_aborts_before_any_issue() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        evidence, service, fakes, req = setup(detection=[f.swallow_cancel(release)])
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(req, service, fakes, evidence, f.fast_limits())
        assert caught.value.result.issues == [] and caught.value.result.status == "failed"
        assert fakes.journey.seen == []
        release.set()
        await asyncio.gather(*caught.value.unterminated, return_exceptions=True)

    f.run(scenario())


def test_an_agent_that_finishes_within_the_grace_is_a_timeout_not_an_abort() -> None:
    async def slow_to_stop(agent: Any, task: Any, tools: Any, correction: Any) -> Any:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await asyncio.sleep(0.01)  # tidies up briefly, well inside the grace, then stops
            raise

    evidence, service, fakes, req = setup(journey=[slow_to_stop])
    result = f.run(run_workflow(req, service, fakes, evidence, f.fast_limits(max_parallel=1)))
    assert ("journey", "timeout") in [(c.role, c.outcome) for c in result.calls]
    assert result.unterminated_tasks == 0 and result.status == "awaiting_review"


def test_facades_are_closed_after_every_call() -> None:
    evidence, service, fakes, req = setup(journey=[f.hang()])
    result = f.run(run_workflow(req, service, fakes, evidence, f.fast_limits()))
    seen = [s for agent in (fakes.detection, fakes.journey, fakes.root_cause, fakes.recommendation)
            for s in agent.seen]  # fmt: skip
    assert len(seen) == len(result.calls) >= 4
    assert all(not s.closed_during_call for s in seen)  # open while the call ran
    assert all(s.tools.closed for s in seen)  # closed after it: normal, timed-out and cancelled calls alike


def test_cancelling_the_workflow_itself_cancels_every_child() -> None:
    async def scenario() -> None:
        evidence, service, fakes, req = setup(journey=[f.hang(), f.hang()])
        task = asyncio.get_running_loop().create_task(
            run_workflow(req, service, fakes, evidence, f.fast_limits(call_timeout_s=10)))
        while len(fakes.journey.seen) < 2:
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert all(s.tools.closed for s in fakes.journey.seen)

    f.run(scenario())  # run() fails if any child task is left behind


@pytest.mark.parametrize("scripts", [{}, {"detection": [f.invalid(), f.invalid()]}, {"journey": [f.hang()]},
                                     {"root_cause": [ValueError("agent bug")]}])  # fmt: skip
def test_no_task_is_left_behind_after_success_or_failure(scripts: dict[str, Any]) -> None:
    evidence, service, fakes, req = setup(**scripts)
    result = f.run(run_workflow(req, service, fakes, evidence, f.fast_limits()))
    assert result.unterminated_tasks == 0


def test_a_blocking_agent_cannot_be_timed_out_and_the_code_says_so() -> None:
    """asyncio cannot interrupt code that never awaits: the timeout cannot fire while it runs."""

    async def blocking(agent: Any, task: Any, tools: Any, correction: Any) -> Any:
        time.sleep(0.25)  # blocks the whole event loop: deliberately bad agent code
        return agent.valid(task, tools)

    evidence, service, fakes, req = setup(journey=[blocking])
    started = time.monotonic()
    result = f.run(run_workflow(req, service, fakes, evidence,
                                f.fast_limits(call_timeout_s=0.05, max_parallel=1)))  # fmt: skip
    assert time.monotonic() - started >= 0.25  # the 0.05 s timeout did not stop it
    first = next(c for c in result.calls if c.role == "journey")
    assert first.outcome == "valid"  # not misreported as a timeout that stopped the agent
    doc = supervisor_module.__doc__ or ""
    assert "blocks the event loop" in doc and "no timeout can happen" in doc


# --- Facades of agents that survive the abort ---


def evidence_prober(release: asyncio.Event, log: dict[str, list[str]]) -> Any:
    """Swallows every cancellation, and after each one tries to read evidence again.
    Its own finally block records when (if ever) it runs."""
    f.RELEASES.append(release)

    async def step(agent: Any, task: Any, tools: Any, correction: Any) -> Any:
        key = task.issue.issue_id
        log[key] = []
        try:
            while not release.is_set():
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    try:
                        tools.get_session_timeline(task.primary_session_ids[0])
                        log[key].append("read")
                    except ToolError as error:
                        log[key].append(error.code)
            return agent.valid(task, tools)
        finally:
            log[key].append("agent_finally")

    return step


def test_an_agent_alive_after_the_abort_cannot_read_evidence() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        log: dict[str, list[str]] = {}
        evidence, service, fakes, req = setup(journey=[evidence_prober(release, log), evidence_prober(release, log)])
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(req, service, fakes, evidence, f.fast_limits())
        handles = caught.value.unterminated
        assert len(handles) == 2 and all(not h.done() for h in handles)  # explicit handles, still alive

        # Closed by the workflow itself: neither agent's own finally block has run.
        assert all("agent_finally" not in entries for entries in log.values())
        assert all(s.tools.closed for s in fakes.journey.seen)
        # During the grace the call was still in progress, so it could read; after the abort it cannot.
        assert all(entries[0] == "read" and entries[-1] == "tools_closed" for entries in log.values())

        for handle in handles:  # poke them again, long after the abort
            handle.cancel()
        await asyncio.sleep(0.01)
        assert all(entries[-1] == "tools_closed" and "read" not in entries[1:] for entries in log.values())
        assert all(not h.done() for h in handles)

        release.set()  # cleanup through the handles the workflow returned
        outcomes = await asyncio.gather(*handles, return_exceptions=True)
        assert all(isinstance(o, ToolError) and o.code == "tools_closed" for o in outcomes)
        assert all(entries[-1] == "agent_finally" for entries in log.values())

    f.run(scenario())


# --- The caller cancels the workflow ---


def every_seen(fakes: Any) -> list[Any]:
    return [s for r in ("detection", "journey", "root_cause", "recommendation") for s in getattr(fakes, r).seen]


def stop_on_cancel(cost: Decimal) -> Any:
    """Waits; when cancelled, stops at once but returns a valid reply instead of re-raising."""

    async def step(agent: Any, task: Any, tools: Any, correction: Any) -> Any:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
        return agent.valid(task, tools, cost)

    return step


async def started(fakes: Any, role: str, count: int) -> None:
    while len(getattr(fakes, role).seen) < count:
        await asyncio.sleep(0.005)


def counts(fakes: Any) -> dict[str, int]:
    return {r: len(getattr(fakes, r).seen) for r in ("detection", "journey", "root_cause", "recommendation")}


def test_caller_cancellation_with_an_agent_that_ignores_it_returns_the_live_handles() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        log: dict[str, list[str]] = {}
        # Issue 1's journey ignores cancellation (and keeps trying to read evidence).
        # Issue 2's journey stops when cancelled, returning a reply that must not be used.
        evidence, service, fakes, req = setup(journey=[evidence_prober(release, log), stop_on_cancel(D("0.07"))])
        task = asyncio.get_running_loop().create_task(
            run_workflow(req, service, fakes, evidence, f.fast_limits(call_timeout_s=10)))
        await started(fakes, "journey", 2)
        task.cancel()
        with pytest.raises(WorkflowAborted) as caught:
            await task
        aborted = caught.value

        # The caller's cancellation is kept as the cause, not turned into an ordinary failure.
        assert isinstance(aborted.__cause__, asyncio.CancelledError)
        assert any("caller cancelled" in note for note in aborted.__notes__)
        # Every still-live task is handed back explicitly, and nothing else is alive.
        assert [t.get_name() for t in aborted.unterminated] == ["journey-ISS-001-2"]
        others = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        assert set(others) == set(aborted.unterminated)
        # Every facade was closed before the abort was returned; the live agent cannot read.
        assert all(s.tools.closed for s in every_seen(fakes))
        assert log["ISS-001"] == ["tools_closed"]  # its first read came after the cancellation
        # Partial result and reported costs are kept; interrupted calls stay estimates.
        result = aborted.result
        assert result.status == "failed" and result.unterminated_tasks == 1
        assert [(c.role, c.issue_id, c.cost_kind) for c in result.calls] == [
            ("detection", None, "reported"), ("journey", "ISS-001", "estimated"),
            ("journey", "ISS-002", "estimated")]  # fmt: skip
        assert result.cost.reported_usd == D("0.10")
        assert all(i.gaps[0].code == "workflow_stopped" and not i.journeys for i in result.issues)
        # No new agent call starts after the cancellation, even after every timeout has passed.
        before = counts(fakes)
        await asyncio.sleep(0.3)
        assert counts(fakes) == before and before["root_cause"] == 0

        release.set()  # cleanup through the returned handles
        outcomes = await asyncio.gather(*aborted.unterminated, return_exceptions=True)
        assert isinstance(outcomes[0], ToolError) and outcomes[0].code == "tools_closed"

    f.run(scenario())


def test_caller_cancellation_during_detection_hands_back_the_detection_call() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        evidence, service, fakes, req = setup(detection=[f.swallow_cancel(release)])
        task = asyncio.get_running_loop().create_task(
            run_workflow(req, service, fakes, evidence, f.fast_limits(call_timeout_s=10)))
        await started(fakes, "detection", 1)
        task.cancel()
        with pytest.raises(WorkflowAborted) as caught:
            await task
        assert [t.get_name() for t in caught.value.unterminated] == ["detection-run-1"]
        assert caught.value.result.issues == [] and fakes.detection.seen[0].tools.closed
        release.set()
        await asyncio.gather(*caught.value.unterminated, return_exceptions=True)

    f.run(scenario())


def test_caller_cancellation_where_everything_stops_in_the_grace_is_plain_cancellation() -> None:
    async def scenario() -> None:
        evidence, service, fakes, req = setup(journey=[stop_on_cancel(D("0.07")), f.hang()])
        task = asyncio.get_running_loop().create_task(
            run_workflow(req, service, fakes, evidence, f.fast_limits(call_timeout_s=10)))
        await started(fakes, "journey", 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()
        assert all(s.tools.closed for s in every_seen(fakes))
        before = counts(fakes)
        await asyncio.sleep(0.1)
        assert counts(fakes) == before  # issue 2 got a reply on cancel, but nothing new started

    f.run(scenario())


def test_a_repeated_cancellation_still_ends_in_a_bounded_time_with_the_handles() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        evidence, service, fakes, req = setup(journey=[f.swallow_cancel(release), f.swallow_cancel(release)])
        task = asyncio.get_running_loop().create_task(
            run_workflow(req, service, fakes, evidence, f.fast_limits(call_timeout_s=10)))
        await started(fakes, "journey", 2)
        began = time.monotonic()
        task.cancel()
        await asyncio.sleep(0.01)
        task.cancel()  # again, during the shutdown
        with pytest.raises(WorkflowAborted) as caught:
            await task
        assert time.monotonic() - began < 1
        assert len(caught.value.unterminated) == 2
        release.set()
        await asyncio.gather(*caught.value.unterminated, return_exceptions=True)

    f.run(scenario())


# --- Two pipelines unresponsive at once ---


def test_two_unresponsive_pipelines_leave_no_unretrieved_exception() -> None:
    import gc

    async def scenario() -> None:
        loop_messages: list[str] = []
        asyncio.get_running_loop().set_exception_handler(lambda loop, ctx: loop_messages.append(ctx["message"]))
        release = asyncio.Event()
        # Both journeys succeed (reported 0.10 each); both root-cause calls then ignore cancellation.
        evidence, service, fakes, req = setup(root_cause=[f.swallow_cancel(release), f.swallow_cancel(release)])
        with pytest.raises(WorkflowAborted) as caught:
            await run_workflow(req, service, fakes, evidence, f.fast_limits())
        aborted = caught.value
        result = aborted.result
        assert sorted(t.get_name() for t in aborted.unterminated) == ["root_cause-ISS-001-4", "root_cause-ISS-002-5"]
        unresponsive = [(x.stage, x.issue_id) for x in result.failures if x.code == "agent_unresponsive"]
        assert unresponsive == [("root_cause", "ISS-001"), ("root_cause", "ISS-002")]  # both recorded
        assert all(i.journeys and i.status == "partial" for i in result.issues)  # both partial outputs kept
        assert result.cost.reported_usd == D("0.30") and result.cost.estimated_unreported_usd == D("1.00")
        before = counts(fakes)
        await asyncio.sleep(0.3)
        assert counts(fakes) == before and before["recommendation"] == 0

        release.set()
        await asyncio.gather(*aborted.unterminated, return_exceptions=True)
        del aborted, result
        caught = None  # type: ignore[assignment]
        gc.collect()
        await asyncio.sleep(0.01)
        gc.collect()
        assert loop_messages == []  # no "Task exception was never retrieved"

    f.run(scenario())
