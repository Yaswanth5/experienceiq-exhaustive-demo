"""The evidence pack's content hash. Standard library only, so that code which checks a pack
(such as backend.analysis.access) never has to import the pack builder or the database reader.
"""

import hashlib
import json


def pack_hash(content: dict[str, object]) -> str:
    """SHA-256 of the pack without generated_at (and without the hash itself)."""
    body = {k: v for k, v in content.items() if k not in ("generated_at", "pack_sha256")}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()
