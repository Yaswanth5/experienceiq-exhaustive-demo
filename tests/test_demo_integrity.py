"""Demo V2, milestone D0: the frozen V1 demo stays byte-for-byte intact.

The expected hashes below were written once, from commit c21122e0cd85d141c199ae1c048d7a218a81ae1f,
and must never be updated to make this test pass. A failure means a protected file changed.
"""

import hashlib
import json
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUN = "RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V"
PACK = "demo/evidence/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V-20261205T113204Z.json"
STORE = ROOT / "demo" / "precomputed_outputs" / RUN / "9bbf11fde3b4ecf4-all_observed-v1"

PROTECTED: dict[str, str] = {
    "backend/__init__.py": "c4d5842e5a384179318bb3211192a3ed68b56fd6aeaa7ea9db20282721b89643",
    "backend/config.py": "4ea8a09935c45bd83af91bd90b0a7225aa8b36ba884011149ae240977dc9628f",
    "backend/analysis/__init__.py": "221583112580b5cee2bf7da83b277c343fbcb40755b7873cb290e16d9c4234ec",
    "backend/analysis/access.py": "160060634fa03f082f20b31d046263967612fb17d0612d537d5d6bb6af81d641",
    "backend/analysis/hashing.py": "41d16895bc893a6647fa5525a20d839a6b99ad22059275a76e9da8bb27aa4f62",
    "backend/analysis/metrics.py": "816f011ab0c587a7ceaada06ede73f5188b8f15ab031e50cce62e0cfb4e72d8a",
    "backend/analysis/models.py": "2c840ff194ed2382d4ce8f447030a92f3e473cf258be7f5899f30e5d45f65517",
    "backend/analysis/pack.py": "144e03dee947aa9ea650bf51a060b23a2246ce5f093aa61749990d76f65acf6b",
    "backend/analysis/reader.py": "a3aabb59b7db0c3c07a4a915fb07c7bf355d990bc48d60b1f3241edb3601a771",
    "backend/analysis/signals.py": "109d6d07280705aa2f9b7c97f06a34db58fc2d948a99209af7147806ec8896ee",
    "backend/database/__init__.py": "2bfe79ee6749df9a62b0cba56fdd406316778132ca3c492b9919dbc36902f0da",
    "backend/database/engine.py": "c1564028a04adf89c47733eecb1bfd1310aa244359980366f09e15315fdccc6a",
    "backend/database/models.py": "45a69eee731be3ef1d5410123e3fd99f51fffebdd110b626a90cd6e10812e8f2",
    "backend/orchestration/__init__.py": "58d43262af6ab27be5bfa69d495d08d42bdf161074f72fc0cbfbbc4fc6ef292b",
    "backend/orchestration/agents.py": "4bd544d7821c40ee92030f58adb80934872dcf1d2e1c44873b21d7788828e4b0",
    "backend/orchestration/budget.py": "e6458f55fac66da8adcf1252ef2efbedda80dffbef1fe39d4b4e91d87d5c52db",
    "backend/orchestration/contracts.py": "b6ce4fcc1d935bb257e3154361097cc206e1e9619be2e1647d371dc7e8c65ecb",
    "backend/orchestration/numbers.py": "a18a864cb5020dbd15c23b49238b0e5ae901045e589b0687fce508b5627368c1",
    "backend/orchestration/selection.py": "334a59214d425be24ddbbc09eb042501ff9922f693bf60e8e28c1e40e949a553",
    "backend/orchestration/supervisor.py": "cfb46cc4fbc07362f0001b03434cc5dabff1f78bb2039371a15384d0201c3c41",
    "backend/orchestration/tools.py": "b1e8e91e625ec612069311939ed46bfcc4cd89757dedd74bfef8fdfcba71b4de",
    "backend/orchestration/validation.py": "4532dc1b105ca5fef3d1d160a7927268c9c75331ebe4e07144c4d0beddf4670b",
    "backend/orchestration/workflow.py": "3985649e4f9b1f3747bd273fb15e5952fa57fa87d71a3acb76ea171c807d7756",
    "backend/precomputed/__init__.py": "40c6972af1fe72a8a25fb3291fb2246d90e642bb98140055bdf82e85d54f964f",
    "backend/precomputed/__main__.py": "50d7997b3736f91d73a1e7d1644fe50df1f1318990b4b2608eb87280243bff75",
    "backend/precomputed/agents.py": "43a25e3e2ce658d411107e76781ea2fd9403131b46bf5c77723dd739a27ed323",
    "backend/precomputed/evidence.py": "abc5684cf5bdd44eff2c1c0a5f020c417cc81994754e957c396321aeb237516a",
    "backend/precomputed/store.py": "7b84c84cb09d4285395159a6a0141d359c554eeb6cc2bc327e750f166556bc71",
    "backend/precomputed/instructions/detection.md": "1fc1a87515df241625f98bd998162bd6374bc39c842c65725a9d207c8f96c826",
    "backend/precomputed/instructions/journey.md": "7ec695fbcbbacd560251ff811174dfdfec1e36c916c8397251dde90801481187",
    "backend/precomputed/instructions/recommendation.md": "def6c06bf65d308b42010d588055d140c33cf4afe43166035f4d74d9dce17a3a",
    "backend/precomputed/instructions/root_cause.md": "3e19d2a38f6ca1d6cf77ef8b771daaa0953f4feff5351fadb17581e77e6c3d5c",
    "backend/schemas/__init__.py": "7321b664f354e2d964488f2a93f79d6bae82b4d7a818c8f2aeb625a785537ed5",
    "backend/schemas/common.py": "cf22af147b4320271996183f9d967bd48b05a66d489c124bcbc6a5512f1e18a0",
    "backend/tracking/__init__.py": "5c0c2f42646c8878459dc7b9f6913d2530708c59a3160b769e0a4b3fd375491e",
    "backend/tracking/intake.py": "418ff0831cffa312f53e6c231f199186b0e6d864de001e68f0dd3ebb1b38ba85",
    "backend/tracking/quality.py": "257bb17f8bb3ba4e448a975f363edcd55cc7ebac16de0865e96a118af76c46f9",
    "backend/tracking/runs.py": "15b27d7988400affab0affa60cc5089f8a0d063fbd58bb236d0df27a7325c7a8",
    "demo/evidence/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V-20261205T113204Z.json": "b688b476c67f3521ab03b3536ddcdcd84a56157cd6859082cf24bdefd5b03d93",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/manifest.json": "4a4c19dc3a35c2c64b944bd711136f6f03d5dbe43330d78cbd6e5ad2a71b1366",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/0f4be41a79e6e6a5f2b4b24e7b7286ea.json": "bc40904fcaa913bdf40dba62f690df85630312d4f138731d09a5c08903d8ce5c",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/121075cb8c94e96c8e3a85e2a0b63e8c.json": "1546fb738039f8dcb6cdef9c40bdd9a08751f72a17177bf024aeb6fe2b6cf0b6",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/34497727b377eaeaa66e0ee5e887e166.json": "ba640577bedf27c6bbddce07bbda7fc4cfd1d6b68e61c2cd02fba7d6c295281f",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/689069f0e414dec1385c0a33988648bf.json": "f3e12baa2193c59cb513d9da5ffe0f23e9153130ed3aaf6b2e01ff4362902268",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/7c8e174a868d40aa314a8b925de411af.json": "b71f579ba38febdde2f97e87f16b81fbfb8efb1a0976bd4089a24d5a093dc1df",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/ae8275761df6adb642784839c68fe923.json": "ecdd2815e8601b59728662473df689fa858c6b1d1066f8466dfa3f92361b0f49",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/outputs/bb4d9f7878979676dbbfb21d5aec14e2.json": "a96c8a17950f28ae175bf62f53c21aeda2114e08f0a92ef25904f15b40ee25eb",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/0f4be41a79e6e6a5f2b4b24e7b7286ea.json": "9964bc923f61aadf3fca5aeb1cceb0cca2e35eb2b914d1a45b5d9a767c062654",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/121075cb8c94e96c8e3a85e2a0b63e8c.json": "b1b22094edbcba5212481f98e6704b7240def2c9a8ba155703e0ef301fc8f5aa",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/34497727b377eaeaa66e0ee5e887e166.json": "128fcdfb127d30b543aba95d0384aeece656eddc61f8c67b2b2255cda285a5a5",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/689069f0e414dec1385c0a33988648bf.json": "9cfc56d2959a3a9504be32ecc731861a452aa4c78a0d89cd99edeb8c8d37756b",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/7c8e174a868d40aa314a8b925de411af.json": "d8e6ffa360d24d3854ee1c03c2e91807d802cf01eb784d2867b1fea040d56025",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/ae8275761df6adb642784839c68fe923.json": "e0ca7cf974e76194739d7008d0886cb3d11042d3de44f7a07cbce51539bf4771",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/pending/bb4d9f7878979676dbbfb21d5aec14e2.json": "bcdaef86884c302ba63bf61ae2f1114c61803b70ab546dc990ba2fbe019b16eb",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/0f4be41a79e6e6a5f2b4b24e7b7286ea.json": "a66fb33afc9f87e8cbea95a0a26d8f0757897b351a0d70a068ee4e382a72dd6d",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/121075cb8c94e96c8e3a85e2a0b63e8c.json": "f63405ebc6ab4b844a9a796c2e23c838a2e5ec904d6aa37426a0497a13769ac0",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/34497727b377eaeaa66e0ee5e887e166.json": "a1f9de380b80d4fa304cba4697b8cf7d4f1795877c2d877aa075370a7a357f39",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/689069f0e414dec1385c0a33988648bf.json": "07ae906a83a182d4af44746b5df945bf754b9299faa6eebe2ba064b665a9e7ea",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/7c8e174a868d40aa314a8b925de411af.json": "684ffce32cef4477aa4072c7aea6d5bf65d00a1ad07db9a24ac7a10900c45e1a",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/ae8275761df6adb642784839c68fe923.json": "4e9debf73c5e65262f2b0eb6dbeb86f52ddc374602d23ff18bbd654d8ebb0e9b",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/status/bb4d9f7878979676dbbfb21d5aec14e2.json": "edc9266eb93fe25d15f0d80daeab6cf8a6589315eefadb0768f34dbf15612d46",
    "demo/precomputed_outputs/RUN-DXASP6ZFTW6FTFXAUOKU3XUN5V/9bbf11fde3b4ecf4-all_observed-v1/store.json": "bc388616dd64ebb832d5dc9c26b4e94c52dcd095ca6c09edea6e47992aa4c54e",
    "requirements.lock": "dce36cf9c4fd7b4607544db7704f5b936581d543cc4e37cd15eed34b82058350",
    "requirements.txt": "419f96a0e52ba12dde75783f80175dd58f6bf36f85acb8b0f1948c44acc787a4",
}

INSTRUCTIONS = {
    "detection": "1fc1a87515df241625f98bd998162bd6374bc39c842c65725a9d207c8f96c826",
    "journey": "7ec695fbcbbacd560251ff811174dfdfec1e36c916c8397251dde90801481187",
    "root_cause": "3e19d2a38f6ca1d6cf77ef8b771daaa0953f4feff5351fadb17581e77e6c3d5c",
    "recommendation": "def6c06bf65d308b42010d588055d140c33cf4afe43166035f4d74d9dce17a3a",
}
SCHEMAS = {
    "detection": "99b780b2b37ffb31e9ebb335d3a56377f479140ae4a96928134c4422f55e6a43",
    "journey": "e3db11af908b1685a677e2a8aebbea621f826c0fb671d1173c90cc9a939275ef",
    "root_cause": "1bf3bc483ef3cd3be48182a16b5cee7f65f68589c2a049cad2595fab628bc994",
    "recommendation": "125e88549773cd66722e8d070a4f11e9f911574ee9eaa26e080ddbd21705d307",
}
VALIDATOR = "2e717c3bbc3cf2e12bf32b74a1ac1cf508492c6460c9bda7eedb754bb79e7b9f"
PINS = {"pydantic": "2.14.4", "pydantic-core": "2.50.5"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _store_state() -> dict[str, tuple[str, int]]:
    return {p.relative_to(STORE).as_posix(): (_sha(p), p.stat().st_mtime_ns) for p in sorted(STORE.rglob("*")) if p.is_file()}


def test_protected_paths_are_unchanged() -> None:
    assert len(PROTECTED) == 64
    changed = [path for path, digest in PROTECTED.items() if _sha(ROOT / path) != digest]
    assert changed == []


def test_store_holds_exactly_the_stored_files() -> None:
    stored = {f"{STORE.relative_to(ROOT).as_posix()}/{name}" for name in _store_state()}
    assert stored == {p for p in PROTECTED if p.startswith("demo/precomputed_outputs/")}
    assert len(stored) == 23


def test_installed_versions_match_the_pins() -> None:
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    for name, version in PINS.items():
        assert f"{name.replace('-', '_')}=={version}" in lock or f"{name}=={version}" in lock
        assert metadata.version(name) == version


def test_live_bindings_match_all_seven_stored_invocations() -> None:
    from backend.precomputed.store import Versions

    live = Versions.current()
    assert dict(live.instruction_sha256) == INSTRUCTIONS
    assert dict(live.schema_sha256) == SCHEMAS
    assert live.validator_sha256 == VALIDATOR
    images = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if "output_schema_sha256" in node:
                images.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for pending in sorted((STORE / "pending").glob("*.json")):
        walk(json.loads(pending.read_text(encoding="utf-8")))
    assert len(images) == 7
    for image in images:
        assert image["instruction_sha256"] in INSTRUCTIONS.values()
        assert image["output_schema_sha256"] in SCHEMAS.values()
    statuses = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((STORE / "status").glob("*.json"))]
    assert [s.get("validator_sha256") for s in statuses] == [VALIDATOR] * 7


_PROBE = """
import sys
from backend.precomputed.__main__ import main
code = main(sys.argv[1:])
print("DATABASE_MODULES", sorted(m for m in sys.modules if m.startswith("backend.database")))
sys.exit(code)
"""


def _cli(*arguments: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("EIQ_")}
    env["EIQ_DATABASE_PATH"] = str(tmp_path / "absent" / "never.sqlite")
    return subprocess.run(
        [sys.executable, "-B", "-c", _PROBE, *arguments, "--run", RUN, "--view", "all_observed", "--pack", PACK],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip


def test_verify_and_replay_are_read_only(tmp_path: Path) -> None:
    before = _store_state()
    verify = _cli("verify", tmp_path=tmp_path)
    assert verify.returncode == 0, verify.stderr
    assert "Store intact" in verify.stdout
    assert "DATABASE_MODULES []" in verify.stdout
    result = tmp_path / "replay.json"
    replay = _cli("replay", "--result", str(result), tmp_path=tmp_path)
    assert replay.returncode == 0, replay.stderr
    assert "DATABASE_MODULES []" in replay.stdout
    data = json.loads(result.read_text(encoding="utf-8"))
    assert data["status"] == "awaiting_review"
    assert len(data["calls"]) == 7
    assert len(data["issues"]) == 1
    assert data["pending"] == []
    assert _store_state() == before
    assert not (tmp_path / "absent").exists()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(pytest.main([__file__]))
