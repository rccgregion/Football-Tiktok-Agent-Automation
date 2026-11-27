"""Schema-chain and pydantic contract tests."""
from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import BaseModel, ValidationError

from playbook.models import (
    Assets,
    CandidateClaim,
    Copy,
    CopyInput,
    FactSheet,
    Package,
    Story,
    VisualSpec,
    normalise_text,
    story_id_for,
    utcnow,
)
from playbook.verification.signing import sign_fact_sheet, verify_fact_sheet
from conftest import NOW, make_story


def _signed_sheet(*, generated_at=None) -> FactSheet:
    sheet = FactSheet(
        fact_sheet_id="fs-test",
        story_id="story-test",
        generated_at=generated_at or utcnow(),
        verified_facts=[],
        corrections_version=0,
    )
    return sign_fact_sheet(sheet)


def test_normalise_text_is_stable():
    assert normalise_text("Bukayo SAKA") == "bukayo saka"
    assert normalise_text("Müller, Thomas") == "muller thomas"
    assert normalise_text("  Arsenal  ") == "arsenal"


def test_story_id_is_deterministic_and_content_addressed():
    a = story_id_for("Arsenal win", ["Arsenal"])
    b = story_id_for("ARSENAL WIN!", ["arsenal"])
    c = story_id_for("Arsenal lose", ["Arsenal"])
    assert a == b
    assert a != c


def test_rumour_story_must_be_labelled():
    with pytest.raises(ValidationError, match="RUMOUR"):
        make_story("Saka joins Chelsea", confidence="RUMOUR")
    ok = make_story("Reports say Saka is linked with Chelsea", confidence="RUMOUR")
    assert ok.confidence == "RUMOUR"


def test_story_staleness_uses_configured_hours():
    old = make_story(published_at=NOW - timedelta(hours=30), staleness_hours=24)
    fresh = make_story(published_at=NOW - timedelta(hours=2), staleness_hours=24)
    assert old.is_stale(NOW)
    assert not fresh.is_stale(NOW)


def test_independent_source_count_uses_domains():
    story = make_story()
    assert story.independent_source_count() == 1
    story.sources.append(
        type(story.sources[0])(
            url="https://other.example.test/same-story",
            source_type="dataset",
            trust=0.9,
        )
    )
    assert story.independent_source_count() == 2


def test_copy_input_requires_valid_signature():
    sheet = _signed_sheet()
    assert CopyInput(fact_sheet=sheet).fact_sheet.fact_sheet_id == "fs-test"

    unsigned = sheet.model_copy(update={"signature": ""})
    with pytest.raises(ValidationError, match="signed"):
        CopyInput(fact_sheet=unsigned)

    tampered = sheet.model_copy(
        update={"verified_facts": []}
    )  # same signature, different payload
    tampered = tampered.model_copy(
        update={"omitted_claims": ["injected claim"]}
    )
    with pytest.raises(ValidationError, match="signed"):
        CopyInput(fact_sheet=tampered)


def test_expired_fact_sheet_is_rejected():
    sheet = _signed_sheet(generated_at=utcnow() - timedelta(hours=7))
    assert not verify_fact_sheet(sheet)
    with pytest.raises(ValidationError, match="signed"):
        CopyInput(fact_sheet=sheet)


def test_signature_survives_json_roundtrip():
    sheet = _signed_sheet()
    reloaded = FactSheet.model_validate_json(sheet.model_dump_json())
    assert verify_fact_sheet(reloaded)


def test_visual_spec_forbids_text_in_art():
    VisualSpec(template_id="t1", art_prompts=["A dramatic floodlit stadium, no people"])
    with pytest.raises(ValidationError, match="never ask for readable text"):
        VisualSpec(template_id="t1", art_prompts=["Please render the text ARSENAL 2-0"])


def test_downstream_schemas_enforce_ai_disclosure():
    copy = Copy(fact_sheet_id="fs", hook="h", caption="c", hashtags=["#a"])
    assert copy.ai_generated is True
    package = Package(package_id="p", slug="s", date="2026-11-17", directory="output/x", fact_sheet_id="fs")
    assert package.ai_generated is True
    assert package.publishing_mode == "package_only"
    assert isinstance(package.assets, Assets)


def test_schema_chain_is_all_pydantic():
    from playbook.agents.registry import SCHEMA_CHAIN

    assert len(SCHEMA_CHAIN) == 6
    for model in SCHEMA_CHAIN:
        assert issubclass(model, BaseModel)


def test_candidate_claim_is_strict():
    with pytest.raises(ValidationError):
        CandidateClaim(claim_type="player_club", entity="Saka", value="Arsenal",
                       statement="Saka is at Arsenal", unexpected="no")
