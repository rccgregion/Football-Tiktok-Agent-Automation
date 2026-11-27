"""Swappable provider interfaces.

Every external capability is behind a Protocol so a model/data/source can be
replaced without touching agent code. Phase 2 ships offline fixtures plus
open-data implementations; nothing here requires an API key.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Callable, Protocol, TypeVar, runtime_checkable

from ..models import RawStory, SearchHit, StructuredSnapshot

T = TypeVar("T")


class MissingCredential(RuntimeError):
    """Raised when a provider that needs a key is enabled without one."""


@runtime_checkable
class StructuredDataProvider(Protocol):
    name: str

    def snapshot(self, league: str, now: datetime | None = None) -> StructuredSnapshot: ...


@runtime_checkable
class FeedProvider(Protocol):
    def entries(self, url: str, since: datetime) -> list[RawStory]: ...


@runtime_checkable
class SearchProvider(Protocol):
    def search(self, query: str, limit: int = 8) -> list[SearchHit]: ...


@runtime_checkable
class Extractor(Protocol):
    def extract(self, html: str, url: str) -> str: ...


class RateLimiter:
    """Minimal token-spacing limiter (e.g. 10 requests/minute)."""

    def __init__(self, per_minute: int = 10):
        self._interval = 60.0 / max(1, per_minute)
        self._last = 0.0

    def acquire(self) -> None:
        elapsed = time.monotonic() - self._last
        if elapsed < self._interval:
            time.sleep(self._interval - elapsed)
        self._last = time.monotonic()


def retry_with_backoff(fn: Callable[[], T], attempts: int = 3, base_seconds: float = 0.2) -> T:
    """Retries transient failures with exponential backoff. No hidden sleeps in tests."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - provider boundary
            last = exc
            if attempt + 1 < attempts:
                time.sleep(base_seconds * (2**attempt))
    assert last is not None
    raise last


def noop_cache() -> Any:
    return None
