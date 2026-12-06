"""Master seeds, derived seeds, per-decision values and the seed-use rules."""

import copy
import itertools
import json
import pickle
from collections import Counter
from datetime import UTC, datetime

import pytest

from backend.simulation import seeds
from backend.simulation.seeds import (
    PURPOSES,
    MasterSeed,
    SeedLedger,
    SeedRefused,
    SeedUse,
    Stream,
    decision_value,
    derive,
)

NOW = datetime(2026, 12, 4, tzinfo=UTC)
TEST_SEED = MasterSeed.for_tests(1)
KEY = derive(TEST_SEED, "smoke-20-v1", "smoke", "order", 0)

# --- Fixed values: any change to the formulas breaks old plans, so it must fail here ---


def test_fixed_values_never_change() -> None:
    assert KEY.hex() == "c123cf9b0c1ff9ca9fee3e29aa189c942f215d7fafef4dd0aabaca1573ce9fb2"
    stream = Stream(KEY)
    assert [stream.below(1000) for _ in range(5)] == [543, 770, 765, 109, 212]
    assert decision_value(KEY.hex(), 3, "read", 1) == 0.5984921303488966
    assert TEST_SEED.fingerprint() == (
        "ca000003323ca7312b0904aa2866b91d5026e8e57d844c72ee2223ca2d4a4721"
    )


# --- The master seed never shows itself ---


def test_new_seeds_are_random_and_real() -> None:
    first, second = MasterSeed.generate(), MasterSeed.generate()
    assert not first.is_test and first.fingerprint() != second.fingerprint()


def test_test_seeds_repeat_and_are_marked() -> None:
    assert MasterSeed.for_tests(7).fingerprint() == MasterSeed.for_tests(7).fingerprint()
    assert MasterSeed.for_tests(7).is_test


REPLAY = MasterSeed.from_recorded_hex(MasterSeed.generate().export_for_answer_key())


@pytest.mark.parametrize(
    "seed", [MasterSeed.generate(), TEST_SEED, REPLAY], ids=["real", "test", "replay"]
)
def test_seed_value_never_appears_in_text(seed: MasterSeed) -> None:
    secret = seed.export_for_answer_key()
    for text in (repr(seed), str(seed), f"{seed}", f"{seed!r}", f"{seed:>40}"):
        assert secret not in text and text.startswith("MasterSeed(")
    assert secret not in repr([seed]) and secret not in repr({"seed": seed})
    assert secret not in seed.fingerprint()
    with pytest.raises(TypeError):
        json.dumps(seed)
    with pytest.raises(TypeError):
        pickle.dumps(seed)
    assert not hasattr(seed, "__dict__")


@pytest.mark.parametrize("seed", [MasterSeed.generate(), TEST_SEED, REPLAY], ids=["real", "test", "replay"])
def test_seed_cannot_be_serialised_or_copied(seed: MasterSeed) -> None:  # D3
    for attempt in (
        seed.__getstate__,
        lambda: seed.__reduce__(),
        lambda: seed.__reduce_ex__(2),
        lambda: copy.copy(seed),
        lambda: copy.deepcopy(seed),
        lambda: pickle.dumps(seed, protocol=0),
        lambda: pickle.dumps(seed, protocol=pickle.HIGHEST_PROTOCOL),
    ):
        with pytest.raises(TypeError):
            attempt()


def test_seeds_are_made_only_by_the_class_methods() -> None:
    with pytest.raises(TypeError):
        MasterSeed(b"\x00" * 16, origin="generated")


def test_seed_value_cannot_change_through_its_input() -> None:
    """A changeable buffer is refused, so nobody can keep a handle on the seed's bytes."""
    buffer = bytearray(16)
    for changeable in (buffer, memoryview(buffer)):
        with pytest.raises(TypeError, match="not a changeable buffer"):
            MasterSeed(changeable, origin="test", _token=seeds._CREATE)  # type: ignore[arg-type]
    seed = MasterSeed(bytes(buffer), origin="test", _token=seeds._CREATE)
    before = seed.fingerprint()
    buffer[:] = b"\xff" * 16  # changing the original input afterwards changes nothing
    assert seed.fingerprint() == before and seed.export_for_answer_key() == "00" * 16


def test_origin_is_fixed_when_the_seed_is_made() -> None:  # D1
    assert (MasterSeed.generate().origin, TEST_SEED.origin, REPLAY.origin) == (
        "generated", "test", "replay"
    )  # fmt: skip
    seed = MasterSeed.for_tests(1)
    for name, value in [("is_test", False), ("origin", "generated"),
                        ("_MasterSeed__origin", "generated"), ("_MasterSeed__value", b"0" * 16),
                        ("anything", 1)]:  # fmt: skip
        with pytest.raises(AttributeError):
            setattr(seed, name, value)
    for name in ("_MasterSeed__origin", "_MasterSeed__value"):
        with pytest.raises(AttributeError):
            delattr(seed, name)
    assert seed.is_test and seed.origin == "test"


def test_recorded_seed_rebuilds_the_same_streams() -> None:
    real = MasterSeed.generate()
    again = MasterSeed.from_recorded_hex(real.export_for_answer_key())
    assert again.origin == "replay" and not again.is_test
    assert derive(real, "standard-500-v3", "main", "order") == derive(
        again, "standard-500-v3", "main", "order"
    )
    for bad in ("", "AB" * 16, "zz" * 16, "ab" * 15):
        with pytest.raises(ValueError):
            MasterSeed.from_recorded_hex(bad)


# --- Separate streams ---


def test_every_input_changes_the_derived_seed() -> None:
    base = ("smoke-20-v1", "smoke", "order", 0)
    variants = [
        ("standard-500-v1", "smoke", "order", 0),
        ("smoke-20-v1", "main", "order", 0),
        ("smoke-20-v1", "smoke", "codes", 0),
        ("smoke-20-v1", "smoke", "order", 1),
    ]
    results = {derive(TEST_SEED, *base)} | {derive(TEST_SEED, *v) for v in variants}
    results.add(derive(MasterSeed.for_tests(2), *base))
    assert len(results) == 6


@pytest.mark.parametrize(
    ("version", "purpose", "stream", "number"),
    [("v1", "practice", "order", 0), ("v 1", "main", "order", 0),
     ("v1", "main", "Order", 0), ("v1", "main", "order", -1),
     ("v1", "main", "order", True)],  # fmt: skip
)
def test_unknown_stream_inputs_are_refused(
    version: str, purpose: str, stream: str, number: int
) -> None:
    with pytest.raises(ValueError):
        derive(TEST_SEED, version, purpose, stream, number)


def test_stream_numbers_are_in_range_and_even() -> None:
    stream = Stream(KEY)
    draws = [stream.below(6) for _ in range(6000)]
    assert set(draws) == set(range(6))
    assert all(850 < count < 1150 for count in Counter(draws).values())
    with pytest.raises(ValueError):
        stream.below(0)


def test_shuffle_keeps_every_item_and_repeats_exactly() -> None:
    items = list(range(50))
    first, again = Stream(KEY).shuffle(items), Stream(KEY).shuffle(items)
    assert first == again and sorted(first) == items and first != items


# --- Per-decision values ---


def test_values_are_between_0_and_1() -> None:
    values = [decision_value(KEY.hex(), step, "read", n) for step in range(20) for n in (1, 2)]
    assert all(0 <= v < 1 for v in values) and len(set(values)) == len(values)


def test_extra_retries_in_one_half_change_nothing_else() -> None:
    """The fault half retries three times at step 2; the control half never does."""
    seed = KEY.hex()

    def run(retries: int) -> dict[tuple[int, str, int], float]:
        made = {}
        plan = [(1, "read")] + [(2, "retry")] * retries + [(3, "read"), (3, "help"), (4, "read")]
        counts: Counter[tuple[int, str]] = Counter()
        for step, kind in plan:
            counts[(step, kind)] += 1
            key = (step, kind, counts[(step, kind)])
            made[key] = decision_value(seed, *key)
        return made

    fault_half, control_half = run(retries=3), run(retries=0)
    for key, value in control_half.items():
        assert fault_half[key] == value, key
    assert {k for k in fault_half if k[1] == "retry"} == {(2, "retry", n) for n in (1, 2, 3)}


def test_different_choices_and_counts_give_different_values() -> None:
    seed = KEY.hex()
    values = {
        decision_value(seed, step, kind, count)
        for step, kind, count in itertools.product(range(3), ("read", "retry"), (1, 2))
    }
    assert len(values) == 12


@pytest.mark.parametrize(
    ("seed", "step", "kind", "count"),
    [("ab", 1, "read", 1), (KEY.hex(), -1, "read", 1), (KEY.hex(), True, "read", 1),
     (KEY.hex(), 1, "Read", 1), (KEY.hex(), 1, "read it", 1), (KEY.hex(), 1, "read", 0)],  # fmt: skip
)
def test_unstable_choice_names_are_refused(seed: str, step: int, kind: str, count: int) -> None:
    with pytest.raises(ValueError):
        decision_value(seed, step, kind, count)


# --- Seed-use ledger rules ---

RUN = "RUN-TEST-0001"


def history(seed: MasterSeed, purpose: str, version: str = "older-plan-v1") -> SeedUse:
    """A ledger line from an earlier run, as the answer key would load it."""
    return SeedUse(seed.fingerprint(), purpose, version, "RUN-EARLIER", NOW)


def test_test_seeds_never_create_or_enter_a_real_run() -> None:
    ledger = SeedLedger()
    with pytest.raises(SeedRefused, match="test seeds"):
        ledger.check(TEST_SEED)
    with pytest.raises(SeedRefused, match="test seeds"):
        ledger.record(TEST_SEED, "smoke", "smoke-20-v3", RUN, NOW)
    assert ledger.uses() == ()


def test_replayed_seeds_never_create_a_run() -> None:  # D1
    ledger = SeedLedger()
    with pytest.raises(SeedRefused, match="replayed seed"):
        ledger.record(REPLAY, "main", "standard-500-v3", RUN, NOW)
    assert ledger.uses() == ()


def test_test_seed_value_cannot_be_passed_off_as_real() -> None:  # D1: the laundering path
    laundered = MasterSeed.from_recorded_hex(TEST_SEED.export_for_answer_key())
    assert laundered.fingerprint() == TEST_SEED.fingerprint() and not laundered.is_test
    with pytest.raises(SeedRefused):
        SeedLedger().record(laundered, "main", "standard-500-v3", RUN, NOW)


APPROVED = [("smoke", "smoke-20-v3"), ("main", "standard-500-v3")]


@pytest.mark.parametrize(("first", "second"), list(itertools.product(PURPOSES, APPROVED)))
def test_any_earlier_use_blocks_every_approved_run(first: str, second: tuple[str, str]) -> None:
    """A seed used once, for any purpose, is refused for every run that could be recorded."""
    seed = MasterSeed.generate()
    ledger = SeedLedger([history(seed, first)])
    SeedLedger().record(MasterSeed.generate(), *second, RUN, NOW)  # the request itself is valid
    with pytest.raises(SeedRefused, match=f"already used for a {first} run"):
        ledger.record(seed, *second, RUN, NOW)
    assert len(ledger.uses()) == 1


def test_reuse_is_reported_before_a_bad_plan_version() -> None:
    """The order is deliberate: the refusal names the earlier run, not the version."""
    seed = MasterSeed.generate()
    ledger = SeedLedger([history(seed, "tuning")])
    with pytest.raises(SeedRefused, match="already used for a tuning run"):
        ledger.record(seed, "tuning", "tuning-120-v1", RUN, NOW)  # version not approved either


def test_one_run_id_takes_one_seed() -> None:  # N2
    ledger = SeedLedger()
    ledger.record(MasterSeed.generate(), "main", "standard-500-v3", RUN, NOW)
    with pytest.raises(SeedRefused, match=f"run {RUN} already has a seed"):
        ledger.record(MasterSeed.generate(), "main", "standard-500-v3", RUN, NOW)
    with pytest.raises(SeedRefused, match="already has a seed"):  # also from an earlier run
        SeedLedger([history(MasterSeed.generate(), "tuning")]).record(
            MasterSeed.generate(), "smoke", "smoke-20-v3", "RUN-EARLIER", NOW
        )
    assert len(ledger.uses()) == 1


def test_loaded_ledger_refuses_one_run_twice() -> None:  # N2
    lines = [SeedUse("a" * 64, "main", "standard-500-v3", RUN, NOW),
             SeedUse("b" * 64, "smoke", "smoke-20-v3", RUN, NOW)]  # fmt: skip
    with pytest.raises(ValueError, match="one run twice"):
        SeedLedger(lines)


@pytest.mark.parametrize(
    ("first", "second"),
    [(("smoke", "smoke-20-v3"), ("main", "standard-500-v3")),
     (("main", "standard-500-v3"), ("smoke", "smoke-20-v3")),
     (("main", "standard-500-v3"), ("main", "standard-500-v3"))],  # fmt: skip
)
def test_reuse_is_refused_after_recording(first: tuple[str, str], second: tuple[str, str]) -> None:
    ledger, seed = SeedLedger(), MasterSeed.generate()
    ledger.record(seed, *first, RUN, NOW)
    with pytest.raises(SeedRefused, match=f"already used for a {first[0]} run"):
        ledger.record(seed, *second, "RUN-TEST-0002", NOW)
    assert len(ledger.uses()) == 1


def test_tuning_seed_is_refused_for_the_main_run_after_reloading() -> None:
    seed = MasterSeed.generate()
    reloaded = MasterSeed.from_recorded_hex(seed.export_for_answer_key())
    with pytest.raises(SeedRefused, match="tuning"):
        SeedLedger([history(seed, "tuning", "tuning-120-v1")]).check(reloaded)
    with pytest.raises(SeedRefused, match="tuning"):
        SeedLedger([history(seed, "tuning", "tuning-120-v1")]).check(seed)


def test_ledger_lines_hold_a_fingerprint_never_the_seed() -> None:
    seed = MasterSeed.generate()
    use = SeedLedger().record(seed, "main", "standard-500-v3", RUN, NOW)
    assert set(vars(use)) == {"fingerprint", "purpose", "plan_version", "run_id", "created_at"}
    assert seed.export_for_answer_key() not in repr(use)
    assert use.fingerprint == seed.fingerprint() and len(use.fingerprint) == 64


@pytest.mark.parametrize(
    ("purpose", "version", "match"),
    [("main", "smoke-20-v3", "not an approved main plan"),  # D8: purpose and version disagree
     ("smoke", "standard-500-v3", "not an approved smoke plan"),
     ("main", "standard-500-v1", "not an approved main plan"),  # retired versions
     ("main", "standard-500-v2", "not an approved main plan"),
     ("smoke", "smoke-20-v2", "not an approved smoke plan"),
     ("tuning", "tuning-120-v1", "not an approved tuning plan"),  # no tuning plan approved yet
     ("main", "plan-v1", "not an approved main plan"),
     ("practice", "standard-500-v3", "unknown purpose")],  # fmt: skip
)
def test_ledger_refuses_purpose_and_version_that_do_not_match(
    purpose: str, version: str, match: str
) -> None:
    ledger = SeedLedger()
    with pytest.raises(ValueError, match=match):
        ledger.record(MasterSeed.generate(), purpose, version, RUN, NOW)
    assert ledger.uses() == ()


@pytest.mark.parametrize("run_id", ["not a run id", "run-lowercase", "RUN-", "SES-ABC123", "RUN-A B", ""])
def test_ledger_refuses_malformed_run_ids(run_id: str) -> None:  # D8
    ledger = SeedLedger()
    with pytest.raises(ValueError):
        ledger.record(MasterSeed.generate(), "main", "standard-500-v3", run_id, NOW)
    assert ledger.uses() == ()


def test_ledger_refuses_bad_entries() -> None:
    with pytest.raises(ValueError, match="time zone"):
        SeedLedger().record(MasterSeed.generate(), "main", "standard-500-v3", RUN,
                            datetime(2026, 1, 1))  # fmt: skip
    use = SeedUse("f" * 64, "main", "standard-500-v3", RUN, NOW)
    with pytest.raises(ValueError, match="twice"):
        SeedLedger([use, use])


@pytest.mark.parametrize(
    "bad",
    [SeedUse("F" * 64, "main", "v", RUN, NOW), SeedUse("f" * 63, "main", "v", RUN, NOW),
     SeedUse("f" * 64, "practice", "v", RUN, NOW), SeedUse("f" * 64, "main", "v", "nope", NOW),
     SeedUse("f" * 64, "main", "v", RUN, datetime(2026, 1, 1))],  # fmt: skip
)
def test_loaded_ledger_lines_are_checked(bad: SeedUse) -> None:  # D8
    with pytest.raises(ValueError):
        SeedLedger([bad])
