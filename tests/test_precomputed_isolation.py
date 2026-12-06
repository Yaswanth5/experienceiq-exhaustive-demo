"""M4d Phase 2: what bundles hold, where they go, and what the precomputed package may touch."""

import ast
import asyncio
import builtins
import io
import json
import os
import pathlib
import re
from pathlib import Path
from typing import Any

import pytest

from backend.config import PROJECT_ROOT
from backend.precomputed import __main__ as cli
from backend.precomputed.agents import PendingCollector, RunIdentity, stored_output_agents
from backend.precomputed.evidence import (
    HIDDEN_KEYS,
    BundleError,
    check_outside_repository,
    hidden_content,
    write_bundle,
)
from backend.simulation.catalogue import load_catalogue
from tests import orchestration_fakes as f
from tests.test_precomputed_flow import Demo

PACKAGE = PROJECT_ROOT / "backend" / "precomputed"
BANNED_IMPORTS = ("anthropic", "claude_agent_sdk", "mcp", "langgraph", "langchain", "httpx", "requests", "urllib",
                  "socket", "http", "aiohttp", "websockets", "ssl", "smtplib", "ftplib")  # fmt: skip


def sources() -> list[Path]:
    return sorted(PACKAGE.glob("*.py"))


def imported(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    return names | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}


def bundle_texts(demo: Demo) -> dict[str, str]:
    return {str(p.relative_to(demo.bundle_root)): p.read_text(encoding="utf-8")
            for b in demo.bundles() for p in b.rglob("*") if p.is_file()}  # fmt: skip


@pytest.fixture
def done(tmp_path: Path) -> Demo:
    demo = Demo(tmp_path)

    def writer(folder: Path) -> None:  # one rejected answer, so a correction bundle exists too
        meta = demo.meta(folder)
        if (meta["agent"], meta["issue_id"], meta["attempt_kind"]) == ("journey", "ISS-002", "normal"):
            demo.answer(folder, {"schema_version": "1.0", "run_id": f.RUN})
        else:
            demo.answer(folder)

    demo.complete(writer)
    return demo


# --- What bundles hold ---


def test_bundles_hold_only_role_scoped_evidence(done: Demo) -> None:
    for folder in done.bundles():
        role, task = done.meta(folder)["agent"], done.task(folder)
        calls = [e["call"] for e in json.loads((folder / "evidence_1.json").read_text())]
        tools = {c["tool"] for c in calls}
        if role == "detection":
            assert tools == {"get_signal_clusters"}
        elif role in ("journey", "root_cause"):
            assert tools == {"get_session_timeline"} and {c["session_id"] for c in calls} == task.session_ids
        else:
            assert calls == []
        options = json.loads((folder / "request_options.json").read_text())
        assert ("get_session_timeline" in options["request_tools"]) == (role != "recommendation")
        assert "get_signal_clusters" not in options["request_tools"]


def test_no_bundle_holds_hidden_field_names_or_catalogue_terms(done: Demo) -> None:
    texts = bundle_texts(done)
    assert any("correction.json" in name for name in texts)  # the correction bundle is scanned too
    catalogue = load_catalogue()
    ids = {p.persona_id for p in catalogue.personas} | {x.family_id for x in catalogue.families}
    ids |= {x.scenario_id for x in catalogue.scenarios}
    phrases = {p.label for p in catalogue.personas} | {x.name for x in catalogue.families}
    phrases |= {x.goal for x in catalogue.scenarios} | {p.main_goal for p in catalogue.personas}
    phrases = {t for t in phrases if len(t.split()) >= 3}  # single words such as "Support" are ordinary text
    assert ids and phrases
    for name, text in texts.items():
        assert not [i for i in ids if re.search(rf"(?<![A-Za-z0-9]){re.escape(i)}(?![A-Za-z0-9])", text)], name
        assert not [t for t in phrases if t in text], name
        if name.endswith(".json"):
            assert not _keys(json.loads(text)) & HIDDEN_KEYS, name
    assert hidden_content({n: t.encode() for n, t in texts.items()}) == []


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_bundles_hold_no_local_paths(done: Demo) -> None:
    for name, text in bundle_texts(done).items():
        for path in (str(Path.home()), str(done.base), str(PROJECT_ROOT), Path.home().name):
            assert path not in text, name


@pytest.mark.parametrize(("files", "flagged"), [
    ({"a.json": b'{"persona_id": "x"}'}, ["a.json"]),
    ({"a.json": b'{"note": "P03 again"}'}, ["a.json"]),
    ({"a.md": b"family J12"}, ["a.md"]),
    ({"a.md": b"friction F07"}, ["a.md"]),
    ({"a.json": b'{"session_id": "SES-P03AAA01", "evidence_id": "EV:SES-J12BCD34:000012"}'}, []),
    ({"a.json": b'{"metric_id": "MET-F03"}'}, ["a.json"]),  # conservative: refused rather than risked
])  # fmt: skip
def test_the_hidden_scan(files: dict[str, bytes], flagged: list[str]) -> None:
    assert hidden_content(files) == flagged


def test_a_bundle_with_hidden_data_is_not_written(tmp_path: Path) -> None:
    with pytest.raises(BundleError, match="hidden"):
        write_bundle(tmp_path / "x", {"task.json": b'{"scenario_id": "J01-AAAA"}'})
    assert not (tmp_path / "x").exists()


def test_session_settings_deny_shell_and_web_and_are_not_called_a_sandbox(done: Demo) -> None:
    settings = json.loads((done.bundles()[0] / ".claude" / "settings.json").read_text())
    assert set(settings["permissions"]["deny"]) == {"Bash", "WebFetch", "WebSearch"}
    assert all(r.startswith(("Read(./", "Write(./", "Edit(./")) for r in settings["permissions"]["allow"])
    doc = (PROJECT_ROOT / "docs" / "precomputed_agent_outputs.md").read_text(encoding="utf-8").lower()
    assert "not a security sandbox" in doc and "is a sandbox" not in doc


# --- Where bundles go ---


@pytest.mark.parametrize("inside", [PROJECT_ROOT, PROJECT_ROOT / "demo" / "bundles", PROJECT_ROOT / "output"])
def test_bundle_folders_inside_the_repository_are_refused(inside: Path) -> None:
    with pytest.raises(BundleError):
        check_outside_repository(inside)


def test_next_refuses_a_bundle_folder_in_the_repository(tmp_path: Path) -> None:
    demo = Demo(tmp_path)
    inside = PROJECT_ROOT / "demo" / "bundles-test"
    assert cli.main(["next", *demo.run_args(), "--bundles", str(inside)]) == cli.REFUSED
    assert not inside.exists()


# --- What the package may touch ---


def test_no_network_sdk_or_provider_imports() -> None:
    for path in sources():
        found = {m for m in imported(path) if any(m == b or m.startswith(b + ".") for b in BANNED_IMPORTS)}
        assert not found, (path.name, found)
    for path in [*sources(), *sorted((PACKAGE / "instructions").glob("*.md"))]:
        text = path.read_text(encoding="utf-8").lower()
        for word in ("api_key", "apikey", "x-api-key", "anthropic_", "bearer ", "http://", "https://"):
            assert word not in text, (path.name, word)


def test_only_the_command_line_may_start_a_program() -> None:
    for path in sources():
        assert ("subprocess" in imported(path)) == (path.name == "__main__.py"), path.name


def test_stored_output_agents_have_no_file_access_in_their_source() -> None:
    tree = ast.parse((PACKAGE / "agents.py").read_text(encoding="utf-8"))
    modules = imported(PACKAGE / "agents.py")
    assert not modules & {"os", "io", "pathlib", "shutil", "tempfile", "subprocess", "sqlite3"}
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    called |= {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"open", "read_text", "read_bytes", "write_text", "write_bytes", "mkdir", "unlink", "exec", "eval"}


def test_stored_output_agents_touch_no_file_during_a_run(done: Demo, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = cli.open_context(f.RUN, f.VIEW, pack_file=done.pack_file, root=done.root, version=1)
    data = cli.verified(ctx)  # loaded before the run, by trusted code
    collector = PendingCollector()
    agents = stored_output_agents(data, collector, RunIdentity(f.RUN, done.pack.pack_sha256, f.VIEW, ctx.versions))
    request = cli.RunRequest(run_id=f.RUN, pack_sha256=done.pack.pack_sha256, view=f.VIEW, max_issues=ctx.max_issues)

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("file access during the run")

    for target, name in ((builtins, "open"), (io, "open"), (os, "open"), (os, "listdir"), (os, "scandir"),
                         (pathlib.Path, "open"), (pathlib.Path, "read_text"), (pathlib.Path, "read_bytes"),
                         (pathlib.Path, "write_bytes"), (pathlib.Path, "exists")):  # fmt: skip
        monkeypatch.setattr(target, name, refuse)
    result = asyncio.run(cli.run_workflow(request, ctx.access, agents, ctx.pack, ctx.limits, metering="not_metered"))
    monkeypatch.undo()
    assert result.status == "awaiting_review" and len(collector.returned) == len(result.calls)


def test_nothing_can_approve_or_deploy() -> None:
    for path in sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)}
        names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not {n for n in names if "approve" in n.lower() or "deploy" in n.lower()}, path.name
