"""Offline fixture provider. Used by tests and `run --offline`.

Fixture data is SYNTHETIC unless a file explicitly says otherwise. It is never
presented as real football fact; production runs use OpenFootball/Wikidata/RSS.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..models import RawStory, SearchHit, SourceRef, StructuredSnapshot, normalise_text, utcnow
from . import FeedProvider, SearchProvider, StructuredDataProvider


def _resolve_time(value: object, now: datetime) -> datetime:
    """Allow 'now-2h' / 'now-30m' / 'now-3d' so offline fixtures never go stale."""
    if isinstance(value, str) and value.startswith("now-"):
        match = re.fullmatch(r"now-(\d+)([mhd])", value)
        if match:
            amount, unit = int(match.group(1)), match.group(2)
            delta = {"m": timedelta(minutes=amount), "h": timedelta(hours=amount),
                     "d": timedelta(days=amount)}[unit]
            return now - delta
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return value  # type: ignore[return-value]


class FixtureProvider:
    """One object implementing all three provider protocols for offline runs."""

    name = "fixtures"

    def __init__(self, path: str | Path, now: datetime | None = None):
        self.path = Path(path)
        self.now = now or utcnow()
        with open(self.path, "r", encoding="utf-8") as handle:
            self.data = json.load(handle)
        self._snapshot: StructuredSnapshot | None = None

    def snapshot(self, league: str, now: datetime | None = None) -> StructuredSnapshot:
        if self._snapshot is None:
            payload = dict(self.data.get("snapshot", {}))
            payload.setdefault("league", league)
            payload.setdefault("snapshot_id", f"fixture-{normalise_text(league)}")
            sources = [
                SourceRef(url=f"fixture://{self.path.name}", source_type="dataset", trust=1.0,
                          title="Synthetic fixture snapshot")
                for _ in range(1)
            ]
            payload["sources"] = payload.get("sources") or [s.model_dump(mode="json") for s in sources]
            self._snapshot = StructuredSnapshot.model_validate(payload)
        return self._snapshot

    def entries(self, url: str, since: datetime) -> list[RawStory]:
        items = []
        for raw in self.data.get("raw_stories", []):
            raw = {key: value for key, value in raw.items() if not key.startswith("_")}
            raw["published_at"] = _resolve_time(raw["published_at"], self.now)
            item = RawStory.model_validate(raw)
            if item.published_at.tzinfo is None:
                item = item.model_copy(update={"published_at": item.published_at.replace(tzinfo=since.tzinfo)})
            if item.published_at >= since:
                items.append(item)
        return items

    def search(self, query: str, limit: int = 8) -> list[SearchHit]:
        return [
            SearchHit.model_validate(hit)
            for hit in self.data.get("search_hits", [])[:limit]
        ]

    def extract(self, html: str, url: str) -> str:
        return html


def assert_is_provider(obj: object) -> None:
    """Compile-time-ish sanity check used in tests."""
    assert isinstance(obj, StructuredDataProvider)
    assert isinstance(obj, FeedProvider)
    assert isinstance(obj, SearchProvider)
