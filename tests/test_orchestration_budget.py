"""M4c Phase 3: the 37-call budget, admission and spare slots."""

import pytest

from backend.orchestration.agents import AgentCallError
from backend.orchestration.budget import (
    CALLS_PER_ISSUE,
    DETECTION_MAX_CALLS,
    MAX_SPARE_PER_ISSUE,
    BudgetError,
    CallBudget,
)
from backend.orchestration.workflow import run_workflow
from tests import orchestration_fakes as f


def after_detection(calls: int, max_calls: int = 37) -> CallBudget:
    budget = CallBudget(max_calls)
    for _ in range(calls):
        assert budget.take_detection()
    return budget


# --- Admission arithmetic ---


@pytest.mark.parametrize(("issues", "detection_calls", "admitted", "spares"), [
    (12, 1, 12, 0),  # 36 left: exactly 12 x 3, nothing spare
    (11, 1, 11, 3),  # 36 - 33 = 3 spares, dealt to the first three issues
    (10, 1, 10, 6),
    (4, 1, 4, 12),  # 36 - 12 = 24, but at most 3 spares each
    (1, 1, 1, 3),
    (12, 2, 11, 2),  # 35 left: floor(35 / 3) = 11 admitted, 2 spare
    (12, 6, 10, 1),  # 31 left: 10 admitted, 1 spare
    (0, 1, 0, 0),
])  # fmt: skip
def test_admission_is_min_n_and_floor_of_remaining_over_three(issues: int, detection_calls: int, admitted: int,
                                                               spares: int) -> None:  # fmt: skip
    budget = after_detection(detection_calls)
    granted = budget.admit(issues)
    assert len(granted) == admitted == min(issues, (37 - detection_calls) // CALLS_PER_ISSUE)
    assert sum(g.spare_granted for g in granted) == spares
    assert all(g.spare_granted <= MAX_SPARE_PER_ISSUE for g in granted)
    assert budget.used + CALLS_PER_ISSUE * admitted + spares <= 37


def test_spare_slots_are_dealt_round_robin_in_issue_order() -> None:
    granted = after_detection(1).admit(7)  # 36 - 21 = 15 spare, at most 3 each
    assert [g.spare_granted for g in granted] == [3, 2, 2, 2, 2, 2, 2]
    granted = after_detection(2).admit(11)  # 35 - 33 = 2 spare
    assert [g.spare_granted for g in granted] == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]


def test_the_exact_37_call_boundary_is_reached_and_never_passed() -> None:
    budget = after_detection(1)
    granted = budget.admit(12)
    for g in granted:
        for _ in range(CALLS_PER_ISSUE):
            g.take_normal()
    assert budget.used == 37
    assert not any(g.take_spare() for g in granted)
    with pytest.raises(BudgetError):
        granted[0].take_normal()
    with pytest.raises(BudgetError):
        budget._consume()  # the global guard itself


def test_detection_has_at_most_six_calls_and_none_after_admission() -> None:
    budget = CallBudget(37)
    assert [budget.take_detection() for _ in range(7)] == [True] * 6 + [False]
    assert budget.detection_used == DETECTION_MAX_CALLS == 6
    budget.admit(1)
    assert not CallBudget(37).admit(0) and not budget.take_detection()


def test_detection_never_exceeds_a_smaller_global_limit() -> None:
    budget = CallBudget(2)
    assert [budget.take_detection() for _ in range(3)] == [True, True, False]
    assert budget.admit(5) == []  # no room for even one issue


def test_issues_may_be_admitted_only_once() -> None:
    budget = after_detection(1)
    budget.admit(2)
    with pytest.raises(BudgetError):
        budget.admit(2)


def test_each_issue_uses_only_its_own_spare_slots() -> None:
    budget = after_detection(1)
    first, second = budget.admit(11)[:2]  # 3 spares: issues 1, 2 and 3 get one each
    assert first.take_spare() and not first.take_spare()  # its one slot only
    assert second.spare_left == 1  # untouched by the first issue's use
    assert second.take_spare()


def test_unused_slots_of_a_skipped_issue_are_not_reallocated() -> None:
    budget = after_detection(1)
    skipped, busy = budget.admit(11)[:2]  # issue 1 is skipped (no valid struggling session)
    assert skipped.spare_left == 1 and busy.spare_left == 1
    assert busy.take_spare() and not busy.take_spare()  # issue 1's slots never move to issue 2
    assert budget.used == 2


@pytest.mark.parametrize("bad", [0, 38, True, -1])
def test_the_global_limit_must_be_1_to_37(bad: int) -> None:
    with pytest.raises(ValueError):
        CallBudget(bad)


# --- In the workflow ---


def workflow(limits_fields: object = None, **scripts: object):  # type: ignore[no-untyped-def]
    evidence = f.pack()
    service = f.access(evidence)
    fakes = f.agents(**scripts)
    limits = limits_fields if hasattr(limits_fields, "max_calls") else f.fast_limits(**(limits_fields or {}))
    return f.run(run_workflow(f.request(service), service, fakes, evidence, limits)), fakes


def test_detection_correction_and_retries_count_against_its_six_calls() -> None:
    script = [f.invalid(), f.invalid()]  # the one correction is used; a second invalid reply fails detection
    result, fakes = workflow(detection=script)
    assert [c.attempt_kind for c in result.calls] == ["normal", "correction"]
    assert fakes.detection.seen[1].correction == ("invalid_output",)
    assert result.status == "failed" and result.issues == []

    transient = AgentCallError("transient", cost_usd=f.COST)
    result, _ = workflow(detection=[transient, transient, f.invalid()])
    assert [c.attempt_kind for c in result.calls[:4]] == ["normal", "retry", "retry", "correction"]
    assert result.status == "awaiting_review" and len(result.issues) == 2


TRANSIENT = AgentCallError("transient", cost_usd=f.COST)


def test_detection_can_use_all_six_calls_two_retries_on_each_attempt() -> None:
    # normal + 2 retries, invalid -> correction + 2 retries: the sixth call succeeds.
    result, fakes = workflow(detection=[TRANSIENT, TRANSIENT, f.invalid(), TRANSIENT, TRANSIENT])
    detection = [(c.attempt_kind, c.outcome) for c in result.calls if c.role == "detection"]
    assert detection == [("normal", "transient_error"), ("retry", "transient_error"), ("retry", "invalid_output"),
                         ("correction", "transient_error"), ("retry", "transient_error"), ("retry", "valid")]  # fmt: skip
    assert len(detection) == DETECTION_MAX_CALLS == 6
    assert [s.correction for s in fakes.detection.seen[3:]] == [("invalid_output",)] * 3  # retries keep the codes
    assert result.status == "awaiting_review" and len(result.issues) == 2
    assert [x.attempt for x in result.failures if x.stage == "detection"] == [1, 2, 3, 4, 5]


def test_detection_fails_after_six_calls_when_the_last_retry_also_fails() -> None:
    result, fakes = workflow(detection=[TRANSIENT, TRANSIENT, f.invalid(), TRANSIENT, TRANSIENT, TRANSIENT])
    assert len(result.calls) == len(fakes.detection.seen) == 6  # never a seventh
    assert result.status == "failed" and result.issues == []
    assert [x.code for x in result.failures if x.stage == "detection"][-1] == "transient_error"


def test_retries_of_the_first_attempt_are_exhausted_after_two() -> None:
    result, _ = workflow(detection=[TRANSIENT, TRANSIENT, TRANSIENT])
    assert [c.attempt_kind for c in result.calls] == ["normal", "retry", "retry"]  # no correction for an error
    assert result.status == "failed"


def test_retries_of_the_correction_are_exhausted_after_two() -> None:
    result, _ = workflow(detection=[f.invalid(), TRANSIENT, TRANSIENT, TRANSIENT])
    assert [c.attempt_kind for c in result.calls] == ["normal", "correction", "retry", "retry"]
    assert result.status == "failed"


def test_a_second_invalid_reply_ends_detection_whatever_retries_remain() -> None:
    result, _ = workflow(detection=[f.invalid(), TRANSIENT, f.invalid()])
    assert [c.attempt_kind for c in result.calls] == ["normal", "correction", "retry"]
    assert result.status == "failed"


def test_the_global_limit_still_caps_detection_retries() -> None:
    result, _ = workflow({"max_calls": 2}, detection=[TRANSIENT, TRANSIENT, TRANSIENT])
    assert len(result.calls) == 2
    assert result.status == "failed"


def test_an_issue_step_gets_two_retries_per_attempt_within_its_spare_slots() -> None:
    # 2 issues: 36 - 6 = 30 spare, capped at 3 each. Issue 1's journey: retry, retry, correction = 3 spares.
    result, _ = workflow(f.fast_limits(max_parallel=1), journey=[TRANSIENT, TRANSIENT, f.invalid(), TRANSIENT])
    first = [c.attempt_kind for c in result.calls if c.role == "journey" and c.issue_id == "ISS-001"]
    assert first == ["normal", "retry", "retry", "correction"]  # the correction's own retry has no slot left
    assert result.issues[0].gaps[0].code == "agent_failed"


def test_issue_corrections_use_only_their_own_spare_slots() -> None:
    # max_calls 8: 1 detection call, 7 left -> 2 issues admitted, 1 spare slot, dealt to issue 1.
    result, _ = workflow({"max_calls": 8}, journey=[f.invalid(), f.invalid()])  # both first journey replies fail
    journey = [(c.issue_id, c.attempt_kind) for c in result.calls if c.role == "journey"]
    assert sorted(journey) == [("ISS-001", "correction"), ("ISS-001", "normal"), ("ISS-002", "normal")]
    first, second = result.issues
    assert first.status == "complete"  # corrected with its own slot
    assert second.status == "not_run" and second.gaps[0].code == "agent_failed"  # no slot of its own
    assert len(result.calls) == 1 + 1 + 3 + 1 == 6  # issue 2's unused normal slots are not moved to issue 1


def test_a_tight_limit_admits_fewer_issues_and_lists_the_rest_as_left_out() -> None:
    result, fakes = workflow({"max_calls": 4})  # 1 detection call, then room for exactly 1 issue
    assert [i.issue.issue_id for i in result.issues] == ["ISS-001"]
    assert [i.issue_id for i in result.left_out] == ["ISS-002"]
    assert len(result.calls) == 4


def test_no_spare_slot_means_no_correction() -> None:
    result, _ = workflow({"max_calls": 4}, journey=[f.invalid()])
    issue = result.issues[0]
    assert [c.attempt_kind for c in result.calls if c.role == "journey"] == ["normal"]
    assert [(g.stage, g.code) for g in issue.gaps][0] == ("journey", "agent_failed")
    assert issue.status == "not_run"


def test_the_workflow_never_makes_more_than_37_calls() -> None:
    transient = AgentCallError("transient", cost_usd=f.COST)
    noisy = [transient, transient, f.invalid(), transient] * 3
    result, _ = workflow(detection=[transient, transient], journey=list(noisy), root_cause=list(noisy),
                         recommendation=list(noisy))  # fmt: skip
    assert len(result.calls) <= 37
    assert [c.call_index for c in result.calls] == list(range(1, len(result.calls) + 1))
