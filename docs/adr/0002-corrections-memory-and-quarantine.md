# ADR 0002 — Corrections memory is append-only and triggers quarantine + re-verification

**Date:** 2026-11-17
**Status:** Accepted and implemented in Phase 2.
**Deciders:** Owner + agent.
**Relates to:** ADR 0001 (fact gate), `src/playbook/report_error.py`,
`src/playbook/verification/corrections.py`.

## Context

"Never make the same factual mistake twice" is a core requirement, but a prompt
instruction ("be more careful") is not a mechanism. A wrong club, shirt number,
manager, league position or score must remain wrong *forever*, even across
restarts, config changes, new models and new operators.

Options considered:

1. Edit the offending caption / Fact Sheet by hand and move on.
2. Keep a mutable `known_mistakes` list that QA consults, updated in place.
3. **Append-only corrections memory** injected into every relevant agent prompt,
   plus automatic quarantine and re-verification of everything already produced
   that touches the reported entities.

## Decision

Adopt option 3.

- `report_error "<what was wrong>"` appends a `Correction` with an id, timestamp,
  normalised text, affected entities and optional blocked claim types. Records
  are **never deleted**; `version` increments monotonically.
- `prompt_block(memory)` is injected into Research, Verification, Copywriter,
  Visual Director and QA prompts. Stub prompts for C–J already carry the
  `{corrections}` placeholder.
- Any Story or claim touching an affected entity must be re-verified against
  **live structured data**. If it cannot be, the claim is OMITTED and — for
  factual claim types — the whole Story is rejected by the Verification hard
  gate (`correction_guard`). Research also refuses non-`OFFICIAL` stories that
  touch a corrected entity.
- Every existing Fact Sheet mentioning an affected entity is moved to the
  `quarantine` table in SQLite. Those stories are then re-run through
  Verification against the current structured snapshot.
- A correction bumps `corrections_version`, which is part of the Fact Sheet id
  hash and signing payload. Re-verified sheets therefore get **new ids**, while
  the original ids stay quarantined forever.
- `playbook demo` resets only the volatile SQLite tables; it never resets the
  corrections memory file. A reported mistake survives every reset.

## Consequences

**Positive**
- The fix is global, durable and testable; nothing depends on an operator
  remembering to re-check.
- Quarantine is an audit trail, not a deletion — we can always show what was
  withdrawn and why.
- Signed Fact Sheets cannot be quietly edited to hide a correction: any change
  invalidates the HMAC signature.

**Negative / costs**
- A broad correction (e.g. naming a whole club) suppresses otherwise good
  stories until an official source is available. We accept lower volume.
- Entity extraction is deliberately conservative: capitalised multi-word names
  plus a vocabulary derived from cached structured snapshots. Ambiguous cases
  are omitted rather than guessed.
- Quarantine grows monotonically; the SQLite file needs routine archival in a
  later phase.

**Reversal cost:** high. Downstream agents, signing and the QA gate all assume
this memory exists.

## Tests that lock this in

`tests/test_corrections.py` (append-only, prompt injection, quarantine +
re-verify, new ids, next-run blocking) and `tests/test_verification.py`
(`correction_guard` rejection, live re-verification with an official source).
