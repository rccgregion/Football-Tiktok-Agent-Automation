"""Agent B — Verification. THE HARD GATE.

No agent downstream may read anything except a signed Fact Sheet produced here.
Every verified fact is backed by retrieved sources + a structured check, and the
whole Story is rejected if any structured check finds a contradiction (e.g. a
stale club) or if the permanent corrections memory cannot be satisfied.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

from ..config import Config
from ..db import Database
from ..logging_config import get_logger, log_event
from ..models import (
    CandidateClaim,
    FactSheet,
    Rejection,
    SourceRef,
    Story,
    StructuredSnapshot,
    VerificationInput,
    VerificationOutput,
    VerifiedFact,
    normalise_text,
    utcnow,
)
from ..providers import StructuredDataProvider
from .corrections import CorrectionsStore, prompt_block
from .prompts import SYSTEM_PROMPT
from .signing import sign_fact_sheet
from .structured_checks import Decision, StructuredChecks

log = get_logger("playbook.agent.verification")

# Free-form/subjective claims state no football fact; omitting them is normal
# and must not trip the corrections hard gate. Everything else is factual.
FACTUAL_CLAIM_TYPES = {
    "player_club", "shirt_number", "manager", "league_position",
    "last_result", "transfer_status", "score", "fixture", "stat",
}


def independent_publishers(sources: list[SourceRef]) -> set[str]:
    """Count INDEPENDENT sources, not URLs.

    Two files from one dataset (en.1.json + en.1-full.json) are one publisher,
    not two independent confirmations. Prefer the declared publisher, falling
    back to the domain when no publisher is recorded.
    """
    keys: set[str] = set()
    for source in sources:
        key = normalise_text(source.publisher) or source.domain
        if key:
            keys.add(key)
    return keys


class VerificationAgent:
    name = "B_verification"

    def __init__(
        self,
        config: Config,
        db: Database,
        structured_provider: StructuredDataProvider,
        corrections_store: CorrectionsStore | None = None,
        prompt_override: str | None = None,
    ):
        self.config = config
        self.db = db
        self.structured_provider = structured_provider
        self.corrections_store = corrections_store or CorrectionsStore(
            config.verification.corrections_memory_path
        )
        self.prompt_override = prompt_override
        self._snapshots: dict[str, StructuredSnapshot | None] = {}

    @property
    def system_prompt(self) -> str:
        template = self.prompt_override or SYSTEM_PROMPT
        return template.format(corrections=prompt_block(self.corrections_store.load()))

    def _snapshot(self, league: str | None) -> StructuredSnapshot | None:
        key = league or "unknown"
        if key not in self._snapshots:
            try:
                snapshot = self.structured_provider.snapshot(key)
                if not self.config.project.dry_run:
                    self.db.save_snapshot(snapshot)
            except Exception as exc:  # provider boundary
                log_event(log, 40, "structured_provider_failed", league=key, error=str(exc))
                snapshot = None
            self._snapshots[key] = snapshot
        return self._snapshots[key]

    def run(self, inp: VerificationInput) -> VerificationOutput:
        now = inp.now or utcnow()
        memory = self.corrections_store.load()
        run_id = hashlib.sha256(
            f"verification|{now.isoformat()}|{memory.version}|"
            f"{','.join(s.story_id for s in inp.stories)}".encode("utf-8")
        ).hexdigest()[:16]

        assert "HARD GATE" in self.system_prompt
        assert prompt_block(memory) in self.system_prompt

        sheets: list[FactSheet] = []
        rejected: list[Rejection] = []
        for story in inp.stories:
            sheet, rejection = self.verify_story(story, now, memory)
            if rejection is not None:
                rejected.append(rejection)
                continue
            assert sheet is not None
            if self.config.verification.fact_sheet_signing:
                sheet = sign_fact_sheet(sheet)
                assert sheet.signature, "Fact Sheet must be signed"
            sheets.append(sheet)
            if not inp.dry_run:
                self.db.save_fact_sheet(sheet)

        log_event(
            log, 20, "verification_run_complete", run_id=run_id,
            input_stories=len(inp.stories), fact_sheets=len(sheets),
            rejected=len(rejected), corrections_version=memory.version,
        )
        return VerificationOutput(
            run_id=run_id,
            generated_at=now,
            fact_sheets=sheets,
            rejected=rejected,
            corrections_version=memory.version,
        )

    def verify_story(
        self, story: Story, now: datetime, memory: object
    ) -> tuple[FactSheet | None, Rejection | None]:
        """Return exactly one of (signed-pending FactSheet, Rejection)."""
        snapshot = self._snapshot(story.league)
        checks = StructuredChecks(snapshot)
        verified: list[VerifiedFact] = []
        omitted: list[str] = []
        rumours: list[str] = []

        # Rumours are labelled and NEVER promoted to verified facts.
        if story.confidence == "RUMOUR":
            for claim in story.claims:
                rumours.append(f"RUMOUR (unconfirmed): {claim.statement}")
            return self._sheet(story, now, [], omitted, rumours), None

        for claim in story.claims:
            result = checks.check(claim)
            flagged = self.corrections_store.blocks_claim(memory, claim)  # type: ignore[arg-type]

            if result.decision == Decision.REJECTED:
                log_event(log, 40, "claim_rejected", story_id=story.story_id,
                          claim_type=claim.claim_type, reason=result.reason)
                return None, Rejection(
                    story_id=story.story_id,
                    reason_code="stale_club_error" if "stale_club_error" in result.reason
                    else "structured_check_failed",
                    detail=result.reason,
                )
            if result.decision == Decision.OMITTED:
                if flagged and claim.claim_type in FACTUAL_CLAIM_TYPES:
                    # A previously reported mistake touching this FACTUAL claim
                    # MUST be re-verified against live structured data. It was
                    # not, so the hard gate rejects rather than risk repeating
                    # it. Subjective/free-form claims are simply omitted.
                    return None, Rejection(
                        story_id=story.story_id,
                        reason_code="correction_guard",
                        detail=f"corrections memory requires live verification; {result.reason}",
                    )
                omitted.append(f"{claim.claim_type}: {claim.statement} ({result.reason})")
                continue

            sources = self._sources_for(story, result.structured_sources)
            domains = independent_publishers(sources)
            caps = self.config.caps
            required = {
                "OFFICIAL": caps.min_sources_for_official,
                "CONFIRMED": caps.min_sources_for_confirmed,
                "REPORTED": caps.min_sources_for_reported,
                "RUMOUR": caps.min_sources_for_confirmed,
            }.get(story.confidence, 2)
            if caps.require_two_independent_sources and story.confidence != "OFFICIAL":
                required = max(required, 2)
            if not any(s.is_official() for s in sources):
                required = max(required, caps.min_sources_for_confirmed)
            if len(domains) < required:
                omitted.append(
                    f"{claim.claim_type}: {claim.statement} "
                    f"(insufficient independent sources: {len(domains)} < {required})"
                )
                if flagged and claim.claim_type in FACTUAL_CLAIM_TYPES:
                    return None, Rejection(
                        story_id=story.story_id,
                        reason_code="correction_guard",
                        detail="corrections memory requires two independent live sources",
                    )
                continue

            fact_id = hashlib.sha256(
                f"{story.story_id}|{claim.claim_type}|{normalise_text(claim.entity)}|"
                f"{normalise_text(claim.value)}".encode("utf-8")
            ).hexdigest()[:16]
            verified.append(
                VerifiedFact(
                    fact_id=fact_id,
                    statement=claim.statement,
                    claim_type=claim.claim_type,
                    entity=claim.entity,
                    value=result.verified_value or claim.value,
                    sources=sources,
                    verified_at=now,
                    independent_source_count=len(domains),
                )
            )
            if flagged:
                log_event(log, 20, "correction_reverified", story_id=story.story_id,
                          claim_type=claim.claim_type)

        if story.claims and not verified and not rumours:
            return None, Rejection(
                story_id=story.story_id,
                reason_code="no_verifiable_claims",
                detail="every candidate claim was omitted; nothing publishable",
            )
        return self._sheet(story, now, verified, omitted, rumours), None

    @staticmethod
    def _sources_for(story: Story, structured: list[SourceRef]) -> list[SourceRef]:
        deduped: dict[str, SourceRef] = {}
        for source in list(story.sources) + list(structured):
            deduped.setdefault(source.url, source)
        return list(deduped.values())

    def _sheet(
        self,
        story: Story,
        now: datetime,
        verified: list[VerifiedFact],
        omitted: list[str],
        rumours: list[str],
    ) -> FactSheet:
        memory = self.corrections_store.load()
        # Deterministic per (story, verified facts, corrections version). An
        # identical re-run is idempotent; a correction bumps the version and
        # produces a NEW id, leaving the quarantined one quarantined forever.
        body = "|".join(
            f"{f.fact_id}:{normalise_text(f.value)}" for f in verified
        ) + f"|v{memory.version}|{'/'.join(sorted(rumours))}"
        sheet_id = "fs-" + hashlib.sha256(
            f"{story.story_id}|{body}".encode("utf-8")
        ).hexdigest()[:20]
        all_sources: dict[str, SourceRef] = {}
        for source in story.sources:
            all_sources.setdefault(source.url, source)
        for fact in verified:
            for source in fact.sources:
                all_sources.setdefault(source.url, source)
        return FactSheet(
            fact_sheet_id=sheet_id,
            story_id=story.story_id,
            generated_at=now,
            verified_facts=verified,
            omitted_claims=omitted,
            rumours=rumours,
            corrections_applied=[c.correction_id for c in memory.active()],
            corrections_version=memory.version,
            sources=list(all_sources.values()),
        )
