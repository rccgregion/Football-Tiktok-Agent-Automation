"""All six structured squad/standings checks + the stale-club hard error."""
from __future__ import annotations

import pytest

from conftest import NOW

from playbook.models import CandidateClaim, StructuredSnapshot, TransferRecord
from playbook.verification.structured_checks import Decision, StructuredChecks


def claim(kind: str, entity: str, value: str) -> CandidateClaim:
    return CandidateClaim(claim_type=kind, entity=entity, value=value,
                          statement=f"{entity}: {value}")


# --- current club -------------------------------------------------------
def test_player_club_verified(snapshot):
    result = StructuredChecks(snapshot).check(claim("player_club", "Bukayo Saka", "Arsenal"))
    assert result.decision == Decision.VERIFIED
    assert result.verified_value == "Arsenal"
    assert result.structured_sources  # provenance attached


def test_stale_club_error_is_caught(snapshot):
    """THE core regression test: a player listed at a former club is REJECTED."""
    result = StructuredChecks(snapshot).check(claim("player_club", "Bukayo Saka", "Chelsea"))
    assert result.decision == Decision.REJECTED
    assert "stale_club_error" in result.reason
    assert "Arsenal" in result.reason


def test_unknown_player_is_omitted_not_guessed(snapshot):
    result = StructuredChecks(snapshot).check(claim("player_club", "Unknown Player", "Arsenal"))
    assert result.decision == Decision.OMITTED


def test_no_snapshot_omits_everything():
    result = StructuredChecks(None).check(claim("player_club", "Bukayo Saka", "Arsenal"))
    assert result.decision == Decision.OMITTED


# --- shirt number -------------------------------------------------------
def test_shirt_number_verified(snapshot):
    result = StructuredChecks(snapshot).check(claim("shirt_number", "Cole Palmer", "10"))
    assert result.decision == Decision.VERIFIED


def test_shirt_number_mismatch_rejected(snapshot):
    result = StructuredChecks(snapshot).check(claim("shirt_number", "Cole Palmer", "9"))
    assert result.decision == Decision.REJECTED
    assert "shirt_number_mismatch" in result.reason


def test_missing_shirt_number_is_omitted(snapshot):
    thinner = snapshot.model_copy(update={
        "players": {"bukayo saka": snapshot.players["bukayo saka"].model_copy(
            update={"shirt_number": None})}
    })
    result = StructuredChecks(thinner).check(claim("shirt_number", "Bukayo Saka", "7"))
    assert result.decision == Decision.OMITTED


# --- manager ------------------------------------------------------------
def test_manager_verified_and_mismatch(snapshot):
    checks = StructuredChecks(snapshot)
    assert checks.check(claim("manager", "Arsenal", "Mikel Arteta")).decision == Decision.VERIFIED
    bad = checks.check(claim("manager", "Arsenal", "Someone Else"))
    assert bad.decision == Decision.REJECTED
    assert checks.check(claim("manager", "Unknown FC", "X")).decision == Decision.OMITTED


# --- league position ----------------------------------------------------
def test_league_position_verified_and_mismatch(snapshot):
    checks = StructuredChecks(snapshot)
    assert checks.check(claim("league_position", "Arsenal", "position 1")).decision == Decision.VERIFIED
    bad = checks.check(claim("league_position", "Arsenal", "4"))
    assert bad.decision == Decision.REJECTED
    assert "league_position_mismatch" in bad.reason


def test_missing_league_position_is_omitted(snapshot):
    thinner = snapshot.model_copy(update={
        "teams": {"arsenal": snapshot.teams["arsenal"].model_copy(update={"league_position": None})}
    })
    assert StructuredChecks(thinner).check(
        claim("league_position", "Arsenal", "1")
    ).decision == Decision.OMITTED


# --- last result --------------------------------------------------------
def test_last_result_verified_and_mismatch(snapshot):
    checks = StructuredChecks(snapshot)
    assert checks.check(claim("last_result", "Chelsea", "W 2-0 vs Manchester City")).decision == Decision.VERIFIED
    assert checks.check(claim("last_result", "Chelsea", "L 0-5")).decision == Decision.REJECTED


def test_missing_last_result_is_omitted(snapshot):
    thinner = snapshot.model_copy(update={
        "teams": {"arsenal": snapshot.teams["arsenal"].model_copy(update={"last_result": None})}
    })
    assert StructuredChecks(thinner).check(claim("last_result", "Arsenal", "W")).decision == Decision.OMITTED


# --- transfer status ----------------------------------------------------
def test_transfer_rumour_is_never_a_fact(snapshot):
    result = StructuredChecks(snapshot).check(claim("transfer_status", "Cole Palmer", "Arsenal"))
    assert result.decision == Decision.OMITTED
    assert "rumour" in result.reason or "unconfirmed" in result.reason


def test_official_transfer_verified(snapshot):
    updated = snapshot.model_copy(update={
        "transfers": {"cole palmer": TransferRecord(
            player="Cole Palmer", from_club="Chelsea", to_club="Arsenal",
            status="official", reported_at=NOW)}
    })
    result = StructuredChecks(updated).check(claim("transfer_status", "Cole Palmer", "official"))
    assert result.decision == Decision.VERIFIED


def test_transfer_mismatch_rejected(snapshot):
    updated = snapshot.model_copy(update={
        "transfers": {"cole palmer": TransferRecord(
            player="Cole Palmer", to_club="Chelsea", status="confirmed", reported_at=NOW)}
    })
    result = StructuredChecks(updated).check(claim("transfer_status", "Cole Palmer", "Arsenal"))
    assert result.decision == Decision.REJECTED


# --- match records / standings / free-form --------------------------------
def test_score_and_fixture_and_stat(snapshot):
    checks = StructuredChecks(snapshot)
    assert checks.check(claim("score", "Chelsea", "2-0")).decision == Decision.VERIFIED
    assert checks.check(claim("score", "Chelsea", "9-9")).decision == Decision.OMITTED
    assert checks.check(claim("fixture", "Chelsea", "2026 11 08")).decision == Decision.VERIFIED
    assert checks.check(claim("fixture", "Chelsea", "1999")).decision == Decision.OMITTED
    assert checks.check(claim("stat", "Arsenal", "28")).decision == Decision.VERIFIED
    assert checks.check(claim("stat", "Arsenal", "999")).decision == Decision.OMITTED


def test_free_form_claim_is_omitted(snapshot):
    result = StructuredChecks(snapshot).check(claim("other", "Arsenal", "electric atmosphere"))
    assert result.decision == Decision.OMITTED


def test_unimplemented_claim_type_is_omitted(snapshot):
    result = StructuredChecks(snapshot).check(claim("stat", "Unknown FC", "5"))
    assert result.decision == Decision.OMITTED
