"""Fake agents and helpers for the M4c workflow tests. No model, SDK, network or API key.

A FakeAgent follows a script, one step per call; when the script runs out it gives a valid
reply built from what its task and tools actually served it. Costs are synthetic Decimals.

Steps:
  VALID                 a valid reply at the agent's cost
  an AgentReply         returned as is
  an exception          raised (AgentCallError for transient, refusal and error)
  an async callable     awaited as (agent, task, tools, correction) -> AgentReply
Helpers build the common async steps: hang(), swallow_cancel(), wait_for(), valid_after().
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from backend.analysis.access import EvidenceAccess
from backend.analysis.models import EvidencePack
from backend.orchestration.agents import AgentReply, AgentSet
from backend.orchestration.contracts import (
    AgentTask,
    CauseTask,
    DetectionTask,
    JourneyTask,
    Limits,
    RecommendationTask,
    Role,
    RunRequest,
)
from backend.orchestration.tools import EvidenceTools
from tests.test_analysis_access import make_pack

RUN = "RUN-ACCESS"
VIEW = "all_observed"
COST = Decimal("0.10")
VALID = "valid"
Step = Any


# --- Valid outputs, built only from what one call was served ---


def _claim(n: int, text: str, evidence: list[str] | None = None, metrics: list[str] | None = None) -> dict[str, Any]:
    return {"claim_id": f"C{n}", "text": text, "evidence_ids": evidence or [], "metric_refs": metrics or []}


def detection_output(task: DetectionTask, tools: EvidenceTools) -> dict[str, Any]:
    issues, dismissed, claims = [], [], []
    for n, cluster_id in enumerate(task.cluster_ids, start=1):
        if len(issues) >= task.max_issues:
            dismissed.append({"cluster_id": cluster_id, "reason": "Not selected for review."})
            continue
        entry = tools.get_signal_clusters(cluster_id=cluster_id).clusters[0]
        claims.append(_claim(n, "Rule hits are stored for this cluster.", evidence=entry.evidence_ids[:1]))
        issues.append({"title": "Repeated interaction on the page", "cluster_ids": [cluster_id],
                       "page_id": entry.cluster.page_id, "why_flagged": "Stored rule hits were recorded.",
                       "claim_ids": [f"C{n}"]})  # fmt: skip
    if not claims:
        claims.append(_claim(1, "No cluster was selected.", metrics=task.metric_ids[:1]))
    return {"schema_version": "1.0", "run_id": tools_run(tools), "claims": claims, "issues": issues,
            "dismissed": dismissed}  # fmt: skip


def journey_output(task: JourneyTask, tools: EvidenceTools) -> dict[str, Any]:
    journeys, claims = [], []
    samples = [(s, "primary") for s in task.primary_session_ids]
    samples += [(s, "supplementary_incomplete") for s in task.supplementary_incomplete_session_ids]
    for n, (session_id, sample) in enumerate(samples, start=1):
        evidence = [r.evidence_id for r in tools.get_session_timeline(session_id).records][:2]
        claims.append(_claim(n, "The session shows repeated clicks.", evidence=evidence[:1]))
        journeys.append({"session_id": session_id, "sample": sample, "inferred_goal": "Open a statement",
                         "goal_certainty": "low", "visible_outcome": "unknown",
                         "steps": [{"evidence_ids": [e], "label": "Recorded step"} for e in evidence],
                         "claim_ids": [f"C{n}"]})  # fmt: skip
    shared = len(samples) + 1
    claims.append(_claim(shared, "Primary sessions share repeated clicks.", evidence=claims[0]["evidence_ids"]))
    return {"schema_version": "1.0", "run_id": tools_run(tools), "claims": claims, "journeys": journeys,
            "shared_pattern": "Repeated clicks before moving on.", "counterexamples": list(task.contrast_session_ids),
            "claim_ids": [f"C{shared}"]}  # fmt: skip


def cause_output(task: CauseTask, tools: EvidenceTools) -> dict[str, Any]:
    evidence = [i for j in task.journeys for s in j.journey.steps for i in s.evidence_ids][:1]
    hypotheses, claims = [], []
    for n, (category, statement) in enumerate(
        [("control_response", "Clicks may not change the view."), ("unknown", "The page may look unchanged.")],
        start=1,
    ):
        claims.append(_claim(n, "A click is recorded in the journey.", evidence=evidence))
        hypotheses.append({"cause_category": category, "statement": statement, "status": "hypothesis",
                           "confidence": "low", "supporting_evidence": evidence,
                           "would_disprove": "A visible response after each click.", "claim_ids": [f"C{n}"]})  # fmt: skip
    return {"schema_version": "1.0", "run_id": tools_run(tools), "claims": claims, "hypotheses": hypotheses}


def recommendation_output(task: RecommendationTask, tools: EvidenceTools) -> dict[str, Any]:
    target = task.hypotheses[0]
    evidence = target.hypothesis.supporting_evidence[:1]
    recommendation = {"title": "Show a loading state", "problem": "Clicks may look ignored.",
                      "change": "Show progress after each click.", "depends_on_hypothesis": target.hypothesis_id,
                      "hypothesis_status": target.hypothesis.status, "impact_level": 3, "effort_level": 2,
                      "risks": ["Adds visual noise."], "success_measure": "Fewer repeated clicks.",
                      "test_plan": "Run a moderated usability session.", "claim_ids": ["C1"]}  # fmt: skip
    return {"schema_version": "1.0", "run_id": tools_run(tools),
            "claims": [_claim(1, "The hypothesis rests on a recorded click.", evidence=evidence)],
            "recommendations": [recommendation]}  # fmt: skip


BUILDERS: dict[str, Callable[[Any, EvidenceTools], dict[str, Any]]] = {
    "detection": detection_output, "journey": journey_output,
    "root_cause": cause_output, "recommendation": recommendation_output,
}  # fmt: skip


def tools_run(tools: EvidenceTools) -> str:
    return RUN  # the fakes never read private facade fields; the run is fixed for the test pack


# --- The fake agent ---


@dataclass
class Seen:
    """What one call was handed: the task, the facade, correction codes, and the facade state after."""

    task: AgentTask
    tools: EvidenceTools
    correction: tuple[str, ...] | None
    closed_during_call: bool = False


class FakeAgent:
    def __init__(self, role: Role, script: list[Step] | None = None, cost: Decimal | None = COST) -> None:
        self.role = role
        self.script = list(script or [])
        self.cost = cost
        self.seen: list[Seen] = []
        self.finished = 0

    async def run(self, task: AgentTask, tools: EvidenceTools, correction_codes: Any) -> AgentReply:
        seen = Seen(task, tools, correction_codes)
        self.seen.append(seen)
        step = self.script.pop(0) if self.script else VALID
        seen.closed_during_call = tools.closed
        await asyncio.sleep(0)  # a real await: every call yields to the event loop at least once
        reply = await self._do(step, task, tools, correction_codes)
        self.finished += 1
        return reply

    async def _do(self, step: Step, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        if step == VALID:
            return self.valid(task, tools)
        if isinstance(step, AgentReply):
            return step
        if isinstance(step, BaseException):
            raise step
        result: AgentReply = await step(self, task, tools, correction)
        return result

    def valid(self, task: AgentTask, tools: EvidenceTools, cost: Decimal | None = None) -> AgentReply:
        return AgentReply(output=BUILDERS[self.role](task, tools), cost_usd=self.cost if cost is None else cost)


def agents(**scripts: Any) -> AgentSet:
    """An AgentSet of four fakes. Pass role=[steps] or role=FakeAgent(...)."""
    made = {}
    for role in ("detection", "journey", "root_cause", "recommendation"):
        value = scripts.get(role)
        made[role] = value if isinstance(value, FakeAgent) else FakeAgent(role, value)  # type: ignore[arg-type]
    return AgentSet(**made)


# --- Async steps ---

AsyncStep = Callable[[FakeAgent, AgentTask, EvidenceTools, Any], Awaitable[AgentReply]]


def hang() -> AsyncStep:
    """Waits forever, but cooperates: cancellation ends it at once."""

    async def step(agent: FakeAgent, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    return step


def swallow_cancel(release: asyncio.Event, swallowed: list[int] | None = None) -> AsyncStep:
    """Ignores every cancellation until release is set: an unresponsive agent."""
    RELEASES.append(release)

    async def step(agent: FakeAgent, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        while not release.is_set():
            try:
                await release.wait()
            except asyncio.CancelledError:
                if swallowed is not None:
                    swallowed.append(1)
        return agent.valid(task, tools)

    return step


def wait_for(event: asyncio.Event, then: Step = VALID, started: asyncio.Event | None = None) -> AsyncStep:
    """Waits for event (cooperatively), then does the step `then`."""

    async def step(agent: FakeAgent, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        if started is not None:
            started.set()
        await event.wait()
        return await agent._do(then, task, tools, correction)

    return step


def valid_after(delay_s: float, cost: Decimal | None = None) -> AsyncStep:
    async def step(agent: FakeAgent, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        await asyncio.sleep(delay_s)
        return agent.valid(task, tools, cost)

    return step


def reply_with(cost: Decimal | None) -> AsyncStep:
    """A valid reply with this cost (None: no cost reported)."""

    async def step(agent: FakeAgent, task: AgentTask, tools: EvidenceTools, correction: Any) -> AgentReply:
        return AgentReply(output=BUILDERS[agent.role](task, tools), cost_usd=cost)

    return step


def invalid(cost: Decimal | None = COST) -> AgentReply:
    return AgentReply(output={"schema_version": "1.0"}, cost_usd=cost)  # fails the schema


# --- Evidence and running ---


def pack() -> EvidencePack:
    return make_pack()


def access(evidence: EvidencePack | None = None) -> EvidenceAccess:
    return EvidenceAccess(evidence or make_pack())


def request(service: EvidenceAccess, view: str = VIEW, **fields: Any) -> RunRequest:
    return RunRequest(run_id=RUN, pack_sha256=service.pack_sha256, view=view, **fields)  # type: ignore[arg-type]


def metric_ids(evidence: EvidencePack, view: str = VIEW) -> list[str]:
    """The view's metric IDs as stored in the pack (what Agent 1 must receive, complete)."""
    return [m.metric_id for v in evidence.views if v.view == view for m in v.metrics]


def fast_limits(**fields: Any) -> Limits:
    """Small real timeouts, so lifecycle tests take milliseconds."""
    return Limits(**({"call_timeout_s": 0.2, "cancel_grace_s": 0.05} | fields))


RELEASES: list[asyncio.Event] = []  # release events of swallow_cancel steps, set if a test fails


def run(coro: Coroutine[Any, Any, Any]) -> Any:
    """Run a coroutine and check that it left no task behind.

    If the coroutine fails, every swallow_cancel step is released first, so that asyncio.run
    can finish its cleanup instead of waiting forever on a task that ignores cancellation."""

    async def checked() -> Any:
        try:
            result = await coro
        except BaseException:
            for event in RELEASES:
                event.set()
            await asyncio.sleep(0.01)
            raise
        finally:
            RELEASES.clear()
        others = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        assert others == [], f"tasks left behind: {[t.get_name() for t in others]}"
        return result

    return asyncio.run(checked())
