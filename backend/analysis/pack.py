"""Builds the evidence pack for one run, and writes it with:

    python -m backend.analysis.pack RUN-ID

The database is opened read-only. The pack is written only under output/evidence/, which
Git ignores, and an existing file is never overwritten.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.analysis.hashing import pack_hash  # re-exported: existing imports keep working
from backend.analysis.metrics import build_metrics
from backend.analysis.models import (
    Evidence,
    EvidencePack,
    Quality,
    RunSummary,
    SessionQualityRow,
    View,
    ViewName,
)
from backend.analysis.reader import (
    AnalysisError,
    EventView,
    RunSnapshot,
    SessionData,
    check_run_id,
    load_run,
    session_end,
    snapshot_session,
)
from backend.analysis.signals import RULES, clusters, session_hits, severity
from backend.config import PROJECT_ROOT, get_settings

OUTPUT_DIR = PROJECT_ROOT / "output" / "evidence"
DIRECT_SYMPTOM_EVENTS = ("state_loss", "viewport_cover")  # event_dictionary.md section 5.6

LIMITATIONS = (
    "Simulated sessions only. Every value describes stored events of this run, nothing else.",
    "A missing sequence number is a data-quality problem, not evidence that a visitor gave up.",
    "A session without a recorded session_end has an unknown outcome, not a failed one.",
    "session_end reason 'left' records how a visit ended, not why the visitor left.",
    "goal_visible means something was visible on screen, not that it was understood or that the "
    "visitor's task succeeded.",
    "Signals and clusters describe observed patterns. They are symptoms, not causes.",
    "Nothing in this pack measures cause and effect: the data is observational.",
    "Severity follows component_architecture.md section 3.4. It is a warning level, not proof of harm.",
    "Severity 'two signal types followed by an unmet visible goal' needs the visitor's intended goal, "
    "which is not available here; it is reported as not assessable.",
    "A rule that needs something to be absent is not assessable when the stored data could hide it.",
    "Components come only from approved event fields; otherwise they are 'unknown'.",
    "Descriptive counts marked lower_bound may be higher: some counted sessions could be missing events.",
    "Values from fewer than 20 sessions are marked small_sample.",
    "Visitor intent, emotion and identity are not inferred.",
)

VIEW_TEXT: dict[ViewName, str] = {
    "all_observed": "Every stored session and every stored event of the run.",
    "without_direct_symptoms": "Every stored session, without state_loss and viewport_cover events, which "
    "show a symptom directly (event_dictionary.md section 5.6).",
    "valid_only": "Only sessions whose quality is valid, with all their events. A comparison view.",
}


def _view(name: ViewName, sessions: Sequence[SessionData], no_event_ids: Sequence[str], dropped: tuple[str, ...]) -> View:
    if dropped:
        sessions = [SessionData(s.session_id, s.quality, tuple(e for e in s.events if e.type not in dropped))
                    for s in sessions]  # fmt: skip
    hits = [h for s in sessions for h in session_hits(s)]
    levels = {s.session_id: severity(s.session_id, [h for h in hits if h.session_id == s.session_id])
              for s in sessions}  # fmt: skip
    return View(
        view=name, description=VIEW_TEXT[name], session_ids=[s.session_id for s in sessions],
        excluded_event_types=list(dropped), metrics=build_metrics(sessions, no_event_ids),
        clusters=clusters(hits, levels), severities=[levels[s.session_id] for s in sessions],
    )  # fmt: skip


def _quality(snapshot: RunSnapshot) -> Quality:
    rows = []
    for s in snapshot.sessions:
        q = s.quality
        end = session_end(s)
        rows.append(SessionQualityRow(
            session_id=s.session_id, device=s.device, quality=q.quality, event_count=q.event_count,
            highest_sequence=q.highest_sequence, has_start=q.has_start, has_end=q.has_end,
            end_reason=str(end.props.get("reason")) if end else "unknown",
            missing_ranges=[[r.first, r.last] for r in q.missing_ranges], dropped_count=q.dropped_count,
            duplicate_count=q.duplicate_count, rejected_count=q.rejected_count,
            rejected_reasons=q.rejected_reasons, invalid_sequence_count=q.invalid_sequence_count,
            sequence_conflicts=q.sequence_conflicts, event_id_conflict_count=len(q.event_id_conflicts),
            out_of_order_count=len(q.out_of_order_sequences), late_count=len(q.late_sequences),
            clock_backward_sequences=q.clock_backward_sequences, after_end_sequences=q.after_end_sequences,
            duplicate_start_sequences=q.duplicate_start_sequences, timed_out=q.timed_out,
        ))  # fmt: skip
    levels = [r.quality for r in rows]
    return Quality(
        valid=levels.count("valid"), incomplete=levels.count("incomplete"), invalid=levels.count("invalid"),
        no_events=len(snapshot.no_event_session_ids), no_event_session_ids=list(snapshot.no_event_session_ids),
        sessions_with_gaps=sum(1 for r in rows if r.missing_ranges),
        dropped_events=sum(r.dropped_count for r in rows), duplicate_events=sum(r.duplicate_count for r in rows),
        rejected_events=snapshot.run_rejections, timed_out_sessions=sum(1 for r in rows if r.timed_out),
        sessions=rows,
    )  # fmt: skip


def _evidence(e: EventView) -> Evidence:
    return Evidence(
        evidence_id=e.evidence_id, event_id=e.event_id, session_id=e.session_id, seq=e.seq, type=e.type,
        mono_ms=e.mono_ms, page_id=e.page_id, page_load_id=e.page_load_id, element_id=e.element_id,
        properties=e.props,
    )  # fmt: skip


def _referenced(views: Sequence[View]) -> set[str]:
    ids: set[str] = set()
    for view in views:
        for metric in view.metrics:
            ids.update(metric.evidence_ids)
        for cluster in view.clusters:
            for hit in cluster.hits:
                ids.update(hit.evidence_ids)
    return ids


def build_pack(snapshot: RunSnapshot, now: datetime) -> EvidencePack:
    sessions = snapshot.sessions
    views = [
        _view("all_observed", sessions, snapshot.no_event_session_ids, ()),
        _view("without_direct_symptoms", sessions, snapshot.no_event_session_ids, DIRECT_SYMPTOM_EVENTS),
        _view("valid_only", [s for s in sessions if s.quality.quality == "valid"], (), ()),
    ]
    events = {e.evidence_id: e for s in sessions for e in s.events}
    referenced = _referenced(views)
    missing = referenced - set(events)
    if missing:  # every reference must resolve to a stored event
        raise AnalysisError(f"{len(missing)} evidence references do not resolve")
    issued = set(snapshot.issued_session_ids)
    devices: dict[str, int] = {}
    for s in sessions:
        devices[s.device] = devices.get(s.device, 0) + 1
    content = {
        "schema_version": "1.0",
        "generated_at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run": RunSummary(
            run_id=snapshot.run_id, data_class=snapshot.data_class,
            created_at=snapshot.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            issued_sessions=len(issued), stored_sessions=len(sessions),
            issued_no_events=len(snapshot.no_event_session_ids),
            stored_not_issued=sum(1 for s in sessions if s.session_id not in issued),
            events=sum(len(s.events) for s in sessions), devices=dict(sorted(devices.items())),
        ).model_dump(),
        "limitations": list(LIMITATIONS),
        "rules": [rule.model_dump() for rule in RULES],
        "quality": _quality(snapshot).model_dump(),
        "views": [view.model_dump() for view in views],
        "evidence": [_evidence(events[i]).model_dump() for i in sorted(referenced)],
    }  # fmt: skip
    return EvidencePack.model_validate(content | {"pack_sha256": pack_hash(content)})


def analyse(run_id: str, database: Path | None = None, now: datetime | None = None) -> EvidencePack:
    """Read one run from the configured (or given) database and build its pack."""
    settings = get_settings()
    check_run_id(run_id)
    late_after = timedelta(seconds=settings.late_after_seconds)
    with snapshot_session(database or settings.database_path) as db:
        snapshot = load_run(db, run_id, late_after)
    return build_pack(snapshot, now or datetime.now(UTC))


def write_pack(pack: EvidencePack, folder: Path = OUTPUT_DIR) -> Path:
    """Write under output/evidence/ only, never over an existing file."""
    folder = folder.resolve()
    if folder != OUTPUT_DIR.resolve():
        raise AnalysisError(f"packs are written only to {OUTPUT_DIR}")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = pack.generated_at.replace("-", "").replace(":", "")
    path = folder / f"{pack.run.run_id}-{stamp}.json"
    with path.open("x", encoding="utf-8", newline="\n") as file:  # "x": fails if it exists
        file.write(json.dumps(pack.model_dump(), indent=2, sort_keys=False) + "\n")
    return path


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.analysis.pack")
    parser.add_argument("run_id", help="the run to analyse, such as RUN-ABC123")
    options = parser.parse_args(arguments)
    try:
        pack = analyse(options.run_id)
        path = write_pack(pack)
    except (AnalysisError, FileExistsError) as error:
        print(f"No pack written: {error}", file=sys.stderr)
        return 1
    q = pack.quality
    print(f"Run {pack.run.run_id}: {pack.run.stored_sessions} stored sessions "
          f"({q.valid} valid, {q.incomplete} incomplete, {q.invalid} invalid, {q.no_events} issued without events), "
          f"{pack.run.events} events. Pack {pack.pack_sha256[:12]}: {path}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
