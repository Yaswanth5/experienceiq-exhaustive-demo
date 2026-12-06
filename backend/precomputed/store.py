"""The local store of precomputed agent outputs (M4d): task keys, hashes, write-once records
and the manifest.

Layout (default root: demo/precomputed_outputs/, never committed by this code):

    <root>/<run_id>/<pack16>-<view>-v<N>/
        store.json          write-once: run, full pack hash, view, version, max_issues, versions
        pending/<key32>.json write-once: a task that needs an output (trusted copy of its identity)
        requests/<key32>.json write-once: the exact evidence requests accepted for that task
        outputs/<key32>.json write-once: an output from an interactive session, with its identity
        status/<key32>.json  write-once: how the workflow judged that output, the first time
        manifest.json       regenerated after every write from the files above

<key32> is the first 32 hex characters of the 64-character task key (128 bits; short enough for
Windows path limits). Every record holds its full key, and verification checks that they agree.

Four different hashes, never mixed:
- task key       sha256 of the canonical task preimage (which question is answered)
- evidence hash  sha256 of the canonical evidence calls and responses (what was served)
- output hash    sha256 of the canonical output (what was answered)
- record hash    sha256 of a record file's bytes; the manifest lists them, and its own
                 files_sha256 covers the sorted list (integrity of the whole set)

Integrity is proportionate to an educational demo: the hashes detect accidental edits,
corruption and stale files. They do not stop someone on this machine from rewriting files and
hashes together; the operator and the machine are part of the trust boundary.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel

from backend.config import PROJECT_ROOT
from backend.orchestration.contracts import (
    ROLES,
    AgentTask,
    CauseOutput,
    CauseTask,
    DetectionOutput,
    DetectionTask,
    JourneyOutput,
    JourneyTask,
    RecommendationOutput,
    RecommendationTask,
    Role,
)

KEY_VERSION = 1
EVIDENCE_RULES_VERSION = 1
STORE_FORMAT = 1
DEFAULT_ROOT = PROJECT_ROOT / "demo" / "precomputed_outputs"
INSTRUCTIONS_DIR = Path(__file__).resolve().parent / "instructions"
VALIDATOR_SOURCES = ("validation.py", "numbers.py")  # in backend/orchestration
KINDS = ("pending", "requests", "outputs", "status")
NAME_LENGTH = 32
AGENT_IDS: dict[str, str] = {
    "detection": "agent-1-behaviour-detection", "journey": "agent-2-customer-journey",
    "root_cause": "agent-3-root-cause", "recommendation": "agent-4-ux-recommendation",
}  # fmt: skip
OUTPUT_MODELS: dict[str, type[BaseModel]] = {
    "detection": DetectionOutput, "journey": JourneyOutput,
    "root_cause": CauseOutput, "recommendation": RecommendationOutput,
}  # fmt: skip
TASK_MODELS: dict[str, type[BaseModel]] = {
    "detection": DetectionTask, "journey": JourneyTask, "root_cause": CauseTask, "recommendation": RecommendationTask,
}  # fmt: skip


class StoreError(Exception):
    """A refused store operation. The message names files and fields, never their content."""


# --- Canonical JSON and hashes ---


def canonical(value: Any) -> bytes:
    """One fixed byte form: sorted keys, no spaces, ASCII only."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def sha256(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen(value: Any) -> Any:
    """A read-only deep copy of parsed JSON: dicts become mappings, lists become tuples."""
    if isinstance(value, Mapping):
        return MappingProxyType({k: frozen(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(frozen(v) for v in value)
    return value


def thawed(value: Any) -> Any:
    """Plain JSON again (for hashing and for handing a copy to the workflow)."""
    if isinstance(value, Mapping):
        return {k: thawed(v) for k, v in value.items()}
    if isinstance(value, tuple | list):
        return [thawed(v) for v in value]
    return value


# --- Versions that every task key binds ---


@dataclass(frozen=True)
class Versions:
    """Hashes of what shapes an answer, read once by trusted code before any run."""

    instruction_sha256: Mapping[str, str]
    schema_sha256: Mapping[str, str]
    validator_sha256: str

    @classmethod
    def current(cls, instructions_dir: Path = INSTRUCTIONS_DIR) -> "Versions":
        instructions = {role: hashlib.sha256((instructions_dir / f"{role}.md").read_bytes()).hexdigest()
                        for role in ROLES}  # fmt: skip
        schemas = {role: sha256(OUTPUT_MODELS[role].model_json_schema()) for role in ROLES}
        source = PROJECT_ROOT / "backend" / "orchestration"
        validator = hashlib.sha256(b"".join((source / name).read_bytes() for name in VALIDATOR_SOURCES)).hexdigest()
        return cls(MappingProxyType(instructions), MappingProxyType(schemas), validator)


def task_json(task: AgentTask) -> dict[str, Any]:
    return task.model_dump(mode="json")


def preimage(role: Role, task: AgentTask, correction_codes: tuple[str, ...] | None, *, run_id: str,
             pack_sha256: str, view: str, versions: Versions) -> dict[str, Any]:  # fmt: skip
    """Everything a task key binds. A stored output answers exactly this, and nothing else."""
    return {
        "key_version": KEY_VERSION, "role": role, "agent_id": AGENT_IDS[role], "run_id": run_id,
        "pack_sha256": pack_sha256, "view": view, "task": task_json(task),
        "correction_codes": sorted(correction_codes) if correction_codes is not None else None,
        "instruction_sha256": versions.instruction_sha256[role], "output_schema_sha256": versions.schema_sha256[role],
        "evidence_rules_version": EVIDENCE_RULES_VERSION,
    }  # fmt: skip


def task_key(image: Mapping[str, Any]) -> str:
    return sha256(thawed(image))


def parse_task(role: str, task: Any) -> AgentTask:
    """Rebuild a task from its stored JSON (strict, as the contracts require)."""
    parsed: AgentTask = TASK_MODELS[role].model_validate_json(json.dumps(thawed(task)))  # type: ignore[assignment]
    return parsed


# --- The store ---


class Store:
    """One store version for one run, pack and view. All writes are write-once."""

    def __init__(self, root: Path, run_id: str, pack_sha256: str, view: str, version: int = 1) -> None:
        if not isinstance(version, int) or isinstance(version, bool) or not 1 <= version <= 999:
            raise StoreError("version must be 1 to 999")
        self.run_id = run_id
        self.pack_sha256 = pack_sha256
        self.view = view
        self.version = version
        self.folder = Path(root).resolve() / run_id / f"{pack_sha256[:16]}-{view}-v{version}"

    # Files

    def _path(self, kind: str, key: str) -> Path:
        if kind not in KINDS:
            raise StoreError(f"unknown record kind {kind}")
        if len(key) != 64 or set(key) - set("0123456789abcdef"):
            raise StoreError("a record key is a 64-character task key")
        return self.folder / kind / f"{key[:NAME_LENGTH]}.json"

    @staticmethod
    def _bytes(record: Mapping[str, Any]) -> bytes:
        return json.dumps(thawed(record), indent=2, sort_keys=True, ensure_ascii=True).encode("ascii") + b"\n"

    def _write_once(self, path: Path, record: Mapping[str, Any]) -> bool:
        """Write a new file. An identical existing file is fine (resume); a different one is refused."""
        data = self._bytes(record)
        if path.exists():
            if path.read_bytes() != data:
                raise StoreError(f"{path.relative_to(self.folder).as_posix()} already exists with different content")
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:  # "x": never over an existing file
            file.write(data)
        return True

    def create(self, max_issues: int) -> None:
        """Create the store, or check that an existing one has the same settings."""
        self._write_once(self.folder / "store.json", self.settings(max_issues))
        self.write_manifest()

    def settings(self, max_issues: int) -> dict[str, Any]:
        return {"store_format": STORE_FORMAT, "run_id": self.run_id, "pack_sha256": self.pack_sha256,
                "view": self.view, "version": self.version, "max_issues": max_issues, "key_version": KEY_VERSION,
                "evidence_rules_version": EVIDENCE_RULES_VERSION}  # fmt: skip

    def exists(self) -> bool:
        return (self.folder / "store.json").exists()

    def read_settings(self) -> dict[str, Any]:
        path = self.folder / "store.json"
        if not path.exists():
            raise StoreError("no store here yet: run next first")
        settings: dict[str, Any] = json.loads(path.read_text(encoding="ascii"))
        expected = self.settings(settings.get("max_issues"))  # type: ignore[arg-type]
        if settings != expected or not isinstance(settings.get("max_issues"), int):
            raise StoreError("store.json does not match this run, pack, view and version")
        return settings

    def write(self, kind: str, key: str, record: Mapping[str, Any]) -> bool:
        if record.get("key") != key:
            raise StoreError("a record's key must match its file name")
        written = self._write_once(self._path(kind, key), record)
        if written:
            self.write_manifest()
        return written

    def read(self, kind: str, key: str) -> dict[str, Any] | None:
        path = self._path(kind, key)
        if not path.exists():
            return None
        record: dict[str, Any] = json.loads(path.read_text(encoding="ascii"))
        return record

    def keys(self, kind: str) -> list[str]:
        """The full task keys of one kind of record. A file whose name and key disagree is refused."""
        folder = self.folder / kind
        found = []
        for path in sorted(folder.glob("*.json")) if folder.exists() else []:
            key = json.loads(path.read_text(encoding="ascii")).get("key")
            if not isinstance(key, str) or path.stem != key[:NAME_LENGTH]:
                raise StoreError(f"{kind}/{path.name} does not hold the key its name gives")
            found.append(key)
        return found

    # Manifest

    def _record_files(self) -> list[Path]:
        files = [self.folder / "store.json"] if (self.folder / "store.json").exists() else []
        for kind in KINDS:
            folder = self.folder / kind
            if folder.exists():
                files += sorted(p for p in folder.iterdir())
        return files

    def _listing(self) -> list[dict[str, str]]:
        return [{"file": p.relative_to(self.folder).as_posix(), "sha256": file_sha256(p)} for p in self._record_files()]

    def write_manifest(self) -> None:
        listing = self._listing()
        manifest = {"store_format": STORE_FORMAT, "run_id": self.run_id, "pack_sha256": self.pack_sha256,
                    "view": self.view, "version": self.version, "files": listing,
                    "files_sha256": sha256(listing)}  # fmt: skip
        (self.folder / "manifest.json").write_bytes(self._bytes(manifest))  # regenerated: the only rewritten file

    def verify(self, versions: Versions) -> list[str]:
        """Every problem found, as short fixed descriptions; an empty list means the store is intact."""
        problems: list[str] = []
        manifest_path = self.folder / "manifest.json"
        if not manifest_path.exists():
            return ["manifest.json is missing"]
        try:
            manifest = json.loads(manifest_path.read_text(encoding="ascii"))
            settings = self.read_settings()
        except (ValueError, StoreError) as error:
            return [f"unreadable store: {type(error).__name__}"]
        for field in ("run_id", "pack_sha256", "view", "version"):
            if manifest.get(field) != getattr(self, field):
                problems.append(f"manifest {field} does not match")
        listed = manifest.get("files")
        if not isinstance(listed, list) or manifest.get("files_sha256") != sha256(listed):
            return [*problems, "manifest file list does not match its own hash"]
        on_disk = {e["file"]: e["sha256"] for e in self._listing()}
        in_manifest = {e.get("file"): e.get("sha256") for e in listed if isinstance(e, dict)}
        for name in sorted(set(in_manifest) - set(on_disk)):
            problems.append(f"{name} is listed but missing")
        for name in sorted(set(on_disk) - set(in_manifest)):
            problems.append(f"{name} is not listed in the manifest")
        for name in sorted(set(on_disk) & set(in_manifest)):
            if on_disk[name] != in_manifest[name]:
                problems.append(f"{name} has changed since it was written")
        if problems:
            return problems
        del settings  # read only to prove store.json matches this store
        return self._check_records(versions)

    def _check_records(self, versions: Versions) -> list[str]:
        problems: list[str] = []
        for kind in KINDS:
            folder = self.folder / kind
            if folder.exists():
                problems += [f"{kind}/{p.name} is not a record" for p in folder.iterdir()
                             if p.suffix != ".json" or len(p.stem) != NAME_LENGTH]  # fmt: skip
        if problems:
            return problems
        try:
            for kind in KINDS:
                self.keys(kind)
        except (StoreError, ValueError) as error:
            return [str(error) if isinstance(error, StoreError) else "a record is not valid JSON"]
        for kind in ("pending", "outputs"):
            for key in self.keys(kind):
                record = self.read(kind, key) or {}
                problems += [f"{kind}/{key[:12]}: {p}" for p in self._identity_problems(key, record, versions)]
                if kind == "outputs" and record.get("output_sha256") != sha256(record.get("output")):
                    problems.append(f"outputs/{key[:12]}: output hash does not match")
        for key in self.keys("requests"):
            record = self.read("requests", key) or {}
            if record.get("key") != key or self.read("pending", key) is None:
                problems.append(f"requests/{key[:12]}: no matching pending task")
        for key in self.keys("outputs"):
            output, requests = self.read("outputs", key) or {}, self.read("requests", key)
            if requests is not None and (output.get("requests") != requests.get("requests")
                                         or output.get("evidence_sha256") != requests.get("evidence_sha256")):  # fmt: skip
                problems.append(f"outputs/{key[:12]}: requests differ from the accepted request record")
        for key in self.keys("status"):
            status = self.read("status", key) or {}
            if status.get("key") != key or self.read("outputs", key) is None:
                problems.append(f"status/{key[:12]}: no matching output")
            elif status.get("status") not in ("accepted", "rejected"):
                problems.append(f"status/{key[:12]}: unknown status")
        return problems

    def _identity_problems(self, key: str, record: Mapping[str, Any], versions: Versions) -> list[str]:
        image = record.get("preimage")
        if record.get("key") != key or not isinstance(image, dict) or task_key(image) != key:
            return ["key does not match its preimage"]
        expected = {"key_version": KEY_VERSION, "run_id": self.run_id, "pack_sha256": self.pack_sha256,
                    "view": self.view, "evidence_rules_version": EVIDENCE_RULES_VERSION}  # fmt: skip
        problems = [f"{field} does not match the store" for field, value in expected.items() if image.get(field) != value]
        role = image.get("role")
        if role not in ROLES or image.get("agent_id") != AGENT_IDS[role]:
            return [*problems, "unknown role or agent"]
        if image.get("instruction_sha256") != versions.instruction_sha256[role]:
            problems.append("instructions have changed since this task was written (start a new store version)")
        if image.get("output_schema_sha256") != versions.schema_sha256[role]:
            problems.append("the output schema has changed since this task was written (start a new store version)")
        return problems

    def load(self) -> "StoredData":
        """Every record, read once into read-only memory. Agents never touch files."""
        return StoredData(
            outputs=MappingProxyType({k: frozen(self.read("outputs", k)) for k in self.keys("outputs")}),
            requests=MappingProxyType({k: frozen(self.read("requests", k)) for k in self.keys("requests")}),
            pending=MappingProxyType({k: frozen(self.read("pending", k)) for k in self.keys("pending")}),
            status=MappingProxyType({k: frozen(self.read("status", k)) for k in self.keys("status")}),
        )


@dataclass(frozen=True)
class StoredData:
    """A verified, read-only snapshot of one store version, loaded before a workflow run."""

    outputs: Mapping[str, Any]
    requests: Mapping[str, Any]
    pending: Mapping[str, Any]
    status: Mapping[str, Any]
