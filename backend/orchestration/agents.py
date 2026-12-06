"""The interface every specialist agent implements, and the set of exactly four agents.

The interface is provider-independent: it names no model, SDK or API. In M4c every agent is a
fake used in tests; no real model is ever called and no API is billed.

Contract for implementers (enforced by the workflow in a later phase, not by this module):
- run() is a coroutine and cooperates with cancellation: it passes CancelledError on and never
  blocks the event loop.
- Anything run() starts finishes before run() returns or raises.
- The reply is raw: the orchestrator validates it before anything else sees it.
"""

import inspect
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import Field

from backend.orchestration.contracts import ROLES, AgentTask, Contract, FailureCode, Role
from backend.orchestration.tools import EvidenceTools


class AgentReply(Contract):
    """What one agent call returns. cost_usd is None when no cost was reported."""

    output: dict[str, Any]
    cost_usd: Decimal | None = Field(default=None, ge=0)
    refused: bool = False


ErrorKind = Literal["transient", "refusal", "error", "pending", "integrity"]
ERROR_KINDS: tuple[str, ...] = ("transient", "refusal", "error", "pending", "integrity")


class AgentCallError(Exception):
    """An agent call that ended without a reply. Carries a reported cost only if there was one.

    pending:   (stored-output agents) the output for this task does not exist yet. Only
               meaningful in a not-metered run; in a synthetic run it is an ordinary agent error.
    integrity: (stored-output agents) the stored output, its task or its evidence does not match
               what this run serves. Never retried; the workflow fails.
    ref:       optional task key (64 lowercase hex characters) for pending and integrity.
    """

    def __init__(self, kind: ErrorKind, cost_usd: Decimal | None = None, ref: str | None = None) -> None:
        if kind not in ERROR_KINDS:
            raise ValueError("kind must be transient, refusal, error, pending or integrity")
        if cost_usd is not None and (
            not isinstance(cost_usd, Decimal) or not cost_usd.is_finite() or cost_usd < 0
        ):
            raise ValueError("a reported cost must be a finite, non-negative Decimal")
        if ref is not None and (not isinstance(ref, str) or len(ref) != 64 or set(ref) - set("0123456789abcdef")):
            raise ValueError("ref must be a task key: 64 lowercase hex characters")
        if ref is not None and kind not in ("pending", "integrity"):
            raise ValueError("only pending and integrity errors carry a task key")
        super().__init__(kind)
        self.kind = kind
        self.cost_usd = cost_usd
        self.ref = ref


@runtime_checkable
class SpecialistAgent(Protocol):
    role: Role

    async def run(
        self, task: AgentTask, tools: EvidenceTools, correction_codes: tuple[FailureCode, ...] | None
    ) -> AgentReply: ...


@dataclass(frozen=True)
class AgentSet:
    """Exactly the four agents, each in its own role, each a distinct object."""

    detection: SpecialistAgent
    journey: SpecialistAgent
    root_cause: SpecialistAgent
    recommendation: SpecialistAgent

    def __post_init__(self) -> None:
        agents = [getattr(self, f.name) for f in fields(self)]
        for name, agent in zip(ROLES, agents, strict=True):
            if agent is None:
                raise ValueError(f"the {name} agent is missing")
            if getattr(agent, "role", None) != name:
                raise ValueError(f"the {name} slot holds an agent with a different role")
            if not inspect.iscoroutinefunction(getattr(agent, "run", None)):
                raise TypeError(f"the {name} agent's run must be a coroutine function")
        if len({id(a) for a in agents}) != len(agents):
            raise ValueError("one object cannot fill two roles")

    def for_role(self, role: Role) -> SpecialistAgent:
        if role not in ROLES:
            raise ValueError("unknown role")
        agent: SpecialistAgent = getattr(self, role)
        return agent
