"""Run binding, the per-call EvidenceTools facade and the served-reference ledger.

- bind_run checks a request against the loaded evidence before any agent can be called.
- EvidenceTools is built for one agent call. The run and view are fixed by the orchestrator;
  the agent cannot pass them. Each role gets only its tools (agent_specifications.md §8.2),
  Agents 2 and 3 only their task's sessions, and every call stops working after close().
- ServedLedger records what that one call was actually given: IDs from its task input and
  from successful tool results. A later validator accepts references only from this record.

Python cannot truly hide attributes: code holding a facade could reach its private fields.
In M4c every agent is a trusted test fake; real confinement needs the M4d tool boundary.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from backend.analysis.access import (
    AccessError,
    ClusterResponse,
    EvidenceAccess,
    MetricResponse,
    TimelineResponse,
)
from backend.orchestration.contracts import (
    AgentTask,
    CauseTask,
    DetectionTask,
    DerivedIssue,
    JourneyTask,
    RecommendationTask,
    Role,
    RunRequest,
    ValidatedHypothesis,
    ValidatedJourney,
)

ToolName = Literal["get_signal_clusters", "get_metric", "get_session_timeline"]

TOOLS_BY_ROLE: dict[str, frozenset[str]] = {
    "detection": frozenset({"get_signal_clusters", "get_metric", "get_session_timeline"}),
    "journey": frozenset({"get_metric", "get_session_timeline"}),
    "root_cause": frozenset({"get_metric", "get_session_timeline"}),
    "recommendation": frozenset({"get_metric"}),
}
SESSION_SCOPED_ROLES = frozenset({"journey", "root_cause"})  # D8: only their task's sessions

ToolErrorCode = Literal[
    "tools_closed", "tool_not_permitted", "tool_limit", "session_not_in_task", "invalid_request",
    "wrong_run", "unknown_cluster", "unknown_metric", "unknown_session", "invalid_offset", "invalid_pack",
]  # fmt: skip
_ACCESS_CODES = frozenset(
    {"invalid_request", "wrong_run", "unknown_cluster", "unknown_metric", "unknown_session", "invalid_offset", "invalid_pack"}
)


class BindingError(Exception):
    """The request does not match the loaded evidence. Raised before any agent is called."""

    def __init__(self, code: Literal["invalid_request", "wrong_run", "pack_mismatch"]) -> None:
        super().__init__(code)
        self.code = code


class ToolError(Exception):
    """A refused tool call, with a fixed code. The message never holds evidence."""

    def __init__(self, code: ToolErrorCode) -> None:
        super().__init__(code)
        self.code = code


# --- Binding ---


class BoundRun:
    """One request bound to the evidence it names. Trusted orchestrator object, never given to agents."""

    __slots__ = ("_access", "_run_id", "_pack_sha256", "_view")

    def __init__(self, access: EvidenceAccess, run_id: str, pack_sha256: str, view: str) -> None:
        self._access = access
        self._run_id = run_id
        self._pack_sha256 = pack_sha256
        self._view = view

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def pack_sha256(self) -> str:
        return self._pack_sha256

    @property
    def view(self) -> str:
        return self._view

    @property
    def access(self) -> EvidenceAccess:
        return self._access


def bind_run(request: RunRequest, access: EvidenceAccess) -> BoundRun:
    """Refuse a different run, pack or view before any agent call."""
    if not isinstance(request, RunRequest) or not isinstance(access, EvidenceAccess):
        raise BindingError("invalid_request")
    try:  # re-check: a model built with model_construct skips validation
        request = RunRequest.model_validate(request.model_dump())
    except ValueError:
        raise BindingError("invalid_request") from None
    if request.run_id != access.run_id:
        raise BindingError("wrong_run")
    if request.pack_sha256 != access.pack_sha256:
        raise BindingError("pack_mismatch")
    try:
        access.session_facts(request.run_id, request.view)  # the view must resolve in this pack
    except AccessError:
        raise BindingError("invalid_request") from None
    return BoundRun(access, request.run_id, request.pack_sha256, request.view)


# --- What one call was served ---


@dataclass(frozen=True)
class Served:
    evidence_ids: frozenset[str]
    metric_ids: frozenset[str]
    cluster_ids: frozenset[str]
    session_ids: frozenset[str]
    element_ids: frozenset[str]
    rule_ids: frozenset[str]
    issue_ids: frozenset[str]
    journey_ids: frozenset[str]
    hypothesis_ids: frozenset[str]


class ServedLedger:
    """IDs served to one agent call. It only grows; snapshot() gives an immutable copy."""

    _KINDS = ("evidence_ids", "metric_ids", "cluster_ids", "session_ids", "element_ids", "rule_ids",
              "issue_ids", "journey_ids", "hypothesis_ids")  # fmt: skip

    def __init__(self) -> None:
        self._ids: dict[str, set[str]] = {kind: set() for kind in self._KINDS}

    def _add(self, kind: str, values: Iterable[str | None]) -> None:
        self._ids[kind].update(v for v in values if v is not None)

    def snapshot(self) -> Served:
        return Served(**{kind: frozenset(values) for kind, values in self._ids.items()})

    # Task input: added before the call starts (D3).

    def add_task(self, task: AgentTask) -> None:
        if isinstance(task, DetectionTask):
            self._add("cluster_ids", task.cluster_ids)
            self._add("metric_ids", task.metric_ids)
        elif isinstance(task, JourneyTask):
            self._add_issue(task.issue)
            self._add("session_ids", task.session_ids)
        elif isinstance(task, CauseTask):
            self._add_issue(task.issue)
            self._add_journeys(task.journeys)
            self._add("metric_ids", task.metric_ids)
        elif isinstance(task, RecommendationTask):
            self._add_issue(task.issue)
            self._add_journeys(task.journeys)
            self._add_hypotheses(task.hypotheses)
            self._add("metric_ids", task.metric_ids)
        else:
            raise TypeError("not an agent task")

    def _add_issue(self, issue: DerivedIssue) -> None:
        self._add("issue_ids", [issue.issue_id])
        self._add("cluster_ids", issue.cluster_ids)

    def _add_journeys(self, journeys: Iterable[ValidatedJourney]) -> None:
        for j in journeys:
            self._add("journey_ids", [j.journey_id])
            self._add("session_ids", [j.journey.session_id])
            self._add("evidence_ids", [i for step in j.journey.steps for i in step.evidence_ids])
            self._add("evidence_ids", [j.journey.breakpoint_evidence_id])

    def _add_hypotheses(self, hypotheses: Iterable[ValidatedHypothesis]) -> None:
        for h in hypotheses:
            self._add("hypothesis_ids", [h.hypothesis_id])
            self._add("evidence_ids", [*h.hypothesis.supporting_evidence, *h.hypothesis.opposing_evidence])

    # Tool results: added only after a successful call.

    def add_clusters(self, response: ClusterResponse) -> None:
        for entry in response.clusters:
            c = entry.cluster
            self._add("cluster_ids", [c.cluster_id])
            self._add("rule_ids", [c.rule_id])
            self._add("element_ids", c.element_ids)
            self._add("evidence_ids", entry.evidence_ids)
            for hit in c.hits:
                self._add("session_ids", [hit.session_id])
                self._add("element_ids", hit.element_ids)
                self._add("evidence_ids", hit.evidence_ids)

    def add_metric(self, response: MetricResponse) -> None:
        self._add("metric_ids", [response.metric.metric_id])
        self._add("evidence_ids", response.metric.evidence_ids)

    def add_timeline(self, response: TimelineResponse) -> None:
        self._add("session_ids", [response.session_id])
        for record in response.records:
            self._add("evidence_ids", [record.evidence_id])
            self._add("element_ids", [record.element_id])


# --- The facade ---


class EvidenceTools:
    """The only evidence access an agent gets, for one call. Run and view are fixed here."""

    __slots__ = ("_bound", "_role", "_ledger", "_sessions", "_max_calls", "_calls", "_closed")

    def __init__(self, bound: BoundRun, role: Role, ledger: ServedLedger, *,
                 allowed_sessions: frozenset[str] | None, max_tool_calls: int) -> None:  # fmt: skip
        if not isinstance(bound, BoundRun) or not isinstance(ledger, ServedLedger):
            raise TypeError("EvidenceTools needs a BoundRun and a ServedLedger")
        if role not in TOOLS_BY_ROLE:
            raise ValueError("unknown role")
        scoped = role in SESSION_SCOPED_ROLES
        if scoped and not (isinstance(allowed_sessions, frozenset) and allowed_sessions):
            raise ValueError(f"the {role} role needs its task's sessions")
        if not scoped and allowed_sessions is not None:
            raise ValueError(f"the {role} role takes no session scope")
        if isinstance(max_tool_calls, bool) or not isinstance(max_tool_calls, int) or not 1 <= max_tool_calls <= 40:
            raise ValueError("max_tool_calls must be 1 to 40")
        self._bound = bound
        self._role: Role = role
        self._ledger = ledger
        self._sessions = allowed_sessions
        self._max_calls = max_tool_calls
        self._calls = 0
        self._closed = False

    @property
    def role(self) -> Role:
        return self._role

    @property
    def permitted_tools(self) -> frozenset[str]:
        return TOOLS_BY_ROLE[self._role]

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Revoke the facade. Every later call fails; this cannot be undone."""
        self._closed = True

    def _start(self, tool: ToolName, unexpected: dict[str, Any]) -> None:
        if self._closed:
            raise ToolError("tools_closed")
        if tool not in TOOLS_BY_ROLE[self._role]:
            raise ToolError("tool_not_permitted")
        self._calls += 1
        if self._calls > self._max_calls:
            raise ToolError("tool_limit")
        if unexpected:  # e.g. run_id or view: the agent never chooses these
            raise ToolError("invalid_request")

    def _request(self, **fields: Any) -> dict[str, Any]:
        return {"run_id": self._bound.run_id, "view": self._bound.view, **fields}

    @staticmethod
    def _refused(error: AccessError) -> ToolError:
        return ToolError(error.code if error.code in _ACCESS_CODES else "invalid_request")  # type: ignore[arg-type]

    def get_signal_clusters(self, *, cluster_id: str | None = None, rule_id: str | None = None,
                            page_id: str | None = None, offset: int = 0, limit: int = 20,
                            **unexpected: Any) -> ClusterResponse:  # fmt: skip
        self._start("get_signal_clusters", unexpected)
        try:
            response = self._bound.access.get_signal_clusters(
                self._request(cluster_id=cluster_id, rule_id=rule_id, page_id=page_id, offset=offset, limit=limit)
            )
        except AccessError as error:
            raise self._refused(error) from None
        self._ledger.add_clusters(response)
        return response

    def get_metric(self, metric_id: str, **unexpected: Any) -> MetricResponse:
        self._start("get_metric", unexpected)
        try:
            response = self._bound.access.get_metric(self._request(metric_id=metric_id))
        except AccessError as error:
            raise self._refused(error) from None
        self._ledger.add_metric(response)
        return response

    def get_session_timeline(self, session_id: str, *, offset: int = 0, limit: int = 50,
                             **unexpected: Any) -> TimelineResponse:  # fmt: skip
        self._start("get_session_timeline", unexpected)
        if self._sessions is not None and session_id not in self._sessions:
            raise ToolError("session_not_in_task")
        try:
            response = self._bound.access.get_session_timeline(
                self._request(session_id=session_id, offset=offset, limit=limit)
            )
        except AccessError as error:
            raise self._refused(error) from None
        self._ledger.add_timeline(response)
        return response
