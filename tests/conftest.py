"""Shared pytest fixtures. All runtime state goes to tmp_path — never the repo."""
from __future__ import annotations

import pytest

from playbook.config import Config, load_config, repo_root
from playbook.db import Database
from playbook.models import (
    CandidateClaim,
    EntityMention,
    SourceRef,
    Story,
    StructuredSnapshot,
    story_id_for,
    utcnow,
)
from playbook.providers.fixtures import FixtureProvider
from playbook.verification.corrections import CorrectionsStore

FIXTURES_JSON = (
    repo_root() / "src" / "playbook" / "providers" / "fixture_data" / "phase2_fixtures.json"
)
# Use the process clock so signed Fact Sheets are always "fresh" in tests,
# regardless of the sandbox's calendar date.
NOW = utcnow()


@pytest.fixture(autouse=True)
def _signing_key(monkeypatch):
    """Keep HMAC keys out of the repository during tests."""
    monkeypatch.setenv("FACT_SHEET_SIGNING_KEY", "phase2-test-signing-key")


@pytest.fixture
def config() -> Config:
    return load_config(repo_root() / "config.example.yaml")


@pytest.fixture
def db(tmp_path) -> Database:
    return Database(tmp_path / "playbook.db")


@pytest.fixture
def corrections(tmp_path) -> CorrectionsStore:
    return CorrectionsStore(tmp_path / "corrections_memory.json")


@pytest.fixture
def fixture_provider() -> FixtureProvider:
    return FixtureProvider(FIXTURES_JSON, now=NOW)


@pytest.fixture
def snapshot(fixture_provider) -> StructuredSnapshot:
    return fixture_provider.snapshot("PL", now=NOW)


@pytest.fixture
def source() -> SourceRef:
    return SourceRef(
        url="https://news.example.test/a-story",
        title="A story",
        publisher="news.example.test",
        source_type="web",
        trust=0.8,
        published_at=NOW,
        retrieved_at=NOW,
    )


def make_story(
    headline: str = "A verified story",
    *,
    confidence: str = "CONFIRMED",
    claims: list[CandidateClaim] | None = None,
    sources: list[SourceRef] | None = None,
    league: str = "PL",
    published_at: datetime = NOW,
    staleness_hours: int = 24,
) -> Story:
    return Story(
        story_id=story_id_for(headline, ["Arsenal"]),
        headline=headline,
        summary="A short summary.",
        entities=[EntityMention(name="Arsenal", kind="club")],
        sources=sources or [
            SourceRef(
                url="https://news.example.test/story",
                title=headline,
                publisher="news.example.test",
                source_type="web",
                trust=0.8,
                published_at=published_at,
                retrieved_at=NOW,
            )
        ],
        confidence=confidence,  # type: ignore[arg-type]
        virality_score=0.6,
        recommended_pillar="post_match_review",
        league=league,
        published_at=published_at,
        retrieved_at=NOW,
        staleness_hours=staleness_hours,
        claims=claims or [],
    )
