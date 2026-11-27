# ADR 0001 — Verification is a hard gate; only a signed Fact Sheet may reach downstream agents

**Date:** 2026-11-17
**Status:** Accepted — owner approved Phase 1 and the Phase 2 build on 2026-11-17. Implemented in Phase 2 (`src/playbook/verification/`, `src/playbook/models.py`, 116 tests).
**Deciders:** Owner + agent.

## Context

Open-weight LLMs are strong at writing but their football knowledge goes stale between training and inference. A model that "remembers" a player's club, a manager, a shirt number or a league position will confidently state something wrong. In short-form football content, a single stale-club claim is both a credibility problem and a defamation/compliance risk. Existing open-source news-to-video projects (see [research.md](../research.md)) have no fact gate, no corrections memory and no structured data layer.

Two options were considered:

1. **Soft check** — let the Copywriter use retrieved sources directly and ask QA to spot mistakes at the end.
2. **Hard gate** — a Verification Agent produces a signed, time-stamped `FactSheet`; downstream agents receive *only* that object; a persistent corrections memory is injected into every run; QA re-verifies the final copy, on-image text and video script against the same Fact Sheet.

## Decision

Adopt **option 2**.

- The schema chain `Story → FactSheet → Copy → VisualSpec → Assets → Package` is validated at every hand-off.
- The Fact Sheet contains verified facts only, each with source URL(s) and `verified_at`. It is signed so downstream agents cannot be handed an unverified blob.
- Any claim that cannot be verified is **omitted**, or labelled `RUMOUR` and phrased "reports say". Never guessed, never from model memory.
- `corrections_memory.json` is loaded into every relevant run; `report_error "<what was wrong>"` appends a permanent correction, quarantines affected packages and re-runs them.
- QA is the second hard gate: PASS / FIX (one auto-repair) / REJECT, with reasons recorded in `qa_report.json`.
- Tests must prove stale-club errors are caught.

## Consequences

**Positive**
- A known mistake cannot be repeated; the fix is permanent and global.
- Every published claim is traceable to a source and a verification time.
- Image models never need to know football facts; all text is composited from the Fact Sheet.

**Negative / costs**
- Verification adds latency and requires structured squad/standings data plus two independent sources for key claims.
- Coverage gaps (NPFL, Super Eagles, AFCON, Turkish Süper Lig on the free data tier) mean some pillars will produce fewer items until dedicated sources are added. We accept lower volume over unverified volume.
- Signing requires a key (`FACT_SHEET_SIGNING_KEY`), which must be managed as a secret.

**Reversal cost:** high. This decision shapes every module, schema and test; changing it later means rewriting all agents. That is why it is recorded as an ADR before Phase 2.

## Resolved in the Phase 2 decision list (2026-11-17)

- **Sources:** no API keys — openfootball (CC0) + allowlisted feeds only. NPFL / Super Eagles / AFCON / Süper Lig stay disabled until a verified key-free structured source exists; unverifiable claims are OMITTED.
- **OFFICIAL vs two sources:** an official/structured source may stand alone for `OFFICIAL` (`min_sources_for_official: 1`); `CONFIRMED` / `REPORTED` require two independent *publishers* (not two URLs from one dataset). No official source present raises the requirement to two.
- **Publishing:** `package_only` remains the default; `queue_for_approval` and `auto_publish` are deferred until an audited TikTok app exists.
