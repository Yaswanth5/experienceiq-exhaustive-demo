"""Evidence for stored-output agents (M4d): one fixed fetch, optional accepted requests, and the
bundles an operator opens in interactive Claude Code.

Every evidence call goes through the role-restricted EvidenceTools facade of the call it
belongs to. The same functions run in production and in replay, so the served-evidence record
and its hash are rebuilt exactly:

1. Fixed fetch, in a fixed order:
   - detection:      every cluster page, offsets ascending
   - journey:        every timeline page of each task session (primary, supplementary, contrast)
   - root cause:     every timeline page of each journey's session, in journey order
   - recommendation: nothing
2. Then exactly the accepted requests, in their recorded order. Fixed calls and requests share
   one facade, so they share its limit: 40 calls per agent invocation.

Bundles hold only the task, facade-served responses and fixed text. They are written outside
the repository and scanned for hidden simulation data first.
"""

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT
from backend.orchestration.contracts import AgentTask, CauseTask, JourneyTask, Role
from backend.orchestration.tools import EvidenceTools
from backend.precomputed.store import OUTPUT_MODELS, canonical, sha256

MAX_CALLS = 40  # per agent invocation: the facade's own limit (Limits.max_tool_calls_per_call)
PAGE = 100  # the access layer's largest page
REQUEST_TOOLS: dict[str, frozenset[str]] = {  # get_signal_clusters is always fetched in full already
    "detection": frozenset({"get_metric", "get_session_timeline"}),
    "journey": frozenset({"get_metric", "get_session_timeline"}),
    "root_cause": frozenset({"get_metric", "get_session_timeline"}),
    "recommendation": frozenset({"get_metric"}),
}
METRIC_ID = re.compile(r"^MET-[A-Z0-9]+(-[A-Z0-9]+)*$")
SESSION_ID = re.compile(r"^SES-[A-Z0-9]{6,32}$")
DEFAULT_BUNDLES = Path.home() / "eiq-bundles"

# Field names that would reveal the hidden simulation plan (as the access-layer tests use).
HIDDEN_KEYS = frozenset({
    "persona", "persona_id", "scenario", "scenario_id", "role", "pair", "pair_id", "seed", "master_seed",
    "behaviour_seed", "raw_seed", "seed_fingerprint", "fault", "fault_code", "friction_code", "planted_condition",
    "family", "family_id", "run_code", "plan", "plan_version", "slot", "run_order", "is_decoy", "true_outcome",
    "goal_met", "exit_reason", "answer_key", "path", "sql", "database", "connection", "events",
})  # fmt: skip
# Identifier shapes of the hidden catalogue (personas P01-P12, families J01-J16, friction codes
# F01-F99) and words that only the hidden plan uses.
HIDDEN_TEXT = re.compile(
    r"(?<![A-Za-z0-9])(?:P(?:0[1-9]|1[0-2])|J(?:0[1-9]|1[0-6])|F[0-9]{2})(?![A-Za-z0-9])"
    r"|(?i:decoy|look-?alike|friction|planted|answer[ _-]?key|persona|scenario)"
)


class RequestRefused(Exception):
    """A requests file that was refused as a whole. codes are fixed strings."""

    def __init__(self, codes: Sequence[str]) -> None:
        super().__init__(", ".join(sorted(set(codes))))
        self.codes = tuple(sorted(set(codes)))


class BundleError(Exception):
    """A bundle that may not be written (inside the repository, or holding hidden data)."""


# --- Calls through the facade ---


def execute(tools: EvidenceTools, call: Mapping[str, Any]) -> dict[str, Any]:
    """One evidence call through the facade, as plain JSON. ToolError passes through."""
    tool = call["tool"]
    if tool == "get_signal_clusters":
        response: Any = tools.get_signal_clusters(offset=call["offset"], limit=call["limit"])
    elif tool == "get_metric":
        response = tools.get_metric(call["metric_id"])
    elif tool == "get_session_timeline":
        response = tools.get_session_timeline(call["session_id"], offset=call["offset"], limit=call["limit"])
    else:
        raise ValueError("unknown tool")
    result: dict[str, Any] = response.model_dump(mode="json")
    return result


def session_order(role: Role, task: AgentTask) -> list[str]:
    if isinstance(task, JourneyTask) and role == "journey":
        return [*task.primary_session_ids, *task.supplementary_incomplete_session_ids, *task.contrast_session_ids]
    if isinstance(task, CauseTask) and role == "root_cause":
        return list(dict.fromkeys(j.journey.session_id for j in task.journeys))
    return []


def fixed_fetch(role: Role, task: AgentTask, tools: EvidenceTools) -> list[dict[str, Any]]:
    """The fixed calls and their responses, in order. Pages follow each response's next_offset."""
    evidence: list[dict[str, Any]] = []

    def pages(first: dict[str, Any]) -> None:
        offset: int | None = 0
        while offset is not None:
            call = first | {"offset": offset, "limit": PAGE}
            response = execute(tools, call)
            evidence.append({"call": call, "response": response})
            offset = response["page"]["next_offset"]

    if role == "detection":
        pages({"tool": "get_signal_clusters"})
    for session_id in session_order(role, task):
        pages({"tool": "get_session_timeline", "session_id": session_id})
    return evidence


def requested_fetch(tools: EvidenceTools, requests: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Exactly the accepted requests, in their recorded order. Nothing is skipped or substituted."""
    return [{"call": dict(call), "response": execute(tools, call)} for call in requests]


def evidence_sha256(evidence: Sequence[Mapping[str, Any]]) -> str:
    return sha256([dict(e) for e in evidence])


# --- Requests (checked as a whole, before any call) ---


def check_requests(role: Role, raw: Any, fixed_calls: Sequence[Mapping[str, Any]], *,
                   metric_ids: frozenset[str], session_ids: frozenset[str],
                   scope: frozenset[str] | None) -> list[dict[str, Any]]:  # fmt: skip
    """The normalised request calls, or RequestRefused with every reason found.

    raw is the parsed requests.json: {"requests": [{"tool": "get_metric", "metric_id": ...},
    {"tool": "get_session_timeline", "session_id": ..., "offset": 0}]}.
    """
    if not isinstance(raw, dict) or set(raw) != {"requests"} or not isinstance(raw["requests"], list):
        raise RequestRefused(["malformed"])
    codes: list[str] = []
    calls: list[dict[str, Any]] = []
    for entry in raw["requests"]:
        call = _normalise(entry, codes)
        if call is None:
            continue
        if call["tool"] not in REQUEST_TOOLS[role]:
            codes.append("tool_not_permitted")
        elif call["tool"] == "get_metric" and call["metric_id"] not in metric_ids:
            codes.append("unknown_metric")
        elif call["tool"] == "get_session_timeline":
            if scope is not None and call["session_id"] not in scope:
                codes.append("session_not_in_task")
            elif call["session_id"] not in session_ids:
                codes.append("unknown_session")
        calls.append(call)
    seen = [canonical(c) for c in fixed_calls]
    for call in calls:
        if canonical(call) in seen:
            codes.append("duplicate")
        seen.append(canonical(call))
    if len(fixed_calls) + len(raw["requests"]) > MAX_CALLS:
        codes.append("over_limit")
    if codes:
        raise RequestRefused(codes)
    return calls


def _normalise(entry: Any, codes: list[str]) -> dict[str, Any] | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("tool"), str):
        codes.append("malformed")
        return None
    tool = entry["tool"]
    if tool == "get_metric":
        if set(entry) != {"tool", "metric_id"} or not isinstance(entry["metric_id"], str) \
                or not METRIC_ID.fullmatch(entry["metric_id"]):  # fmt: skip
            codes.append("malformed")
            return None
        return {"tool": tool, "metric_id": entry["metric_id"]}
    if tool == "get_session_timeline":
        offset = entry.get("offset", 0)
        if not set(entry) <= {"tool", "session_id", "offset"} or not isinstance(entry.get("session_id"), str) \
                or not SESSION_ID.fullmatch(entry["session_id"]) or isinstance(offset, bool) \
                or not isinstance(offset, int) or not 0 <= offset <= 1_000_000:  # fmt: skip
            codes.append("malformed")
            return None
        return {"tool": tool, "session_id": entry["session_id"], "offset": offset, "limit": PAGE}
    codes.append("tool_not_permitted")
    return None


# --- Bundles ---


def check_outside_repository(folder: Path) -> Path:
    resolved = Path(folder).expanduser().resolve()
    if resolved == PROJECT_ROOT.resolve() or resolved.is_relative_to(PROJECT_ROOT.resolve()):
        raise BundleError("bundles must be written outside the repository")
    return resolved


def _json_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _json_keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _json_keys(v)}
    return set()


def hidden_content(files: Mapping[str, bytes]) -> list[str]:
    """Names of bundle files that hold hidden simulation data (field names or catalogue terms)."""
    found = []
    for name, data in files.items():
        text = data.decode("utf-8")
        hidden_key = name.endswith(".json") and bool(_json_keys(json.loads(text)) & HIDDEN_KEYS)
        if hidden_key or HIDDEN_TEXT.search(text):
            found.append(name)
    return found


SETTINGS = {  # permission settings: they reduce accidental access; they are not a sandbox
    "permissions": {
        "allow": ["Read(./**)", "Write(./output.json)", "Edit(./output.json)", "Write(./requests.json)",
                  "Edit(./requests.json)"],
        "deny": ["Bash", "WebFetch", "WebSearch"],
    },
}  # fmt: skip


def _json(value: Any) -> bytes:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True).encode("ascii") + b"\n"


def bundle_files(work: Any, *, instructions: str, metric_ids: Sequence[str], store_info: Mapping[str, Any]) -> dict[str, bytes]:
    """Every file of one bundle, in memory, so it can be scanned before anything is written."""
    evidence = json.loads(work.evidence_json)
    tools = sorted(REQUEST_TOOLS[work.role])
    options = {"calls_left": MAX_CALLS - len(evidence), "request_tools": tools,
               "metric_ids": sorted(metric_ids) if "get_metric" in tools else [],
               "example": {"requests": [{"tool": "get_metric", "metric_id": "MET-EXAMPLE"}]}}  # fmt: skip
    meta = {"bundle_format": 1, "key": work.key, "agent": work.role, "issue_id": work.issue_id,
            "attempt_kind": work.attempt_kind, "fixed_evidence_sha256": work.evidence_sha256,
            "task_sha256": sha256(json.loads(work.task_json))} | dict(store_info)  # fmt: skip
    files = {
        "INSTRUCTIONS.md": (_HEADER.format(calls_left=options["calls_left"]) + instructions).encode("utf-8"),
        "task.json": _json(json.loads(work.task_json)),
        "evidence_1.json": _json(evidence),
        "output_schema.json": _json(OUTPUT_MODELS[work.role].model_json_schema()),
        "request_options.json": _json(options),
        "bundle.json": _json(meta),
        ".claude/settings.json": _json(SETTINGS),
    }
    if work.attempt_kind == "correction":
        files["correction.json"] = _json({"correction_codes": list(work.correction_codes or ())})
        files["rejected_output.json"] = _json(json.loads(work.rejected_output_json))
    return files


def bundle_name(work: Any) -> str:
    return f"{work.role}-{work.issue_id or 'run'}-{work.attempt_kind}-{work.key[:12]}"


def write_bundle(folder: Path, files: Mapping[str, bytes]) -> bool:
    """Write a bundle once. An identical existing bundle is kept (resume); a different one is refused."""
    if folder.exists():
        for name, data in files.items():
            if not (folder / name).exists() or (folder / name).read_bytes() != data:
                raise BundleError(f"a different bundle already exists at {folder.name}")
        return False
    hidden = hidden_content(files)
    if hidden:
        raise BundleError(f"hidden simulation data in {', '.join(sorted(hidden))}; nothing written")
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(data)
    return True


_HEADER = """# Stored-output task

You are one specialist agent in an educational UX-analysis demo. Work only from the files in this
folder. Do not use the web, a shell, or any other file.

Files:
- `task.json`: your task.
- `evidence_1.json`: the evidence already fetched for you (calls and responses, in order).
- `output_schema.json`: the JSON Schema your answer must follow exactly.
- `request_options.json`: what extra evidence you may ask for ({calls_left} calls left).
- `correction.json` and `rejected_output.json` (only when present): your earlier answer was
  rejected by automatic checks; fix the reasons listed and answer again.

Steps:
1. Read the task and the evidence.
2. Optional: if you need more evidence, write `requests.json` (format in `request_options.json`),
   then stop and tell the operator. The operator runs the fetch command, which writes
   `evidence_2.json`. Read it before you answer. You may ask once.
3. Write your answer to `output.json`: one JSON object that follows `output_schema.json`.

Rules for every answer:
- Cite only evidence IDs, metric IDs, session IDs and other IDs that appear in `task.json` or in
  the evidence files. Never invent an ID, a value or an event.
- Every number in a claim must match a metric that the same claim cites. Write no numbers
  anywhere else (no number words either).
- Say what the evidence shows, not what people felt or meant. Keep uncertainty explicit.
- Never mark anything as approved, verified, proven or deployed. A person reviews every output.

---

"""
