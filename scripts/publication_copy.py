"""Builds a clean, separate publication copy of the committed project for the private archive.

    python scripts/publication_copy.py <target-folder>

Exports the committed tree of HEAD (git archive: no untracked files, databases, caches, virtual
environments, node_modules or local output), removes the paths listed in EXCLUDE, scans every
remaining text file for secrets and local machine details, and writes PUBLICATION_MANIFEST.md
listing what was excluded and why. The working repository is not changed. Refuses to write into a
folder that already exists.
"""

import io
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDE = {
    "data/hidden/": "hidden answer key (which scenarios carry a planted fault); never an agent input",
    "demo/v2/simulation/plan_demo_v1.json": "hidden plan: maps every visit to its scenario and role (the demo V2 answer key)",
    "demo/v2/simulation/runs/": "run reports: map each synthetic session to its hidden scenario and role (answer key, session level)",
    "demo/v2/final/preserved_artifacts_sha256.txt": "local integrity checklist; it names files that are excluded here",
}

SECRET = re.compile(r"sk-ant-[\w-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[bp]-[\w-]{10,}")
LOCAL = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+|/home/[a-z]|AppData[\\/]|M8190", re.IGNORECASE)
# Known, intentional matches: detection patterns and dummy values inside tests and guards.
ALLOWED = {"backend/logging_config.py", "backend/simulation/catalogue.py", "frontend/site/build/guards.ts",
           "frontend/site/tests/guards.test.ts", "tests/test_config.py", "tests/test_logging.py", "scripts/publication_copy.py"}  # fmt: skip
EXTRA_WORDS: list[str] = []  # given on the command line after the folder: private words that must not appear


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    target = Path(sys.argv[1]).resolve()
    EXTRA_WORDS.extend(w.lower() for w in sys.argv[2:])
    if target.exists():
        print(f"{target} already exists; refusing to overwrite it.")
        return 1
    if ROOT in target.parents or target == ROOT:
        print("The publication copy must be outside the working repository.")
        return 1
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
    target.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")
    removed: list[str] = []
    for path, why in EXCLUDE.items():
        p = target / path
        if p.is_dir():
            removed += [f"{f.relative_to(target).as_posix()} ({why})" for f in sorted(p.rglob("*")) if f.is_file()]
            shutil.rmtree(p)
        elif p.exists():
            removed.append(f"{path} ({why})")
            p.unlink()
    problems = []
    files = sorted(f for f in target.rglob("*") if f.is_file())
    for f in files:
        rel = f.relative_to(target).as_posix()
        data = f.read_bytes()
        if b"\0" in data[:4096]:
            continue  # binary: PDF, MP4, WebM, PNG are checked separately by their sources
        text = data.decode("utf-8", errors="replace")
        if rel not in ALLOWED and SECRET.search(text):
            problems.append(f"{rel}: secret-like text")
        if LOCAL.search(text):
            problems.append(f"{rel}: local machine path")
        lower = text.lower()
        problems += [f"{rel}: private word {w!r}" for w in EXTRA_WORDS if w and w in lower]
    for name in (".env", "node_modules", ".venv", "__pycache__"):
        problems += [f"{p.relative_to(target).as_posix()}: should not be here" for p in target.rglob(name)]
    problems += [f"{p.relative_to(target).as_posix()}: database" for p in target.rglob("*") if p.suffix in {".sqlite", ".db", ".sqlite3"}]
    manifest = ["# Publication manifest", "", f"Built from commit `{revision}` of the working repository with `git archive` (committed files only).", "",
                "Never included (not committed): databases and their sidecar files, `data/events/`, `data/sessions/`, `output/`, "
                "`.venv/`, `node_modules/`, caches, `.env` files, local agent bundles.", "",
                "## Removed after export", ""] + [f"- {r}" for r in removed] + ["",
                "The source code that generates the plan (`backend/demo_v2/plan.py`) is included, so the answer key can be regenerated "
                "by anyone reading the code: this archive is not a blind test for human readers. Agents never read it.", "",
                "Tests and commands that read the removed files (the demo V2 plan, run reports and hidden roles) need them regenerated "
                "first: run `python -m backend.demo_v2.pipeline --label release-1.0 --release 1.0` (and release 1.1) as described in "
                "`docs/demo_guide.md`.", "",
                f"## Scan ({len(files)} files)", "", "Secrets, local machine paths, private words, databases, environments: "
                + ("none found." if not problems else f"{len(problems)} problem(s), listed below.")] + [f"- {p}" for p in problems]  # fmt: skip
    (target / "PUBLICATION_MANIFEST.md").write_bytes(("\n".join(manifest) + "\n").encode())
    print("\n".join(manifest[-(len(problems) + 1):]))
    print(f"{len(files)} files in {target}; removed {len(removed)}.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
