"""The M4c workflow: plain, typed, async Python around four injected agents.

1. Bind the request to the loaded evidence and check the caller's metric IDs (before any call).
2. Agent 1 (detection) sees every cluster and metric ID in the view.
3. Issues are derived (D5), admitted (37-call budget) and run as pipelines, at most two at a
   time: Agent 2 (journey) -> Agent 3 (root cause) -> Agent 4 (recommendation).
4. Every reply is validated before anything else sees it.
5. The result is always for human review. Recommendations are only ever "proposed".

Stop conditions (O2): an unknown cost, the reported-cost ceiling, an exhausted cost budget and
the run deadline stop NEW calls only. Calls already running finish within their own timeouts;
their costs are accounted for and their validated outputs kept. An agent that survives the
cancellation grace aborts the workflow at once (WorkflowAborted), taking precedence over O2.

Costs are synthetic in M4c. No model is called here: agents are whatever the caller injects,
and in M4c they are test fakes. Consolidation of the result belongs to a later phase.

Metering (M4d). metering="synthetic" (the default) is the M4c behaviour, unchanged.
metering="not_metered" is a run of stored, precomputed outputs: no cost exists in this program,
so every amount is null (never zero), there is no cost admission, and a reply that reports a
cost is refused. Two outcomes exist for stored-output agents:
- pending (AgentCallError "pending"): the output does not exist yet. Recorded as
  output_pending; never retried, never corrected, not a failure. The pipeline stops with an
  output_pending gap, other pipelines continue, and the result is "incomplete". In a synthetic
  run, pending is an ordinary agent error.
- integrity (AgentCallError "integrity"): the stored output, its task or its evidence does not
  match the run. Never retried or corrected; no new call starts, and the result is "failed".
  Validated results already produced are kept.
"""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from backend.analysis.access import AccessError, EvidenceAccess
from backend.analysis.hashing import pack_hash
from backend.analysis.models import Cluster, EvidencePack, Metric
from backend.orchestration.agents import AgentCallError, AgentReply, AgentSet
from backend.orchestration.budget import CallBudget, CostLedger, IssueBudget, UnmeteredLedger
from backend.orchestration.contracts import (
    ALWAYS_LIMITATIONS,
    AgentTask,
    CallRecord,
    CauseOutput,
    CauseTask,
    DerivedIssue,
    DetectionOutput,
    DetectionTask,
    Dismissal,
    Failure,
    FailureCode,
    Gap,
    GapCode,
    IssueResult,
    JourneyOutput,
    JourneyTask,
    LimitationCode,
    Limits,
    PendingCall,
    ProposedRecommendation,
    RecommendationOutput,
    RecommendationTask,
    Role,
    RunRequest,
    ValidatedHypothesis,
    ValidatedJourney,
    WorkflowResult,
)
from backend.orchestration.selection import Selection, derive_issue, journey_limitations, select_sessions
from backend.orchestration.supervisor import AgentUnresponsive, TaskSupervisor, WorkflowAborted
from backend.orchestration.tools import BindingError, BoundRun, EvidenceTools, Served, ServedLedger, ToolError, bind_run
from backend.orchestration.validation import (
    CallContext,
    OutputRejected,
    validate_causes,
    validate_detection,
    validate_journey,
    validate_recommendations,
)

EVIDENCE_SESSION = r"EV:(SES-[A-Z0-9]{6,32}):[0-9]{6,9}"
# The Agent 1 task contract's own bound on metric IDs (contracts.py). Not a separate choice:
# a view with more metrics is refused loudly here rather than failing later or being cut.
# Every pack today holds exactly 41 per view (build_metrics emits a fixed catalogue).
MAX_METRIC_IDS: int = next(m.max_length for m in DetectionTask.model_fields["metric_ids"].metadata
                           if getattr(m, "max_length", None) is not None)  # fmt: skip
PAGE_LIMIT = 100
ERROR_CODES: dict[str, FailureCode] = {
    "transient": "transient_error", "refusal": "refusal", "error": "agent_error",
    "pending": "agent_error",  # only reached in a synthetic run, where pending is an ordinary agent error
    "integrity": "integrity_error",
}  # fmt: skip
HALT_FAILURE: dict[str, FailureCode] = {
    "cost_unknown": "cost_unknown", "cost_budget_exhausted": "cost_budget_exhausted", "run_deadline": "run_deadline",
}  # fmt: skip
VALIDATORS: dict[str, Any] = {
    "detection": validate_detection, "journey": validate_journey,
    "root_cause": validate_causes, "recommendation": validate_recommendations,
}  # fmt: skip
STAGES: tuple[Role, ...] = ("journey", "root_cause", "recommendation")
METERING = ("synthetic", "not_metered")


async def run_workflow(request: RunRequest, access: EvidenceAccess, agents: AgentSet, pack: EvidencePack,
                       limits: Limits | None = None, metering: str = "synthetic") -> WorkflowResult:  # fmt: skip
    """Run the four agents over one bound run and view.

    pack is the trusted caller's EvidencePack, the one access was built from. It is used only
    here, to read the view's complete metric ID list; no agent ever receives it.

    Raises BindingError before any agent call if the request, pack, view or metric list does
    not match, and WorkflowAborted if an agent cannot be stopped. There is deliberately no
    synchronous entry point in M4c."""
    limits = Limits() if limits is None else limits
    if not isinstance(limits, Limits):
        raise TypeError("limits must be a Limits")
    if not isinstance(agents, AgentSet):
        raise TypeError("agents must be an AgentSet")
    if metering not in METERING:
        raise ValueError("metering must be synthetic or not_metered")
    bound = bind_run(request, access)
    metric_ids = view_metric_ids(bound, pack)
    workflow = _Workflow(bound, agents, limits, metric_ids, min(request.max_issues, limits.max_issues), metering)
    return await workflow.execute()


def view_metric_ids(bound: BoundRun, pack: EvidencePack) -> tuple[str, ...]:
    """The bound view's complete metric ID list, taken from a pack proven to be the bound one.

    Complete by construction: every metric of the view, never filtered or truncated. Refused
    (before any agent call) when the pack is not the one bound (pack_mismatch), or when its
    view is missing, repeats a metric ID, holds a metric the access service does not serve, or
    holds more IDs than the Agent 1 task contract accepts (invalid_request).
    """
    if not isinstance(pack, EvidencePack):
        raise BindingError("invalid_request")
    recomputed = pack_hash(pack.model_dump())  # the content itself, not just its stated hash
    if not recomputed == pack.pack_sha256 == bound.pack_sha256:
        raise BindingError("pack_mismatch")
    views = [v for v in pack.views if v.view == bound.view]
    if len(views) != 1:
        raise BindingError("invalid_request")
    metric_ids = [m.metric_id for m in views[0].metrics]
    if len(metric_ids) != len(set(metric_ids)) or len(metric_ids) > MAX_METRIC_IDS:
        raise BindingError("invalid_request")  # refused, never deduplicated or cut short
    for metric_id in metric_ids:  # the pack and the access service must agree on every metric
        try:
            bound.access.get_metric({"run_id": bound.run_id, "view": bound.view, "metric_id": metric_id})
        except AccessError:
            raise BindingError("invalid_request") from None
    return tuple(sorted(metric_ids))


def _error_code(error: BaseException | None) -> FailureCode:
    if isinstance(error, AgentCallError):
        return ERROR_CODES[error.kind]
    if isinstance(error, ToolError) and error.code == "tool_limit":
        return "tool_limit"
    return "agent_error"


@dataclass(frozen=True)
class _Ok:
    output: Any


@dataclass(frozen=True)
class _Failed:
    code: FailureCode


@dataclass(frozen=True)
class _Stopped:
    code: GapCode


@dataclass(frozen=True)
class _Pending:
    """The stored output for this call does not exist yet (not-metered runs only)."""


@dataclass
class _Issue:
    number: int  # 1-based, in Agent 1's order
    issue: DerivedIssue
    budget: IssueBudget
    metric_ids: list[str]
    selection: Selection | None = None
    journeys: list[ValidatedJourney] = field(default_factory=list)
    hypotheses: list[ValidatedHypothesis] = field(default_factory=list)
    recommendations: list[ProposedRecommendation] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)

    def result(self) -> IssueResult:
        status = "complete" if self.recommendations else ("partial" if self.journeys else "not_run")
        return IssueResult(issue=self.issue, status=status, journeys=self.journeys, hypotheses=self.hypotheses,
                           recommendations=self.recommendations, gaps=self.gaps)  # fmt: skip


class _Workflow:
    def __init__(self, bound: BoundRun, agents: AgentSet, limits: Limits, metric_ids: tuple[str, ...],
                 max_issues: int, metering: str = "synthetic") -> None:  # fmt: skip
        self.bound = bound
        self.access = bound.access
        self.agents = agents
        self.limits = limits
        self.metric_ids = metric_ids
        self.max_issues = max_issues
        self.budget = CallBudget(limits.max_calls)
        self.metered = metering == "synthetic"
        self.cost: CostLedger | UnmeteredLedger = CostLedger(limits) if self.metered else UnmeteredLedger()
        self.pending: list[PendingCall] = []
        self.detection_pending = False
        self.integrity_failed = False
        self.supervisor = TaskSupervisor(limits.cancel_grace_s)
        self.calls: list[CallRecord] = []
        self.failures: list[Failure] = []
        self.started = 0
        self.stop: GapCode | None = None  # the first stop condition; later ones are noted as failures only
        self.noted: set[str] = set()
        self.open_tools: set[EvidenceTools] = set()  # facades of calls not yet finished or given up
        self.deadline = 0.0
        self.detection_ok = False
        self.dismissed: list[Dismissal] = []
        self.issues: list[_Issue] = []
        self.left_out: list[DerivedIssue] = []
        self.facts = self.access.session_facts(bound.run_id, bound.view)
        self.clusters = self._all_clusters()

    # --- Reading stored facts (trusted code only; never handed to an agent) ---

    def _request(self, **fields: Any) -> dict[str, Any]:
        return {"run_id": self.bound.run_id, "view": self.bound.view, **fields}

    def _all_clusters(self) -> dict[str, Cluster]:
        clusters: dict[str, Cluster] = {}
        offset: int | None = 0
        while offset is not None:
            page = self.access.get_signal_clusters(self._request(offset=offset, limit=PAGE_LIMIT))
            clusters |= {e.cluster.cluster_id: e.cluster for e in page.clusters}
            offset = page.page.next_offset
        return clusters

    def _metrics(self, metric_ids: frozenset[str]) -> dict[str, Metric]:
        found = {}
        for metric_id in sorted(metric_ids):
            try:
                found[metric_id] = self.access.get_metric(self._request(metric_id=metric_id)).metric
            except AccessError:
                continue  # the validator then refuses any reference to it
        return found

    def _evidence_types(self, evidence_ids: frozenset[str]) -> dict[str, str]:
        sessions = sorted({m.group(1) for i in evidence_ids if (m := re.fullmatch(EVIDENCE_SESSION, i))})
        types: dict[str, str] = {}
        for session_id in sessions:
            offset: int | None = 0
            while offset is not None:
                try:
                    page = self.access.get_session_timeline(
                        self._request(session_id=session_id, offset=offset, limit=PAGE_LIMIT))
                except AccessError:
                    break
                types |= {r.evidence_id: r.type for r in page.records if r.evidence_id in evidence_ids}
                offset = page.page.next_offset
        return types

    def _context(self, role: Role, served: Served) -> CallContext:
        return CallContext(
            run_id=self.bound.run_id, served=served, metrics=self._metrics(served.metric_ids),
            clusters=self.clusters if role == "detection" else {},
            evidence_types=self._evidence_types(served.evidence_ids) if role == "root_cause" else {},
            max_reply_bytes=self.limits.max_reply_bytes,
        )  # fmt: skip

    # --- The run ---

    async def execute(self) -> WorkflowResult:
        self.deadline = asyncio.get_running_loop().time() + self.limits.run_deadline_s
        try:
            detection = await self._detect()
            if detection is not None:
                await self._run_issues(detection)
        except AgentUnresponsive:
            unterminated = await self._shut_down()
            raise WorkflowAborted(self._result(aborted=True, unterminated=len(unterminated)), unterminated) from None
        except asyncio.CancelledError as cancelled:  # the caller cancelled the workflow
            unterminated = await self._shut_down()
            if not unterminated:
                raise  # everything stopped within the grace: ordinary cancellation
            aborted = WorkflowAborted(self._result(aborted=True, unterminated=len(unterminated)), unterminated)
            aborted.add_note("the caller cancelled the workflow; some tasks ignored cancellation")
            raise aborted from cancelled  # __cause__ keeps the caller's cancellation
        except BaseException:
            await self._shut_down()  # never leave children behind on an unexpected error
            raise
        alive = self.supervisor.alive()
        if alive:  # cannot happen when every pipeline has finished; checked so it can never pass silently
            unterminated = await self._shut_down()
            self.failures.append(Failure(stage="workflow", code="agent_unresponsive"))
            raise WorkflowAborted(self._result(aborted=True, unterminated=len(unterminated)), unterminated)
        return self._result(aborted=False)

    async def _shut_down(self) -> tuple["asyncio.Task[Any]", ...]:
        """Stop the workflow's children, in a bounded time, and return the tasks still alive.

        1. No new agent call may start (admission sees the stop).
        2. Every open facade is closed, from this code, before anything is cancelled: a task
           that ignores cancellation keeps running, but cannot read evidence any more.
        3. Every owned task is cancelled; the wait lasts at most one grace period, even if the
           caller cancels again meanwhile.
        4. The outcome of every finished task is retrieved, so no failure goes unobserved.
        """
        if self.stop is None:
            self.stop = "workflow_stopped"
        self._revoke_all_tools()
        loop = asyncio.get_running_loop()
        alive = self.supervisor.alive()
        for task in alive:
            task.cancel()
        until = loop.time() + self.limits.cancel_grace_s
        while alive and (left := until - loop.time()) > 0:
            try:
                await asyncio.wait(alive, timeout=left)
            except asyncio.CancelledError:
                pass  # a repeated cancellation: keep the bounded wait, the first one is being handled
            alive = self.supervisor.alive()
        for task in self.supervisor.tasks:
            if task.done() and not task.cancelled():
                task.exception()  # marks it retrieved
        return self.supervisor.alive()

    def _revoke_all_tools(self) -> None:
        """Close every open facade at once, from the workflow's own code. This does not depend on
        any agent (or pipeline) task running its finally blocks: a task that ignores cancellation
        keeps its handle, but its facade refuses every later tool call with tools_closed."""
        for tools in list(self.open_tools):
            tools.close()
        self.open_tools.clear()

    async def _detect(self) -> DetectionOutput | None:
        task = DetectionTask(run_id=self.bound.run_id, cluster_ids=list(self.clusters),
                             metric_ids=list(self.metric_ids), max_issues=self.max_issues)  # fmt: skip
        outcome = await self._invoke("detection", task, None)
        if isinstance(outcome, _Pending):
            self.detection_pending = True
            return None
        if not isinstance(outcome, _Ok):
            return None
        self.detection_ok = True
        return outcome.output  # type: ignore[no-any-return]

    async def _run_issues(self, detection: DetectionOutput) -> None:
        self.dismissed = list(detection.dismissed)
        claims = {c.claim_id: c for c in detection.claims}
        derived = [derive_issue(f"ISS-{n:03d}", d, self.clusters, self.facts)
                   for n, d in enumerate(detection.issues, start=1)]  # fmt: skip
        budgets = self.budget.admit(len(derived))
        self.left_out = derived[len(budgets):]
        for n, (issue, budget) in enumerate(zip(derived, budgets, strict=False), start=1):
            refs = sorted({m for cid in detection.issues[n - 1].claim_ids for m in claims[cid].metric_refs})
            self.issues.append(_Issue(n, issue, budget, refs))
        gate = asyncio.Semaphore(self.limits.max_parallel)
        pipelines = [self.supervisor.spawn(self._pipeline(state, gate), f"pipeline-{state.issue.issue_id}")
                     for state in self.issues]  # fmt: skip
        pending = set(pipelines)
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_EXCEPTION)
            # Retrieve every finished pipeline's outcome (each failed call is already recorded),
            # then raise the first failure in issue order, so the outcome does not depend on timing.
            failed = [task for task in pipelines if task in done and not task.cancelled()
                      and task.exception() is not None]  # fmt: skip
            if failed:
                raise failed[0].exception()  # type: ignore[misc]

    async def _pipeline(self, state: _Issue, gate: asyncio.Semaphore) -> None:
        async with gate:
            issue = state.issue
            state.selection = selection = select_sessions(issue.cluster_ids, self.clusters, self.facts)
            if not selection.has_primary:
                self._skip(state, "journey", "no_valid_struggling_sessions")
                return
            journey_task = JourneyTask(issue=issue, primary_session_ids=list(selection.primary),
                                       supplementary_incomplete_session_ids=list(selection.supplementary),
                                       contrast_session_ids=list(selection.contrast),
                                       limitations=journey_limitations(selection))  # fmt: skip
            outcome = await self._invoke("journey", journey_task, state)
            if not isinstance(outcome, _Ok):
                self._skip(state, "journey", self._gap(outcome))
                return
            journey_output: JourneyOutput = outcome.output
            base = (state.number - 1) * 9
            state.journeys = [ValidatedJourney(journey_id=f"JRN-{base + k:03d}", journey=j)
                              for k, j in enumerate(journey_output.journeys, start=1)]  # fmt: skip
            metric_ids = self._grow(state, journey_output.claims)

            cause_task = CauseTask(issue=issue, journeys=state.journeys, metric_ids=metric_ids,
                                   component=issue.component)  # fmt: skip
            outcome = await self._invoke("root_cause", cause_task, state)
            if not isinstance(outcome, _Ok):
                self._skip(state, "root_cause", self._gap(outcome))
                return
            cause_output: CauseOutput = outcome.output
            base = (state.number - 1) * 4
            state.hypotheses = [ValidatedHypothesis(hypothesis_id=f"HYP-{base + k:03d}", component=issue.component,
                                                    hypothesis=h)
                                for k, h in enumerate(cause_output.hypotheses, start=1)]  # fmt: skip
            metric_ids = self._grow(state, cause_output.claims)

            recommendation_task = RecommendationTask(issue=issue, journeys=state.journeys, hypotheses=state.hypotheses,
                                                     metric_ids=metric_ids)  # fmt: skip
            outcome = await self._invoke("recommendation", recommendation_task, state)
            if not isinstance(outcome, _Ok):
                self._skip(state, "recommendation", self._gap(outcome))
                return
            recommendation_output: RecommendationOutput = outcome.output
            base = (state.number - 1) * 5
            state.recommendations = [ProposedRecommendation(recommendation_id=f"REC-{base + k:03d}", recommendation=r)
                                     for k, r in enumerate(recommendation_output.recommendations, start=1)]  # fmt: skip

    def _grow(self, state: _Issue, claims: Sequence[Any]) -> list[str]:
        state.metric_ids = sorted(set(state.metric_ids) | {m for c in claims for m in c.metric_refs})
        return state.metric_ids[:50]

    @staticmethod
    def _gap(outcome: Any) -> GapCode:
        if isinstance(outcome, _Pending):
            return "output_pending"
        if isinstance(outcome, _Stopped):
            return outcome.code
        if outcome.code == "integrity_error":
            return "integrity_failure"
        return "call_budget_exhausted" if outcome.code == "call_budget_exhausted" else "agent_failed"

    @staticmethod
    def _skip(state: _Issue, stage: Role, code: GapCode) -> None:
        state.gaps.append(Gap(stage=stage, code=code))
        later = STAGES[STAGES.index(stage) + 1:]
        after: GapCode = "upstream_pending" if code == "output_pending" else "upstream_failed"
        state.gaps += [Gap(stage=s, code=after) for s in later]

    # --- One agent step: admission, slots, the call, cost, validation, correction and retries ---

    def _halt(self, code: GapCode, failure: FailureCode | None = None) -> None:
        """Stop new calls. Each workflow-level failure code is recorded once."""
        if self.stop is None:
            self.stop = code
        failure = failure or HALT_FAILURE[code]
        if failure not in self.noted:
            self.noted.add(failure)
            self.failures.append(Failure(stage="workflow", code=failure))

    def _admission(self) -> GapCode | None:
        if self.stop is not None:
            return self.stop
        if asyncio.get_running_loop().time() >= self.deadline:
            self._halt("run_deadline")
        elif not self.cost.may_start():
            self._halt("cost_unknown" if self.cost.unknown else "cost_budget_exhausted")
        return self.stop

    def _record(self, index: int, role: Role, state: _Issue | None, kind: str, outcome: str,
                cost: Decimal | None, reserve: Decimal | None) -> None:  # fmt: skip
        cost_kind, amount = self.cost.record(cost, reserve)
        self.calls.append(CallRecord(call_index=index, role=role, issue_id=state.issue.issue_id if state else None,
                                     attempt_kind=kind, outcome=outcome, cost_kind=cost_kind,  # type: ignore[arg-type]
                                     cost_usd=amount, reserve_usd=reserve))  # fmt: skip
        if cost_kind == "estimated":
            self._halt("cost_unknown")  # O1/O8: actual spend is unknown, so no further call starts
        if self.cost.ceiling_exceeded:
            self._halt("cost_budget_exhausted", "cost_ceiling_exceeded")  # the result will be failed

    def _scope(self, role: Role, task: AgentTask) -> frozenset[str] | None:
        if isinstance(task, JourneyTask | CauseTask):
            return task.session_ids
        return None

    async def _invoke(self, role: Role, task: AgentTask, state: _Issue | None) -> _Ok | _Failed | _Stopped | _Pending:
        kind = "normal"
        correction: tuple[str, ...] | None = None
        corrected = False
        retries = 0
        attempt = 0
        last: FailureCode = "agent_error"
        while True:
            stopped = self._admission()
            if stopped is not None:
                return _Stopped(stopped)
            if state is None:
                if not self.budget.take_detection():
                    return _Failed("call_budget_exhausted" if kind == "normal" else last)
            elif kind == "normal":
                state.budget.take_normal()
            elif not state.budget.take_spare():
                return _Failed(last)  # this issue has no spare slot left
            attempt += 1
            self.started += 1
            index = self.started
            reserve = self.cost.reserve()
            ledger = ServedLedger()
            ledger.add_task(task)
            tools = EvidenceTools(self.bound, role, ledger, allowed_sessions=self._scope(role, task),
                                  max_tool_calls=self.limits.max_tool_calls_per_call)  # fmt: skip
            self.open_tools.add(tools)
            agent = self.agents.for_role(role)
            name = f"{role}-{state.issue.issue_id if state else 'run'}-{index}"
            try:
                outcome = await self.supervisor.run_call(agent.run(task, tools, correction), self.limits.call_timeout_s,
                                                         name)  # type: ignore[arg-type]  # fmt: skip
            except AgentUnresponsive:
                self._record(index, role, state, kind, "agent_unresponsive", None, reserve)
                self._fail(role, state, "agent_unresponsive", attempt)
                raise
            except asyncio.CancelledError:
                self._record(index, role, state, kind, "upstream_failed", None, reserve)  # cancelled by the workflow
                raise
            finally:
                tools.close()  # the facade never outlives its call
                self.open_tools.discard(tools)

            if outcome.kind == "timeout":
                self._record(index, role, state, kind, "timeout", None, reserve)
                self._fail(role, state, "timeout", attempt)
                return _Failed("timeout")  # never retried
            if outcome.kind == "raised":
                error = outcome.error
                cost = error.cost_usd if isinstance(error, AgentCallError) else None
                special = error.kind if isinstance(error, AgentCallError) else None
                if not self.metered and cost is not None:  # no cost exists in a not-metered run
                    self._record(index, role, state, kind, "agent_error", None, reserve)
                    self._fail(role, state, "agent_error", attempt)
                    return _Failed("agent_error")
                if special == "pending" and not self.metered:  # handled before any retry or correction
                    self._record(index, role, state, kind, "output_pending", None, reserve)
                    self.pending.append(PendingCall(role=role, issue_id=state.issue.issue_id if state else None,
                                                    attempt_kind=kind, ref=error.ref))  # type: ignore[arg-type,union-attr]  # fmt: skip
                    return _Pending()
                if special == "integrity":  # never retried or corrected; no new call starts; the run fails
                    self.integrity_failed = True
                    if self.stop is None:
                        self.stop = "integrity_failure"
                    self._record(index, role, state, kind, "integrity_error", cost, reserve)
                    self._fail(role, state, "integrity_error", attempt, ref=error.ref)  # type: ignore[union-attr]
                    return _Failed("integrity_error")
                code = _error_code(error)
                self._record(index, role, state, kind, code, cost, reserve)
                self._fail(role, state, code, attempt)
                last = code
                if code == "transient_error" and cost is not None and retries < self.limits.max_transient_retries:
                    retries += 1
                    kind = "retry"
                    continue
                return _Failed(code)
            reply = outcome.value
            if not isinstance(reply, AgentReply):
                self._record(index, role, state, kind, "agent_error", None, reserve)
                self._fail(role, state, "agent_error", attempt)
                return _Failed("agent_error")
            if not self.metered and reply.cost_usd is not None:  # a stored output never carries a cost
                self._record(index, role, state, kind, "agent_error", None, reserve)
                self._fail(role, state, "agent_error", attempt)
                return _Failed("agent_error")
            if reply.refused:
                self._record(index, role, state, kind, "refusal", reply.cost_usd, reserve)
                self._fail(role, state, "refusal", attempt)
                return _Failed("refusal")
            try:
                parsed = VALIDATORS[role](reply.output, task, self._context(role, ledger.snapshot()))
            except OutputRejected as rejection:
                code = rejection.codes[0]
                self._record(index, role, state, kind, code, reply.cost_usd, reserve)
                self._fail(role, state, code, attempt)  # type: ignore[arg-type]
                last = code  # type: ignore[assignment]
                if corrected:
                    return _Failed(last)
                corrected = True
                correction = rejection.codes  # type: ignore[assignment]
                kind = "correction"
                retries = 0  # the correction call has its own transient-error retries
                continue
            self._record(index, role, state, kind, "valid", reply.cost_usd, reserve)
            return _Ok(parsed)

    def _fail(self, role: Role, state: _Issue | None, code: FailureCode, attempt: int, ref: str | None = None) -> None:
        self.failures.append(Failure(stage=role, issue_id=state.issue.issue_id if state else None, code=code,
                                     attempt=attempt, ref=ref))  # fmt: skip

    # --- The result (consolidation proper is a later phase) ---

    def _result(self, *, aborted: bool, unterminated: int = 0) -> WorkflowResult:
        detection_failed = not self.detection_ok and not self.detection_pending
        failed = aborted or detection_failed or self.cost.ceiling_exceeded or self.integrity_failed
        status = "failed" if failed else ("incomplete" if self.pending else "awaiting_review")
        limitations: list[LimitationCode] = list(ALWAYS_LIMITATIONS)
        if any(s.selection and s.selection.supplementary for s in self.issues):
            limitations.append("incomplete_supplementary")
        if any(s.selection and s.selection.has_primary for s in self.issues):
            limitations.append("unmatched_contrasts")
        if any(s.recommendations for s in self.issues):
            limitations.append("uncalibrated_scores")
        if not self.metered:
            limitations.append("precomputed_outputs")
        issues = [self._issue_result(s, aborted) for s in self.issues]  # issue order, not finishing order
        stage_order = {"binding": 0, "detection": 1, "journey": 2, "root_cause": 3, "recommendation": 4, "workflow": 5}
        failures = sorted(self.failures, key=lambda f: (f.issue_id or "", stage_order[f.stage], f.attempt, f.code))
        return WorkflowResult(
            status=status, run_id=self.bound.run_id,
            pack_sha256=self.bound.pack_sha256, view=self.bound.view, issues=issues, dismissed=self.dismissed,
            left_out=self.left_out, failures=failures[:100], calls=sorted(self.calls, key=lambda c: c.call_index),
            pending=self.pending, cost=self.cost.report(), limitations=limitations, unterminated_tasks=unterminated,
        )  # fmt: skip

    def _issue_result(self, state: _Issue, aborted: bool) -> IssueResult:
        """A pipeline that ended without a gap or recommendations was cut off by an abort."""
        result = state.result()
        if result.gaps or result.recommendations:
            return result
        done = len([x for x in (state.journeys, state.hypotheses) if x])
        stage = STAGES[done]
        code: GapCode = "workflow_stopped" if aborted else (self.stop or "workflow_stopped")
        gaps = [Gap(stage=stage, code=code), *(Gap(stage=s, code="upstream_failed") for s in STAGES[done + 1:])]
        return result.model_copy(update={"gaps": gaps})
