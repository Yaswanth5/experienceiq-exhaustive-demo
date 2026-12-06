"""M4c Phase 1b: the orchestration package stays away from the database, hidden code,
model providers, the network, the shell and the filesystem.

Two checks: an AST guard over the package's own source (direct imports and calls), and a
fresh-interpreter probe over every module (everything they load, directly or not).
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.config import PROJECT_ROOT

PACKAGE = PROJECT_ROOT / "backend" / "orchestration"

BANNED_IMPORTS = (
    "backend.analysis.reader", "backend.analysis.pack", "sqlite3", "sqlalchemy", "backend.simulation",
    "backend.evaluation", "backend.api", "backend.database", "backend.config", "claude_agent_sdk", "mcp",
    "anthropic", "langgraph", "langchain", "os", "subprocess", "socket", "httpx", "requests", "urllib",
    "pathlib", "shutil", "io", "tempfile", "importlib",
)  # fmt: skip
BANNED_CALLS = {"open", "eval", "exec", "compile", "__import__", "breakpoint", "input"}

# What no orchestration module may load, even indirectly.
PROBE_BANNED = (
    "sqlite3", "sqlalchemy", "backend.analysis.reader", "backend.analysis.pack", "backend.database",
    "backend.config", "backend.simulation", "backend.evaluation", "backend.api", "claude_agent_sdk", "mcp",
    "anthropic", "langgraph", "langchain", "httpx",
)  # fmt: skip


def sources() -> list[Path]:
    found = sorted(PACKAGE.glob("*.py"))
    assert {p.name for p in found} >= {"__init__.py", "contracts.py", "agents.py", "tools.py"}
    return found


def imported(tree: ast.AST) -> set[str]:
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    return names


def is_banned(module: str, banned: tuple[str, ...]) -> bool:
    return any(module == b or module.startswith(b + ".") for b in banned)


def test_no_banned_direct_imports() -> None:
    for path in sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not {m for m in imported(tree) if is_banned(m, BANNED_IMPORTS)}, path.name
        relative = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level]
        assert not relative, path.name  # every import is spelled out, so the guard sees it


def test_no_banned_calls() -> None:
    for path in sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        called |= {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        assert not called & BANNED_CALLS, (path.name, called & BANNED_CALLS)


def test_no_api_keys_or_provider_names_in_the_source() -> None:
    for path in sources():
        text = path.read_text(encoding="utf-8").lower()
        for word in ("api_key", "apikey", "anthropic_", "x-api-key", "bearer ", "http://", "https://", "environ"):
            assert word not in text, (path.name, word)


def test_nothing_can_approve() -> None:
    for path in sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)}
        assert not {n for n in names if "approve" in n.lower()}, path.name


def test_the_guard_notices_a_banned_import() -> None:
    tree = ast.parse("import sqlite3\nfrom backend.analysis.reader import load_run\nfrom os import path\n")
    assert {m for m in imported(tree) if is_banned(m, BANNED_IMPORTS)} == {"sqlite3", "backend.analysis.reader", "os"}
    assert not is_banned("osmosis", BANNED_IMPORTS)


def probe(modules: list[str]) -> dict[str, list[str]]:
    """Import each module in its own fresh interpreter and list the banned modules it loaded."""
    code = (
        "import importlib, json, sys; sys.path.insert(0, sys.argv[1]); banned = json.loads(sys.argv[2]); "
        "importlib.import_module(sys.argv[3]); "
        "print(json.dumps(sorted(m for m in sys.modules if any(m == b or m.startswith(b + '.') for b in banned))))"
    )
    env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "PYTHONDONTWRITEBYTECODE": "1"}
    out = {}
    for module in modules:
        done = subprocess.run([sys.executable, "-B", "-E", "-s", "-c", code, str(PROJECT_ROOT), json.dumps(PROBE_BANNED), module],
                              capture_output=True, text=True, timeout=120, cwd=PROJECT_ROOT, env=env)  # fmt: skip
        assert done.returncode == 0, done.stderr
        out[module] = json.loads(done.stdout)
    return out


def test_no_orchestration_module_loads_banned_code_even_indirectly() -> None:
    modules = ["backend.orchestration" + ("" if p.stem == "__init__" else "." + p.stem) for p in sources()]
    assert probe(modules) == {m: [] for m in modules}


@pytest.mark.parametrize("leaky", ["backend.analysis.pack", "backend.analysis.reader"])
def test_the_probe_notices_a_leak(leaky: str) -> None:
    assert {"backend.analysis.reader", "sqlite3", "sqlalchemy"} <= set(probe([leaky])[leaky])
