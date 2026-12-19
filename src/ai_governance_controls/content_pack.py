"""Bundled, versioned governance content pack.

`data/content_pack.json` is exported from aigovernance.com by
`scripts/export_mcp_content_pack.py` in the site repository. It holds the control
library and implementation kits as published on the site (CC BY 4.0). Regulation
write-ups, playbook guides, news and Model Radar stay on the site and are linked.
"""
from __future__ import annotations
import hashlib, json
from functools import lru_cache
from importlib import resources
from pathlib import Path

ATTRIBUTION = "Content from AI Governance Institute (aigovernance.com), licensed CC BY 4.0."


@lru_cache(maxsize=1)
def _load() -> dict:
    text = resources.files(__package__).joinpath("data/content_pack.json").read_text(encoding="utf-8")
    return json.loads(text)


def content_pack() -> dict:
    """A copy of the pack, so callers can't mutate the cached original."""
    return json.loads(json.dumps(_load()))


def pack_version() -> str:
    return _load()["manifest"]["packVersion"]


def verify_pack() -> bool:
    """True when the bundled pack matches the content hash in its manifest."""
    pack = _load()
    body = {k: v for k, v in pack.items() if k != "manifest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return pack["manifest"]["contentHash"] == "sha256:" + hashlib.sha256(canonical).hexdigest()


def export_pack(path: str | Path | None = None) -> dict:
    pack = content_pack()
    if path:
        Path(path).write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    return pack

export_content_pack = export_pack


def resolve_control(control_id: str) -> dict | None:
    item = _load()["controls"].get(str(control_id).strip().upper())
    return json.loads(json.dumps(item)) if item else None


def resolve_kit(slug: str) -> dict | None:
    item = _load()["kits"].get(str(slug).strip())
    return json.loads(json.dumps(item)) if item else None


def resolve_kit_artifact(artifact_id: str) -> tuple[str, str, dict] | None:
    """Accepts 'kit-slug/artifact-key', or a bare artifact key when only one kit uses it."""
    artifact_id = str(artifact_id).strip()
    kits = _load()["kits"]
    if "/" in artifact_id:
        slug, key = artifact_id.split("/", 1)
        art = kits.get(slug, {}).get("artifacts", {}).get(key)
        return (slug, key, json.loads(json.dumps(art))) if art else None
    matches = [(slug, artifact_id, k["artifacts"][artifact_id]) for slug, k in kits.items() if artifact_id in k["artifacts"]]
    if len(matches) == 1:
        slug, key, art = matches[0]
        return slug, key, json.loads(json.dumps(art))
    return None
