"""Stored-output agents (M4d): one implementation for all four roles.

A StoredOutputAgent answers from a verified, in-memory snapshot of the store (StoredData). It
never opens a file, a network connection or a model. For each call it:

1. computes the task key from the task, the correction codes and the bound run;
2. fetches its evidence through the call's own facade: the fixed fetch, then exactly the
   accepted requests in their recorded order;
3. if an output is stored for that key: checks its identity and evidence hash, then returns it
   (with no cost: a not-metered run). The workflow validates it like any other reply;
4. if not: records a PendingWork in the explicit PendingCollector and raises "pending".

Any mismatch (identity, evidence, requests) raises the distinct "integrity" outcome, never an
ordinary agent error. The collector is owned and read by the trusted caller after the run.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from backend.orchestration.agents import AgentCallError, AgentReply, AgentSet
from backend.orchestration.contracts import ROLES, AgentTask, CauseTask, DetectionTask, JourneyTask, Role
from backend.orchestration.tools import EvidenceTools, ToolError
from backend.precomputed.evidence import evidence_sha256, fixed_fetch, requested_fetch
from backend.precomputed.store import StoredData, Versions, canonical, preimage, sha256, task_key, thawed


@dataclass(frozen=True)
class PendingWork:
    """Everything needed to write one bundle, built by one invocation from its own values.

    JSON fields are canonical strings, so an entry can never change after it is made."""

    key: str
    role: Role
    issue_id: str | None
    attempt_kind: str  # "normal" or "correction"
    correction_codes: tuple[str, ...] | None
    preimage_json: str
    task_json: str
    evidence_json: str  # the fixed calls and responses, in order
    evidence_sha256: str
    calls_used: int
    rejected_output_json: str | None = None
    rejected_output_sha256: str | None = None


@dataclass(frozen=True)
class Returned:
    """A stored output this run returned to the workflow (to record how it was judged)."""

    key: str
    role: Role
    issue_id: str | None
    attempt_kind: str


@dataclass
class PendingCollector:
    """Owned by the trusted caller and read after the run. Agents only add to it.

    asyncio runs one task at a time and every add happens without an await, so concurrent
    pipelines cannot interleave inside it. Each entry is built only from its own call's values."""

    pending: dict[str, PendingWork] = field(default_factory=dict)
    returned: dict[tuple[str, str | None, str], Returned] = field(default_factory=dict)
    integrity: list[tuple[str, str]] = field(default_factory=list)  # (task key, fixed reason)

    def add(self, work: PendingWork) -> None:
        known = self.pending.get(work.key)
        if known is not None and known != work:
            raise ValueError("two different pending entries for one task key")
        self.pending[work.key] = work

    def note_returned(self, item: Returned) -> None:
        slot = (item.role, item.issue_id, item.attempt_kind)
        known = self.returned.get(slot)
        if known is not None and known != item:
            raise ValueError("two different outputs for one call slot")
        self.returned[slot] = item

    def note_integrity(self, key: str, reason: str) -> None:
        self.integrity.append((key, reason))


@dataclass(frozen=True)
class RunIdentity:
    run_id: str
    pack_sha256: str
    view: str
    versions: Versions


class StoredOutputAgent:
    def __init__(self, role: Role, data: StoredData, collector: PendingCollector, identity: RunIdentity) -> None:
        self.role = role
        self._data = data
        self._collector = collector
        self._identity = identity

    async def run(self, task: AgentTask, tools: EvidenceTools, correction_codes: Any) -> AgentReply:
        ident = self._identity
        codes = tuple(correction_codes) if correction_codes is not None else None
        image = preimage(self.role, task, codes, run_id=ident.run_id, pack_sha256=ident.pack_sha256,
                         view=ident.view, versions=ident.versions)  # fmt: skip
        key = task_key(image)
        issue_id = None if isinstance(task, DetectionTask) else task.issue.issue_id
        attempt_kind = "normal" if codes is None else "correction"
        stored = self._data.outputs.get(key)
        accepted_requests = self._data.requests.get(key)
        requests = (stored or accepted_requests or {}).get("requests", ())
        try:
            fixed = fixed_fetch(self.role, task, tools)
            evidence = fixed + requested_fetch(tools, thawed(requests))
        except ToolError as error:
            if error.code == "tool_limit" or (stored is None and accepted_requests is None):
                raise  # a genuine evidence problem of this task (for example over 40 calls), reported as such
            self._fail(key, "recorded evidence can no longer be served")
        if stored is None:
            self._check_pending_record(key, image, fixed, accepted_requests, evidence)
            self._collector.add(self._pending(key, image, task, codes, issue_id, attempt_kind, fixed))
            raise AgentCallError("pending", ref=key)
        self._check_stored(key, image, stored, accepted_requests, evidence)
        self._collector.note_returned(Returned(key, self.role, issue_id, attempt_kind))
        return AgentReply(output=thawed(stored["output"]), cost_usd=None)

    def _fail(self, key: str, reason: str) -> None:
        self._collector.note_integrity(key, reason)
        raise AgentCallError("integrity", ref=key)

    def _check_pending_record(self, key: str, image: dict[str, Any], fixed: list[dict[str, Any]],
                              accepted: Mapping[str, Any] | None, evidence: list[dict[str, Any]]) -> None:  # fmt: skip
        record = self._data.pending.get(key)
        if record is None:
            return
        if thawed(record["preimage"]) != image:
            self._fail(key, "pending record identity differs")
        if record["fixed_evidence_sha256"] != evidence_sha256(fixed):
            self._fail(key, "fixed evidence differs from the pending record")
        if accepted is not None and accepted["evidence_sha256"] != evidence_sha256(evidence):
            self._fail(key, "requested evidence differs from the accepted request record")

    def _check_stored(self, key: str, image: dict[str, Any], stored: Mapping[str, Any],
                      accepted: Mapping[str, Any] | None, evidence: list[dict[str, Any]]) -> None:  # fmt: skip
        if thawed(stored["preimage"]) != image:  # every field: run, pack, view, role, task, codes, versions
            self._fail(key, "stored output identity differs")
        if stored["output_sha256"] != sha256(thawed(stored["output"])):
            self._fail(key, "stored output hash differs")
        if accepted is not None and canonical(thawed(accepted["requests"])) != canonical(thawed(stored["requests"])):
            self._fail(key, "stored requests differ from the accepted request record")
        if stored["evidence_sha256"] != evidence_sha256(evidence):
            self._fail(key, "evidence differs from what was served when the output was made")

    def _pending(self, key: str, image: dict[str, Any], task: AgentTask, codes: tuple[str, ...] | None,
                 issue_id: str | None, attempt_kind: str, fixed: list[dict[str, Any]]) -> PendingWork:  # fmt: skip
        rejected_json = rejected_sha = None
        if codes is not None:  # a correction: the rejected first answer is the normal task's stored output
            first = preimage(self.role, task, None, run_id=self._identity.run_id,
                             pack_sha256=self._identity.pack_sha256, view=self._identity.view,
                             versions=self._identity.versions)  # fmt: skip
            rejected = self._data.outputs.get(task_key(first))
            if rejected is None:
                self._fail(key, "a correction without a stored first answer")
            rejected_json = json.dumps(thawed(rejected["output"]), sort_keys=True)  # type: ignore[index]
            rejected_sha = rejected["output_sha256"]  # type: ignore[index]
        return PendingWork(key=key, role=self.role, issue_id=issue_id, attempt_kind=attempt_kind,
                           correction_codes=codes, preimage_json=json.dumps(image, sort_keys=True),
                           task_json=json.dumps(image["task"], sort_keys=True),
                           evidence_json=json.dumps(fixed, sort_keys=True), evidence_sha256=evidence_sha256(fixed),
                           calls_used=len(fixed), rejected_output_json=rejected_json,
                           rejected_output_sha256=rejected_sha)  # fmt: skip


def stored_output_agents(data: StoredData, collector: PendingCollector, identity: RunIdentity) -> AgentSet:
    """The four agents: one implementation, four role instances."""
    agents = {role: StoredOutputAgent(role, data, collector, identity) for role in ROLES}
    return AgentSet(**agents)  # type: ignore[arg-type]


def task_scope(task: AgentTask) -> frozenset[str] | None:
    """The facade's session scope for a task, as the workflow sets it."""
    return task.session_ids if isinstance(task, JourneyTask | CauseTask) else None
