"""`report_error "<what was wrong>"` — permanent corrections + quarantine/rerun.

This is the mechanism that guarantees a known factual mistake is never
repeated: the correction is appended (never deleted), injected into every
future prompt, every existing Fact Sheet that touches its entities is
quarantined, and those stories are re-verified against live structured data.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import load_config
from .db import Database
from .logging_config import get_logger, log_event
from .models import utcnow
from .verification.corrections import CorrectionsStore, derive_entities
from .verification.signing import sign_fact_sheet

log = get_logger("playbook.report_error")


def _vocabulary(db: Database) -> list[str]:
    """Known entity names from cached structured snapshots, for entity extraction."""
    names: set[str] = set()
    with db.connect() as conn:
        rows = conn.execute("SELECT payload FROM snapshots").fetchall()
    from .models import StructuredSnapshot

    for row in rows:
        snapshot = StructuredSnapshot.model_validate_json(row["payload"])
        names.update(team.name for team in snapshot.teams.values())
        names.update(player.club for player in snapshot.players.values())
    return sorted(names)


def report_error(
    text: str,
    *,
    config_path: str | Path | None = None,
    db_path: str | Path | None = None,
    corrections_path: str | Path | None = None,
    rerun: bool = True,
) -> dict[str, Any]:
    cfg = load_config(config_path)
    db = Database(db_path or cfg.path("data/playbook.db"))
    store = CorrectionsStore(corrections_path or cfg.verification.corrections_memory_path)

    correction = store.add(text, vocabulary=_vocabulary(db))
    entities = correction.affected_entities
    log_event(log, 30, "correction_reported", correction_id=correction.correction_id,
              entities=entities, version=store.load().version)

    # Quarantine every existing Fact Sheet that mentions an affected entity.
    affected_sheets = []
    for sheet in db.all_fact_sheets():
        haystack = sheet.model_dump_json().casefold()
        if any(entity.casefold() in haystack for entity in entities):
            db.quarantine(sheet.fact_sheet_id, f"correction {correction.correction_id}: {text}")
            affected_sheets.append(sheet)

    rerun_result: list[dict[str, Any]] = []
    if rerun and cfg.verification.on_correction == "quarantine_and_rerun":
        from .pipeline import build_context
        from .verification.signing import verify_fact_sheet

        ctx = build_context(
            config_path=config_path,
            offline=True,
            db_path=db.path,
            corrections_path=store.path,
        )
        memory = store.load()
        for sheet in affected_sheets:
            story = db.get_story(sheet.story_id)
            if story is None:
                rerun_result.append({"story_id": sheet.story_id, "action": "story_missing"})
                continue
            new_sheet, rejection = ctx.verification.verify_story(story, utcnow(), memory)
            if rejection is not None:
                rerun_result.append({
                    "story_id": story.story_id,
                    "action": "rejected_on_rerun",
                    "reason_code": rejection.reason_code,
                    "detail": rejection.detail,
                })
                log_event(log, 40, "rerun_rejected", story_id=story.story_id,
                          reason_code=rejection.reason_code)
            else:
                assert new_sheet is not None
                if cfg.verification.fact_sheet_signing:
                    new_sheet = sign_fact_sheet(new_sheet)
                    assert verify_fact_sheet(new_sheet)
                db.save_fact_sheet(new_sheet)
                rerun_result.append({
                    "story_id": story.story_id,
                    "action": "reverified",
                    "fact_sheet_id": new_sheet.fact_sheet_id,
                })

    return {
        "correction_id": correction.correction_id,
        "version": store.load().version,
        "affected_entities": entities,
        "quarantined_fact_sheets": [s.fact_sheet_id for s in affected_sheets],
        "rerun": rerun_result,
        "prompt_injection": True,
    }
