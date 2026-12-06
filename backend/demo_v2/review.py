"""Human review: an append-only, hash-chained decision log, and the transparent ranking.

Each decision line holds the SHA-256 of the line before it, the SHA-256 of the workflow result the
reviewer was looking at, and the SHA-256 of the recommendation's exact content. Reading the log
checks the whole chain: an edited, removed or reordered line is refused. The newest decision for a
recommendation counts. Only an "approve" decision linked to one of the prepared improvements can
switch that improvement on, and only in a release 1.1 run.

Nothing here approves anything by itself. The reviewer is recorded only as "reviewer".
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.demo_v2.plan import DEMO_DIR

REVIEW_DIR = DEMO_DIR / "review"
DECISIONS = REVIEW_DIR / "decisions.jsonl"
WORKFLOW = REVIEW_DIR / "workflow_result.json"
GENESIS = "0" * 64
DECISION_KINDS = ("approve", "reject", "needs_evidence")
NOT_IN_DEMO = "not_in_demo"

# The candidate changes prepared for this demo. Each is off until an approval names it.
IMPROVEMENTS: dict[str, dict[str, str]] = {
    "loading_feedback": {"code": "T1", "title": "Show loading feedback for the statements",
                         "change": "A visible 'Loading statements' notice with aria-busy while the figures load."},
    "keep_selection": {"code": "T2", "title": "Keep the visitor's statement choices for the visit",
                       "change": "The chosen statement and period stay selected after visiting another page."},
    "name_search": {"code": "T3", "title": "Find companies by name, not only by exact ticker",
                    "change": "Search also matches the company name, a name ending in 'Ltd' and the start of name or ticker."},
    "notice_in_flow": {"code": "T4", "title": "Put the notice in the page flow and make it dismissible",
                       "change": "The notice no longer sits in a fixed layer over the page; it can be dismissed."},
}  # fmt: skip

SEVERITY_WEIGHT = {"high": 3.0, "medium": 2.0, "low": 1.0, "none": 0.5}
EVIDENCE_WEIGHT = {"supported": 1.0, "hypothesis": 0.7, "inconclusive": 0.4, "weakened": 0.0}


class LogError(Exception):
    """The decision log is damaged or a decision is not allowed."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def recommendation_sha256(recommendation: dict[str, Any]) -> str:
    return sha256_bytes(canonical(recommendation))


def read_log(path: Path = DECISIONS) -> list[dict[str, Any]]:
    """Every decision, oldest first, after checking the whole chain."""
    if not path.exists():
        return []
    entries = []
    previous = GENESIS
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            raise LogError(f"line {number} is empty")
        entry = json.loads(line)
        body = {k: v for k, v in entry.items() if k != "line_sha256"}
        if entry.get("prev_sha256") != previous or entry.get("seq") != number:
            raise LogError(f"line {number} does not follow the line before it")
        if sha256_bytes(canonical(body)) != entry.get("line_sha256"):
            raise LogError(f"line {number} was changed after it was written")
        previous = entry["line_sha256"]
        entries.append(entry)
    return entries


def append_decision(*, workflow_sha256: str, recommendation_id: str, recommendation: dict[str, Any],
                    decision: str, improvement: str | None, note: str, path: Path = DECISIONS,
                    now: datetime | None = None) -> dict[str, Any]:  # fmt: skip
    if decision not in DECISION_KINDS:
        raise LogError(f"decision must be one of {DECISION_KINDS}")
    if decision == "approve":
        if improvement not in (*IMPROVEMENTS, NOT_IN_DEMO):
            raise LogError("an approval must name one prepared improvement, or 'not_in_demo'")
    elif improvement is not None:
        raise LogError("only an approval may name an improvement")
    if len(note) > 500:
        raise LogError("the note is limited to 500 characters")
    entries = read_log(path)
    body = {
        "seq": len(entries) + 1,
        "prev_sha256": entries[-1]["line_sha256"] if entries else GENESIS,
        "at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "reviewer": "reviewer",
        "workflow_sha256": workflow_sha256,
        "recommendation_id": recommendation_id,
        "recommendation_sha256": recommendation_sha256(recommendation),
        "decision": decision,
        "improvement": improvement,
        "note": note.strip(),
    }
    entry = body | {"line_sha256": sha256_bytes(canonical(body))}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as file:  # append only
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def latest_decisions(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for entry in entries:
        latest[entry["recommendation_id"]] = entry
    return latest


def approved_improvements(path: Path = DECISIONS, workflow: Path = WORKFLOW) -> list[str]:
    """The improvements a person approved for the current workflow result. Nothing else."""
    if not workflow.exists():
        return []
    current = sha256_bytes(workflow.read_bytes())
    chosen = {e["improvement"] for e in latest_decisions(read_log(path)).values()
              if e["decision"] == "approve" and e["workflow_sha256"] == current and e["improvement"] in IMPROVEMENTS}  # fmt: skip
    return sorted(chosen)


# --- Ranking ---


@dataclass(frozen=True)
class Ranked:
    recommendation_id: str
    issue_id: str
    title: str
    score: float
    reach: float
    severity: str
    evidence: str
    impact: int
    effort: int
    sessions: int


def rank(workflow: dict[str, Any], pack: dict[str, Any], view: str = "all_observed") -> list[Ranked]:
    """score = reach x severity weight x evidence weight x (impact / effort). Every factor is shown."""
    chosen = next(v for v in pack["views"] if v["view"] == view)
    sessions_in_view = max(1, len(chosen["session_ids"]))
    cluster_sessions = {c["cluster_id"]: {h["session_id"] for h in c["hits"]} for c in chosen["clusters"]}
    ranked = []
    for result in workflow.get("issues", []):
        issue = result["issue"]
        sessions = set().union(*(cluster_sessions.get(c, set()) for c in issue["cluster_ids"]))
        reach = len(sessions) / sessions_in_view
        for proposed in result.get("recommendations", []):
            rec = proposed["recommendation"]
            impact, effort = int(rec["impact_level"]), int(rec["effort_level"])
            score = reach * SEVERITY_WEIGHT[issue["severity"]] * EVIDENCE_WEIGHT[rec["hypothesis_status"]] * impact / effort
            ranked.append(Ranked(proposed["recommendation_id"], issue["issue_id"], rec["title"], round(score, 4),
                                 round(reach, 3), issue["severity"], rec["hypothesis_status"], impact, effort,
                                 len(sessions)))  # fmt: skip
    return sorted(ranked, key=lambda r: (-r.score, r.recommendation_id))
