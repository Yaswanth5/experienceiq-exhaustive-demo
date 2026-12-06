"""Read-only access to one built evidence pack (M4b). Pure Python: no database, file or network.

Three capabilities, named after the planned agent tools in agent_specifications.md section 8.2:
get_signal_clusters, get_metric and get_session_timeline. This is not an MCP server and not
an agent sandbox; it is the code such a server would call.

Evidence isolation: the pack's evidence list is shared by its three views. A record is
returned only if the selected view itself references it, never merely because it exists
somewhere in the pack.

session_facts is for trusted orchestration code only (choosing which sessions an agent is
given). It is not one of the agent tools and must never be exposed to an agent.

Import boundary: this module imports only the pack models, the tracking field types and
backend.analysis.hashing. It must not import the pack builder or the database reader, even
indirectly (tests check this in a clean interpreter).
"""

from collections.abc import Mapping
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from backend.analysis.models import Cluster, Evidence, EvidencePack, Metric, View, ViewName
from backend.analysis.hashing import pack_hash
from backend.tracking.schemas import PageId, RunId, SessionId

MAX_LIMIT = 100
VIEW_NAMES: tuple[str, ...] = get_args(ViewName)
PAGES = (*get_args(PageId), "multiple")  # "multiple": the page of an S06 path loop

TIMELINE_LIMITATION = (
    "Selected evidence only: these are the stored events that this view's metrics or signal "
    "results refer to, in sequence order. Other events of the session are not included, so this "
    "is not the session's complete history. Absence of an event here says nothing about whether "
    "it happened."
)


class AccessError(Exception):
    """A refused request. The code is fixed; the message never holds pack contents."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


Offset = Annotated[int, Field(ge=0, le=1_000_000)]
Limit = Annotated[int, Field(ge=1, le=MAX_LIMIT)]
RuleId = Annotated[str, StringConstraints(pattern=r"^S(0[1-9]|1[0-2])$")]
MetricId = Annotated[str, StringConstraints(pattern=r"^MET-[A-Z0-9]+(-[A-Z0-9]+)*$", max_length=80)]
ClusterId = Annotated[str, StringConstraints(pattern=r"^CL-[a-z]+-[a-z_]+-S(0[1-9]|1[0-2])$", max_length=80)]


# --- Requests ---


class ClusterRequest(_Strict):
    run_id: RunId
    view: ViewName
    cluster_id: ClusterId | None = None
    rule_id: RuleId | None = None
    page_id: Literal[PAGES] | None = None  # type: ignore[valid-type]
    offset: Offset = 0
    limit: Limit = 20


class MetricRequest(_Strict):
    run_id: RunId
    view: ViewName
    metric_id: MetricId


class TimelineRequest(_Strict):
    run_id: RunId
    view: ViewName
    session_id: SessionId
    offset: Offset = 0
    limit: Limit = 50


# --- Responses ---


class Page(_Strict):
    total: int
    offset: int
    limit: int
    returned: int
    next_offset: int | None


class ClusterEntry(_Strict):
    cluster: Cluster  # exactly as stored in the pack
    evidence_ids: list[str]  # every evidence ID of its results, sorted


class ClusterResponse(_Strict):
    run_id: str
    view: ViewName
    clusters: list[ClusterEntry]
    page: Page


class MetricResponse(_Strict):
    run_id: str
    view: ViewName
    metric: Metric  # exactly as stored in the pack; nothing recalculated


class SessionFactsRequest(_Strict):
    run_id: RunId
    view: ViewName


class SessionFacts(_Strict):
    """The minimum stored facts needed to choose sessions. Nothing else about a session."""

    session_id: str
    quality: Literal["valid", "incomplete", "invalid"]  # from the pack's quality section
    severity: Literal["none", "low", "medium", "high"]  # from the view's per-session severity
    severity_status: Literal["complete", "partial"]


class TimelineResponse(_Strict):
    run_id: str
    view: ViewName
    session_id: str
    complete: Literal[False] = False
    completeness: Literal["selected_evidence_only"] = "selected_evidence_only"
    limitation: str = TIMELINE_LIMITATION
    stored_event_count: int  # how many events the session has in storage (from the quality section)
    records: list[Evidence]
    page: Page


# --- The service ---


def _view_evidence(view: View) -> frozenset[str]:
    """The only evidence IDs this view may return: those its own metrics and clusters cite."""
    ids = {i for m in view.metrics for i in m.evidence_ids}
    ids |= {i for c in view.clusters for h in c.hits for i in h.evidence_ids}
    return frozenset(ids)


def _page(total: int, offset: int, limit: int) -> tuple[int, int, Page]:
    if offset > total:
        raise AccessError("invalid_offset", f"offset {offset} is past the end ({total} items)")
    end = min(offset + limit, total)
    return offset, end, Page(total=total, offset=offset, limit=limit, returned=end - offset,
                             next_offset=end if end < total else None)  # fmt: skip


class EvidenceAccess:
    """Read-only access to exactly one pack and one run."""

    def __init__(self, pack: EvidencePack) -> None:
        if not isinstance(pack, EvidencePack):
            raise AccessError("invalid_pack", "expected an EvidencePack")
        content = pack.model_dump()
        if pack_hash(content) != pack.pack_sha256:
            raise AccessError("invalid_pack", "the pack does not match its pack_sha256")
        if sorted(v.view for v in pack.views) != sorted(VIEW_NAMES) or len(pack.views) != len(VIEW_NAMES):
            raise AccessError("invalid_pack", "the pack must hold each of the three views once")
        # A private deep copy: changes to the caller's objects cannot reach the service.
        self._pack = EvidencePack.model_validate(content)
        self.run_id = self._pack.run.run_id
        self._views = {v.view: v for v in self._pack.views}
        self._allowed = {name: _view_evidence(v) for name, v in self._views.items()}
        self._evidence = {e.evidence_id: e for e in self._pack.evidence}
        self._stored_counts = {r.session_id: r.event_count for r in self._pack.quality.sessions}
        self._facts = {name: self._session_facts(v) for name, v in self._views.items()}

    def _session_facts(self, view: View) -> tuple[SessionFacts, ...]:
        quality = {r.session_id: r.quality for r in self._pack.quality.sessions}
        levels = {s.session_id: s for s in view.severities}
        if any(s not in quality or s not in levels for s in view.session_ids):
            raise AccessError("invalid_pack", f"view {view.view} has a session without quality or severity")
        return tuple(
            SessionFacts(session_id=s, quality=quality[s], severity=levels[s].severity,
                         severity_status=levels[s].severity_status)
            for s in sorted(view.session_ids)
        )  # fmt: skip

    @property
    def pack_sha256(self) -> str:
        """The hash of the pack this service holds (checked when the service was created)."""
        return self._pack.pack_sha256

    def _request(self, model: type[_Strict], request: Any) -> Any:
        if isinstance(request, model):
            parsed = request
        elif isinstance(request, Mapping):
            try:
                parsed = model.model_validate(dict(request))
            except ValidationError as error:
                fields = sorted({".".join(str(p) for p in e["loc"]) or "request" for e in error.errors()})
                raise AccessError("invalid_request", "bad or unexpected fields: " + ", ".join(fields)) from None
        else:
            raise AccessError("invalid_request", f"expected {model.__name__} or a mapping")
        if parsed.run_id != self.run_id:
            raise AccessError("wrong_run", "this service holds a different run")
        return parsed

    def _view(self, name: str) -> View:
        return self._views[name]  # the request model has already checked the name

    def session_facts(self, run_id: str, view: str) -> tuple[SessionFacts, ...]:
        """Trusted orchestration code only, never an agent tool: every session in the view,
        sorted by session ID, with its stored quality and severity."""
        q: SessionFactsRequest = self._request(SessionFactsRequest, {"run_id": run_id, "view": view})
        return tuple(SessionFacts.model_validate(f.model_dump()) for f in self._facts[q.view])

    def get_signal_clusters(self, request: ClusterRequest | Mapping[str, Any]) -> ClusterResponse:
        q: ClusterRequest = self._request(ClusterRequest, request)
        view = self._view(q.view)
        found = list(view.clusters)
        if q.cluster_id is not None:
            found = [c for c in found if c.cluster_id == q.cluster_id]
            if not found:
                raise AccessError("unknown_cluster", f"no cluster {q.cluster_id} in view {q.view}")
        found = [c for c in found if (q.rule_id is None or c.rule_id == q.rule_id)
                 and (q.page_id is None or c.page_id == q.page_id)]  # fmt: skip
        start, end, page = _page(len(found), q.offset, q.limit)
        allowed = self._allowed[q.view]
        entries = [
            ClusterEntry(
                cluster=Cluster.model_validate(c.model_dump()),
                evidence_ids=sorted({i for h in c.hits for i in h.evidence_ids} & allowed),
            )
            for c in found[start:end]
        ]
        return ClusterResponse(run_id=self.run_id, view=q.view, clusters=entries, page=page)

    def get_metric(self, request: MetricRequest | Mapping[str, Any]) -> MetricResponse:
        q: MetricRequest = self._request(MetricRequest, request)
        metric = next((m for m in self._view(q.view).metrics if m.metric_id == q.metric_id), None)
        if metric is None:
            raise AccessError("unknown_metric", f"no metric {q.metric_id} in view {q.view}")
        return MetricResponse(run_id=self.run_id, view=q.view, metric=Metric.model_validate(metric.model_dump()))

    def get_session_timeline(self, request: TimelineRequest | Mapping[str, Any]) -> TimelineResponse:
        q: TimelineRequest = self._request(TimelineRequest, request)
        view = self._view(q.view)
        if q.session_id not in view.session_ids:
            raise AccessError("unknown_session", f"session {q.session_id} is not in view {q.view}")
        allowed = self._allowed[q.view]
        records = sorted(
            (e for i, e in self._evidence.items() if i in allowed and e.session_id == q.session_id),
            key=lambda e: e.seq,
        )
        start, end, page = _page(len(records), q.offset, q.limit)
        return TimelineResponse(
            run_id=self.run_id, view=q.view, session_id=q.session_id,
            stored_event_count=self._stored_counts.get(q.session_id, 0),
            records=[Evidence.model_validate(e.model_dump()) for e in records[start:end]], page=page,
        )  # fmt: skip
