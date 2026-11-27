"""Structured squad/standings checks used by the Verification hard gate.

Each candidate claim is checked ONLY against the retrieved StructuredSnapshot.
A missing field means OMIT (never guess). A contradictory field — most
importantly a stale club — means REJECT the whole story.
"""
from __future__ import annotations

from enum import Enum

from pydantic import Field

from ..models import (
    CandidateClaim,
    SourceRef,
    StrictModel,
    StructuredSnapshot,
    normalise_club,
    normalise_text,
)


class Decision(str, Enum):
    VERIFIED = "verified"
    OMITTED = "omitted"
    REJECTED = "rejected"


class CheckResult(StrictModel):
    decision: Decision
    reason: str
    verified_value: str | None = None
    structured_sources: list[SourceRef] = Field(default_factory=list)


def _num(value: str) -> int | None:
    """Extract the first integer from a claim value such as '10' or 'position 4'."""
    import re

    match = re.search(r"-?\d+", value)
    return int(match.group()) if match else None


def _verified(claim: CandidateClaim, value: str, sources: list[SourceRef], note: str = "") -> CheckResult:
    return CheckResult(
        decision=Decision.VERIFIED,
        reason=note or "matched structured snapshot",
        verified_value=value,
        structured_sources=sources,
    )


def _omitted(reason: str) -> CheckResult:
    return CheckResult(decision=Decision.OMITTED, reason=reason)


def _rejected(reason: str) -> CheckResult:
    return CheckResult(decision=Decision.REJECTED, reason=reason)


class StructuredChecks:
    def __init__(self, snapshot: StructuredSnapshot | None):
        self.snapshot = snapshot
        self.sources = list(snapshot.sources) if snapshot else []

    def check(self, claim: CandidateClaim) -> CheckResult:
        if self.snapshot is None:
            return _omitted("no structured snapshot available for this league")
        handler = getattr(self, f"_check_{claim.claim_type}", None)
        if handler is None:
            return _omitted(f"no structured check implemented for {claim.claim_type}")
        return handler(claim)

    # ---- squad / roster -----------------------------------------------
    def _check_player_club(self, claim: CandidateClaim) -> CheckResult:
        player = self.snapshot.player(claim.entity)  # type: ignore[union-attr]
        if player is None:
            return _omitted("player absent from current squad snapshot")
        if normalise_club(player.club) != normalise_club(claim.value):
            return _rejected(
                f"stale_club_error: claim says {claim.entity!r} is at {claim.value!r}, "
                f"but the current structured squad says {player.club!r} "
                f"(updated {player.updated_at.date()})"
            )
        return _verified(claim, player.club, self.sources, "current club confirmed by squad snapshot")

    def _check_shirt_number(self, claim: CandidateClaim) -> CheckResult:
        player = self.snapshot.player(claim.entity)  # type: ignore[union-attr]
        if player is None or player.shirt_number is None:
            return _omitted("shirt number not present in structured squad snapshot")
        claimed = _num(claim.value)
        if claimed is None:
            return _omitted("claim value is not a comparable shirt number")
        if claimed != player.shirt_number:
            return _rejected(
                f"shirt_number_mismatch: claim says {claimed}, snapshot says {player.shirt_number}"
            )
        return _verified(claim, str(player.shirt_number), self.sources)

    # ---- club / competition -------------------------------------------
    def _check_manager(self, claim: CandidateClaim) -> CheckResult:
        team = self.snapshot.team(claim.entity)  # type: ignore[union-attr]
        if team is None or team.manager is None:
            return _omitted("manager not present in structured snapshot")
        if normalise_text(team.manager) != normalise_text(claim.value):
            return _rejected(
                f"manager_mismatch: claim says {claim.value!r}, snapshot says {team.manager!r}"
            )
        return _verified(claim, team.manager, self.sources)

    def _check_league_position(self, claim: CandidateClaim) -> CheckResult:
        team = self.snapshot.team(claim.entity)  # type: ignore[union-attr]
        if team is None or team.league_position is None:
            return _omitted("league position not present in structured standings")
        claimed = _num(claim.value)
        if claimed is None:
            return _omitted("claim value is not a comparable league position")
        if claimed != team.league_position:
            return _rejected(
                f"league_position_mismatch: claim says {claimed}, standings say {team.league_position}"
            )
        return _verified(claim, str(team.league_position), self.sources)

    def _check_last_result(self, claim: CandidateClaim) -> CheckResult:
        team = self.snapshot.team(claim.entity)  # type: ignore[union-attr]
        if team is None or team.last_result is None:
            return _omitted("last result not present in structured snapshot")
        if normalise_text(claim.value) not in normalise_text(team.last_result):
            return _rejected(
                f"last_result_mismatch: claim says {claim.value!r}, snapshot says {team.last_result!r}"
            )
        return _verified(claim, team.last_result, self.sources)

    def _check_transfer_status(self, claim: CandidateClaim) -> CheckResult:
        transfer = self.snapshot.transfer(claim.entity)  # type: ignore[union-attr]
        if transfer is None:
            return _omitted("no structured transfer record for this player")
        if transfer.status in ("none", "rumour"):
            return _omitted("transfer is unconfirmed/rumour; never publish as fact")
        combined = normalise_text(f"{transfer.status} {transfer.to_club or ''} {transfer.from_club or ''}")
        if normalise_text(claim.value) not in combined:
            return _rejected(
                f"transfer_status_mismatch: claim says {claim.value!r}, "
                f"structured record says {transfer.status} {transfer.to_club or ''}".strip()
            )
        return _verified(claim, transfer.status, self.sources)

    # ---- match records -------------------------------------------------
    def _check_score(self, claim: CandidateClaim) -> CheckResult:
        for match in self.snapshot.matches:  # type: ignore[union-attr]
            score = match.get("score")
            if not score:
                continue
            rendered = f"{score[0]}-{score[1]}"
            teams = normalise_text(f"{match.get('team1','')} {match.get('team2','')}")
            involved = normalise_text(claim.entity) in teams
            if involved and normalise_text(rendered) == normalise_text(claim.value):
                return _verified(claim, rendered, self.sources, "score confirmed by match record")
        return _omitted("score not found in structured match records")

    def _check_fixture(self, claim: CandidateClaim) -> CheckResult:
        for match in self.snapshot.matches:  # type: ignore[union-attr]
            teams = normalise_text(f"{match.get('team1','')} {match.get('team2','')}")
            haystack = teams + " " + normalise_text(str(match.get("date", "")))
            if normalise_text(claim.entity) in haystack and normalise_text(claim.value) in haystack:
                return _verified(claim, str(match.get("date")), self.sources, "fixture confirmed")
        return _omitted("fixture not found in structured match records")

    def _check_stat(self, claim: CandidateClaim) -> CheckResult:
        for row in self.snapshot.standings:  # type: ignore[union-attr]
            if normalise_text(claim.entity) not in normalise_text(str(row.get("team", ""))):
                continue
            values = normalise_text(" ".join(str(v) for v in row.values()))
            if normalise_text(claim.value) in values:
                return _verified(claim, claim.value, self.sources, "statistic confirmed by standings")
        return _omitted("statistic not found in structured standings")

    def _check_other(self, claim: CandidateClaim) -> CheckResult:
        return _omitted("free-form claim has no structured check; cannot be verified")
