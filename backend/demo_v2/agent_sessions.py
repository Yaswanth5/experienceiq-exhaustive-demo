"""Runs the four agents' pending tasks as fresh Claude Code sessions, one bundle at a time.

Each session is a new, non-interactive `claude -p` process started inside its bundle folder (outside
the repository), so the bundle's own .claude/settings.json applies: reading the bundle, writing only
output.json and requests.json; no shell, no web. The prompt is fixed text and names no scenario,
role, fault or answer. The session uses the Claude Code login already on this computer; this module
refuses to start if any API key or other provider setting is present, so it can never fall back to
separately billed API use.

Sessions run strictly one after another. A usage limit, an error, or a missing output stops the
loop; nothing is retried automatically and nothing is invented.

    python -m backend.demo_v2.agent_sessions --run RUN-... --pack demo/v2/evidence/RUN-....json
"""

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT
from backend.demo_v2.plan import DEMO_DIR

STORE_ROOT = DEMO_DIR / "precomputed_outputs"
BUNDLES = Path.home() / "eiq-bundles" / "v2"
LOG = DEMO_DIR / "agents" / "sessions.jsonl"
VIEW = "all_observed"
MAX_ISSUES = 6
PROMPT_V1 = ("Read INSTRUCTIONS.md in this folder and follow it exactly. Use only the files in this folder. "
             "Stop when you have written output.json, or requests.json if you need more evidence first.")  # fmt: skip
# From store version 2 on, the prompt also restates one rule INSTRUCTIONS.md already contains, because
# both store version 1 detection attempts were rejected for writing the word "one". It adds no
# information about the evidence, the scenarios or the expected answer.
NUMBER_RULE = (" Before you finish, check every text field: INSTRUCTIONS.md forbids number words, so do not write words such as "
               "'one', 'two', 'single', 'once' or 'twice' anywhere (for example write 'a cluster' or 'in the same visit'); a number "
               "may appear only as digits that match a metric the same claim cites.")  # fmt: skip
# From store version 3 on, it also restates the journey rule every store version 2 journey answer broke
# (7 of 7 rejected): the top-level claim_ids had claims about contrast sessions in them.
CLAIM_RULE = (" If your answer has a top-level claim_ids list (the claims behind the shared pattern), put in it only claims "
              "that cite at least one evidence ID of a primary session; a claim about a contrast session belongs in that "
              "contrast journey's claim_ids, and every claim must be listed exactly where it belongs.")  # fmt: skip
# From store version 4 on: the validator's restricted vocabulary and limits, stated in full, because store
# version 3 answers were rejected for naming the site's own tab label (a restricted word) and for a
# shared_pattern over the schema's 500 characters. These restate the unchanged validator and schema;
# they say nothing about the evidence, the scenarios or the expected answer. A test keeps the word list
# in step with the validator.
RESTRICTED_WORDS = (
    "prove, proves, proved, proven, proof, verified, confirm, confirms, confirmed, definitely, certainly, conclusively; "
    "matched, control group, A/B, statistically significant, compared with, compared to; "
    "revenue, profit, profits, sales, income, ROI, earnings"
)
CAUSE_ONLY_WORDS = ("performance, search matching, control response, layout stability, state retention, form guidance, "
                    "screen obstruction, task failure, content clarity, caused by, because of, due to, root cause")  # fmt: skip
STYLE_RULES = (
    " The automatic checks reject any answer whose text contains these restricted words, in any letter case, even when they "
    f"are part of a real label on the website: {RESTRICTED_WORDS}. In a detection answer these are also restricted: "
    f"{CAUSE_ONLY_WORDS}. Describe labels neutrally instead (for example 'the first statement tab', 'the visits used for "
    "contrast', 'set beside'). Do not use the characters ` < > {{ }} or any currency symbol in text."
    " Keep every text short: shared_pattern must be at most 500 characters, and every field must respect the maxLength in "
    "output_schema.json. The claims behind a shared pattern must rest on the struggling (primary) visits only: never cite "
    "a contrast or normal comparison visit as support for the shared pattern. Every factual claim must cite the evidence "
    "IDs it rests on. Schema compliance and precise citation matter more than descriptive detail: when unsure, write less."
)
PROMPT = PROMPT_V1


def prompt_for(version: int) -> str:
    """The fixed operator prompt for a store version (each later version keeps the earlier lines)."""
    return (PROMPT_V1 + (NUMBER_RULE if version >= 2 else "") + (CLAIM_RULE if version >= 3 else "")
            + (STYLE_RULES if version >= 4 else ""))  # fmt: skip


def diagnose(role: str, output: Any, task: dict[str, Any] | None = None) -> list[str]:
    """A local reading of why an answer breaks the unchanged checks: schema errors, restricted words,
    marks, number words and the journey shared-pattern rule. It changes nothing and is used only to
    tell a correction session what its rejected answer got wrong (version 4 on)."""
    from pydantic import ValidationError

    from backend.orchestration import contracts, numbers, validation

    models = {"detection": contracts.DetectionOutput, "journey": contracts.JourneyOutput,
              "root_cause": contracts.CauseOutput, "recommendation": contracts.RecommendationOutput}  # fmt: skip
    found: list[str] = []
    try:
        parsed = models[role].model_validate(output)
    except ValidationError as error:
        parsed = None
        for item in error.errors()[:6]:
            found.append(f"schema: field {'.'.join(str(x) for x in item['loc'])}: {item['msg']}")
    except KeyError:
        return found

    def texts(value: Any) -> list[str]:
        if isinstance(value, dict):
            return [t for v in value.values() for t in texts(v)]
        if isinstance(value, list):
            return [t for v in value for t in texts(v)]
        return [value] if isinstance(value, str) else []

    lists = [validation.PROOF_WORDS, validation.COMPARISON_WORDS, validation.REVENUE_WORDS]
    if role == "detection":
        lists.append(validation.CAUSE_WORDS)
    for text in texts(output):
        for words in lists:
            match = re.search(r"(?i)(?<![A-Za-z0-9])(?:" + "|".join(words) + r")(?![A-Za-z0-9])", text)
            if match:
                found.append(f"restricted word '{match.group(0)}' in: \"{text[:90]}\"")
        for mark in (*validation.CODE_MARKS, *validation.CURRENCY_MARKS):
            if mark in text:
                found.append(f"restricted character '{mark}' in: \"{text[:90]}\"")
        word = re.search(numbers.NUMBER_WORD, text)
        if word:
            found.append(f"number word '{word.group(0)}' in: \"{text[:90]}\"")
    if role == "journey" and parsed is not None and task:
        primary = set(task.get("primary_session_ids", []))
        claims = {c.claim_id: c for c in parsed.claims}
        for claim_id in parsed.claim_ids:
            cited = {i.split(":")[1] for i in claims[claim_id].evidence_ids if i.count(":") == 2} if claim_id in claims else set()
            if not cited & primary:
                found.append(f"shared-pattern claim {claim_id} cites no evidence from a primary session")
    return sorted(set(found))[:12]


def correction_note(bundle: Path) -> str:
    """For a correction bundle (version 4 on): what a local check found in the rejected answer."""
    rejected = bundle / "rejected_output.json"
    if not rejected.exists():
        return ""
    role = bundle.name.split("-")[0]
    task_file = json.loads((bundle / "task.json").read_text(encoding="utf-8"))
    task = task_file.get("task", task_file) if isinstance(task_file, dict) else None
    found = diagnose(role, json.loads(rejected.read_text(encoding="utf-8")), task)
    if not found:
        return ""
    return (" A local check of rejected_output.json against the same rules found: " + "; ".join(found)
            + ". Fix every one of these, and check the whole new answer against the rules above before you finish.")  # fmt: skip
AFTER_FETCH = "evidence_2.json is now in this folder. Read it, then write output.json as INSTRUCTIONS.md says, and stop."
BLOCKED_ENV = re.compile(r"^(ANTHROPIC_|CLAUDE_CODE_USE_|AWS_BEARER|CLAUDE_CODE_OAUTH|CLAUDE_API)", re.IGNORECASE)
PY = [sys.executable, "-m", "backend.precomputed"]
print = functools.partial(print, flush=True)  # noqa: A001 - progress must show while sessions run


MIN_FREE_MB = 1000  # one session uses about 250-450 MB; stop well before the computer runs short


class Stop(Exception):
    """The loop must stop; the reason is recorded."""


def free_memory_mb() -> int | None:
    """Free physical memory in MB (Windows only; None elsewhere)."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                    ("avail", ctypes.c_ulonglong), ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong), ("extended", ctypes.c_ulonglong)]  # fmt: skip

    status = Status()
    status.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
    return int(status.avail // (1024 * 1024))


def check_memory() -> None:
    free = free_memory_mb()
    if free is not None and free < MIN_FREE_MB:
        raise Stop(f"only {free} MB of memory is free (need {MIN_FREE_MB} MB): stopping before the next session")


def session_env() -> dict[str, str]:
    """The parent's environment without any Claude Code session or API settings."""
    for name in os.environ:
        if BLOCKED_ENV.match(name):
            raise Stop(f"{name} is set: refusing, so no separately billed API path can be used")
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}


def auth_status() -> dict[str, Any]:
    exe = shutil.which("claude")
    if not exe:
        raise Stop("the claude command is not installed")
    done = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, env=session_env(), timeout=60, check=False)
    status = json.loads(done.stdout)
    keep = ("loggedIn", "authMethod", "apiProvider", "subscriptionType")
    result = {k: status.get(k) for k in keep}
    if result["authMethod"] != "claude.ai" or result["apiProvider"] != "firstParty" or not result["loggedIn"]:
        raise Stop(f"not a Claude subscription login: {result}")
    return result


def _cli(*arguments: str) -> str:
    done = subprocess.run([*PY, *arguments], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)
    return done.stdout + done.stderr


def _bundles(text: str) -> list[Path]:
    return [Path(m.group(1)) for m in re.finditer(r"^\s+(\S.*?) \((?:written|already there)\)$", text, flags=re.M)]


def _session(bundle: Path, prompt: str, resume: str | None = None) -> dict[str, Any]:
    exe = shutil.which("claude") or "claude"
    # acceptEdits: file edits inside the working folder (the bundle) are accepted without a prompt,
    # which non-interactive mode cannot show. Shell and web stay denied by the bundle settings.
    command = [exe, "-p", prompt, "--output-format", "json", "--max-turns", "40", "--permission-mode", "acceptEdits"]
    if resume:
        command += ["--resume", resume]
    started = time.monotonic()
    done = subprocess.run(command, cwd=bundle, env=session_env(), capture_output=True, text=True, timeout=2400, check=False)
    try:
        data = json.loads(done.stdout)
    except json.JSONDecodeError:
        data = {"is_error": True, "result": (done.stdout + done.stderr)[-500:]}
    data["_seconds"] = round(time.monotonic() - started, 1)
    return data


def _record(entry: dict[str, Any]) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(entry) + "\n")


def run_bundle(bundle: Path, common: list[str], prompt: str = PROMPT) -> str:
    """One task: a fresh session, an optional fetch and resume, then ingest. Returns ingest's output."""
    if not (bundle / "output.json").exists():
        check_memory()
        if STYLE_RULES in prompt:
            prompt = prompt + correction_note(bundle)
        data = _session(bundle, prompt)
        models = sorted((data.get("modelUsage") or {}).keys())
        entry = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "bundle": bundle.name, "session_id": data.get("session_id"),
                 "models": models, "turns": data.get("num_turns"), "seconds": data["_seconds"], "is_error": data.get("is_error"),
                 "notional_cost_usd_not_billed": data.get("total_cost_usd"), "step": "answer",
                 "prompt": "v1" + ("+number_rule" if NUMBER_RULE in prompt else "") + ("+claim_rule" if CLAIM_RULE in prompt else "")
                 + ("+style_rules" if STYLE_RULES in prompt else "") + ("+correction_note" if "A local check of" in prompt else "")}  # fmt: skip
        _record(entry)
        text = str(data.get("result", ""))
        if data.get("is_error") or re.search(r"usage limit|rate limit|limit reached|resets at", text, re.I):
            raise Stop(f"session for {bundle.name} ended with an error or a usage limit: {text[:200]}")
        if not (bundle / "output.json").exists() and (bundle / "requests.json").exists():
            print(_cli("fetch", str(bundle), *common))
            check_memory()
            data = _session(bundle, AFTER_FETCH, resume=data.get("session_id"))
            _record(entry | {"step": "answer_after_fetch", "seconds": data["_seconds"], "is_error": data.get("is_error"),
                             "turns": data.get("num_turns"), "notional_cost_usd_not_billed": data.get("total_cost_usd")})  # fmt: skip
        if not (bundle / "output.json").exists():
            raise Stop(f"the session for {bundle.name} wrote no output.json")
    model = _model_of(bundle)
    return _cli("ingest", str(bundle), "--model", model, "--bundles", str(BUNDLES), *common)


def _model_of(bundle: Path) -> str:
    for line in reversed(LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []):
        entry = json.loads(line)
        if entry["bundle"] == bundle.name and entry["models"]:
            return str(entry["models"][0])
    return "unknown"


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.agent_sessions")
    parser.add_argument("--run", required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=40, help="stop after this many tasks")
    parser.add_argument("--version", type=int, default=1, help="store version (a new version starts a fresh store)")
    options = parser.parse_args(arguments)
    common = ["--pack", str(options.pack), "--store", str(STORE_ROOT)]
    run_args = ["--run", options.run, "--view", VIEW, "--version", str(options.version)]
    prompt = prompt_for(options.version)
    try:
        print("Claude Code login:", json.dumps(auth_status()))
        text = _cli("next", *run_args, *common, "--bundles", str(BUNDLES), "--max-issues", str(MAX_ISSUES))
        print(text)
        done = 0
        while (pending := _bundles(text)) and done < options.limit:
            text = run_bundle(pending[0], [*common], prompt)
            print(text)
            done += 1
            if "Nothing is pending" in text:
                break
            if not _bundles(text):  # ingest prints new bundles; otherwise ask next again
                text = _cli("next", *run_args, *common, "--bundles", str(BUNDLES))
                print(text)
    except Stop as stop:
        print(f"Stopped: {stop}", file=sys.stderr)
        return 2
    status = _cli("status", *run_args, *common)
    print(status)
    final = _cli("next", *run_args, *common, "--bundles", str(BUNDLES))
    print(final)
    return 0 if "Nothing is pending" in final else 1


if __name__ == "__main__":
    sys.exit(main())
