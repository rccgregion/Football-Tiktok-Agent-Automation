"""SQLite cache, idempotent jobs, quarantine and cost ledger."""
from __future__ import annotations

from conftest import NOW, make_story

from playbook.db import Database, content_hash
from playbook.models import FactSheet


def test_schema_created_and_counts_empty(db):
    counts = db.counts()
    assert set(counts) >= {"stories", "source_cache", "snapshots", "fact_sheets",
                           "quarantine", "jobs", "costs"}
    assert all(value == 0 for value in counts.values())


def test_source_cache_roundtrip_and_ttl(db):
    db.cache_put("https://example.test/a", {"x": 1})
    assert db.cache_get("https://example.test/a") == {"x": 1}
    assert db.cache_get("https://example.test/a", ttl_minutes=-1) is None
    assert db.cache_get("https://example.test/missing") is None


def test_story_save_get_and_recent(db):
    story = make_story()
    db.save_story(story)
    assert db.get_story(story.story_id).headline == story.headline
    assert [s.story_id for s in db.recent_stories(NOW.replace(hour=0, minute=0))] == [story.story_id]


def test_snapshot_latest(db, snapshot):
    db.save_snapshot(snapshot)
    assert db.latest_snapshot("PL").snapshot_id == snapshot.snapshot_id
    assert db.latest_snapshot("PD") is None


def test_fact_sheets_quarantine_and_search(db):
    sheet = FactSheet(fact_sheet_id="fs-1", story_id="s", generated_at=NOW,
                      signature="sig", corrections_version=0)
    db.save_fact_sheet(sheet)
    assert len(db.all_fact_sheets()) == 1
    assert len(db.fact_sheets_mentioning("fs-1")) == 1
    assert db.fact_sheets_mentioning("fs-1")[0].fact_sheet_id == "fs-1"
    assert not db.is_quarantined("fs-1")
    db.quarantine("fs-1", "correction")
    assert db.is_quarantined("fs-1")


def test_idempotent_jobs(db):
    h = content_hash({"a": 1})
    assert not db.job_is_done("job-1", "research", h)
    db.record_job("job-1", "research", h, "done", {"stories": 3})
    assert db.job_is_done("job-1", "research", h)
    assert not db.job_is_done("job-1", "research", content_hash({"a": 2}))
    assert not db.job_is_done("job-2", "research", h)


def test_cost_ledger(db):
    db.record_cost("job-1", "research", "items_retrieved", 8, "item")
    db.record_cost("job-1", "pipeline", "gpu_hours", 0.25, "gpu_h", unit_cost=0.4)
    summary = db.cost_summary()
    assert summary["items_retrieved_item"] == 8.0
    assert summary["gpu_hours_gpu_h"] == 0.25
    assert summary["estimated_spend"] == 0.1


def test_reset_volatile_clears_cache_but_not_schema(db, snapshot):
    db.save_snapshot(snapshot)
    db.save_story(make_story())
    db.record_cost("j", "s", "items_retrieved", 1, "item")
    db.reset_volatile()
    assert all(value == 0 for value in db.counts().values())


def test_content_hash_is_order_insensitive():
    assert content_hash({"a": 1, "b": 2}) == content_hash({"b": 2, "a": 1})
    assert content_hash({"a": 1}) != content_hash({"a": 2})
