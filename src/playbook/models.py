"""Pydantic schemas for the shared schema chain.

Phase 2 implements and validates: Story -> FactSheet (+ the schemas for the
later hand-offs so the whole chain is type-stable from day one).

Rule: nothing in a Fact Sheet comes from model memory. Every verified fact
carries source references and a verification timestamp.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Confidence = Literal["OFFICIAL", "CONFIRMED", "REPORTED", "RUMOUR"]
ClaimType = Literal[
    "player_club",
    "shirt_number",
    "manager",
    "league_position",
    "last_result",
    "transfer_status",
    "score",
    "fixture",
    "stat",
    "other",
]
EntityKind = Literal["player", "club", "manager", "competition", "other"]
SourceType = Literal["structured_api", "dataset", "rss", "web", "official", "wire"]

RUMOUR_LABELS = ("reports say", "reportedly", "unconfirmed", "rumour", "linked with")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalise_text(value: str) -> str:
    """Stable normalisation for names, headlines and dedupe keys."""
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


_CLUB_SUFFIXES = (" fc", " afc", " cf", " sc", " ac", " club", " f c")


def normalise_club(value: str) -> str:
    """Canonical club key: 'Arsenal FC' and 'Arsenal' must compare equal.

    Real openfootball data uses 'Arsenal FC'; news copy says 'Arsenal'. Without
    this, a correct current-club claim would be wrongly flagged as a stale club.
    """
    name = normalise_text(value)
    changed = True
    while changed:
        changed = False
        for suffix in _CLUB_SUFFIXES:
            if name.endswith(suffix) and len(name) > len(suffix):
                name = name[: -len(suffix)].strip()
                changed = True
    return name


def story_id_for(headline: str, entities: list[str]) -> str:
    key = normalise_text(headline) + "|" + "|".join(sorted(normalise_text(e) for e in entities))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class SourceRef(StrictModel):
    url: str = Field(min_length=1)
    title: str = ""
    publisher: str = ""
    published_at: datetime | None = None
    retrieved_at: datetime = Field(default_factory=utcnow)
    source_type: SourceType = "web"
    trust: float = Field(default=0.5, ge=0.0, le=1.0)

    @property
    def domain(self) -> str:
        host = urlparse(self.url).netloc.casefold()
        return host[4:] if host.startswith("www.") else host

    def is_official(self) -> bool:
        return self.source_type in ("official", "structured_api", "dataset")


class EntityMention(StrictModel):
    name: str = Field(min_length=1)
    kind: EntityKind
    canonical_id: str | None = None


class CandidateClaim(StrictModel):
    """An unverified claim extracted from a Story. Verification's only input."""

    claim_type: ClaimType
    entity: str = Field(min_length=1)
    value: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    source_urls: list[str] = Field(default_factory=list)


class Story(StrictModel):
    story_id: str
    headline: str = Field(min_length=1)
    summary: str = ""
    entities: list[EntityMention] = Field(default_factory=list)
    sources: list[SourceRef] = Field(min_length=1)
    confidence: Confidence
    virality_score: float = Field(default=0.0, ge=0.0, le=1.0)
    recommended_pillar: str
    league: str | None = None
    published_at: datetime
    retrieved_at: datetime = Field(default_factory=utcnow)
    staleness_hours: int = Field(default=24, ge=1)
    claims: list[CandidateClaim] = Field(default_factory=list)
    corrections_applied: list[str] = Field(default_factory=list)

    @field_validator("retrieved_at", "published_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    @model_validator(mode="after")
    def _rumour_must_be_labelled(self) -> "Story":
        if self.confidence == "RUMOUR" and not any(
            label in (self.headline + " " + self.summary).casefold() for label in RUMOUR_LABELS
        ):
            raise ValueError("RUMOUR stories must carry a rumour label ('reports say', 'reportedly', ...)")
        return self

    def is_stale(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        age_hours = (now - self.published_at).total_seconds() / 3600.0
        return age_hours > self.staleness_hours

    def entity_names(self) -> list[str]:
        return [e.name for e in self.entities]

    def independent_source_count(self) -> int:
        return len({s.domain for s in self.sources if s.domain})


class RawStory(StrictModel):
    """Provider-level item, before Research enriches it into a Story."""

    headline: str = Field(min_length=1)
    summary: str = ""
    url: str = Field(min_length=1)
    published_at: datetime
    publisher: str = ""
    source_type: SourceType = "rss"
    trust: float = Field(default=0.5, ge=0.0, le=1.0)
    league: str | None = None
    confidence: Confidence = "REPORTED"
    entities: list[EntityMention] = Field(default_factory=list)
    claims: list[CandidateClaim] = Field(default_factory=list)

    def entity_names(self) -> list[str]:
        return [e.name for e in self.entities]


class SearchHit(StrictModel):
    title: str
    url: str
    snippet: str = ""
    engine: str = ""
    retrieved_at: datetime = Field(default_factory=utcnow)


class SquadPlayer(StrictModel):
    name: str
    club: str
    shirt_number: int | None = None
    league: str = ""
    updated_at: datetime = Field(default_factory=utcnow)


class TeamInfo(StrictModel):
    name: str
    manager: str | None = None
    league_position: int | None = None
    last_result: str | None = None
    updated_at: datetime = Field(default_factory=utcnow)


class TransferRecord(StrictModel):
    player: str
    from_club: str | None = None
    to_club: str | None = None
    status: Literal["official", "confirmed", "rumour", "none"] = "none"
    reported_at: datetime = Field(default_factory=utcnow)


class StructuredSnapshot(StrictModel):
    """Structured squad/standings data used by the Verification hard gate."""

    snapshot_id: str
    league: str
    retrieved_at: datetime = Field(default_factory=utcnow)
    sources: list[SourceRef] = Field(default_factory=list)
    teams: dict[str, TeamInfo] = Field(default_factory=dict)
    players: dict[str, SquadPlayer] = Field(default_factory=dict)
    transfers: dict[str, TransferRecord] = Field(default_factory=dict)
    standings: list[dict[str, Any]] = Field(default_factory=list)
    matches: list[dict[str, Any]] = Field(default_factory=list)

    def player(self, name: str) -> SquadPlayer | None:
        return self.players.get(normalise_text(name))

    def team(self, name: str) -> TeamInfo | None:
        key = normalise_text(name)
        if key in self.teams:
            return self.teams[key]
        # Alias fallback: 'Arsenal' -> 'Arsenal FC'. Only accept an UNAMBIGUOUS
        # single match; otherwise return None so the claim is omitted, not guessed.
        wanted = normalise_club(name)
        matches = [info for stored, info in self.teams.items()
                   if normalise_club(stored) == wanted]
        return matches[0] if len(matches) == 1 else None

    def transfer(self, player: str) -> TransferRecord | None:
        return self.transfers.get(normalise_text(player))


class VerifiedFact(StrictModel):
    fact_id: str
    statement: str
    claim_type: ClaimType
    entity: str
    value: str
    sources: list[SourceRef]
    verified_at: datetime = Field(default_factory=utcnow)
    independent_source_count: int = Field(default=1, ge=1)


class FactSheet(StrictModel):
    """The ONLY object downstream agents are allowed to read."""

    fact_sheet_id: str
    story_id: str
    generated_at: datetime = Field(default_factory=utcnow)
    verified_facts: list[VerifiedFact] = Field(default_factory=list)
    omitted_claims: list[str] = Field(default_factory=list)
    rumours: list[str] = Field(default_factory=list)
    corrections_applied: list[str] = Field(default_factory=list)
    corrections_version: int = 0
    sources: list[SourceRef] = Field(default_factory=list)
    signature: str = ""
    signature_algorithm: Literal["HMAC-SHA256"] = "HMAC-SHA256"

    @staticmethod
    def _canonical_time(value: datetime) -> str:
        """Timezone-independent ISO string so JSON round-trips cannot break a signature."""
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")

    def signing_payload(self) -> str:
        """Canonical, stable bytes used for the signature."""
        import json

        payload = {
            "fact_sheet_id": self.fact_sheet_id,
            "story_id": self.story_id,
            "generated_at": self._canonical_time(self.generated_at),
            "corrections_version": self.corrections_version,
            "verified_facts": [
                {
                    "fact_id": f.fact_id,
                    "statement": f.statement,
                    "claim_type": f.claim_type,
                    "entity": normalise_text(f.entity),
                    "value": normalise_text(f.value),
                    "sources": sorted(s.url for s in f.sources),
                    "verified_at": self._canonical_time(f.verified_at),
                }
                for f in self.verified_facts
            ],
            "rumours": sorted(self.rumours),
            "omitted_claims": sorted(self.omitted_claims),
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Rejection(StrictModel):
    story_id: str
    reason_code: str
    detail: str


class ResearchInput(StrictModel):
    leagues: list[str] = Field(default_factory=list)
    pillars: list[str] = Field(default_factory=list)
    since_hours: int = 48
    max_items: int = 50
    now: datetime | None = None
    dry_run: bool = False


class ResearchOutput(StrictModel):
    run_id: str
    generated_at: datetime = Field(default_factory=utcnow)
    stories: list[Story] = Field(default_factory=list)
    discarded: list[Rejection] = Field(default_factory=list)
    corrections_version: int = 0


class VerificationInput(StrictModel):
    stories: list[Story] = Field(default_factory=list)
    now: datetime | None = None
    dry_run: bool = False


class VerificationOutput(StrictModel):
    run_id: str
    generated_at: datetime = Field(default_factory=utcnow)
    fact_sheets: list[FactSheet] = Field(default_factory=list)
    rejected: list[Rejection] = Field(default_factory=list)
    corrections_version: int = 0


class Correction(StrictModel):
    correction_id: str
    created_at: datetime = Field(default_factory=utcnow)
    raw_text: str
    normalised_text: str
    affected_entities: list[str] = Field(default_factory=list)
    blocked_claim_types: list[ClaimType] = Field(default_factory=list)
    status: Literal["active", "superseded"] = "active"
    origin: str = "report_error"


class CorrectionsMemory(StrictModel):
    """Persistent, append-only corrections memory injected into every run."""

    version: int = 0
    updated_at: datetime = Field(default_factory=utcnow)
    corrections: list[Correction] = Field(default_factory=list)

    def active(self) -> list[Correction]:
        return [c for c in self.corrections if c.status == "active"]


class CopyInput(StrictModel):
    """Phase 3 stub: proves downstream agents may ONLY receive a FactSheet."""

    fact_sheet: FactSheet

    @model_validator(mode="after")
    def _signed(self) -> "CopyInput":
        from .verification.signing import verify_fact_sheet

        if not verify_fact_sheet(self.fact_sheet):
            raise ValueError("CopyInput requires a validly signed, unexpired FactSheet")
        return self


class VisualSpec(StrictModel):
    """Phase 3 stub: artwork-only prompts + layout spec, no rendered text."""

    template_id: str
    art_prompts: list[str]
    layout: dict[str, Any] = Field(default_factory=dict)
    forbid_text_in_art: bool = True

    @field_validator("art_prompts")
    @classmethod
    def _no_text_requests(cls, prompts: list[str]) -> list[str]:
        banned = ("render the text", "write the name", "show the score",
                  "include a table", "draw the logo")
        for prompt in prompts:
            if any(phrase in prompt.casefold() for phrase in banned):
                raise ValueError("image prompts must never ask for readable text/names/scores/logos")
        return prompts


class Copy(StrictModel):
    """Output of the Phase 3 Copywriter. Must cite the signed Fact Sheet."""

    fact_sheet_id: str
    hook: str
    caption: str
    hashtags: list[str] = Field(default_factory=list)
    voiceover_script: str = ""
    rumour_labels: list[str] = Field(default_factory=list)
    ai_generated: Literal[True] = True
    language: str = "en-GB"


class Asset(StrictModel):
    asset_id: str
    kind: Literal["poster", "image", "audio", "video", "caption_file", "index"]
    path: str
    width: int | None = None
    height: int | None = None
    sha256: str = ""
    ai_generated: bool = True
    text_overlay_programmatic: bool = True
    ocr_verified: bool = False


class Assets(StrictModel):
    assets: list[Asset] = Field(default_factory=list)
    fact_sheet_id: str | None = None


class QAReport(StrictModel):
    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    ai_generated: Literal[True] = True
    tiktok_ai_label_required: Literal[True] = True


class Package(StrictModel):
    """Final ready-to-post package under output/YYYY-MM-DD/<slug>/."""

    package_id: str
    slug: str
    date: str
    directory: str
    fact_sheet_id: str
    copy_block: Copy | None = None
    visual_spec: VisualSpec | None = None
    assets: Assets = Field(default_factory=Assets)
    qa: QAReport | None = None
    publishing_mode: Literal["package_only", "queue_for_approval", "auto_publish"] = "package_only"
    ai_generated: Literal[True] = True
