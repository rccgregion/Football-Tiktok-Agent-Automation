# Phase 2 — data layer, Research, Verification, corrections memory

**Built:** 2026-11-17 · **Status:** implemented, awaiting your approval before Phase 3.
**Owner decisions applied:** 8 GB VRAM (`gpu_8g`), **no API keys**, top-5 Europe + UCL first,
`package_only`, cloud-GPU burst deferred to Phase 3.

## What Phase 2 actually is

A CPU-only, fully offline-capable fact pipeline. It does **not** generate posters,
videos, captions or packages yet — those are Phases 3–5. What it does guarantee is
that by the time a Copywriter exists, it can only ever read a signed, verified
Fact Sheet.

```
allowlisted source / CC0 dataset
        │  (FeedProvider, StructuredDataProvider, SearchProvider, Extractor)
        ▼
   Agent A: Research ──► Story[]            (freshness, dedupe, caps, corrections)
        │
        ▼
   Agent B: Verification (HARD GATE)
        ├── structured checks (squad / standings / results / transfers / scores)
        ├── two independent publishers
        ├── permanent corrections memory
        └── HMAC-SHA256 signed FactSheet  ──► SQLite  ──► downstream (Phase 3+)
```

Every hand-off is a Pydantic model; the whole chain
`Story → FactSheet → Copy → VisualSpec → Assets → Package` is declared and
type-checked now, even though only the first two links are implemented.

## Files

| Path | What it does |
| --- | --- |
| `src/playbook/models.py` | All Pydantic schemas (strict, `extra="forbid"`): Story, CandidateClaim, SourceRef, StructuredSnapshot, VerifiedFact, FactSheet, CopyInput, VisualSpec, Copy, Assets, QAReport, Package, CorrectionsMemory. |
| `src/playbook/config.py` | `load_config()` — YAML → validated config. Secrets are env-var *names* only. |
| `src/playbook/db.py` | Single SQLite file: story cache, source cache, snapshots, Fact Sheets, quarantine, idempotent jobs, cost ledger. |
| `src/playbook/logging_config.py` | Structured JSON logs to stderr, no dependencies. |
| `src/playbook/hardware.py` | VRAM/CPU detection, `gpu_8g` profile, documented GPU-hour estimates. No cloud provider implemented (Phase 3). |
| `src/playbook/providers/` | Protocols + `RateLimiter` + `retry_with_backoff`; `FixtureProvider` (offline), `OpenFootballProvider` (CC0, keyless, real GitHub API), RSS/SearXNG/Wikidata/football-data.org adapters, `net.build_client()` with explicit CA-bundle support. |
| `src/playbook/research/` | Agent A: `agent.py` + `prompts/a_research.md`. |
| `src/playbook/verification/` | Agent B: `agent.py`, `structured_checks.py`, `signing.py`, `corrections.py`, `prompts/b_verification.md`. |
| `src/playbook/agents/` | Registry of all ten agents A–J with their own prompt files and input/output schemas; C–J are declared Phase 3–8 stubs. |
| `src/playbook/report_error.py` | `report_error "<what was wrong>"` — append-only correction, quarantine affected Fact Sheets, re-verify. |
| `src/playbook/pipeline.py` | `build_context()` + `run_phase2()` wiring, idempotent job keys, cost ledger. |
| `src/playbook/models_lock.py` + `models.lock` | Exact revisions, commercial-use gating, SHA-256 verification. **No weights downloaded.** |
| `src/playbook/cli.py` | `playbook demo / run / report-error / status / doctor / hardware / show-prompt / models`. |
| `tests/` | 116 tests (see below). |

## The hard rules, enforced in code

1. **No model-memory facts.** Both agent prompts say so; `Research` only emits
   retrieved items; `Verification` only reads `StructuredSnapshot` + source refs.
2. **Structured checks.** `player_club`, `shirt_number`, `manager`,
   `league_position`, `last_result`, `transfer_status`, `score`, `fixture`,
   `stat` are each checked against a retrieved snapshot. A missing field is
   **OMITTED** (never guessed). A contradiction is a **REJECT** — most
   importantly `stale_club_error`. `other` is always omitted.
3. **Two independent sources.** Independence is counted by *publisher*, not by
   URL, so `en.1.json` and `en.1-full.json` from one dataset do not masquerade
   as two confirmations. An official/structured source may stand alone for
   `OFFICIAL`; everything else needs two.
4. **Rumours.** A `RUMOUR` story must contain a label ("reports say", …) or the
   `Story` schema rejects it. Verification emits rumours in a labelled list and
   **zero** verified facts.
5. **Signed Fact Sheet.** HMAC-SHA256 over canonical facts + identity +
   corrections version. `CopyInput` (Phase 3) refuses any sheet that is
   unsigned, tampered or older than 6 hours. Signature survives a JSON/SQLite
   round-trip because timestamps are canonicalised to UTC microseconds.
6. **Permanent corrections memory.** `report_error` appends (never deletes),
   injects the text into Research/Verification/Copy/Visual/QA prompts,
   quarantines affected Fact Sheets, and re-verifies those stories against live
   structured data. A correction bumps the version and therefore produces new
   Fact Sheet ids — quarantined ones stay quarantined forever.
7. **AI disclosure.** `Copy`, `Package`, `QAReport` hard-code
   `ai_generated: True`; `VisualSpec` rejects prompts that ask an image model
   to render text/names/scores/logos.
8. **Commercial licences only.** `models.lock` refuses non-commercial entries;
   no weights are downloaded in Phase 2.

## Commands

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
playbook doctor                         # deps, config, hardware, no keys
playbook demo                           # offline end-to-end (synthetic fixtures)
playbook run --offline --leagues PL     # same, machine-readable JSON
playbook run --live                     # real CC0 data (needs an allowlisted feed)
playbook report-error "You said Bukayo Saka plays for Chelsea"  # permanent fix
playbook status                         # DB counts, corrections, costs
playbook show-prompt                    # what every agent is told
playbook models                         # licence / pin / checksum status
playbook hardware                       # GPU-hour estimates
pytest                                  # 116 tests
```

`playbook demo` resets the *volatile* SQLite tables so it is reproducible. It
never resets `data/corrections_memory.json` — reported mistakes survive every
reset.

### Live, key-free data

`OpenFootballProvider` reads `https://api.github.com/repos/openfootball/football.json/contents/<season>/<file>`
(CC0-1.0). Verified on 2026-11-17 that `2025-26` contains `en.1.json` … `fr.1.json`,
`tr.1.json`, plus `-full.json` lineups for PL/Bundesliga/Austria. It derives
standings, last results and player→current club from the most recent starting XI.
Shirt numbers/managers are **not** in the dataset and are left `None`.

Club aliases are canonicalised (`Arsenal FC` ≡ `Arsenal`) so a correct
current-club claim is not mis-flagged as stale. Ambiguous aliases resolve to
`None` → the claim is omitted.

If your environment uses a private CA (common behind a proxy), set
`PLAYBOOK_CA_BUNDLE=/path/to/ca.pem` (or the standard `SSL_CERT_FILE`). TLS
verification is always on; there is no `verify=False` anywhere.

`football-data.org` is implemented but **disabled**: without
`FOOTBALL_DATA_TOKEN` it raises `MissingCredential` rather than quietly falling
back to model memory.

## Test coverage (116 tests)

| Area | Key proof |
| --- | --- |
| `test_structured_checks.py` | All six structured checks; **`stale_club_error` caught**; missing fields omitted; no snapshot omitted; rumour transfer omitted. |
| `test_verification.py` | Hard gate rejects stale-club story; signed sheets; tamper detection; rumour labelling; single weak source not published; corrections guard; prompt injection. |
| `test_research.py` | Freshness, dedupe, league caps, pillar/config alignment, corrections guard, idempotent/resumable runs, cost ledger. |
| `test_corrections.py` | Append-only memory, prompt injection, quarantine + re-verify, new ids after a correction, next-run blocking. |
| `test_aliases.py` | Real `Arsenal FC` data vs `Arsenal` copy; ambiguous alias → omit; CA-bundle client. |
| `test_models.py` | Schema chain, `CopyInput` signed-only, expiry, JSON round-trip, no-text-in-art, AI disclosure. |
| `test_providers.py` | Protocol conformance, openfootball adapter via mocked + live-shaped data, no-key failure, RSS, SearXNG, Wikidata, extractors, backoff. |
| `test_agents_registry.py` | All ten agents have own prompt + Pydantic schemas; only A/B implemented; chain order. |
| `test_models_lock.py` | Commercial-use gating, exact pins, SHA-256, downloads disabled. |
| `test_cli.py` / `test_config.py` / `test_db.py` | CLI loop, owner decisions, SQLite cache/jobs/quarantine/costs. |

## What Phase 2 deliberately does NOT do

- No LLM inference, no image/video/TTS models, no weights downloaded.
- No posters, captions, voiceovers, packages, daily index or dashboard.
- No scheduler, no Docker Compose, no FastAPI app, no TikTok publishing.
- No live news scraping: `rss: []` in the example config until feeds are
  allowlisted. `playbook run --live` currently returns no stories for that
  reason, which is the safe behaviour.
- No cloud-GPU burst provider (owner deferred the choice to Phase 3).

All of the above are Phase 3–8 and require your approval before starting.
