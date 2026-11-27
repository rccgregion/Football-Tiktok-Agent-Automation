"""Corrections memory + report_error quarantine/rerun (never repeat a mistake)."""
from __future__ import annotations

import json

import pytest

from conftest import NOW

from playbook.models import CorrectionsMemory, ResearchInput
from playbook.pipeline import build_context, run_phase2
from playbook.report_error import report_error
from playbook.verification.corrections import CorrectionsStore, derive_entities, prompt_block


def test_store_is_append_only_and_versions_increment(corrections):
    assert corrections.load().version == 0
    a = corrections.add("We wrongly said Bukayo Saka plays for Chelsea")
    b = corrections.add("We wrongly said Arsenal were 4th")
    memory = corrections.load()
    assert memory.version == 2
    assert [c.correction_id for c in memory.corrections] == [a.correction_id, b.correction_id]
    assert all(c.status == "active" for c in memory.active())


def test_derive_entities_and_vocabulary():
    assert "Bukayo Saka" in derive_entities("Bukayo Saka joined Chelsea")
    # Vocabulary resolves aliases even when the source text is lower-cased.
    assert "Manchester City" in derive_entities(
        "a quiet story about manchester city", vocabulary=["Manchester City"]
    )


def test_empty_memory_prompt_still_forbids_model_memory():
    block = prompt_block(CorrectionsMemory())
    assert "CORRECTIONS MEMORY: empty" in block
    assert "model memory" in block


def test_prompt_block_lists_all_active_corrections(corrections):
    corrections.add("Mistake one about Bukayo Saka", affected_entities=["Bukayo Saka"])
    corrections.add("Mistake two about Arsenal", affected_entities=["Arsenal"])
    block = prompt_block(corrections.load())
    assert "Mistake one" in block and "Mistake two" in block
    assert "version: 2" in block
    assert "OMIT" in block


def test_atomic_write_is_valid_json(corrections):
    corrections.add("A correction")
    raw = json.loads(corrections.path.read_text(encoding="utf-8"))
    assert raw["version"] == 1
    assert not corrections.path.with_suffix(".tmp").exists()


def test_empty_report_error_is_rejected(corrections):
    with pytest.raises(ValueError):
        corrections.add("   ")


def _seed_demo(tmp_path, db_name="playbook.db"):
    context = build_context(
        offline=True,
        db_path=tmp_path / db_name,
        corrections_path=tmp_path / "corrections.json",
        now=NOW,
    )
    result = run_phase2(context, ResearchInput(now=NOW, since_hours=168))
    return context, result


def test_report_error_quarantines_and_reverifies(tmp_path):
    context, result = _seed_demo(tmp_path)
    assert len(result["verification"].fact_sheets) >= 4

    outcome = report_error(
        "We wrongly said Bukayo Saka plays for Chelsea",
        db_path=context.db.path,
        corrections_path=context.corrections.path,
    )
    assert outcome["version"] == 1
    assert "Bukayo Saka" in outcome["affected_entities"]
    assert outcome["quarantined_fact_sheets"]
    assert any(item["action"] == "reverified" for item in outcome["rerun"])
    assert all(context.db.is_quarantined(fid) for fid in outcome["quarantined_fact_sheets"])

    # A new correction version produces NEW ids; the bad ones stay quarantined.
    new_ids = {
        item["fact_sheet_id"] for item in outcome["rerun"] if item["action"] == "reverified"
    }
    assert not (set(outcome["quarantined_fact_sheets"]) & new_ids)

    # Injection is visible in every relevant agent prompt.
    assert "Bukayo Saka plays for Chelsea" in context.research.system_prompt
    assert "Bukayo Saka plays for Chelsea" in context.verification.system_prompt


def test_report_error_no_rerun_option(tmp_path):
    context, _ = _seed_demo(tmp_path)
    outcome = report_error(
        "Another mistake about Bukayo Saka",
        db_path=context.db.path,
        corrections_path=context.corrections.path,
        rerun=False,
    )
    assert outcome["rerun"] == []
    assert outcome["quarantined_fact_sheets"]


def test_reported_mistake_blocks_research_on_next_run(tmp_path):
    context, _ = _seed_demo(tmp_path)
    report_error("We wrongly said Bukayo Saka plays for Chelsea",
                 db_path=context.db.path, corrections_path=context.corrections.path)
    fresh = build_context(
        offline=True,
        db_path=tmp_path / "fresh.db",
        corrections_path=context.corrections.path,
        now=NOW,
    )
    out = fresh.research.run(ResearchInput(now=NOW, since_hours=168))
    assert any(r.reason_code == "correction_guard" for r in out.discarded)
    assert all(s.confidence == "OFFICIAL" for s in out.stories
               if "Bukayo Saka" in s.headline)
