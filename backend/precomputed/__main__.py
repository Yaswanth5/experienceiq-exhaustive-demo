"""Command line for precomputed agent outputs (M4d). No model, API, SDK or network is used here.

    python -m backend.precomputed next    --run RUN-ID --view VIEW [--pack FILE] [--store DIR] [--version N]
                                          [--bundles DIR] [--max-issues N]
    python -m backend.precomputed fetch   BUNDLE [--pack FILE] [--store DIR]
    python -m backend.precomputed ingest  BUNDLE [--model ID] [--claude-version TEXT] [--pack FILE]
                                          [--store DIR] [--bundles DIR]
    python -m backend.precomputed status  --run RUN-ID --view VIEW [--pack FILE] [--store DIR] [--version N]
    python -m backend.precomputed verify  --run RUN-ID --view VIEW [--pack FILE] [--store DIR] [--version N]
    python -m backend.precomputed replay  --run RUN-ID --view VIEW [--pack FILE] [--store DIR] [--version N]
                                          [--result FILE]

Without --pack, the evidence pack is rebuilt (read-only) from the local database. The pack
hash binds every stored output, so a store only replays against the same evidence.

Exit codes: 0 done, 1 refused input or store error, 2 incomplete (outputs still pending),
3 integrity failure, 4 the workflow failed or was aborted.
"""

import argparse
import asyncio
import datetime as dt
import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.analysis.access import EvidenceAccess
from backend.analysis.models import EvidencePack
from backend.orchestration.contracts import Limits, RunRequest, WorkflowResult
from backend.orchestration.supervisor import WorkflowAborted
from backend.orchestration.tools import BindingError, EvidenceTools, ServedLedger, ToolError, bind_run
from backend.orchestration.workflow import run_workflow, view_metric_ids
from backend.precomputed.agents import PendingCollector, RunIdentity, stored_output_agents, task_scope
from backend.precomputed.evidence import (
    DEFAULT_BUNDLES,
    BundleError,
    RequestRefused,
    bundle_files,
    bundle_name,
    check_outside_repository,
    check_requests,
    evidence_sha256,
    fixed_fetch,
    requested_fetch,
)
from backend.precomputed.store import (
    DEFAULT_ROOT,
    INSTRUCTIONS_DIR,
    Store,
    StoredData,
    StoreError,
    Versions,
    parse_task,
    sha256,
)

OK, REFUSED, INCOMPLETE, INTEGRITY, FAILED = 0, 1, 2, 3, 4
MAX_OUTPUT_BYTES = 1_048_576  # a file size guard only; the workflow's validator enforces the reply limit


class Stop(Exception):
    """Ends a command with an exit code and a message."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def say(*lines: str) -> None:
    for line in lines:
        print(line)


# --- Context: pack, access, store and versions, all checked before any workflow run ---


@dataclass
class Context:
    pack: EvidencePack
    access: EvidenceAccess
    store: Store
    versions: Versions
    instructions: dict[str, str]
    max_issues: int
    metric_ids: tuple[str, ...]
    bundles: Path | None
    limits: Limits


def load_pack(run_id: str, pack_file: Path | None) -> EvidencePack:
    if pack_file is not None:
        return EvidencePack.model_validate(json.loads(Path(pack_file).read_text(encoding="utf-8")))
    from backend.analysis.pack import analyse  # reads the local database read-only

    return analyse(run_id)


def open_context(run_id: str, view: str, *, pack_file: Path | None, root: Path, version: int,
                 bundles: Path | None = None, max_issues: int | None = None, create: bool = False,
                 pack_sha256: str | None = None) -> Context:  # fmt: skip
    pack = load_pack(run_id, pack_file)
    if pack.run.run_id != run_id or (pack_sha256 is not None and pack.pack_sha256 != pack_sha256):
        raise Stop(INTEGRITY, "the evidence pack is not the one this store was made for")
    access = EvidenceAccess(pack)
    store = Store(root, run_id, pack.pack_sha256, view, version)
    if create and not store.exists():
        store.create(max_issues or 12)
    settings = store.read_settings()
    if max_issues is not None and settings["max_issues"] != max_issues:
        raise Stop(REFUSED, "this store version was made with a different --max-issues; start a new --version")
    try:
        bound = bind_run(RunRequest(run_id=run_id, pack_sha256=pack.pack_sha256, view=view), access)  # type: ignore[arg-type]
        metric_ids = view_metric_ids(bound, pack)
    except (BindingError, ValueError) as error:
        raise Stop(REFUSED, f"the run, pack or view was refused: {error}") from None
    instructions = {p.stem: p.read_text(encoding="utf-8") for p in sorted(INSTRUCTIONS_DIR.glob("*.md"))}
    return Context(pack, access, store, Versions.current(), instructions, settings["max_issues"], metric_ids,
                   check_outside_repository(bundles) if bundles is not None else None, Limits())  # fmt: skip


def verified(ctx: Context) -> StoredData:
    problems = ctx.store.verify(ctx.versions)
    if problems:
        raise Stop(INTEGRITY, "the store failed verification:\n  " + "\n  ".join(problems))
    return ctx.store.load()


# --- One workflow pass over the store ---


@dataclass
class Pass:
    result: WorkflowResult
    collector: PendingCollector
    aborted: bool
    data: StoredData


def run_pass(ctx: Context) -> Pass:
    data = verified(ctx)  # read and checked before the run; agents never touch files
    collector = PendingCollector()
    identity = RunIdentity(ctx.store.run_id, ctx.store.pack_sha256, ctx.store.view, ctx.versions)
    request = RunRequest(run_id=ctx.store.run_id, pack_sha256=ctx.store.pack_sha256, view=ctx.store.view,  # type: ignore[arg-type]
                         max_issues=ctx.max_issues)  # fmt: skip
    agents = stored_output_agents(data, collector, identity)
    try:
        result = asyncio.run(run_workflow(request, ctx.access, agents, ctx.pack, ctx.limits, metering="not_metered"))
        return Pass(result, collector, False, data)
    except WorkflowAborted as aborted:
        return Pass(aborted.result, collector, True, data)


def cross_check(collector: PendingCollector, result: WorkflowResult) -> list[str]:
    """The collector and the result must name exactly the same pending calls."""
    from_result = {(p.ref, p.role, p.issue_id, p.attempt_kind) for p in result.pending}
    from_agents = {(w.key, w.role, w.issue_id, w.attempt_kind) for w in collector.pending.values()}
    problems = [f"pending in the result only: {r[1]} {r[2] or 'run'} {r[3]}" for r in sorted(from_result - from_agents,
                                                                                            key=str)]  # fmt: skip
    problems += [f"pending in the collector only: {r[1]} {r[2] or 'run'} {r[3]}" for r in sorted(from_agents - from_result,
                                                                                               key=str)]  # fmt: skip
    if len(result.pending) != len(collector.pending):
        problems.append("the number of pending calls differs")
    return problems


def judged(p: Pass) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """How the workflow judged each stored output it was given: new statuses, and disagreements."""
    new: dict[str, dict[str, Any]] = {}
    mismatches: list[str] = []
    for call in p.result.calls:
        item = p.collector.returned.get((call.role, call.issue_id, call.attempt_kind))
        if item is None:
            continue
        status = "accepted" if call.outcome == "valid" else "rejected"
        code = None if status == "accepted" else call.outcome
        known = p.data.status.get(item.key)
        if known is not None:
            if (known["status"], known.get("code")) != (status, code):
                mismatches.append(f"{call.role} {call.issue_id or 'run'} {call.attempt_kind}: recorded "
                                  f"{known['status']}, now {status}")  # fmt: skip
        else:
            new[item.key] = {"key": item.key, "status": status, "code": code, "validator_sha256": None,
                             "validated_at": now(), "independently_verified": False}  # fmt: skip
    return new, mismatches


def now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def summary(result: WorkflowResult) -> list[str]:
    lines = [f"Workflow status: {result.status}; agent invocations: {len(result.calls)} of at most 37 "
             f"(cost: not metered; Claude subscription usage is not measured here)."]  # fmt: skip
    for issue in result.issues:
        gaps = ", ".join(f"{g.stage}:{g.code}" for g in issue.gaps) or "none"
        lines.append(f"  {issue.issue.issue_id}: {issue.status}; journeys {len(issue.journeys)}, hypotheses "
                     f"{len(issue.hypotheses)}, proposed recommendations {len(issue.recommendations)}; gaps: {gaps}")  # fmt: skip
    for failure in result.failures:
        ref = f" task {failure.ref[:12]}" if failure.ref else ""
        lines.append(f"  failure: {failure.stage} {failure.issue_id or ''} {failure.code} (attempt {failure.attempt}){ref}")
    return lines


def integrity_problems(p: Pass) -> list[str]:
    found = [f"integrity: task {key[:12]}: {reason}" for key, reason in p.collector.integrity]
    if any(f.code == "integrity_error" for f in p.result.failures) and not found:
        found.append("integrity: the workflow reported an integrity failure")
    found += cross_check(p.collector, p.result)
    return found


# --- Commands ---


def cmd_next(ctx: Context) -> int:
    if ctx.bundles is None:
        raise Stop(REFUSED, "a bundle folder is needed")
    p = run_pass(ctx)
    say(*summary(p.result))
    if p.aborted:
        raise Stop(FAILED, "the workflow was aborted; no bundles were written")
    problems = integrity_problems(p)
    new, mismatches = judged(p)
    if problems or mismatches:
        raise Stop(INTEGRITY, "nothing was written:\n  " + "\n  ".join([*problems, *mismatches]))
    for key, status in sorted(new.items()):
        ctx.store.write("status", key, status | {"validator_sha256": ctx.versions.validator_sha256})
        say(f"Judged {key[:12]}: {status['status']}" + (f" ({status['code']})" if status["code"] else ""))
    written = []
    for work in sorted(p.collector.pending.values(), key=lambda w: (w.issue_id or "", w.role, w.attempt_kind)):
        evidence = json.loads(work.evidence_json)
        ctx.store.write("pending", work.key, {
            "key": work.key, "preimage": json.loads(work.preimage_json), "fixed_calls": [e["call"] for e in evidence],
            "fixed_evidence_sha256": work.evidence_sha256, "fixed_calls_used": work.calls_used,
            "rejected_output_sha256": work.rejected_output_sha256,
        })  # fmt: skip
        info = {"run_id": ctx.store.run_id, "pack_sha256": ctx.store.pack_sha256, "view": ctx.store.view,
                "store_version": ctx.store.version}  # fmt: skip
        files = bundle_files(work, instructions=ctx.instructions[work.role], metric_ids=ctx.metric_ids, store_info=info)
        folder = ctx.bundles / ctx.store.run_id / ctx.store.folder.name / bundle_name(work)
        state = "written" if _write_bundle(folder, files) else "already there"
        written.append(f"  {folder} ({state})")
    if written:
        say("Bundles for pending outputs:", *written)
    elif p.result.status == "awaiting_review":
        say("Nothing is pending: run replay.")
    return OK if p.result.status in ("incomplete", "awaiting_review") else FAILED


def _write_bundle(folder: Path, files: dict[str, bytes]) -> bool:
    from backend.precomputed.evidence import write_bundle

    try:
        return write_bundle(folder, files)
    except BundleError as error:
        raise Stop(INTEGRITY, str(error)) from None


def read_bundle(folder: Path) -> dict[str, Any]:
    path = Path(folder) / "bundle.json"
    if not path.exists():
        raise Stop(REFUSED, "not a bundle folder (no bundle.json)")
    meta: dict[str, Any] = json.loads(path.read_text(encoding="ascii"))
    return meta


def bundle_context(folder: Path, options: argparse.Namespace) -> tuple[Context, dict[str, Any], dict[str, Any]]:
    meta = read_bundle(folder)
    ctx = open_context(meta["run_id"], meta["view"], pack_file=options.pack, root=options.store,
                       version=meta["store_version"], bundles=getattr(options, "bundles", None),
                       pack_sha256=meta["pack_sha256"])  # fmt: skip
    verified(ctx)
    pending = ctx.store.read("pending", meta["key"])
    if pending is None:
        raise Stop(REFUSED, "this store has no pending task for this bundle")
    return ctx, meta, pending


def cmd_fetch(folder: Path, options: argparse.Namespace) -> int:
    ctx, meta, pending = bundle_context(folder, options)
    key = meta["key"]
    if ctx.store.read("outputs", key) is not None:
        raise Stop(REFUSED, "an output is already stored for this task; requests can no longer change")
    requests_file = Path(folder) / "requests.json"
    if not requests_file.exists():
        raise Stop(REFUSED, "no requests.json in the bundle")
    try:
        raw = json.loads(requests_file.read_text(encoding="utf-8"))
    except ValueError:
        raise Stop(REFUSED, "requests refused: malformed") from None
    role = pending["preimage"]["role"]
    task = parse_task(role, pending["preimage"]["task"])
    bound = bind_run(RunRequest(run_id=ctx.store.run_id, pack_sha256=ctx.store.pack_sha256, view=ctx.store.view),  # type: ignore[arg-type]
                     ctx.access)  # fmt: skip
    ledger = ServedLedger()
    ledger.add_task(task)
    scope = task_scope(task)
    tools = EvidenceTools(bound, role, ledger, allowed_sessions=scope, max_tool_calls=ctx.limits.max_tool_calls_per_call)
    fixed = fixed_fetch(role, task, tools)
    if evidence_sha256(fixed) != pending["fixed_evidence_sha256"]:
        raise Stop(INTEGRITY, "the fixed evidence differs from the pending record")
    sessions = frozenset(f.session_id for f in ctx.access.session_facts(ctx.store.run_id, ctx.store.view))
    try:
        calls = check_requests(role, raw, pending["fixed_calls"], metric_ids=frozenset(ctx.metric_ids),
                               session_ids=sessions, scope=scope)  # fmt: skip
    except RequestRefused as refused:
        raise Stop(REFUSED, f"requests refused as a whole, nothing fetched: {', '.join(refused.codes)}") from None
    accepted = ctx.store.read("requests", key)
    if accepted is not None and accepted["requests"] != calls:
        raise Stop(REFUSED, "a different request list was already accepted for this task; start a new store version")
    try:
        requested = requested_fetch(tools, calls)
    except ToolError as error:
        raise Stop(REFUSED, f"requests refused as a whole, nothing written: {error.code}") from None
    evidence = fixed + requested
    ctx.store.write("requests", key, {"key": key, "requests": calls, "evidence_sha256": evidence_sha256(evidence),
                                      "calls_used": len(evidence)})  # fmt: skip
    data = (json.dumps(requested, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    target = Path(folder) / "evidence_2.json"
    if not target.exists():
        with target.open("xb") as file:
            file.write(data)
    elif target.read_bytes() != data:
        raise Stop(INTEGRITY, "evidence_2.json in the bundle differs from the accepted requests")
    say(f"Fetched {len(requested)} requested calls ({len(evidence)} of 40 used); wrote evidence_2.json.")
    return OK


def claude_code_version(given: str | None) -> str:
    """The operator's value, else `claude --version` (prints a version; no model call), else unavailable."""
    if given:
        return given
    program = shutil.which("claude")
    if program is None:
        return "unavailable"
    try:
        done = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    return done.stdout.strip()[:80] or "unavailable"


def cmd_ingest(folder: Path, options: argparse.Namespace) -> int:
    ctx, meta, pending = bundle_context(folder, options)
    key = meta["key"]
    if ctx.store.read("outputs", key) is not None:
        say("An output is already stored for this task; continuing with next.")
        return cmd_next(ctx)
    output_file = Path(folder) / "output.json"
    if not output_file.exists():
        raise Stop(REFUSED, "no output.json in the bundle")
    if output_file.stat().st_size > MAX_OUTPUT_BYTES:
        raise Stop(REFUSED, "output.json is too large")
    try:
        output = json.loads(output_file.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Stop(REFUSED, "output.json is not valid JSON") from None
    if not isinstance(output, dict):
        raise Stop(REFUSED, "output.json must hold one JSON object")
    accepted = ctx.store.read("requests", key)
    if accepted is None and (Path(folder) / "requests.json").exists():
        raise Stop(REFUSED, "requests.json was written but not fetched: run fetch first")
    model = getattr(options, "model", None)
    record = {
        "key": key, "preimage": pending["preimage"], "requests": accepted["requests"] if accepted else [],
        "evidence_sha256": accepted["evidence_sha256"] if accepted else pending["fixed_evidence_sha256"],
        "calls_used": accepted["calls_used"] if accepted else pending["fixed_calls_used"],
        "output": output, "output_sha256": sha256(output),
        "generator": {"tool": "interactive Claude Code", "claude_code_version": claude_code_version(options.claude_version),
                      "model_id": model, "model_id_source": "operator" if model else "unavailable"},
        "generated_at": now(),
    }  # fmt: skip
    ctx.store.write("outputs", key, record)
    say(f"Stored the output for {meta['agent']} {meta['issue_id'] or 'run'} ({meta['attempt_kind']}).")
    return cmd_next(ctx)


def cmd_status(ctx: Context) -> int:
    store = ctx.store
    outputs, statuses = store.keys("outputs"), {k: store.read("status", k) for k in store.keys("status")}
    waiting = [k for k in store.keys("pending") if k not in outputs]
    counts = {s: sum(1 for v in statuses.values() if v and v["status"] == s) for s in ("accepted", "rejected")}
    say(f"Store: {store.folder}",
        f"Outputs stored: {len(outputs)} (= interactive sessions used); accepted {counts['accepted']}, "
        f"rejected {counts['rejected']}, not yet judged {len(outputs) - len(statuses)}",
        f"Pending tasks without an output: {len(waiting)}; accepted request lists: {len(store.keys('requests'))}")  # fmt: skip
    for key in waiting:
        record = store.read("pending", key) or {}
        image = record.get("preimage", {})
        say(f"  pending: {image.get('role')} {(image.get('task') or {}).get('issue', {}).get('issue_id', 'run')} "
            f"{'correction' if image.get('correction_codes') else 'normal'} {key[:12]}")  # fmt: skip
    return OK


def cmd_verify(ctx: Context) -> int:
    verified(ctx)
    say(f"Store intact: {ctx.store.folder}")
    return OK


def cmd_replay(ctx: Context, result_file: Path | None) -> int:
    p = run_pass(ctx)
    say(*summary(p.result))
    if p.aborted:
        raise Stop(FAILED, "the workflow was aborted")
    problems = integrity_problems(p)
    new, mismatches = judged(p)
    if problems or mismatches:
        raise Stop(INTEGRITY, "replay refused:\n  " + "\n  ".join([*problems, *mismatches]))
    if new:
        raise Stop(REFUSED, "some stored outputs were never judged by a production pass: run next first")
    if p.result.status == "incomplete":
        raise Stop(INCOMPLETE, f"replay is incomplete: {len(p.result.pending)} output(s) still pending")
    if p.result.status != "awaiting_review":
        raise Stop(FAILED, "the workflow failed")
    if result_file is not None:
        with Path(result_file).open("x", encoding="utf-8", newline="\n") as file:
            file.write(p.result.model_dump_json(indent=2) + "\n")
        say(f"Result written to {result_file}")
    say("Replay complete. Every recommendation is proposed only and awaits human review.")
    return OK


# --- Arguments ---


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(prog="python -m backend.precomputed",
                                   description="Precomputed agent outputs: no model or API calls.")  # fmt: skip
    commands = main.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser, run: bool = True) -> None:
        if run:
            sub.add_argument("--run", required=True, help="run ID, such as RUN-ABC123")
            sub.add_argument("--view", required=True, help="evidence view, such as all_observed")
            sub.add_argument("--version", type=int, default=1, help="store version (default 1)")
        sub.add_argument("--pack", type=Path, help="evidence pack JSON (default: rebuilt from the local database)")
        sub.add_argument("--store", type=Path, default=DEFAULT_ROOT, help="store root (default demo/precomputed_outputs)")

    nxt = commands.add_parser("next", help="run one pass and write bundles for pending outputs")
    common(nxt)
    nxt.add_argument("--bundles", type=Path, default=DEFAULT_BUNDLES, help="bundle folder, outside the repository")
    nxt.add_argument("--max-issues", type=int, help="maximum issues (fixed when the store is created; default 12)")
    for name, text in (("fetch", "fetch the evidence a bundle's requests.json asks for"),
                       ("ingest", "store a bundle's output.json, then run next")):  # fmt: skip
        sub = commands.add_parser(name, help=text)
        sub.add_argument("bundle", type=Path)
        common(sub, run=False)
        if name == "ingest":
            sub.add_argument("--model", help="model ID, as shown by /status in the session")
            sub.add_argument("--claude-version", help="Claude Code version (default: claude --version)")
            sub.add_argument("--bundles", type=Path, default=DEFAULT_BUNDLES)
    for name, text in (("status", "show what is stored and pending"), ("verify", "check every hash"),
                       ("replay", "run the workflow over a complete store")):  # fmt: skip
        sub = commands.add_parser(name, help=text)
        common(sub)
        if name == "replay":
            sub.add_argument("--result", type=Path, help="write the result JSON here (never overwritten)")
    return main


def main(arguments: Sequence[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    try:
        if options.command in ("fetch", "ingest"):
            command = cmd_fetch if options.command == "fetch" else cmd_ingest
            return command(options.bundle, options)
        ctx = open_context(options.run, options.view, pack_file=options.pack, root=options.store,
                           version=options.version, bundles=getattr(options, "bundles", None),
                           max_issues=getattr(options, "max_issues", None), create=options.command == "next")  # fmt: skip
        if options.command == "next":
            return cmd_next(ctx)
        if options.command == "status":
            return cmd_status(ctx)
        if options.command == "verify":
            return cmd_verify(ctx)
        return cmd_replay(ctx, options.result)
    except Stop as stop:
        print(str(stop), file=sys.stderr)
        return stop.code
    except (StoreError, BundleError) as error:
        print(f"Refused: {error}", file=sys.stderr)
        return REFUSED
    except OSError as error:  # for example a path too long for Windows, or a file that already exists
        print(f"Refused: {type(error).__name__}: {error.strerror or error}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
