"""Model lock: exact revisions, commercial-use gating and SHA-256 verification.

Phase 2 downloads NO weights. This module exists so that when a later phase
does, it cannot accidentally pull a floating `@latest`, a non-commercial model,
or a file whose checksum does not match.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .config import repo_root

DEFAULT_LOCK_PATH = repo_root() / "models.lock"
BANNED_LICENCE_MARKERS = ("non-commercial", "noncommercial", "cc-by-nc", "research only")


class ModelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    category: str
    revision: str | None = None
    source_url: str
    licence: str
    commercial_use: bool
    sha256: str | None = None
    checksum_status: str
    min_vram_gb: float = 0
    runtime: str = ""
    notes: str = ""


class ModelLock(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: int
    updated_at: str = ""
    policy: dict[str, Any] = Field(default_factory=dict)
    models: list[ModelEntry] = Field(default_factory=list)
    excluded: list[dict[str, str]] = Field(default_factory=list)

    def get(self, model_id: str) -> ModelEntry | None:
        return next((m for m in self.models if m.id == model_id), None)


def load_lock(path: str | Path | None = None) -> ModelLock:
    with open(path or DEFAULT_LOCK_PATH, "r", encoding="utf-8") as handle:
        return ModelLock.model_validate(json.load(handle))


def assert_allowed(entry: ModelEntry) -> None:
    """Refuse non-commercial / restricted models before any download or use."""
    if not entry.commercial_use:
        raise ValueError(f"{entry.id}: non-commercial model excluded from production")
    if any(marker in entry.licence.casefold() for marker in BANNED_LICENCE_MARKERS):
        raise ValueError(f"{entry.id}: licence {entry.licence!r} is not commercial-use clear")


def verify_checksum(path: str | Path, expected_sha256: str) -> bool:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected_sha256.lower()


def sha256_of(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assert_pinned(entry: ModelEntry) -> None:
    if not entry.revision:
        raise ValueError(
            f"{entry.id}: exact revision is not pinned. Fill `revision` and `sha256` "
            "in models.lock before downloading or using this model."
        )
    if not entry.sha256:
        raise ValueError(f"{entry.id}: sha256 missing; checksum verification is mandatory")


def download_model(model_id: str, dest: str | Path, *, lock_path: str | Path | None = None) -> Path:
    """Download ONE pinned model file and verify its SHA-256.

    Deliberately inert unless PLAYBOOK_ALLOW_MODEL_DOWNLOAD=1. Phase 2 sets no
    such flag, so no weights are downloaded by this build.
    """
    if os.environ.get("PLAYBOOK_ALLOW_MODEL_DOWNLOAD") != "1":
        raise RuntimeError(
            "model downloads are disabled (set PLAYBOOK_ALLOW_MODEL_DOWNLOAD=1 in the "
            "phase that actually needs weights; Phase 2 downloads nothing)"
        )
    lock = load_lock(lock_path)
    entry = lock.get(model_id)
    if entry is None:
        raise KeyError(f"{model_id} is not in models.lock")
    assert_allowed(entry)
    assert_pinned(entry)
    assert entry.sha256 is not None

    import httpx

    from .providers.net import build_client

    target = Path(dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    with build_client(120.0) as client, client.stream("GET", entry.source_url) as response:
        response.raise_for_status()
        with open(target, "wb") as handle:
            for chunk in response.iter_bytes():
                handle.write(chunk)
    if not verify_checksum(target, entry.sha256):
        target.unlink(missing_ok=True)
        raise RuntimeError(f"{model_id}: SHA-256 mismatch — file deleted")
    return target


def lock_status(path: str | Path | None = None) -> dict[str, Any]:
    lock = load_lock(path)
    for entry in lock.models:
        assert_allowed(entry)
    return {
        "version": lock.version,
        "policy": lock.policy,
        "models": [
            {
                "id": m.id,
                "licence": m.licence,
                "commercial_use": m.commercial_use,
                "revision": m.revision,
                "checksum_status": m.checksum_status,
                "pinned": bool(m.revision and m.sha256),
            }
            for m in lock.models
        ],
        "excluded_count": len(lock.excluded),
        "weights_present": False,
        "note": "Phase 2 downloads no model weights; all entries are declarations only.",
    }
