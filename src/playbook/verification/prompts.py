"""Verification Agent system prompt, loaded from its own file so it can be swapped."""
from __future__ import annotations

from pathlib import Path

PROMPT_PATH = Path(__file__).parents[1] / "agents" / "prompts" / "b_verification.md"
SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")
