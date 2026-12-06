from datetime import UTC, datetime, timedelta

import pytest

from backend.tracking.quality import (
    IntakeProblems,
    SequenceRange,
    SessionQuality,
    StoredEvent,
    analyze_session,
    find_missing_ranges,
)

NOW = datetime(2027, 1, 15, 10, tzinfo=UTC)
LATE_AFTER = timedelta(seconds=30)


def analyze(*sequence: int, problems: IntakeProblems | None = None, **changes) -> SessionQuality:
    arrivals = [
        StoredEvent(
            sequence_number=number,
            event_type="session_start" if number == 1 else "page_view",
            mono_ms=number * 100,
            occurred_at=NOW,
            received_at=NOW + changes.get("delay", timedelta(0)),
        )
        for number in sequence
    ]
    return analyze_session("SES-000001", arrivals, problems or IntakeProblems(), LATE_AFTER)


@pytest.mark.parametrize(
    ("numbers", "missing"),
    [
        ([], []),
        ([1, 2, 3], []),
        ([1, 3], [(2, 2)]),
        ([3, 1, 2], []),
        ([3], [(1, 2)]),
        ([1, 5, 9], [(2, 4), (6, 8)]),
        ([1, 1_000_000], [(2, 999_999)]),
    ],
)
def test_missing_ranges(numbers: list[int], missing: list[tuple[int, int]]) -> None:
    assert find_missing_ranges(numbers) == [SequenceRange(first=a, last=b) for a, b in missing]


def test_in_order() -> None:
    result = analyze(1, 2, 3)
    assert result.quality == "valid"
    assert result.out_of_order_sequences == []


def test_gap_is_incomplete() -> None:
    assert analyze(1, 3).quality == "incomplete"


def test_out_of_order_is_still_valid() -> None:
    result = analyze(3, 1, 2)
    assert result.quality == "valid"
    assert result.out_of_order_sequences == [1, 2]


def test_gap_is_resolved_by_a_later_arrival() -> None:
    assert analyze(1, 3).missing_ranges == [SequenceRange(first=2, last=2)]
    resolved = analyze(1, 3, 2)
    assert (resolved.missing_ranges, resolved.quality) == ([], "valid")
    assert resolved.out_of_order_sequences == [2]


def test_late_means_more_than_the_limit() -> None:
    assert analyze(1, delay=LATE_AFTER).late_sequences == []
    late = analyze(1, delay=LATE_AFTER + timedelta(milliseconds=1))
    assert late.late_sequences == [1]
    assert late.quality == "valid"  # late is not bad


def test_duplicates_do_not_change_quality_or_count() -> None:
    result = analyze(1, 2, problems=IntakeProblems(duplicate_count=4))
    assert (result.event_count, result.duplicate_count, result.quality) == (2, 4, "valid")


@pytest.mark.parametrize(
    "problems",
    [
        IntakeProblems(sequence_conflicts=(2, 2)),
        IntakeProblems(event_id_conflicts=("a",)),
        IntakeProblems(invalid_sequence_count=1),
    ],
)
def test_conflicts_are_incomplete(problems: IntakeProblems) -> None:
    assert analyze(1, 2, problems=problems).quality == "incomplete"


def test_repeated_conflicts_are_listed_once() -> None:
    result = analyze(1, problems=IntakeProblems(sequence_conflicts=(2, 2, 1)))
    assert result.sequence_conflicts == [1, 2]


def test_no_start_is_invalid() -> None:
    assert analyze(2, 3).quality == "invalid"


def test_dropped_events_are_incomplete() -> None:
    start = StoredEvent(1, "session_start", 0, NOW, NOW)
    end = StoredEvent(2, "session_end", 10, NOW, NOW, dropped_count=3)
    result = analyze_session("SES-000001", [start, end], IntakeProblems(), LATE_AFTER)
    assert (result.quality, result.dropped_count, result.has_end) == ("incomplete", 3, True)


def test_backward_clock_is_flagged_but_order_is_kept() -> None:
    first = StoredEvent(1, "session_start", 500, NOW, NOW)
    second = StoredEvent(2, "page_view", 400, NOW, NOW)
    result = analyze_session("SES-000001", [first, second], IntakeProblems(), LATE_AFTER)
    assert (result.clock_backward_sequences, result.quality) == ([2], "valid")


def test_same_input_gives_same_result() -> None:
    assert analyze(3, 1, 2) == analyze(3, 1, 2)
