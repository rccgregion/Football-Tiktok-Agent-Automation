"""Phase 2 pipeline wiring: config -> providers -> agents -> SQLite.

Kept in one place so the CLI, tests and (Phase 6) scheduler all use exactly the
same construction. No model weights, no API keys, no network in offline mode.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Config, LeagueConfig, load_config, repo_root
from .db import Database
from .hardware import HardwareInfo, detect, estimate_gpu_hours
from .logging_config import get_logger, log_event
from .models import ResearchInput, ResearchOutput, VerificationInput, VerificationOutput
from .providers import FeedProvider, SearchProvider, StructuredDataProvider
from .providers.fixture_data import PHASE2_FIXTURES
from .providers.fixtures import FixtureProvider
from .providers.openfootball import OpenFootballProvider
from .providers.web import RSSProvider
from .research.agent import ResearchAgent
from .verification.agent import VerificationAgent
from .verification.corrections import CorrectionsStore

log = get_logger("playbook.pipeline")

DEFAULT_FIXTURES = PHASE2_FIXTURES


@dataclass
class Context:
    config: Config
    db: Database
    research: ResearchAgent
    verification: VerificationAgent
    corrections: CorrectionsStore
    hardware: HardwareInfo
    offline: bool = True
    now: datetime | None = None
    extras: dict[str, Any] = field(default_factory=dict)


def build_context(
    *,
    config_path: str | Path | None = None,
    offline: bool = True,
    db_path: str | Path | None = None,
    corrections_path: str | Path | None = None,
    fixtures_path: str | Path | None = None,
    now: datetime | None = None,
    structured_provider: StructuredDataProvider | None = None,
    feed_provider: FeedProvider | None = None,
    search_provider: SearchProvider | None = None,
) -> Context:
    cfg = load_config(config_path)

    if offline:
        # Offline mode is a deterministic, single-league fixture run. Raise the
        # per-league cap so every teaching case (verified / stale / rumour /
        # stale item) is visible in one demo instead of being capped away.
        cfg.leagues = [
            LeagueConfig(
                id="PL",
                display_name="Premier League (synthetic offline fixtures)",
                enabled=True,
                structured_provider="fixtures",
                rss=["fixture://phase2/offline"],
            )
        ]
        cfg.caps.max_per_league_per_day = 50

    db_path = db_path or cfg.path("data/playbook.db")
    db = Database(db_path)
    corrections = CorrectionsStore(
        corrections_path or cfg.verification.corrections_memory_path
    )

    if offline:
        fixtures = FixtureProvider(fixtures_path or DEFAULT_FIXTURES, now=now)
        structured: StructuredDataProvider = structured_provider or fixtures
        feed: FeedProvider = feed_provider or fixtures
        search: SearchProvider | None = search_provider or fixtures
    else:
        structured = structured_provider or OpenFootballProvider(cache=db)
        feed = feed_provider or RSSProvider()
        search = search_provider

    research = ResearchAgent(cfg, db, feed, search, corrections)
    verification = VerificationAgent(cfg, db, structured, corrections)
    hardware = detect(cfg.hardware.profile)
    log_event(log, 20, "context_built", offline=offline, profile=hardware.profile,
              leagues=[league.id for league in cfg.enabled_leagues()])

    return Context(
        config=cfg,
        db=db,
        research=research,
        verification=verification,
        corrections=corrections,
        hardware=hardware,
        offline=offline,
        now=now,
        extras={"search_provider": search},
    )


def run_phase2(ctx: Context, inp: ResearchInput | None = None, *, force: bool = False) -> dict[str, Any]:
    """Research -> Verification, with idempotent job bookkeeping + cost ledger."""
    from .db import content_hash

    inp = inp or ResearchInput()
    if ctx.now is not None:
        inp = inp.model_copy(update={"now": ctx.now})
    job_key = f"phase2-{inp.now.strftime('%Y-%m-%d') if inp.now else 'now'}"
    input_hash = content_hash({"leagues": inp.leagues, "since_hours": inp.since_hours,
                               "max_items": inp.max_items,
                               "corrections": ctx.corrections.load().version})
    if not force and ctx.db.job_is_done(job_key, "research_verify", input_hash):
        log_event(log, 20, "job_skipped_idempotent", job_key=job_key)
        return {"skipped": True, "job_key": job_key, "reason": "identical input already completed"}

    research_out: ResearchOutput = ctx.research.run(inp)
    verify_out: VerificationOutput = ctx.verification.run(
        VerificationInput(stories=research_out.stories, now=inp.now, dry_run=inp.dry_run)
    )

    ctx.db.record_cost(job_key, "research", "items_retrieved",
                       len(research_out.stories) + len(research_out.discarded), "item",
                       note="offline fixtures" if ctx.offline else "live sources")
    ctx.db.record_cost(job_key, "verification", "fact_sheets",
                       len(verify_out.fact_sheets), "item")
    if ctx.offline:
        ctx.db.record_cost(job_key, "pipeline", "gpu_hours", 0.0, "gpu_h",
                           unit_cost=ctx.config.hardware.gpu_hourly_rate,
                           note="Phase 2 is CPU-only; no model weights")
    ctx.db.record_job(job_key, "research_verify", input_hash, "done",
                      {"stories": len(research_out.stories),
                       "fact_sheets": len(verify_out.fact_sheets),
                       "rejected": len(verify_out.rejected)})

    return {
        "skipped": False,
        "job_key": job_key,
        "research": research_out,
        "verification": verify_out,
        "hardware": ctx.hardware.as_dict(),
        "gpu_estimate_voiceover_3_posts": estimate_gpu_hours(3, "voiceover"),
        "costs": ctx.db.cost_summary(),
        "db_counts": ctx.db.counts(),
    }
