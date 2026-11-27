"""SQLite cache and idempotent job bookkeeping.

Everything retrieved is cached here: raw sources, structured snapshots,
stories, Fact Sheets and job results. Single file, no server, CPU-friendly.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .logging_config import get_logger, log_event
from .models import FactSheet, Story, StructuredSnapshot, utcnow

log = get_logger("playbook.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
    story_id TEXT PRIMARY KEY,
    headline TEXT NOT NULL,
    league TEXT,
    pillar TEXT,
    confidence TEXT,
    virality REAL,
    published_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_cache (
    url TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id TEXT PRIMARY KEY,
    league TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_sheets (
    fact_sheet_id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    signature TEXT NOT NULL,
    corrections_version INTEGER NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
    fact_sheet_id TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    quarantined_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_key TEXT NOT NULL,
    stage TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    output TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (job_key, stage)
);
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    job_key TEXT NOT NULL,
    stage TEXT NOT NULL,
    resource TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    unit_cost REAL,
    currency TEXT DEFAULT 'USD',
    note TEXT
);
"""


def content_hash(value: Any) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    raw = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- stories -----------------------------------------------------
    def save_story(self, story: Story) -> None:
        payload = story.model_dump_json()
        with self.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO stories
                   (story_id, headline, league, pillar, confidence, virality,
                    published_at, payload, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    story.story_id,
                    story.headline,
                    story.league,
                    story.recommended_pillar,
                    story.confidence,
                    story.virality_score,
                    story.published_at.isoformat(),
                    payload,
                    utcnow().isoformat(),
                ),
            )

    def get_story(self, story_id: str) -> Story | None:
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM stories WHERE story_id=?", (story_id,)).fetchone()
        return Story.model_validate_json(row["payload"]) if row else None

    def recent_stories(self, since: datetime) -> list[Story]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM stories WHERE published_at >= ?", (since.isoformat(),)
            ).fetchall()
        return [Story.model_validate_json(row["payload"]) for row in rows]

    # ---- raw source cache ---------------------------------------------
    def cache_put(self, url: str, payload: Any) -> None:
        raw = json.dumps(payload, default=str, ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO source_cache (url, fetched_at, payload) VALUES (?,?,?)",
                (url, utcnow().isoformat(), raw),
            )

    def cache_get(self, url: str, ttl_minutes: int = 30) -> Any | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT fetched_at, payload FROM source_cache WHERE url=?", (url,)
            ).fetchone()
        if not row:
            return None
        fetched = datetime.fromisoformat(row["fetched_at"])
        if utcnow() - fetched > timedelta(minutes=ttl_minutes):
            return None
        return json.loads(row["payload"])

    # ---- structured snapshots -----------------------------------------
    def save_snapshot(self, snapshot: StructuredSnapshot) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO snapshots
                   (snapshot_id, league, retrieved_at, payload) VALUES (?,?,?,?)""",
                (
                    snapshot.snapshot_id,
                    snapshot.league,
                    snapshot.retrieved_at.isoformat(),
                    snapshot.model_dump_json(),
                ),
            )

    def latest_snapshot(self, league: str) -> StructuredSnapshot | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT payload FROM snapshots WHERE league=? ORDER BY retrieved_at DESC LIMIT 1",
                (league,),
            ).fetchone()
        return StructuredSnapshot.model_validate_json(row["payload"]) if row else None

    # ---- fact sheets ---------------------------------------------------
    def save_fact_sheet(self, sheet: FactSheet) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO fact_sheets
                   (fact_sheet_id, story_id, created_at, signature,
                    corrections_version, payload) VALUES (?,?,?,?,?,?)""",
                (
                    sheet.fact_sheet_id,
                    sheet.story_id,
                    sheet.generated_at.isoformat(),
                    sheet.signature,
                    sheet.corrections_version,
                    sheet.model_dump_json(),
                ),
            )

    def all_fact_sheets(self) -> list[FactSheet]:
        with self.connect() as conn:
            rows = conn.execute("SELECT payload FROM fact_sheets").fetchall()
        return [FactSheet.model_validate_json(row["payload"]) for row in rows]

    def fact_sheets_mentioning(self, needle: str) -> list[FactSheet]:
        needle = needle.casefold()
        return [
            sheet
            for sheet in self.all_fact_sheets()
            if needle in sheet.model_dump_json().casefold()
        ]

    def quarantine(self, fact_sheet_id: str, reason: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO quarantine (fact_sheet_id, reason, quarantined_at) VALUES (?,?,?)",
                (fact_sheet_id, reason, utcnow().isoformat()),
            )
        log_event(log, 30, "fact_sheet_quarantined", fact_sheet_id=fact_sheet_id, reason=reason)

    def is_quarantined(self, fact_sheet_id: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM quarantine WHERE fact_sheet_id=?", (fact_sheet_id,)
            ).fetchone()
        return row is not None

    # ---- idempotent jobs ----------------------------------------------
    def job_is_done(self, job_key: str, stage: str, input_hash: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT input_hash, status FROM jobs WHERE job_key=? AND stage=?",
                (job_key, stage),
            ).fetchone()
        return bool(row and row["input_hash"] == input_hash and row["status"] == "done")

    def record_job(self, job_key: str, stage: str, input_hash: str, status: str, output: Any = None) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO jobs
                   (job_key, stage, input_hash, status, output, updated_at)
                   VALUES (?,?,?,?,?,?)""",
                (
                    job_key,
                    stage,
                    input_hash,
                    status,
                    json.dumps(output, default=str) if output is not None else None,
                    utcnow().isoformat(),
                ),
            )

    def reset_volatile(self) -> None:
        """Clear cached run data for a reproducible offline demo.

        Deliberately does NOT touch the corrections memory (a separate,
        append-only JSON file): a reported mistake survives every reset.
        """
        with self.connect() as conn:
            for table in ("stories", "source_cache", "snapshots", "fact_sheets",
                          "quarantine", "jobs", "costs"):
                conn.execute(f"DELETE FROM {table}")
        log_event(log, 20, "volatile_tables_reset", note="corrections memory preserved")

    # ---- cost ledger -----------------------------------------------------
    def record_cost(
        self,
        job_key: str,
        stage: str,
        resource: str,
        quantity: float,
        unit: str,
        unit_cost: float | None = None,
        note: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO costs
                   (ts, job_key, stage, resource, quantity, unit, unit_cost, note)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (utcnow().isoformat(), job_key, stage, resource, quantity, unit, unit_cost, note),
            )

    def cost_summary(self) -> dict[str, float]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT resource, unit, quantity, unit_cost FROM costs"
            ).fetchall()
        totals: dict[str, float] = {}
        spend = 0.0
        for row in rows:
            key = f"{row['resource']}_{row['unit']}"
            totals[key] = totals.get(key, 0.0) + float(row["quantity"])
            if row["unit_cost"] is not None:
                spend += float(row["quantity"]) * float(row["unit_cost"])
        totals["estimated_spend"] = round(spend, 6)
        return totals

    def counts(self) -> dict[str, int]:
        with self.connect() as conn:
            return {
                table: conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
                for table in ("stories", "source_cache", "snapshots", "fact_sheets",
                              "quarantine", "jobs", "costs")
            }
