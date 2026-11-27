"""Provider interfaces + open-source adapters (all key-free)."""
from __future__ import annotations

from datetime import timedelta
from email.utils import format_datetime

import httpx
import pytest

from conftest import FIXTURES_JSON, NOW

from playbook.models import RawStory, StructuredSnapshot
from playbook.providers import (
    Extractor,
    FeedProvider,
    MissingCredential,
    RateLimiter,
    SearchProvider,
    StructuredDataProvider,
    retry_with_backoff,
)
from playbook.providers.fixtures import FixtureProvider, assert_is_provider
from playbook.providers.openfootball import LEAGUE_FILES, LINEUP_FILES, OpenFootballProvider
from playbook.providers.web import (
    FootballDataOrgProvider,
    PlainTextExtractor,
    RSSProvider,
    SearXNGProvider,
    TrafilaturaExtractor,
    WikidataResolver,
)


def test_fixture_provider_implements_all_protocols(fixture_provider):
    assert_is_provider(fixture_provider)
    assert isinstance(fixture_provider, StructuredDataProvider)
    assert isinstance(fixture_provider, FeedProvider)
    assert isinstance(fixture_provider, SearchProvider)
    assert isinstance(fixture_provider, Extractor)


def test_fixture_relative_dates_never_go_stale():
    provider = FixtureProvider(FIXTURES_JSON, now=NOW)
    items = provider.entries("fixture://x", NOW - timedelta(days=7))
    assert items
    assert all((NOW - item.published_at).total_seconds() < 7 * 86400 for item in items)
    assert all(isinstance(item, RawStory) for item in items)
    # Unterstrich-prefixed fixture annotation keys never leak into the schema.
    assert all(not k.startswith("_") for k in items[0].model_dump())


def test_fixture_snapshot_is_normalised(snapshot):
    assert isinstance(snapshot, StructuredSnapshot)
    assert "arsenal" in snapshot.teams
    assert "bukayo saka" in snapshot.players
    assert snapshot.player("Bukayo Saka").club == "Arsenal"
    assert snapshot.team("ARSENAL").league_position == 1
    assert snapshot.matches
    assert len(snapshot.sources) >= 2


def test_fixture_search_hits(fixture_provider):
    hits = fixture_provider.search("Arsenal squad", limit=1)
    assert len(hits) == 1
    assert hits[0].url.startswith("https://")


# --- openfootball (CC0, no key) ------------------------------------------
MATCH_DATA = {
    "name": "England | Premier League 2025/26",
    "matches": [
        {"round": "1", "date": "2026-11-08", "team1": "Arsenal", "team2": "Chelsea",
         "score": {"ft": [2, 0]}},
        {"round": "2", "date": "2026-11-15", "team1": "Chelsea", "team2": "Arsenal",
         "score": {"ft": [1, 1]}},
        {"round": "3", "date": "2026-12-01", "team1": "Arsenal", "team2": "Everton"},
    ],
}
LINEUP_DATA = {
    "name": "England | Premier League 2025/26 (full)",
    "matches": [
        {"round": "2", "date": "2026-11-15", "team1": "Chelsea", "team2": "Arsenal",
         "score": {"ft": [1, 1]},
         "lineup": [
             {"starter": [{"name": "Cole PALMER"}, {"name": "Robert SANCHEZ"}]},
             {"starter": [{"name": "Bukayo SAKA"}, {"name": "Declan RICE"}]},
         ]},
    ],
}


def _openfootball_client():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("en.1.json"):
            return httpx.Response(200, json=MATCH_DATA)
        if path.endswith("en.1-full.json"):
            return httpx.Response(200, json=LINEUP_DATA)
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_openfootball_builds_standings_and_lineup_derived_clubs():
    provider = OpenFootballProvider(
        client=_openfootball_client(), rate_limiter=RateLimiter(per_minute=100000)
    )
    snap = provider.snapshot("PL", now=NOW)
    assert snap.team("Arsenal").league_position == 1
    assert snap.team("Arsenal").last_result is not None
    assert snap.player("Bukayo SAKA").club == "Arsenal"
    assert snap.player("Cole PALMER").club == "Chelsea"
    # Shirt numbers are NOT in the dataset -> never guessed.
    assert snap.player("Bukayo SAKA").shirt_number is None
    assert len(snap.matches) == 3
    assert snap.matches[-1]["score"] is None  # unplayed fixture
    assert all(s.source_type == "dataset" for s in snap.sources)


def test_openfootball_unknown_league_refuses_to_invent_data():
    provider = OpenFootballProvider(
        client=_openfootball_client(), rate_limiter=RateLimiter(per_minute=100000)
    )
    with pytest.raises(ValueError, match="no verified file"):
        provider.snapshot("MADE_UP")
    assert set(LEAGUE_FILES) >= {"PL", "PD", "SA", "BL1", "FL1", "SUPER_LIG"}
    assert set(LINEUP_FILES) == {"PL", "BL1"}


def test_openfootball_missing_file_is_not_silently_faked():
    provider = OpenFootballProvider(
        client=_openfootball_client(), rate_limiter=RateLimiter(per_minute=100000)
    )
    with pytest.raises(RuntimeError, match="no data"):
        provider.snapshot("PD")


def test_football_data_org_is_disabled_without_a_key():
    with pytest.raises(MissingCredential, match="openfootball"):
        FootballDataOrgProvider(None)


def test_optional_extractors():
    html = "<html><head><style>x</style></head><body><p>Arsenal <b>win</b></p><script>bad()</script></body></html>"
    plain = PlainTextExtractor().extract(html, "https://example.test")
    assert "Arsenal win" in plain
    assert "bad()" not in plain
    assert "Arsenal" in TrafilaturaExtractor().extract(html, "https://example.test")


def test_rss_provider_respects_allowlist_and_since():
    feed = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>Test Feed</title>
<item><title>Arsenal win</title><link>https://example.test/1</link>
<pubDate>{format_datetime(NOW - timedelta(hours=2))}</pubDate>
<description>A &lt;b&gt;result&lt;/b&gt;</description></item>
<item><title>Old news</title><link>https://example.test/2</link>
<pubDate>{format_datetime(NOW - timedelta(days=10))}</pubDate></item>
</channel></rss>""".encode()
    provider = RSSProvider(fetcher=lambda url: feed)
    items = provider.entries("https://allowed.example.test/rss", NOW - timedelta(hours=48))
    assert len(items) == 1
    assert items[0].headline == "Arsenal win"
    assert items[0].publisher == "Test Feed"
    assert "<b>" not in items[0].summary


def test_searxng_and_wikidata_use_public_apis_only():
    def handler(request: httpx.Request) -> httpx.Response:
        if "wbsearchentities" in str(request.url):
            return httpx.Response(200, json={"search": [
                {"id": "Q18741", "label": "Arsenal F.C.", "description": "football club"}
            ]})
        return httpx.Response(200, json={"results": [
            {"title": "Arsenal", "url": "https://example.test/a", "content": "club", "engines": ["brave"]}
        ]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    hits = SearXNGProvider(client=client).search("Arsenal", limit=1)
    assert hits[0].url == "https://example.test/a"
    entity = WikidataResolver(client=client).resolve("Arsenal")
    assert entity["id"] == "Q18741"


def test_retry_with_backoff_eventually_raises():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        raise RuntimeError("transient")

    with pytest.raises(RuntimeError):
        retry_with_backoff(flaky, attempts=2, base_seconds=0.0)
    assert calls["n"] == 2


def test_retry_with_backoff_succeeds_on_second_attempt():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return "ok"

    assert retry_with_backoff(flaky, attempts=3, base_seconds=0.0) == "ok"
