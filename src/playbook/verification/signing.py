"""Fact Sheet signing (HMAC-SHA256) and freshness validation.

Signature covers only verified facts + identity + corrections version, so any
edit to a fact invalidates the sheet. Downstream agents must call
`verify_fact_sheet` before reading it.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from ..config import repo_root
from ..models import FactSheet, utcnow

DEFAULT_KEY_FILE = repo_root() / "data" / "fact_sheet.key"


def _key_path() -> Path:
    override = os.environ.get("PLAYBOOK_SIGNING_KEY_FILE")
    return Path(override) if override else DEFAULT_KEY_FILE


def signing_key() -> bytes:
    """Env var wins; otherwise a local 0600 key file is created once."""
    from_env = os.environ.get("FACT_SHEET_SIGNING_KEY")
    if from_env:
        return from_env.encode("utf-8")
    path = _key_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
        path.chmod(0o600)
    return path.read_text(encoding="utf-8").strip().encode("utf-8")


def sign_fact_sheet(sheet: FactSheet) -> FactSheet:
    digest = hmac.new(signing_key(), sheet.signing_payload().encode("utf-8"), hashlib.sha256).hexdigest()
    return sheet.model_copy(update={"signature": digest})


def verify_fact_sheet(
    sheet: FactSheet, max_age_hours: int = 6, now: datetime | None = None
) -> bool:
    """Validate signature + freshness. `now` makes tests deterministic."""
    if not sheet.signature:
        return False
    expected = hmac.new(signing_key(), sheet.signing_payload().encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sheet.signature, expected):
        return False
    reference = now or utcnow()
    if reference - sheet.generated_at > timedelta(hours=max_age_hours):
        return False
    return True
