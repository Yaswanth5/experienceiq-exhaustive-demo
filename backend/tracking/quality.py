"""Sequence checks for one session. Same input always gives the same result.

These describe data quality only. A gap never means that a visitor gave up.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from backend.schemas.common import ApiModel


@dataclass(frozen=True)
class StoredEvent:
    sequence_number: int
    event_type: str
    mono_ms: float
    occurred_at: datetime
    received_at: datetime
    dropped_count: int = 0


@dataclass(frozen=True)
class IntakeProblems:
    """Facts about events that were not stored."""

    duplicate_count: int = 0
    # Refused events by reason, conflicts included. Each failed attempt counts once.
    rejected_reasons: Mapping[str, int] = field(default_factory=dict)
    rejected_details_truncated: bool = False
    invalid_sequence_count: int = 0
    sequence_conflicts: tuple[int, ...] = ()
    event_id_conflicts: tuple[str, ...] = ()
    timed_out_at: datetime | None = None


class SequenceRange(ApiModel):
    first: int
    last: int


class SessionQuality(ApiModel):
    session_id: str
    # Can change until every event has arrived.
    quality: Literal["valid", "incomplete", "invalid"]
    event_count: int
    highest_sequence: int
    has_start: bool
    has_end: bool
    dropped_count: int
    missing_ranges: list[SequenceRange]
    out_of_order_sequences: list[int]  # arrived after a higher number, filling a gap
    late_sequences: list[int]  # long delay between happening and arriving
    clock_backward_sequences: list[int]
    duplicate_count: int
    rejected_count: int  # separate from gaps: these reached the server but were refused
    rejected_reasons: dict[str, int]
    rejected_details_truncated: bool  # if true, the two conflict lists are partial
    invalid_sequence_count: int  # bad or absent number, even beside other errors
    sequence_conflicts: list[int]
    event_id_conflicts: list[str]
    after_end_sequences: list[int]  # numbered after the first session_end
    duplicate_start_sequences: list[int]  # every session_start but the first
    timed_out: bool  # no end event before a long silence; provisional until all batches are in
    after_timeout_sequences: list[int]  # arrived after the timeout; stored anyway


def find_missing_ranges(sequence_numbers: Sequence[int]) -> list[SequenceRange]:
    """Gaps from 1 to the highest number. Loss after the highest cannot be seen."""
    missing: list[SequenceRange] = []
    expected = 1
    for number in sorted(set(sequence_numbers)):
        if number > expected:
            missing.append(SequenceRange(first=expected, last=number - 1))
        expected = number + 1
    return missing


def analyze_session(
    session_id: str,
    arrivals: Sequence[StoredEvent],
    problems: IntakeProblems,
    late_after: timedelta,
) -> SessionQuality:
    """Analyse stored events, given in the order they arrived."""
    out_of_order: list[int] = []
    highest = 0
    for event in arrivals:
        if event.sequence_number < highest:
            out_of_order.append(event.sequence_number)
        highest = max(highest, event.sequence_number)

    in_order = sorted(arrivals, key=lambda event: event.sequence_number)
    clock_backward = [
        later.sequence_number
        for earlier, later in zip(in_order, in_order[1:], strict=False)
        if later.mono_ms < earlier.mono_ms
    ]
    late = [e.sequence_number for e in in_order if e.received_at - e.occurred_at > late_after]
    missing = find_missing_ranges([e.sequence_number for e in arrivals])
    dropped = sum(e.dropped_count for e in arrivals)
    rejected = sum(problems.rejected_reasons.values())

    # By number, not arrival: an event that merely arrives late is not after the end.
    ends = [e.sequence_number for e in in_order if e.event_type == "session_end"]
    starts = [e.sequence_number for e in in_order if e.event_type == "session_start"]
    after_end = [e.sequence_number for e in in_order if ends and e.sequence_number > ends[0]]
    timed_out_at = problems.timed_out_at
    after_timeout = [
        e.sequence_number
        for e in in_order
        if timed_out_at is not None and e.received_at >= timed_out_at
    ]

    # Rules from event_dictionary.md, section 5.5.
    quality: Literal["valid", "incomplete", "invalid"] = "valid"
    if (
        missing
        or dropped
        or rejected
        or problems.sequence_conflicts
        or problems.event_id_conflicts
        or problems.invalid_sequence_count
        or after_end
        or len(starts) > 1
        or timed_out_at is not None
    ):
        quality = "incomplete"
    if not starts:
        quality = "invalid"

    return SessionQuality(
        session_id=session_id,
        quality=quality,
        event_count=len(arrivals),
        highest_sequence=highest,
        has_start=bool(starts),
        has_end=bool(ends),
        dropped_count=dropped,
        missing_ranges=missing,
        out_of_order_sequences=sorted(out_of_order),
        late_sequences=late,
        clock_backward_sequences=clock_backward,
        duplicate_count=problems.duplicate_count,
        rejected_count=rejected,
        rejected_reasons=dict(sorted(problems.rejected_reasons.items())),
        rejected_details_truncated=problems.rejected_details_truncated,
        invalid_sequence_count=problems.invalid_sequence_count,
        sequence_conflicts=sorted(set(problems.sequence_conflicts)),
        event_id_conflicts=sorted(set(problems.event_id_conflicts)),
        after_end_sequences=after_end,
        duplicate_start_sequences=starts[1:],
        timed_out=timed_out_at is not None,
        after_timeout_sequences=after_timeout,
    )
