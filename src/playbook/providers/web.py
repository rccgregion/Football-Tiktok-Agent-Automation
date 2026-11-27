"""Web/RSS/entity providers. All optional and all behind interfaces.

Phase 2 default is offline fixtures + openfootball. These classes exist so the
Research agent can be pointed at live, key-free sources later without edits.
"""
from __future__ import annotations

import calendar
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urlparse

import feedparser
import httpx

from .net import build_client
from ..logging_config import get_logger, log_event
from ..models import RawStory, SearchHit, SourceRef, StructuredSnapshot, TeamInfo, normalise_text, utcnow
from . import MissingCredential, RateLimiter

log = get_logger("playbook.provider.web")


def _struct_time_to_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


class RSSProvider:
    """RSS/Atom via feedparser. Only allowlisted feeds are passed in."""

    def __init__(self, fetcher: Callable[[str], bytes] | None = None, timeout: float = 20.0):
        self.fetcher = fetcher
        self.timeout = timeout

    def entries(self, url: str, since: datetime) -> list[RawStory]:
        if self.fetcher:
            content = self.fetcher(url)
        else:
            with build_client(self.timeout) as client:
                content = client.get(url).content
        parsed = feedparser.parse(content)
        publisher = (parsed.get("feed") or {}).get("title", "") or urlparse(url).netloc
        items: list[RawStory] = []
        for entry in parsed.get("entries", []):
            published = _struct_time_to_datetime(
                entry.get("published_parsed") or entry.get("updated_parsed")
            )
            if published is None or published < since:
                continue
            link = entry.get("link") or url
            summary = re.sub(r"<[^>]+>", " ", entry.get("summary", "") or "").strip()
            items.append(
                RawStory(
                    headline=(entry.get("title") or "").strip(),
                    summary=summary[:1000],
                    url=link,
                    published_at=published,
                    publisher=publisher,
                    source_type="rss",
                    trust=0.7,
                )
            )
        log_event(log, 20, "rss_entries", url=url, kept=len(items))
        return items


class SearXNGProvider:
    """Self-hosted SearXNG (AGPL-3.0 service, unmodified, JSON API only)."""

    def __init__(self, base_url: str = "http://searxng:8080", client: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        self.client = client or build_client(20.0)
        self.rate_limiter = RateLimiter(per_minute=20)

    def search(self, query: str, limit: int = 8) -> list[SearchHit]:
        self.rate_limiter.acquire()
        response = self.client.get(
            f"{self.base_url}/search",
            params={"q": query, "format": "json", "language": "en"},
        )
        response.raise_for_status()
        return [
            SearchHit(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("content", ""),
                engine=",".join(item.get("engines", []) or []),
            )
            for item in (response.json().get("results", []) or [])[:limit]
        ]


class _TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.parts)).strip()


class PlainTextExtractor:
    """Dependency-free fallback extractor."""

    def extract(self, html: str, url: str) -> str:
        parser = _TextHTMLParser()
        parser.feed(html)
        return parser.text()


class TrafilaturaExtractor:
    """Preferred extractor; trafilatura is an optional dependency."""

    def extract(self, html: str, url: str) -> str:
        try:
            import trafilatura  # type: ignore
        except ImportError:
            return PlainTextExtractor().extract(html, url)
        return trafilatura.extract(html, url=url) or PlainTextExtractor().extract(html, url)


class WikidataResolver:
    """Entity alias resolution (CC0). Never a source of *current* club/manager."""

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or build_client(20.0)

    def resolve(self, name: str, language: str = "en") -> dict[str, str] | None:
        response = self.client.get(
            "https://www.wikidata.org/w/api.php",
            params={"action": "wbsearchentities", "search": name, "language": language,
                    "format": "json", "limit": 1},
        )
        response.raise_for_status()
        results = response.json().get("search", [])
        if not results:
            return None
        hit = results[0]
        return {"id": hit.get("id", ""), "label": hit.get("label", name),
                "description": hit.get("description", "")}


class FootballDataOrgProvider:
    """OPTIONAL: only enabled when a key exists. Disabled in Phase 2 by owner decision.

    Deliberately builds only standings/positions — it never invents squad,
    shirt-number or manager data that the free tier does not supply.
    """

    name = "football_data_org"

    def __init__(self, token: str | None, client: httpx.Client | None = None,
                 base_url: str = "https://api.football-data.org/v4"):
        if not token:
            raise MissingCredential(
                "football-data.org requires FOOTBALL_DATA_TOKEN; "
                "Phase 2 uses openfootball (CC0, no key) instead"
            )
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.client = client or build_client(20.0)
        self.rate_limiter = RateLimiter(per_minute=10)

    def snapshot(self, league: str, now: datetime | None = None) -> StructuredSnapshot:
        now = now or utcnow()
        url = f"{self.base_url}/competitions/{league}/standings"
        self.rate_limiter.acquire()
        response = self.client.get(url, headers={"X-Auth-Token": self.token})
        response.raise_for_status()
        payload = response.json()
        teams: dict[str, TeamInfo] = {}
        rows: list[dict[str, Any]] = []
        for table in payload.get("standings", []):
            for row in table.get("table", []):
                name = (row.get("team") or {}).get("name", "")
                if not name:
                    continue
                teams[normalise_text(name)] = TeamInfo(
                    name=name, league_position=row.get("position"), updated_at=now
                )
                rows.append({"position": row.get("position"), "team": name,
                             "played": row.get("playedGames"), "points": row.get("points")})
        return StructuredSnapshot(
            snapshot_id=f"football-data-{league}-{now.strftime('%Y%m%dT%H%M%S')}",
            league=league,
            retrieved_at=now,
            sources=[SourceRef(url=url, source_type="structured_api", trust=0.95,
                               retrieved_at=now, title="football-data.org standings")],
            teams=teams,
            standings=rows,
        )
