"""Persistent corrections memory — loaded into EVERY relevant run.

`report_error "<what was wrong>"` appends here. Records are never deleted:
a mistake, once reported, can never be repeated by a later run.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

from ..config import repo_root
from ..models import (
    CandidateClaim,
    ClaimType,
    Correction,
    CorrectionsMemory,
    Story,
    normalise_text,
    utcnow,
)

_ENTITY_RE = re.compile(r"\b[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+)+\b")


def derive_entities(text: str, vocabulary: list[str] | None = None) -> list[str]:
    """Extract candidate entity names without an LLM (deterministic)."""
    found = {match.strip() for match in _ENTITY_RE.findall(text)}
    for known in vocabulary or []:
        if normalise_text(known) and normalise_text(known) in normalise_text(text):
            found.add(known)
    return sorted(found)


def prompt_block(memory: CorrectionsMemory) -> str:
    """Text injected into Research / Verification / Copy / QA system prompts."""
    active = memory.active()
    if not active:
        return (
            "CORRECTIONS MEMORY: empty. No previously reported factual mistakes. "
            "Still do not state any football fact from model memory."
        )
    lines = [
        "CORRECTIONS MEMORY (authoritative, permanent — never contradict these):",
        f"version: {memory.version}; active corrections: {len(active)}",
    ]
    for correction in active:
        lines.append(f"- [{correction.correction_id}] {correction.raw_text}")
        if correction.affected_entities:
            lines.append(f"  affected entities: {', '.join(correction.affected_entities)}")
        if correction.blocked_claim_types:
            lines.append(f"  blocked claim types: {', '.join(correction.blocked_claim_types)}")
    lines.append(
        "Any Story or claim touching these entities/facts must be re-verified against "
        "live structured data. If it cannot be verified, OMIT it or label it a rumour."
    )
    return "\n".join(lines)


class CorrectionsStore:
    def __init__(self, path: str | Path | None = None):
        if path is None:
            path = os.environ.get("PLAYBOOK_CORRECTIONS_PATH") or (
                repo_root() / "data" / "corrections_memory.json"
            )
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> CorrectionsMemory:
        if not self.path.exists():
            return CorrectionsMemory()
        with open(self.path, "r", encoding="utf-8") as handle:
            return CorrectionsMemory.model_validate(json.load(handle))

    def _save(self, memory: CorrectionsMemory, raw_text: str, *,
              affected_entities: list[str] | None = None,
              blocked_claim_types: list[ClaimType] | None = None,
              vocabulary: list[str] | None = None) -> CorrectionsMemory:
        entities = affected_entities if affected_entities is not None else derive_entities(raw_text, vocabulary)
        stamp = utcnow()
        correction_id = hashlib.sha256(
            f"{stamp.isoformat()}|{normalise_text(raw_text)}".encode("utf-8")
        ).hexdigest()[:16]
        memory.corrections.append(
            Correction(
                correction_id=correction_id,
                created_at=stamp,
                raw_text=raw_text,
                normalised_text=normalise_text(raw_text),
                affected_entities=entities,
                blocked_claim_types=list(blocked_claim_types or []),
            )
        )
        memory.version = len(memory.corrections)
        memory.updated_at = stamp
        return memory

    def add(self, raw_text: str, *, affected_entities: list[str] | None = None,
            blocked_claim_types: list[ClaimType] | None = None,
            vocabulary: list[str] | None = None) -> Correction:
        """Append a permanent correction. Atomic write; never removes entries."""
        if not raw_text or not raw_text.strip():
            raise ValueError("report_error needs a description of what was wrong")
        memory = self.load()
        memory = self._save(memory, raw_text.strip(),
                            affected_entities=affected_entities,
                            blocked_claim_types=blocked_claim_types,
                            vocabulary=vocabulary)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(memory.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        return memory.corrections[-1]

    def affects(self, memory: CorrectionsMemory, story: Story) -> bool:
        haystack = normalise_text(
            story.headline + " " + story.summary + " " + " ".join(story.entity_names())
            + " " + " ".join(c.statement for c in story.claims)
        )
        for correction in memory.active():
            for entity in correction.affected_entities:
                if normalise_text(entity) and normalise_text(entity) in haystack:
                    return True
        return False

    def blocks_claim(self, memory: CorrectionsMemory, claim: CandidateClaim) -> bool:
        haystack = normalise_text(f"{claim.statement} {claim.entity} {claim.value}")
        for correction in memory.active():
            if correction.blocked_claim_types and claim.claim_type in correction.blocked_claim_types:
                return True
            for entity in correction.affected_entities:
                if normalise_text(entity) and normalise_text(entity) in haystack:
                    return True
        return False
