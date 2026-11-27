"""Configuration loading. Kept deliberately small and readable."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ProjectConfig(_Loose):
    name: str = "The Playbook"
    timezone: str = "Africa/Lagos"
    output_root: str = "output"
    data_root: str = "data"
    dry_run: bool = False
    kill_switch: bool = False
    log_level: str = "INFO"
    log_format: str = "json"


class PillarConfig(_Loose):
    id: str
    weight: float = 1.0
    daily_cap: int = 1
    staleness_hours: int = 24
    label_required: str = ""


class LeagueConfig(_Loose):
    id: str
    display_name: str = ""
    enabled: bool = True
    structured_provider: str | None = None
    provider_competition_code: str | None = None
    rss: list[str] = Field(default_factory=list)
    note: str = ""


class CapsConfig(_Loose):
    default_news_staleness_hours: int = 24
    default_breaking_staleness_hours: int = 6
    min_sources_for_official: int = 1
    min_sources_for_confirmed: int = 2
    min_sources_for_reported: int = 2
    require_two_independent_sources: bool = True
    max_per_league_per_day: int = 2
    max_same_headline_per_days: int = 7


class VerificationConfig(_Loose):
    fact_sheet_signing: bool = True
    signing_key_env: str = "FACT_SHEET_SIGNING_KEY"
    corrections_memory_path: str = "data/corrections_memory.json"
    max_fact_sheet_age_hours: int = 6
    reject_unverifiable_claims: bool = True
    rumour_labels: list[str] = Field(default_factory=lambda: ["reports say", "reportedly", "unconfirmed"])
    on_correction: str = "quarantine_and_rerun"


class PublishingConfig(_Loose):
    mode: str = "package_only"


class HardwareConfig(_Loose):
    profile: str = "auto"
    gpu_hourly_rate: float | None = None
    cloud_burst: dict[str, Any] = Field(default_factory=dict)


class Config(_Loose):
    version: int = 1
    project: ProjectConfig = Field(default_factory=ProjectConfig)
    schedule: dict[str, Any] = Field(default_factory=dict)
    pillars: list[PillarConfig] = Field(default_factory=list)
    caps: CapsConfig = Field(default_factory=CapsConfig)
    leagues: list[LeagueConfig] = Field(default_factory=list)
    sources: dict[str, Any] = Field(default_factory=dict)
    verification: VerificationConfig = Field(default_factory=VerificationConfig)
    publishing: PublishingConfig = Field(default_factory=PublishingConfig)
    hardware: HardwareConfig = Field(default_factory=HardwareConfig)

    def enabled_leagues(self) -> list[LeagueConfig]:
        return [league for league in self.leagues if league.enabled]

    def pillar(self, pillar_id: str) -> PillarConfig | None:
        return next((p for p in self.pillars if p.id == pillar_id), None)

    def path(self, value: str) -> Path:
        candidate = Path(value)
        return candidate if candidate.is_absolute() else repo_root() / candidate


def load_config(path: str | Path | None = None) -> Config:
    """Load config.yaml, falling back to the committed example.

    Never reads secrets: API keys are referenced by env-var *name* only.
    """
    if path is None:
        path = os.environ.get("PLAYBOOK_CONFIG")
    if path is None:
        for name in ("config.yaml", "config.example.yaml"):
            candidate = repo_root() / name
            if candidate.exists():
                path = candidate
                break
    if path is None:
        return Config()
    with open(path, "r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return Config.model_validate(raw)
