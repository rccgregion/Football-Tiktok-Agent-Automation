"""Agent A — Research.

Ingests allowlisted key-free sources, applies freshness/correction/cap rules,
and emits Story objects. Pure deterministic Python in Phase 2 (no LLM needed
for retrieval/ranking); a local LLM provider can be swapped in later.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from ..config import Config
from ..db import Database
from ..logging_config import get_logger, log_event
from ..models import (
    ResearchInput,
    ResearchOutput,
    Rejection,
    Story,
    normalise_text,
    story_id_for,
    utcnow,
)
from ..providers import FeedProvider, SearchProvider
from ..verification.corrections import CorrectionsStore, prompt_block
from .prompts import SYSTEM_PROMPT

log = get_logger("playbook.agent.research")

# Keys are the pillar ids in config.example.yaml — keep them in sync so the
# staleness/cap rules actually apply to the recommended pillar.
PILLAR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "breaking_news_transfers": ("breaking", "official", "confirmed", "announced", "signing", "transfer"),
    "post_match_review": ("match", "win", "draw", "defeat", "score", "highlights", "recap"),
    "preview": ("preview", "ahead of", "kickoff", "fixture", "build-up"),
    "tables_stats": ("record", "stat", "goals", "streak", "numbers", "xg", "table", "points"),
    "tactical_analysis": ("tactics", "press", "formation", "analysis", "shape"),
    "debates_rankings": ("rank", "debate", "best", "worst", "top ten", "greatest"),
    "history_facts": ("history", "anniversary", "classic", "legend", "on this day"),
    "rumours": ("reports say", "reportedly", "linked with", "rumour", "unconfirmed"),
    "nigerian_african_football": ("npfl", "super eagles", "afcon", "nigeria"),
    "international_football": ("international", "world cup", "nations league", "friendly"),
}


def recommend_pillar(headline: str, summary: str = "") -> str:
    haystack = (headline + " " + summary).casefold()
    scores = {pillar: sum(1 for kw in kws if kw in haystack) for pillar, kws in PILLAR_KEYWORDS.items()}
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] else "post_match_review"


def virality_score(item: object, trust: float = 0.5) -> float:
    """Deterministic, explainable proxy: source trust + keyword lift + freshness."""
    text = normalise_text((getattr(item, "headline", "") or "") + " " + (getattr(item, "summary", "") or ""))
    lift = sum(0.08 for kw in ("record", "official", "breaking", "final", "transfer", "derby", "champions", "ucl") if kw in text)
    return round(min(1.0, max(0.0, 0.35 + 0.5 * trust + lift)), 3)


class ResearchAgent:
    name = "A_research"

    def __init__(
        self,
        config: Config,
        db: Database,
        feed_provider: FeedProvider,
        search_provider: SearchProvider | None = None,
        corrections_store: CorrectionsStore | None = None,
        prompt_override: str | None = None,
    ):
        self.config = config
        self.db = db
        self.feed_provider = feed_provider
        self.search_provider = search_provider
        self.corrections_store = corrections_store or CorrectionsStore(
            config.verification.corrections_memory_path
        )
        self.prompt_override = prompt_override

    @property
    def system_prompt(self) -> str:
        memory = self.corrections_store.load()
        template = self.prompt_override or SYSTEM_PROMPT
        return template.format(corrections=prompt_block(memory))

    def run(self, inp: ResearchInput) -> ResearchOutput:
        now = inp.now or utcnow()
        memory = self.corrections_store.load()
        run_id = hashlib.sha256(
            f"research|{now.isoformat()}|{'|'.join(inp.leagues)}".encode("utf-8")
        ).hexdigest()[:16]

        assert "NEVER state a football fact from model memory" in self.system_prompt
        assert prompt_block(memory) in self.system_prompt

        leagues = [league for league in self.config.enabled_leagues()
                   if not inp.leagues or league.id in inp.leagues]
        candidates = []
        for league in leagues:
            for url in league.rss:
                try:
                    items = self.feed_provider.entries(url, now - timedelta(hours=inp.since_hours))
                except Exception as exc:  # provider boundary: one bad feed must not kill the run
                    log_event(log, 30, "feed_failed", url=url, error=str(exc))
                    continue
                for item in items:
                    item = item.model_copy(update={"league": item.league or league.id})
                    candidates.append(item)

        seen: set[str] = set()
        stories: list[Story] = []
        discarded: list[Rejection] = []
        per_league: dict[str, int] = {}

        for item in sorted(candidates, key=lambda c: virality_score(c, c.trust), reverse=True):
            if len(stories) >= inp.max_items:
                break
            sid = story_id_for(item.headline, item.entity_names())
            if sid in seen:
                discarded.append(Rejection(story_id=sid, reason_code="duplicate_in_run",
                                           detail=item.headline))
                continue
            seen.add(sid)
            pillar = recommend_pillar(item.headline, item.summary)
            rule = self.config.pillar(pillar)
            caps = self.config.caps
            default_hours = (caps.default_breaking_staleness_hours
                             if item.confidence == "RUMOUR" or pillar in ("breaking_news_transfers", "rumours")
                             else caps.default_news_staleness_hours)
            staleness_hours = rule.staleness_hours if rule else default_hours

            story = Story(
                story_id=sid,
                headline=item.headline,
                summary=item.summary,
                entities=item.entities,
                sources=[self._source_ref(item)],
                confidence=item.confidence,
                virality_score=virality_score(item, item.trust),
                recommended_pillar=pillar,
                league=item.league,
                published_at=item.published_at,
                retrieved_at=now,
                staleness_hours=staleness_hours,
                claims=item.claims,
                corrections_applied=[c.correction_id for c in memory.active()],
            )
            if story.is_stale(now):
                discarded.append(Rejection(story_id=sid, reason_code="stale",
                                           detail=f"older than {staleness_hours}h"))
                continue
            if self.corrections_store.affects(memory, story) and item.confidence != "OFFICIAL":
                discarded.append(Rejection(story_id=sid, reason_code="correction_guard",
                                           detail="affected by corrections memory; needs official source"))
                continue
            if self.db and self._recent_duplicate(sid, item.headline, now, caps.max_same_headline_per_days):
                discarded.append(Rejection(story_id=sid, reason_code="duplicate_recent",
                                           detail="headline seen in recent window"))
                continue
            league_key = item.league or "unknown"
            if per_league.get(league_key, 0) >= caps.max_per_league_per_day:
                discarded.append(Rejection(story_id=sid, reason_code="league_cap",
                                           detail=f"max {caps.max_per_league_per_day}/league/day"))
                continue
            per_league[league_key] = per_league.get(league_key, 0) + 1
            stories.append(story)
            if not inp.dry_run:
                self.db.save_story(story)

        log_event(
            log, 20, "research_run_complete", run_id=run_id, candidates=len(candidates),
            stories=len(stories), discarded=len(discarded),
            corrections_version=memory.version,
        )
        return ResearchOutput(
            run_id=run_id,
            generated_at=now,
            stories=stories,
            discarded=discarded,
            corrections_version=memory.version,
        )

    def _source_ref(self, item: object):
        from ..models import SourceRef

        return SourceRef(
            url=item.url,  # type: ignore[attr-defined]
            title=item.headline,  # type: ignore[attr-defined]
            publisher=item.publisher,  # type: ignore[attr-defined]
            published_at=item.published_at,  # type: ignore[attr-defined]
            retrieved_at=utcnow(),
            source_type=item.source_type,  # type: ignore[attr-defined]
            trust=item.trust,  # type: ignore[attr-defined]
        )

    def _recent_duplicate(self, sid: str, headline: str, now: datetime, days: int) -> bool:
        recent = self.db.recent_stories(now - timedelta(days=days))
        key = normalise_text(headline)
        return any(s.story_id == sid or normalise_text(s.headline) == key for s in recent)
