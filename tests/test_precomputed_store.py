"""M4d Phase 2: task keys, write-once records and manifest integrity of the precomputed store."""

import json
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from backend.orchestration.contracts import DetectionTask
from backend.precomputed import store as s
from backend.precomputed.store import Store, StoreError, Versions, canonical, preimage, task_key
from tests import orchestration_fakes as f
from tests.test_precomputed_flow import Demo, by

PACK = "ab" * 32
VERSIONS = Versions(MappingProxyType({r: "1" * 64 for r in s.ROLES}), MappingProxyType({r: "2" * 64 for r in s.ROLES}),
                    "3" * 64)  # fmt: skip
TASK = DetectionTask(run_id=f.RUN, cluster_ids=[], metric_ids=["MET-A"], max_issues=3)


def key(role: str = "detection", task: Any = TASK, codes: Any = None, versions: Versions = VERSIONS, **ident: str) -> str:
    fields = {"run_id": f.RUN, "pack_sha256": PACK, "view": f.VIEW} | ident
    return task_key(preimage(role, task, codes, versions=versions, **fields))  # type: ignore[arg-type]


# --- Keys ---


def test_canonical_json_is_fixed_whatever_the_key_order() -> None:
    assert canonical({"b": 1, "a": [1, {"d": 2, "c": 3}]}) == canonical({"a": [1, {"c": 3, "d": 2}], "b": 1})
    assert canonical({"a": "é"}) == b'{"a":"\\u00e9"}'
    with pytest.raises(ValueError):
        canonical({"a": float("nan")})


def test_a_task_key_is_deterministic() -> None:
    assert key() == key() and len(key()) == 64
    assert key(codes=("b", "a")) == key(codes=("a", "b"))  # correction codes are a set


def test_the_preimage_binds_every_dimension() -> None:
    image = preimage("detection", TASK, None, run_id=f.RUN, pack_sha256=PACK, view=f.VIEW, versions=VERSIONS)
    assert set(image) == {"key_version", "role", "agent_id", "run_id", "pack_sha256", "view", "task", "correction_codes",
                          "instruction_sha256", "output_schema_sha256", "evidence_rules_version"}  # fmt: skip
    assert image["pack_sha256"] == PACK  # the full hash, not a prefix


@pytest.mark.parametrize("change", [
    {"run_id": "RUN-OTHER"}, {"pack_sha256": "cd" * 32}, {"view": "valid_only"},
    {"task": DetectionTask(run_id=f.RUN, cluster_ids=[], metric_ids=["MET-B"], max_issues=3)},
    {"codes": ()}, {"codes": ("invalid_output",)},
    {"versions": Versions(MappingProxyType({r: "9" * 64 for r in s.ROLES}), VERSIONS.schema_sha256, "3" * 64)},
    {"versions": Versions(VERSIONS.instruction_sha256, MappingProxyType({r: "9" * 64 for r in s.ROLES}), "3" * 64)},
])  # fmt: skip
def test_every_bound_dimension_changes_the_key(change: dict[str, Any]) -> None:
    assert key(**change) != key()


def test_role_and_evidence_rules_change_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    images = {r: preimage(r, TASK, None, run_id=f.RUN, pack_sha256=PACK, view=f.VIEW, versions=VERSIONS) for r in s.ROLES}
    assert len({task_key(i) for i in images.values()}) == 4
    assert len({i["agent_id"] for i in images.values()}) == 4
    before = key()
    monkeypatch.setattr(s, "EVIDENCE_RULES_VERSION", 2)
    assert key() != before


def test_versions_hash_the_real_instructions_schemas_and_validators() -> None:
    versions = Versions.current()
    for role in s.ROLES:
        assert len(versions.instruction_sha256[role]) == 64 == len(versions.schema_sha256[role])
    assert len(set(versions.instruction_sha256.values())) == 4 and len(versions.validator_sha256) == 64


# --- Write-once records ---


def test_records_are_write_once(tmp_path: Path) -> None:
    store = Store(tmp_path, f.RUN, PACK, f.VIEW)
    store.create(12)
    record = {"key": "a" * 64, "value": 1}
    assert store.write("status", "a" * 64, record) is True
    assert store.write("status", "a" * 64, record) is False  # identical: fine, nothing rewritten
    with pytest.raises(StoreError, match="different content"):
        store.write("status", "a" * 64, record | {"value": 2})
    assert store.read("status", "a" * 64) == record
    with pytest.raises(StoreError):
        store.write("status", "b" * 64, record)  # the key must match the file name
    with pytest.raises(StoreError):
        store.write("other", "a" * 64, record)
    with pytest.raises(StoreError):
        store.write("status", "A" * 64, {"key": "A" * 64})


def test_store_settings_are_fixed_when_created(tmp_path: Path) -> None:
    store = Store(tmp_path, f.RUN, PACK, f.VIEW)
    store.create(12)
    store.create(12)
    with pytest.raises(StoreError):
        store.create(5)
    assert Store(tmp_path, f.RUN, PACK, f.VIEW, 2).folder != store.folder
    with pytest.raises(StoreError):
        Store(tmp_path, f.RUN, PACK, f.VIEW, 0)


def test_a_new_store_verifies(tmp_path: Path) -> None:
    store = Store(tmp_path, f.RUN, PACK, f.VIEW)
    assert store.verify(VERSIONS) == ["manifest.json is missing"]
    store.create(12)
    assert store.verify(VERSIONS) == []


# --- Tampering (on a real, complete store) ---


@pytest.fixture
def done(tmp_path: Path) -> Demo:
    demo = Demo(tmp_path)
    demo.complete()
    assert demo.verify() == 0
    return demo


def an_output(demo: Demo) -> Path:
    return demo.store().folder / "outputs" / f"{demo.meta(by(demo, 'journey', 'ISS-001'))['key'][:32]}.json"


def problems(demo: Demo) -> list[str]:
    return demo.store().verify(Versions.current())


def test_a_changed_byte_is_found(done: Demo) -> None:
    path = an_output(done)
    path.write_bytes(path.read_bytes().replace(b"Recorded step", b"Recorded stop"))
    assert any("has changed" in p for p in problems(done))
    assert done.verify() == 3 and done.replay() == 3


def test_a_missing_file_is_found(done: Demo) -> None:
    an_output(done).unlink()
    assert any("listed but missing" in p for p in problems(done))


def test_an_unlisted_file_is_found(done: Demo) -> None:
    (done.store().folder / "outputs" / ("f" * 32 + ".json")).write_text("{}", encoding="ascii")
    assert any("not listed" in p for p in problems(done))


def test_an_edited_manifest_is_found(done: Demo) -> None:
    path = done.store().folder / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["files"] = manifest["files"][1:]
    path.write_text(json.dumps(manifest), encoding="ascii")
    assert problems(done) == ["manifest file list does not match its own hash"]


def test_a_wrong_run_pack_or_view_in_the_store_is_found(done: Demo) -> None:
    store = done.store()
    path = store.folder / "store.json"
    path.write_text(path.read_text().replace(f'"view": "{f.VIEW}"', '"view": "valid_only"'), encoding="ascii")
    store.write_manifest()
    assert any("unreadable store" in p for p in problems(done))


def rewrite(demo: Demo, path: Path, change: Any) -> None:
    record = json.loads(path.read_text())
    change(record)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="ascii")
    demo.store().write_manifest()


def test_a_preimage_that_does_not_give_its_key_is_found(done: Demo) -> None:
    rewrite(done, an_output(done), lambda r: r["preimage"].update({"view": "valid_only"}))
    assert any("key does not match its preimage" in p for p in problems(done))


def test_an_output_whose_hash_does_not_match_is_found(done: Demo) -> None:
    rewrite(done, an_output(done), lambda r: r["output"].update({"shared_pattern": "Something else."}))
    assert any("output hash does not match" in p for p in problems(done))


def test_a_file_name_that_does_not_match_its_key_is_found(done: Demo) -> None:
    path = an_output(done)
    path.rename(path.with_name("e" * 32 + ".json"))
    done.store().write_manifest()
    assert any("does not hold the key" in p for p in problems(done))


def test_changed_instructions_or_schema_are_found(done: Demo) -> None:
    current = Versions.current()
    changed = Versions(MappingProxyType(dict(current.instruction_sha256) | {"journey": "0" * 64}),
                       current.schema_sha256, current.validator_sha256)  # fmt: skip
    assert any("instructions have changed" in p for p in done.store().verify(changed))
    changed = Versions(current.instruction_sha256, MappingProxyType(dict(current.schema_sha256) | {"journey": "0" * 64}),
                       current.validator_sha256)  # fmt: skip
    assert any("output schema has changed" in p for p in done.store().verify(changed))


def test_a_status_without_an_output_is_found(done: Demo) -> None:
    an_output(done).unlink()
    done.store().write_manifest()
    assert any("no matching output" in p for p in problems(done))


def test_output_requests_must_match_the_accepted_record(tmp_path: Path) -> None:
    demo = Demo(tmp_path)
    assert demo.next() == 0
    folder = by(demo, "detection")
    (folder / "requests.json").write_text(json.dumps({"requests": [{"tool": "get_metric",
                                                                    "metric_id": f.metric_ids(demo.pack)[0]}]}))  # fmt: skip
    assert demo.fetch(folder) == 0
    demo.complete()
    path = demo.store().folder / "outputs" / f"{demo.meta(folder)['key'][:32]}.json"
    rewrite(demo, path, lambda r: r.update({"requests": []}))
    assert any("requests differ" in p for p in problems(demo))
