"""openfootball/football.json structured-data provider (CC0-1.0, no API key).

Uses the GitHub contents API (raw JSON) so it works with no credentials.
Builds team standings / last results from fixtures and, where `-full.json`
lineups exist, derives player -> current club from the most recent match.

Missing fields are left as None on purpose: Verification OMITS a claim it
cannot verify rather than guessing it from model memory.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from .net import build_client
from ..logging_config import get_logger, log_event
from ..models import (
    SquadPlayer,
    SourceRef,
    StructuredSnapshot,
    TeamInfo,
    normalise_text,
    utcnow,
)
from . import RateLimiter

log = get_logger("playbook.provider.openfootball")

BASE_URL = "https://api.github.com/repos/openfootball/football.json/contents/{season}/{file}"

# Verified against the repository's 2025-26 directory listing on 2026-11-17.
LEAGUE_FILES: dict[str, str] = {
    "PL": "en.1.json",
    "PD": "es.1.json",
    "SA": "it.1.json",
    "BL1": "de.1.json",
    "FL1": "fr.1.json",
    "SUPER_LIG": "tr.1.json",
}

# Only these `-full.json` files exist in that season directory; others 404 and
# are skipped rather than invented.
LINEUP_FILES: dict[str, str] = {
    "PL": "en.1-full.json",
    "BL1": "de.1-full.json",
}


def _score(match: dict[str, Any]) -> list[int] | None:
    raw = match.get("score")
    if isinstance(raw, dict):
        raw = raw.get("ft")
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            return [int(raw[0]), int(raw[1])]
        except (TypeError, ValueError):
            return None
    return None


def _match_date(match: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(match.get("date"))).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


class OpenFootballProvider:
    name = "openfootball"

    def __init__(
        self,
        season: str = "2025-26",
        client: httpx.Client | None = None,
        cache: Any | None = None,
        rate_limiter: RateLimiter | None = None,
        include_lineups: bool = True,
    ):
        self.season = season
        self.client = client or build_client(30.0)
        self.cache = cache
        self.rate_limiter = rate_limiter or RateLimiter(per_minute=10)
        self.include_lineups = include_lineups

    def url_for(self, file: str) -> str:
        return BASE_URL.format(season=self.season, file=file)

    def _get(self, file: str) -> dict[str, Any] | None:
        url = self.url_for(file)
        if self.cache is not None:
            cached = self.cache.cache_get(url, ttl_minutes=60)
            if cached is not None:
                return cached
        self.rate_limiter.acquire()
        response = self.client.get(url, headers={"Accept": "application/vnd.github.raw"})
        if response.status_code == 404:
            log_event(log, 20, "openfootball_file_missing", file=file)
            return None
        response.raise_for_status()
        payload = response.json()
        if self.cache is not None:
            self.cache.cache_put(url, payload)
        return payload

    def snapshot(self, league: str, now: datetime | None = None) -> StructuredSnapshot:
        now = now or utcnow()
        file = LEAGUE_FILES.get(league)
        if file is None:
            raise ValueError(
                f"openfootball has no verified file for league {league!r}; "
                "add one to LEAGUE_FILES or use another provider"
            )
        data = self._get(file)
        if data is None:
            raise RuntimeError(f"openfootball returned no data for {file}")
        matches = data.get("matches", [])
        sources = [
            SourceRef(
                url=self.url_for(file),
                title=str(data.get("name", file)),
                source_type="dataset",
                trust=0.9,
                retrieved_at=now,
            )
        ]

        teams: dict[str, TeamInfo] = {}
        points: dict[str, int] = {}
        played: dict[str, int] = {}
        latest: dict[str, tuple[datetime, str]] = {}
        match_records: list[dict[str, Any]] = []

        for match in matches:
            team1, team2 = match.get("team1"), match.get("team2")
            if not team1 or not team2:
                continue
            date = _match_date(match)
            played_score = _score(match)
            match_records.append(
                {
                    "date": match.get("date"),
                    "team1": team1,
                    "team2": team2,
                    "score": played_score,
                    "round": match.get("round"),
                }
            )
            for name in (team1, team2):
                key = normalise_text(name)
                teams.setdefault(key, TeamInfo(name=name, updated_at=now))
                points.setdefault(key, 0)
                played.setdefault(key, 0)
            score = played_score
            if score is None or date is None:
                continue  # unplayed fixture or unusable date
            k1, k2 = normalise_text(team1), normalise_text(team2)
            played[k1] += 1
            played[k2] += 1
            if score[0] > score[1]:
                points[k1] += 3
            elif score[0] < score[1]:
                points[k2] += 3
            else:
                points[k1] += 1
                points[k2] += 1
            if date is not None:
                desc1 = f"{date.date()} {'W' if score[0] > score[1] else 'D' if score[0] == score[1] else 'L'} {score[0]}-{score[1]} vs {team2}"
                desc2 = f"{date.date()} {'W' if score[1] > score[0] else 'D' if score[0] == score[1] else 'L'} {score[1]}-{score[0]} vs {team1}"
                if k1 not in latest or date > latest[k1][0]:
                    latest[k1] = (date, desc1)
                if k2 not in latest or date > latest[k2][0]:
                    latest[k2] = (date, desc2)

        standings = sorted(
            (
                {
                    "position": i + 1,
                    "team": teams[key].name,
                    "played": played[key],
                    "points": points[key],
                }
                for i, key in enumerate(
                    sorted(points, key=lambda k: (-points[k], -played[k], teams[k].name))
                )
            ),
            key=lambda row: row["position"],
        )
        for row in standings:
            teams[normalise_text(row["team"])].league_position = row["position"]
        for key, (_, description) in latest.items():
            teams[key].last_result = description

        players: dict[str, SquadPlayer] = {}
        if self.include_lineups and league in LINEUP_FILES:
            full = self._get(LINEUP_FILES[league])
            if full is not None:
                sources.append(
                    SourceRef(
                        url=self.url_for(LINEUP_FILES[league]),
                        title=str(full.get("name", LINEUP_FILES[league])),
                        source_type="dataset",
                        trust=0.85,
                        retrieved_at=now,
                    )
                )
                seen_at: dict[str, tuple[datetime, str]] = {}
                for match in full.get("matches", []):
                    date = _match_date(match)
                    lineup = match.get("lineup") or []
                    if date is None or len(lineup) != 2:
                        continue
                    for side, club in ((0, match.get("team1")), (1, match.get("team2"))):
                        if not club:
                            continue
                        for entry in (lineup[side].get("starter") or []):
                            name = entry.get("name") if isinstance(entry, dict) else None
                            if not name:
                                continue
                            key = normalise_text(name)
                            if key not in seen_at or date > seen_at[key][0]:
                                seen_at[key] = (date, club)
                for key, (date, club) in seen_at.items():
                    players[key] = SquadPlayer(
                        name=key,
                        club=club,
                        shirt_number=None,  # not in the dataset -> never guessed
                        league=league,
                        updated_at=date,
                    )

        log_event(
            log, 20, "openfootball_snapshot_built",
            league=league, teams=len(teams), players=len(players), matches=len(matches),
        )
        return StructuredSnapshot(
            snapshot_id=f"openfootball-{league}-{now.strftime('%Y%m%dT%H%M%S')}",
            league=league,
            retrieved_at=now,
            sources=sources,
            teams=teams,
            players=players,
            standings=standings,
            matches=match_records,
        )
