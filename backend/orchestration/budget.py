"""Call budget and synthetic cost ledger (M4c revision 5, O1-O3, O8). Pure arithmetic.

Calls: at most 37 per run, counting every invocation (normal, correction, retry). Detection
uses at most 6. After detection, each admitted issue reserves 3 normal calls (Agents 2, 3, 4):

    admitted  = min(n, (max_calls - calls_used) // 3)
    remaining = max_calls - calls_used - 3 * admitted

The remaining slots are spare slots, dealt round-robin in issue order (at most 3 per issue)
before any pipeline starts. An issue uses only its own slots; unused slots are never moved,
so the allocation does not depend on which pipeline finishes first.

Cost: money is Decimal. In M4c every cost is synthetic (fake agents report made-up values);
nothing here knows about providers, prices or real usage. The per-call reserve is an estimate
used only to decide whether a call may start; it is not a cap on what a call spends.
"""

from decimal import Decimal

from backend.orchestration.contracts import CostReport, Limits

DETECTION_MAX_CALLS = 6
CALLS_PER_ISSUE = 3
MAX_SPARE_PER_ISSUE = 3


class BudgetError(RuntimeError):
    """A slot was taken that was never granted. A programming error, never an agent's."""


class CallBudget:
    def __init__(self, max_calls: int) -> None:
        if isinstance(max_calls, bool) or not 1 <= max_calls <= 37:
            raise ValueError("max_calls must be 1 to 37")
        self.max_calls = max_calls
        self.used = 0
        self.detection_used = 0
        self._admitted = False
        self._reserved = 0  # normal and spare slots granted to issues, not yet used

    def _consume(self) -> None:
        if self.used >= self.max_calls:
            raise BudgetError("the global call limit would be exceeded")
        self.used += 1

    def take_detection(self) -> bool:
        """One detection invocation, if detection and the run both have room."""
        if self._admitted or self.detection_used >= DETECTION_MAX_CALLS or self.used >= self.max_calls:
            return False
        self._consume()
        self.detection_used += 1
        return True

    def admit(self, issue_count: int) -> list["IssueBudget"]:
        """Admit issues in order and deal spare slots, once, before any pipeline starts."""
        if self._admitted:
            raise BudgetError("issues were already admitted")
        self._admitted = True
        room = self.max_calls - self.used
        admitted = min(issue_count, room // CALLS_PER_ISSUE)
        remaining = room - CALLS_PER_ISSUE * admitted
        spares = [0] * admitted
        while remaining > 0 and admitted and any(s < MAX_SPARE_PER_ISSUE for s in spares):
            for i in range(admitted):
                if remaining and spares[i] < MAX_SPARE_PER_ISSUE:
                    spares[i] += 1
                    remaining -= 1
        self._reserved = CALLS_PER_ISSUE * admitted + sum(spares)
        return [IssueBudget(self, spare) for spare in spares]

    def _use_reserved(self) -> None:
        if self._reserved <= 0:
            raise BudgetError("no reserved slot is left")
        self._reserved -= 1
        self._consume()


class IssueBudget:
    """One issue's 3 normal calls and its own spare slots."""

    def __init__(self, budget: CallBudget, spare: int) -> None:
        self._budget = budget
        self.normal_left = CALLS_PER_ISSUE
        self.spare_granted = spare
        self.spare_left = spare

    def take_normal(self) -> None:
        if self.normal_left <= 0:
            raise BudgetError("this issue has no normal call left")
        self.normal_left -= 1
        self._budget._use_reserved()

    def take_spare(self) -> bool:
        if self.spare_left <= 0:
            return False
        self.spare_left -= 1
        self._budget._use_reserved()
        return True


class CostLedger:
    """Synthetic cost accounting. reported and estimated figures are never mixed."""

    def __init__(self, limits: Limits) -> None:
        self._limits = limits
        self.reported = Decimal("0")
        self.estimated = Decimal("0")
        self.largest_reported = Decimal("0")
        self.unknown = False
        self.over_reserve = 0

    def reserve(self) -> Decimal:
        """The estimate for the next call: never below the configured minimum, never falls."""
        return max(self._limits.cost_reserve_usd, self.largest_reported)

    def may_start(self) -> bool:
        """Admission: only while every cost is known and reported + reserve <= ceiling - buffer."""
        limit = self._limits.cost_ceiling_usd - self._limits.cost_buffer_usd
        return not self.unknown and self.reported + self.reserve() <= limit

    def record(self, cost: Decimal | None, reserve: Decimal) -> tuple[str, Decimal]:
        """Account for one finished invocation. Returns (cost_kind, amount)."""
        if cost is None or not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0:
            self.estimated += reserve
            self.unknown = True
            return "estimated", reserve
        self.reported += cost
        self.largest_reported = max(self.largest_reported, cost)
        if cost > reserve:
            self.over_reserve += 1
        return "reported", cost

    @property
    def ceiling_exceeded(self) -> bool:
        return self.reported > self._limits.cost_ceiling_usd

    def report(self) -> CostReport:
        complete = self.estimated == 0
        return CostReport(
            reported_usd=self.reported, estimated_unreported_usd=self.estimated,
            reported_plus_estimated_usd=self.reported + self.estimated, total_is_complete=complete,
            cost_uncertain=not complete, alert_reached=self.reported >= self._limits.cost_alert_usd,
            ceiling_exceeded=self.ceiling_exceeded, calls_over_reserve=self.over_reserve, cost_source="synthetic",
        )  # fmt: skip


class UnmeteredLedger:
    """Accounting for a run of stored, precomputed outputs (M4d).

    Those outputs were generated earlier, outside this program, in interactive Claude Code on a
    subscription. This program cannot see or measure that usage, so it records no amount at all:
    every figure is null, never zero, and there is no cost admission (no cost exists here).
    The call budget, deadlines and every other limit still apply; they live elsewhere.
    """

    unknown = False
    ceiling_exceeded = False

    def reserve(self) -> None:
        return None

    def may_start(self) -> bool:
        return True

    def record(self, cost: Decimal | None, reserve: Decimal | None) -> tuple[str, None]:
        if cost is not None or reserve is not None:
            raise ValueError("a not-metered call has no amounts")  # the workflow refuses such replies first
        return "not_metered", None

    def report(self) -> CostReport:
        return CostReport(
            reported_usd=None, estimated_unreported_usd=None, reported_plus_estimated_usd=None,
            total_is_complete=None, cost_uncertain=None, alert_reached=None, ceiling_exceeded=None,
            calls_over_reserve=None, cost_source="not_metered",
        )  # fmt: skip
