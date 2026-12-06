"""Task ownership, per-call timeouts and cancellation (M4c revision 5, with the O2 clarification).

The supervisor creates and keeps every task of one workflow: issue pipelines and agent calls.

Cancellation in asyncio is cooperative. task.cancel() only asks: CancelledError is raised at the
task's next await. Nothing here can stop Python code that never awaits.

At a call timeout the call is cancelled and given cancel_grace_s to finish:
- it finishes: the call timed out (its output, if any, is discarded);
- it is still alive: AgentUnresponsive. The workflow then cancels everything else and raises
  WorkflowAborted with the handles of every task still alive. It never returns normally while
  a child task is alive, and it never waits indefinitely.

Not handled, and not detectable: an agent that blocks the event loop (a busy loop, time.sleep,
blocking input/output). While it runs, no timer fires, so no timeout can happen. Stopping such
code needs a process boundary (M4d), which asyncio cannot provide.
"""

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any, Literal

from backend.orchestration.contracts import WorkflowResult


class AgentUnresponsive(Exception):
    """An agent call survived cancellation and the grace period."""

    def __init__(self, task: "asyncio.Task[Any]") -> None:
        super().__init__("agent_unresponsive")
        self.task = task


class WorkflowAborted(Exception):
    """The workflow failed with tasks still alive.

    result: the failed result, with validated partial work and every cost already accounted for.
    unterminated: the live task handles. The caller owns them and the event loop, and must not
    start another workflow in this process.
    """

    def __init__(self, result: WorkflowResult, unterminated: tuple["asyncio.Task[Any]", ...]) -> None:
        super().__init__("workflow_aborted")
        self.result = result
        self.unterminated = unterminated


@dataclass(frozen=True)
class CallOutcome:
    kind: Literal["returned", "raised", "timeout"]
    value: Any = None  # the return value, when kind is "returned"
    error: BaseException | None = None  # the exception, when kind is "raised"


class TaskSupervisor:
    def __init__(self, cancel_grace_s: float) -> None:
        if not cancel_grace_s > 0:
            raise ValueError("the cancellation grace must be positive")
        self._grace = cancel_grace_s
        self._tasks: list[asyncio.Task[Any]] = []

    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> "asyncio.Task[Any]":
        task = asyncio.get_running_loop().create_task(coro, name=name)
        self._tasks.append(task)
        return task

    @property
    def tasks(self) -> tuple["asyncio.Task[Any]", ...]:
        return tuple(self._tasks)

    def alive(self) -> tuple["asyncio.Task[Any]", ...]:
        return tuple(t for t in self._tasks if not t.done())

    async def run_call(self, coro: Coroutine[Any, Any, Any], timeout_s: float, name: str) -> CallOutcome:
        """Run one agent call under its own timeout. Raises AgentUnresponsive after the grace."""
        task = self.spawn(coro, name)
        try:
            done, _ = await asyncio.wait({task}, timeout=timeout_s)
        except asyncio.CancelledError:
            task.cancel()  # the pipeline itself is being cancelled: the call must not outlive it
            raise
        if done:
            return _outcome(task)
        task.cancel()
        done, _ = await asyncio.wait({task}, timeout=self._grace)
        if not done:
            raise AgentUnresponsive(task)
        _outcome(task)  # retrieve any exception, then discard it
        return CallOutcome("timeout")

    async def cancel_all(self) -> tuple["asyncio.Task[Any]", ...]:
        """Cancel every live task, wait at most the grace period, and return those still alive."""
        alive = self.alive()
        for task in alive:
            task.cancel()
        if alive:
            await asyncio.wait(alive, timeout=self._grace)
        for task in alive:
            if task.done():
                _outcome(task)
        return self.alive()


def _outcome(task: "asyncio.Task[Any]") -> CallOutcome:
    if task.cancelled():
        return CallOutcome("raised", error=asyncio.CancelledError())
    error = task.exception()
    if error is not None:
        return CallOutcome("raised", error=error)
    return CallOutcome("returned", value=task.result())
