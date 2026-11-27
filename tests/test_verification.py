"""Verification Agent — the hard gate."""
from __future__ import annotations

import pytest

from conftest import NOW, make_story

from playbook.models import (
    CandidateClaim,
    SourceRef,
    VerificationInput,
)
from playbook.verification import VerificationAgent
from playbook.verification.signing import verify_fact_sheet


@pytest.fixture
def agent(config, db, fixture_provider, corrections) -> VerificationAgent:
    return VerificationAgent(config, db, fixture_provider, corrections)


def _claim(kind, entity, value, statement=None):
    return CandidateClaim(claim_type=kind, entity=entity, value=value,
                          statement=statement or f"{entity}: {value}")


def test_stale_club_story_is_rejected_by_hard_gate(agent):
    story = make_story("Bukayo Saka of Chelsea named in starting XI", claims=[
        _claim("player_club", "Bukayo Saka", "Chelsea", "Bukayo Saka plays for Chelsea")
    ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert out.fact_sheets == []
    assert len(out.rejected) == 1
    assert out.rejected[0].reason_code == "stale_club_error"
    assert "Arsenal" in out.rejected[0].detail
    assert "stale_club_error" in out.rejected[0].detail


def test_verified_story_produces_signed_sheet(agent):
    story = make_story("Official: Arsenal confirmed Bukayo Saka deal", confidence="OFFICIAL", claims=[
        _claim("player_club", "Bukayo Saka", "Arsenal"),
        _claim("shirt_number", "Bukayo Saka", "7"),
        _claim("league_position", "Arsenal", "1"),
    ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert len(out.fact_sheets) == 1
    sheet = out.fact_sheets[0]
    assert sheet.signature
    assert verify_fact_sheet(sheet)
    assert len(sheet.verified_facts) == 3
    assert all(f.independent_source_count >= 2 for f in sheet.verified_facts)
    assert all(f.sources for f in sheet.verified_facts)
    assert sheet.corrections_version == 0


def test_tampered_fact_sheet_fails_verification(agent):
    story = make_story("Cole Palmer scores twice", claims=[
        _claim("player_club", "Cole Palmer", "Chelsea")
    ])
    sheet = agent.run(VerificationInput(stories=[story], now=NOW)).fact_sheets[0]
    assert verify_fact_sheet(sheet)
    tampered = sheet.model_copy(update={"omitted_claims": ["injected"]})
    assert not verify_fact_sheet(tampered)


def test_rumour_is_labelled_never_verified(agent):
    story = make_story("Reports say Arsenal are linked with Cole Palmer",
                       confidence="RUMOUR", claims=[
                           _claim("transfer_status", "Cole Palmer", "Arsenal")
                       ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    sheet = out.fact_sheets[0]
    assert sheet.verified_facts == []
    assert sheet.rumours
    assert "RUMOUR" in sheet.rumours[0]
    assert out.rejected == []


def test_unverifiable_claim_is_omitted_or_story_rejected(agent):
    story = make_story("Arsenal atmosphere review", claims=[
        _claim("other", "Arsenal", "electric atmosphere")
    ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert out.fact_sheets == []
    assert out.rejected[0].reason_code == "no_verifiable_claims"


def test_single_weak_source_is_not_published(agent):
    # The story source claims to be the SAME publisher as the structured data,
    # so there is only one independent publisher -> claim omitted -> reject.
    story = make_story("Only one publisher", claims=[
        _claim("player_club", "Bukayo Saka", "Arsenal")
    ], sources=[SourceRef(
        url="https://data.openfootball.local/duplicate",
        publisher="openfootball (fixture)",
        source_type="web",
        trust=0.4,
        published_at=NOW,
        retrieved_at=NOW,
    )])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert out.fact_sheets == []
    assert out.rejected[0].reason_code == "no_verifiable_claims"


def test_corrections_guard_rejects_unverifiable_flagged_claim(agent, corrections):
    corrections.add("We wrongly said Bukayo Saka plays for Chelsea",
                    affected_entities=["Bukayo Saka"])
    # A transfer claim for a player whose structured record says "none" is
    # OMITTED; because a correction touches that player, the guard rejects.
    story = make_story("Bukayo Saka transfer talk", claims=[
        _claim("transfer_status", "Bukayo Saka", "Chelsea")
    ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert out.fact_sheets == []
    assert out.rejected[0].reason_code == "correction_guard"
    assert out.corrections_version == 1


def test_corrections_allow_live_reverification(agent, corrections):
    corrections.add("We wrongly said Bukayo Saka plays for Chelsea",
                    affected_entities=["Bukayo Saka"])
    story = make_story("Bukayo Saka is an Arsenal player", confidence="OFFICIAL", claims=[
        _claim("player_club", "Bukayo Saka", "Arsenal")
    ])
    out = agent.run(VerificationInput(stories=[story], now=NOW))
    assert len(out.fact_sheets) == 1
    assert out.fact_sheets[0].corrections_version == 1
    assert "Bukayo Saka plays for Chelsea" in agent.system_prompt


def test_prompt_injects_corrections_and_declares_hard_gate(agent):
    assert "HARD GATE" in agent.system_prompt
    assert "CORRECTIONS MEMORY" in agent.system_prompt
    assert "no football fact may come from model memory" in agent.system_prompt.lower()


def test_missing_structured_data_rejects_verifiable_claims(config, db, corrections):
    class Broken:
        name = "broken"

        def snapshot(self, league, now=None):
            raise RuntimeError("network down")

    broken_agent = VerificationAgent(config, db, Broken(), corrections)
    story = make_story("Saka at Arsenal", claims=[
        _claim("player_club", "Bukayo Saka", "Arsenal")
    ])
    out = broken_agent.run(VerificationInput(stories=[story], now=NOW))
    assert out.fact_sheets == []
    assert out.rejected[0].reason_code == "no_verifiable_claims"
