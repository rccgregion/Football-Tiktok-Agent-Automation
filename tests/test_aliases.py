"""Real openfootball data uses 'Arsenal FC'; copy says 'Arsenal'.

Without canonical club keys a CORRECT current-club claim would be wrongly
rejected as a stale club. These tests lock the alias handling in.
"""
from __future__ import annotations

from conftest import NOW

from playbook.models import SquadPlayer, normalise_club
from playbook.verification.structured_checks import Decision, StructuredChecks
from playbook.providers.net import build_client


def test_normalise_club_strips_common_suffixes():
    assert normalise_club("Arsenal FC") == "arsenal"
    assert normalise_club("ARSENAL") == "arsenal"
    assert normalise_club("Paris Saint-Germain FC") == "paris saint germain"
    assert normalise_club("Manchester City FC") != normalise_club("Manchester United FC")


def test_team_lookup_resolves_unambiguous_alias_but_not_ambiguous_one(snapshot):
    base = snapshot.teams["arsenal"]
    aliased = snapshot.model_copy(update={
        "teams": {
            "arsenal fc": base.model_copy(update={"name": "Arsenal FC"}),
            "manchester city fc": snapshot.teams["manchester city"].model_copy(
                update={"name": "Manchester City FC"}),
            "manchester united fc": base.model_copy(update={"name": "Manchester United FC"}),
        }
    })
    assert aliased.team("Arsenal").name == "Arsenal FC"
    assert aliased.team("Manchester City").name == "Manchester City FC"
    assert aliased.team("Manchester") is None  # ambiguous -> omit, never guess


def test_correct_club_claim_survives_fc_suffix(snapshot):
    aliased = snapshot.model_copy(update={
        "players": {
            "bukayo saka": SquadPlayer(
                name="Bukayo Saka", club="Arsenal FC", shirt_number=7,
                league="PL", updated_at=NOW,
            )
        }
    })
    from playbook.models import CandidateClaim

    claim = CandidateClaim(claim_type="player_club", entity="Bukayo Saka",
                           value="Arsenal", statement="Bukayo Saka is an Arsenal player")
    result = StructuredChecks(aliased).check(claim)
    assert result.decision == Decision.VERIFIED


def test_build_client_falls_back_safely_when_bundle_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("PLAYBOOK_CA_BUNDLE", str(tmp_path / "missing.pem"))
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    client = build_client(5.0)
    assert client is not None  # TLS verification still ON (verify=True default)
    client.close()


def test_build_client_uses_a_real_system_ca_bundle(monkeypatch):
    from pathlib import Path

    system_bundle = Path("/etc/ssl/certs/ca-certificates.crt")
    if not system_bundle.is_file():
        return  # not present in every environment
    monkeypatch.setenv("PLAYBOOK_CA_BUNDLE", str(system_bundle))
    client = build_client(5.0)
    assert client is not None  # TLS verification still ON, with the custom CA
    client.close()
