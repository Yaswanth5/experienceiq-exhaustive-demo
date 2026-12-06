"""Master seeds, derived seeds, repeatable random numbers, and the seed-use rules.

Hidden data: agents must never import this module or see anything it makes.

Nothing here uses Python's `random` module. Its methods may change between Python
versions; these functions are built on SHA-256 and HMAC, so a plan made today can be
rebuilt exactly later.
"""

import hashlib
import hmac
import re
import secrets
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, NoReturn, TypeVar, get_args

from pydantic import TypeAdapter

from backend.tracking.schemas import RunId

Purpose = Literal["smoke", "tuning", "main", "reserve"]
PURPOSES: tuple[str, ...] = get_args(Purpose)

# Approved plan versions and the one purpose each serves. Tuning and reserve plans are
# not approved yet, so no new run can be recorded for them.
PLAN_VERSIONS: dict[str, str] = {"smoke-20-v3": "smoke", "standard-500-v3": "main"}

# Where a seed came from. Only "generated" seeds may create a real run.
Origin = Literal["generated", "test", "replay"]
ORIGINS: tuple[str, ...] = get_args(Origin)
_RUN_ID: TypeAdapter[str] = TypeAdapter(RunId)

_SEED_BYTES = 16  # 128 bits
_FINGERPRINT_LABEL = b"eiq-seed-fingerprint|v1|"
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_STREAM = re.compile(r"^[a-z][a-z_]{0,19}$")
_CREATE = object()  # only the class methods below may make a seed

T = TypeVar("T")


class MasterSeed:
    """One run's master seed. It never shows its value in text, logs or errors.

    Its origin is fixed when it is made and cannot be changed afterwards:
    - "generated": new random bits; the only kind that may create a real run.
    - "test": a fixed, publicly known seed for tests.
    - "replay": read back from the answer key, only to rebuild an old plan.
    """

    __slots__ = ("__value", "__origin")

    def __init__(self, value: bytes, *, origin: str, _token: object = None) -> None:
        if _token is not _CREATE:
            raise TypeError("use MasterSeed.generate() or MasterSeed.for_tests()")
        if type(value) is not bytes:  # a bytearray could be changed after the seed is made
            raise TypeError("a master seed is made from bytes, not a changeable buffer")
        if len(value) != _SEED_BYTES:
            raise ValueError("a master seed has 16 bytes")
        if origin not in ORIGINS:
            raise ValueError("unknown seed origin")
        object.__setattr__(self, "_MasterSeed__value", value)
        object.__setattr__(self, "_MasterSeed__origin", origin)

    def __setattr__(self, name: str, value: object) -> NoReturn:
        raise AttributeError("a master seed cannot be changed")

    def __delattr__(self, name: str) -> NoReturn:
        raise AttributeError("a master seed cannot be changed")

    @property
    def origin(self) -> str:
        return self.__origin

    @property
    def is_test(self) -> bool:
        return self.__origin == "test"

    @classmethod
    def generate(cls) -> "MasterSeed":
        """A new random seed for a real run."""
        return cls(secrets.token_bytes(_SEED_BYTES), origin="generated", _token=_CREATE)

    @classmethod
    def for_tests(cls, number: int) -> "MasterSeed":
        """A fixed seed for tests. It can never be recorded or create a real run."""
        if not isinstance(number, int) or isinstance(number, bool):
            raise TypeError("test seed numbers are whole numbers")
        value = hashlib.sha256(f"eiq-test-seed|{number}".encode()).digest()[:_SEED_BYTES]
        return cls(value, origin="test", _token=_CREATE)

    @classmethod
    def from_recorded_hex(cls, text: str) -> "MasterSeed":
        """Rebuild a run's seed from the answer key, only to reproduce its plan.

        The result can never create a new run, so a test seed's value cannot be passed
        off as a real seed this way.
        """
        if not re.fullmatch(r"[0-9a-f]{32}", text):
            raise ValueError("a recorded seed is 32 lower-case hex characters")
        return cls(bytes.fromhex(text), origin="replay", _token=_CREATE)

    def fingerprint(self) -> str:
        """Identifies the seed in the ledger. The seed cannot be worked out from it."""
        return hashlib.sha256(_FINGERPRINT_LABEL + self.__value).hexdigest()

    def export_for_answer_key(self) -> str:
        """The seed as text. Only the answer-key writer may call this."""
        return self.__value.hex()

    def _key(self) -> bytes:
        return self.__value

    def __repr__(self) -> str:
        return {"test": "MasterSeed(test)", "replay": "MasterSeed(replay)"}.get(
            self.__origin, "MasterSeed(hidden)"
        )

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce__(self) -> NoReturn:
        raise TypeError("a master seed cannot be pickled or copied out")

    def __getstate__(self) -> NoReturn:
        raise TypeError("a master seed cannot be pickled or copied out")


def derive(seed: MasterSeed, plan_version: str, purpose: str, stream: str, number: int = 0) -> bytes:
    """A separate 32-byte seed for one stream. Same inputs, same result, on any computer."""
    if purpose not in PURPOSES:
        raise ValueError(f"unknown purpose {purpose!r}")
    if not _STREAM.fullmatch(stream) or not re.fullmatch(r"[a-z0-9.-]{1,40}", plan_version):
        raise ValueError("stream and plan version must be short fixed names")
    if not isinstance(number, int) or isinstance(number, bool) or number < 0:
        raise ValueError("stream number must be a whole number from 0")
    message = f"eiq-plan|{plan_version}|{purpose}|{stream}|{number}".encode()
    return hmac.new(seed._key(), message, hashlib.sha256).digest()


class Stream:
    """Repeatable random numbers from a 32-byte key: SHA-256 of the key and a counter."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("a stream key has 32 bytes")
        self._key = key
        self._counter = 0

    def _next(self) -> int:
        block = hashlib.sha256(self._key + self._counter.to_bytes(8, "big")).digest()
        self._counter += 1
        return int.from_bytes(block[:8], "big")

    def below(self, limit: int) -> int:
        """A whole number from 0 to limit - 1, every value equally likely."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        span = 1 << 64
        fair = span - span % limit  # draws at or above this would favour small numbers
        while True:
            value = self._next()
            if value < fair:
                return value % limit

    def shuffle(self, items: Iterable[T]) -> list[T]:
        """A new list in shuffled order (Fisher-Yates)."""
        result = list(items)
        for index in range(len(result) - 1, 0, -1):
            other = self.below(index + 1)
            result[index], result[other] = result[other], result[index]
        return result

    def pick(self, items: Sequence[T]) -> T:
        return items[self.below(len(items))]


def decision_value(behaviour_seed: str, step: int, kind: str, count: int = 1) -> float:
    """A number from 0 up to 1 for one named choice. No shared sequence is used up.

    Each value depends only on the session's behaviour seed, the step's index in its
    scenario, a stable choice name such as "read" or "retry", and how many times that
    choice was already made in that step. Extra retries in one session therefore never
    change any other choice, and both halves of a pair get the same value for the same
    choice.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", behaviour_seed):
        raise ValueError("behaviour seed must be 64 lower-case hex characters")
    if not isinstance(step, int) or isinstance(step, bool) or step < 0:
        raise ValueError("step must be a whole number from 0")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError("count must be a whole number from 1")
    if not _NAME.fullmatch(kind):
        raise ValueError("choice names are short lower-case words, such as 'read'")
    message = f"eiq-decision|v1|{step}|{kind}|{count}".encode()
    digest = hmac.new(bytes.fromhex(behaviour_seed), message, hashlib.sha256).digest()
    return (int.from_bytes(digest[:8], "big") >> 11) / (1 << 53)


# --- Seed-use ledger rules ---


class SeedRefused(Exception):
    """This seed may not create a real run."""


@dataclass(frozen=True)
class SeedUse:
    """One line of the ledger. It holds a fingerprint, never the seed."""

    fingerprint: str
    purpose: str
    plan_version: str
    run_id: str
    created_at: datetime


def _check_row(fingerprint: str, purpose: str, run_id: str, created_at: datetime) -> None:
    """Rules every ledger line must meet, whether new or loaded from earlier runs."""
    if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("a fingerprint is 64 lower-case hex characters")
    if purpose not in PURPOSES:
        raise ValueError(f"unknown purpose {purpose!r}")
    _RUN_ID.validate_python(run_id)  # raises ValueError for a malformed run ID
    if created_at.tzinfo is None:
        raise ValueError("created_at needs a time zone")


class SeedLedger:
    """The rules, kept in memory.

    One seed makes one run, and one run has one seed. The answer key will later hold the
    same rules with unique fingerprint and run ID columns, and reserve each seed inside
    one transaction, so two runs can never claim one seed.
    Lines loaded from earlier runs are checked for shape only, so that a seed used by a
    tuning run is still refused later; new lines must also name an approved plan.
    """

    def __init__(self, uses: Iterable[SeedUse] = ()) -> None:
        self._uses: dict[str, SeedUse] = {}
        for use in uses:
            _check_row(use.fingerprint, use.purpose, use.run_id, use.created_at)
            if use.fingerprint in self._uses:
                raise ValueError("the ledger lists one seed twice")
            if self._has_run(use.run_id):
                raise ValueError("the ledger lists one run twice")
            self._uses[use.fingerprint] = use

    def _has_run(self, run_id: str) -> bool:
        return any(use.run_id == run_id for use in self._uses.values())

    def check(self, seed: MasterSeed) -> None:
        if seed.origin == "test":
            raise SeedRefused("test seeds cannot create real runs")
        earlier = self._uses.get(seed.fingerprint())
        if earlier is not None:
            raise SeedRefused(f"this seed was already used for a {earlier.purpose} run")
        if seed.origin != "generated":
            raise SeedRefused("a replayed seed can only rebuild an old plan, not create a run")

    def record(
        self,
        seed: MasterSeed,
        purpose: str,
        plan_version: str,
        run_id: str,
        created_at: datetime,
    ) -> SeedUse:
        """Check and record in one call, so nothing can slip in between."""
        self.check(seed)
        _check_row(seed.fingerprint(), purpose, run_id, created_at)
        if PLAN_VERSIONS.get(plan_version) != purpose:
            raise ValueError(f"{plan_version!r} is not an approved {purpose} plan version")
        if self._has_run(run_id):
            raise SeedRefused(f"run {run_id} already has a seed")
        use = SeedUse(seed.fingerprint(), purpose, plan_version, run_id, created_at)
        self._uses[use.fingerprint] = use
        return use

    def uses(self) -> tuple[SeedUse, ...]:
        return tuple(self._uses.values())
