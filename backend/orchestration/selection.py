"""Session selection and derived issue values (M4c revision 5). Trusted orchestrator code.

Uses only stored facts: the issue's clusters (their hits) and session_facts (quality,
severity, severity status). No seed, no randomness, no new classifications.

PRIMARY      valid sessions with at least one hit in the issue's clusters; ordered by hit count
             (descending), severity (descending), session ID; at most 6.
SUPPLEMENTARY only when there are 1 or 2 primary sessions: incomplete sessions with a hit, in the
             same order, topping the sample up to 3. Invalid sessions are never selected.
CONTRAST     valid sessions with no hit and no not-assessable result for this issue, severity
             "none" and severity status "complete"; ordered by session ID; at most 3.
No primary session: Agents 2, 3 and 4 are not called (gap no_valid_struggling_sessions).
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from backend.analysis.access import SessionFacts
from backend.analysis.models import Cluster
from backend.orchestration.contracts import MULTIPLE_COMPONENTS, DerivedIssue, DetectedIssue, LimitationCode

MAX_PRIMARY = 6
TOP_UP_TO = 3
MAX_CONTRAST = 3
SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


@dataclass(frozen=True)
class Selection:
    primary: tuple[str, ...]
    supplementary: tuple[str, ...]
    contrast: tuple[str, ...]

    @property
    def has_primary(self) -> bool:
        return bool(self.primary)


def _issue_clusters(cluster_ids: Sequence[str], clusters: Mapping[str, Cluster]) -> list[Cluster]:
    missing = [i for i in cluster_ids if i not in clusters]
    if missing:
        raise ValueError("the issue cites a cluster that is not stored in this view")
    return [clusters[i] for i in cluster_ids]


def select_sessions(cluster_ids: Sequence[str], clusters: Mapping[str, Cluster],
                    facts: Sequence[SessionFacts]) -> Selection:  # fmt: skip
    members = _issue_clusters(cluster_ids, clusters)
    hits = Counter(h.session_id for c in members for h in c.hits if h.status == "hit")
    not_assessable = Counter(h.session_id for c in members for h in c.hits if h.status == "not_assessable")
    by_id = {f.session_id: f for f in facts}

    def order(session_id: str) -> tuple[int, int, str]:
        return (-hits[session_id], -SEVERITY_RANK[by_id[session_id].severity], session_id)

    struggling = [s for s in by_id if hits[s] >= 1]  # only sessions in this view
    primary = sorted((s for s in struggling if by_id[s].quality == "valid"), key=order)[:MAX_PRIMARY]
    supplementary: list[str] = []
    if 1 <= len(primary) < TOP_UP_TO:
        incomplete = sorted((s for s in struggling if by_id[s].quality == "incomplete"), key=order)
        supplementary = incomplete[: TOP_UP_TO - len(primary)]
    contrast = sorted(
        s for s, f in by_id.items()
        if hits[s] == 0 and not_assessable[s] == 0 and f.quality == "valid"
        and f.severity == "none" and f.severity_status == "complete"
    )[:MAX_CONTRAST]  # fmt: skip
    return Selection(tuple(primary), tuple(supplementary), tuple(contrast))


def journey_limitations(selection: Selection) -> list[LimitationCode]:
    codes: list[LimitationCode] = ["partial_timeline", "unmatched_contrasts"]
    if selection.supplementary:
        codes.append("incomplete_supplementary")
    return codes


def derive_issue(issue_id: str, detected: DetectedIssue, clusters: Mapping[str, Cluster],
                 facts: Sequence[SessionFacts]) -> DerivedIssue:  # fmt: skip
    """D5 and O6: component and severity come from stored clusters, never from the agent."""
    members = _issue_clusters(detected.cluster_ids, clusters)
    components = sorted({c.component for c in members})
    severity = "none"
    for c in members:
        for level, count in c.sessions_by_severity.items():
            if count > 0 and SEVERITY_RANK.get(level, -1) > SEVERITY_RANK[severity]:
                severity = level
    contributing = {h.session_id for c in members for h in c.hits if h.status == "hit"}
    partial = any(f.severity_status == "partial" for f in facts if f.session_id in contributing)
    return DerivedIssue(
        issue_id=issue_id, title=detected.title, cluster_ids=list(detected.cluster_ids), page_id=detected.page_id,
        component=components[0] if len(components) == 1 else MULTIPLE_COMPONENTS, components=components,
        severity=severity, severity_status="partial" if partial else "complete",  # type: ignore[arg-type]
        harmless_explanations=list(detected.harmless_explanations), why_flagged=detected.why_flagged,
    )  # fmt: skip
