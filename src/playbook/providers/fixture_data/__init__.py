"""Bundled synthetic offline fixtures (JSON data, not Python modules)."""
from __future__ import annotations

from pathlib import Path

PHASE2_FIXTURES = Path(__file__).parent / "phase2_fixtures.json"

__all__ = ["PHASE2_FIXTURES"]
