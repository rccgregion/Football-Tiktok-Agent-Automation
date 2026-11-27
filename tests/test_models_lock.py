"""Model lock: commercial-use gating, exact pins, SHA-256 verification."""
from __future__ import annotations

import json

import pytest

from playbook.models_lock import (
    ModelEntry,
    assert_allowed,
    assert_pinned,
    download_model,
    load_lock,
    lock_status,
    sha256_of,
    verify_checksum,
)


def test_lock_loads_and_every_model_is_commercial_use_clear():
    lock = load_lock()
    assert lock.version == 1
    assert len(lock.models) >= 6
    for entry in lock.models:
        assert entry.commercial_use is True
        assert_allowed(entry)
    assert lock.policy["commercial_use_only"] is True
    assert lock.policy["no_weights_downloaded_yet"] is True


def test_excluded_non_commercial_models_are_recorded():
    lock = load_lock()
    ids = {row["id"] for row in lock.excluded}
    assert "black-forest-labs/FLUX.1-dev" in ids
    assert "ComfyUI (bundled)" in ids
    assert "coqui/XTTS" in ids


def test_non_commercial_entry_is_refused():
    bad = ModelEntry(
        id="bad/model", category="tts", source_url="https://example.test",
        licence="CC-BY-NC-4.0", commercial_use=False,
        checksum_status="pending",
    )
    with pytest.raises(ValueError, match="non-commercial"):
        assert_allowed(bad)


def test_unpinned_models_cannot_be_downloaded():
    lock = load_lock()
    unpinned = next(m for m in lock.models if m.revision is None)
    with pytest.raises(ValueError, match="exact revision"):
        assert_pinned(unpinned)


def test_kokoro_is_the_only_entry_with_a_published_checksum():
    lock = load_lock()
    with_checksum = [m for m in lock.models if m.sha256]
    assert len(with_checksum) == 1
    assert with_checksum[0].id == "hexgrad/Kokoro-82M-v1.0"
    assert len(with_checksum[0].sha256) == 64


def test_sha256_verification(tmp_path):
    payload = tmp_path / "weights.bin"
    payload.write_bytes(b"deterministic bytes")
    digest = sha256_of(payload)
    assert verify_checksum(payload, digest)
    assert verify_checksum(payload, digest.upper())
    assert not verify_checksum(payload, "0" * 64)


def test_download_is_disabled_in_phase_2(tmp_path, monkeypatch):
    monkeypatch.delenv("PLAYBOOK_ALLOW_MODEL_DOWNLOAD", raising=False)
    with pytest.raises(RuntimeError, match="disabled"):
        download_model("Qwen/Qwen3-8B", tmp_path / "model.bin")


def test_download_refuses_unknown_or_unpinned_models(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYBOOK_ALLOW_MODEL_DOWNLOAD", "1")
    with pytest.raises(KeyError):
        download_model("not/in-lock", tmp_path / "model.bin")
    with pytest.raises(ValueError, match="exact revision"):
        download_model("Qwen/Qwen3-8B", tmp_path / "model.bin")


def test_lock_status_cli(capsys):
    from playbook.cli import main

    assert main(["models"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["weights_present"] is False
    assert status["excluded_count"] >= 8
    assert all(m["commercial_use"] for m in status["models"])
