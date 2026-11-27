# The Playbook — autonomous football content agent system

An open-source, scheduled multi-agent system that turns **verified live football data** into ready-to-post TikTok packages: optimised post copy, 9:16 posters, and short videos (voiceover format first, then a two-presenter studio format).

> **Status (2026-11-17): Phase 1 complete; Phase 2 built and awaiting approval.**
> Phase 1 delivered bootstrap verification, research, hardware/licence review, config and runbook.
> **Phase 2 is real, working code**: the SQLite data layer, Research (A), the Verification
> hard gate (B), signed Fact Sheets, permanent corrections memory, key-free open-source
> providers, a hardware abstraction, a model lock and **116 passing tests**. It is CPU-only:
> no posters, videos, packages, dashboard or publishing yet. Phases 3–8 are gated on your
> approval. See [docs/PHASE2.md](docs/PHASE2.md) for the build, [docs/BOOTSTRAP.md](docs/BOOTSTRAP.md)
> for Phase 1, and below for the commands you can run **today**.

## The non-negotiables

1. **No football fact from model memory.** Every claim comes from retrieved sources or the structured data layer. An LLM that says "Player X plays for Club Y" without a source is a bug.
2. **Image models never render text.** No names, scores, tables or logos inside generated art. All text is composited programmatically from the signed Fact Sheet.
3. **Verification is a hard gate.** Downstream agents may read *only* a verified `FactSheet`. Rumours are labelled. Corrections are permanent and injected into every run.
4. **Commercial-use licences only.** See [docs/MODEL_LICENSES.md](docs/MODEL_LICENSES.md). Non-commercial weights are flagged and excluded.
5. **AI disclosure is never stripped.** Every package with realistic AI imagery, synthetic voice or avatars is marked `ai_generated: true` and, when published through the API, sent with `is_aigc: true`.

## Architecture

The schema chain is **implemented as Pydantic models now**; agents A and B are live,
C–J are declared with their own prompts and schemas but are Phase 3–8 stubs.

```
Story → FactSheet → Copy → VisualSpec → Assets → Package
   ▲          ▲         ▲         ▲          ▲         ▲
   └──────────┴─────────┴─────────┴──────────┴─────────┘
        Pydantic-validated at every hand-off
   implemented: A + B        declared stubs: C–J
```

| Agent | Responsibility |
| --- | --- |
| Orchestrator | Schedule (research every 30 min, 3–6 production batches/day), balanced content calendar, caps per pillar/league, dedupe, retries, run logs, kill switch, dry-run. |
| Research **(A, built)** | Top-5 Europe + UCL first (owner decision). `rss: []` until feeds are allowlisted; structured layer is openfootball (CC0, no key). Freshness, dedupe, caps, corrections injection. Confidence: `OFFICIAL / CONFIRMED / REPORTED / RUMOUR`. |
| Verification **(B, built)** | Hard gate. Structured squad/standings/result/transfer checks, two independent publishers, HMAC-signed Fact Sheet, permanent `corrections_memory.json`, `report-error`. Stale-club errors are rejected. |
| Copywriter | Hook (2 variants), on-screen lines, caption, 5–8 hashtags, SEO keywords, 20–45 s VO script, posting slot, comment question. Fact Sheet only. |
| Visual Director | Artwork-only prompts + layout spec (template ID, text zones, brand colours, safe zones). |
| Poster Renderer | 1080×1920 PNG, optional 2160×3840, 3–6 carousel slides; QA for resolution, safe zones, overflow, contrast, OCR-vs-intended-text. |
| Video Producer | Format 1: TTS + word-timed captions + art motion + music + HyperFrames graphics, 9:16 H.264 15–60 s, cover frame, caption-free master. Format 2 (Phase 7): two original fictional synthetic presenters, lower-thirds, ticker. |
| QA & Compliance | Final gate: PASS / FIX (one auto-repair) / REJECT. No unverified claims, no defamation/hate, no copyrighted match footage, no infringing logos/likenesses, AI disclosure. |
| Packager & Publisher | `/output/YYYY-MM-DD/<slug>/` with `post.json`, posters, `video.mp4`, `cover.jpg`, `captions.srt`, `voiceover.wav`, `fact_sheet.json`, `qa_report.json`; daily `index.html` + CSV. Modes: `package_only` (default), `queue_for_approval`, `auto_publish`. |
| Analytics & Learning | Import views/watch time/likes/shares/comments/follows, learn winning pillars/hooks/times/styles, update weights weekly, weekly insights report. |

Shared infrastructure: Python 3.11 async workers, APScheduler (optional Prefect), FastAPI dashboard, Docker Compose, SQLite cache + sqlite-vec dedupe, structured logs, resumable idempotent jobs, per-post compute-cost tracking, hardware auto-detection, cloud-GPU burst.

## Setup

### Requirements (dev / CPU tier)

- Python 3.11, `pip`, `git`, `ffmpeg` (LGPL build), Docker + Compose for the full stack.
- Node.js **24.22.1+** (or 22.23.4+ / 26.12.1+) only if you want to re-run the REA bootstrap. See [docs/BOOTSTRAP.md](docs/BOOTSTRAP.md).
- Cheap CPU box for research/copy/verification/packaging. GPU optional for posters; GPU or cloud burst for b-roll/avatars. See [docs/HARDWARE.md](docs/HARDWARE.md).

```bash
git clone <this repo> && cd Football-Tiktok-Agent-Automation
python3.11 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'                 # editable install + pytest
cp config.example.yaml config.yaml      # optional: config.yaml is gitignored
cp .env.example .env                    # optional: Phase 2 needs NO keys
playbook doctor                         # deps, hardware, config, no keys required
playbook demo                           # offline end-to-end demo (synthetic data)
playbook status                         # DB counts, corrections, cost ledger
pytest                                  # 116 tests
```

**Phase 2 needs no API keys, no GPU, no Docker and no model weights.** The offline
demo runs entirely from bundled synthetic fixtures; `playbook run --live` uses the
CC0 `openfootball/football.json` dataset via the public GitHub API. If a private CA
is needed behind a proxy, set `PLAYBOOK_CA_BUNDLE=/path/to/ca.pem` (TLS verification
is never disabled).

All future model downloads are pinned by exact revision with SHA-256 verification
and a commercial-use licence check (`models.lock`, `playbook models`). **Nothing
downloads on install and no weights exist in this repo.**

### Hardware requirements and GPU-hour estimates

| Tier | What runs | Est. GPU-hours / post |
| --- | --- | --- |
| CPU only (2–4 cores, 4 GB RAM) | Research, verification, copy, packaging, dashboard | 0 (posters/b-roll disabled) |
| 8 GB VRAM | + FLUX.1 schnell fp8, Kokoro, Wan2.1-T2V-1.3B | ≈ 0.17–0.36 |
| 16–24 GB VRAM | + better quantisation, faster batches | ≈ 0.15–0.30 |
| Studio format (Phase 7) | + MuseTalk presenters | ≈ 0.3–0.6 |

At 3–6 posts/day: roughly **0.5–3.6 GPU-hours/day**. Cost = measured GPU-hours × `gpu_hourly_rate` from `config.yaml`; the dashboard reports actual per-post cost. Full derivation in [docs/HARDWARE.md](docs/HARDWARE.md).

### Publishing (read this before enabling `auto_publish`)

TikTok's **Content Posting API** requires a registered developer app, URL verification and a **compliance audit**. Until the app passes that audit, all posts from an unaudited client are forced to **private**, regardless of the requested privacy level; draft/inbox upload keeps a human in the loop. Therefore `package_only` is the default and `auto_publish` stays disabled until you confirm an audited app. Set `is_aigc: true` on every AI-generated post — never strip metadata or evade the label. Sources: [1](https://vorplabs.com/agent-tools/tiktok-content-posting-api), [2](https://postproxy.dev/blog/how-to-post-to-tiktok-via-api/), [3](https://openhosst.com/blog/tiktok-automation).

## How to add a league

1. Add a `leagues:` entry in `config.yaml` with `id`, `display_name`, `enabled`,
   `structured_provider`, `openfootball_file` and `rss` (allowlisted feeds only).
   `rss: []` is the safe default — no scraping until terms are checked.
2. Register the CC0 dataset filename in `LEAGUE_FILES` in
   `src/playbook/providers/openfootball.py` (verify the file exists upstream first —
   do not guess a filename). If no key-free structured source exists, leave
   `structured_provider: null`: Verification will OMIT unverifiable claims.
3. If the league needs its own feed, implement `FeedProvider.entries()` in
   `src/playbook/providers/`; the `StructuredDataProvider`, `SearchProvider` and
   `Extractor` protocols are already in `src/playbook/providers/__init__.py`.
4. Club aliases are handled by `normalise_club()` in `src/playbook/models.py`
   (e.g. `Arsenal FC` ≡ `Arsenal`); add a test if the league uses unusual suffixes.
   Use `WikidataResolver` for entity IDs — **never** as a source of current clubs.
5. Add a fixture test proving a stale-club / stale-position claim is rejected, then
   run `pytest`. No agent code changes are needed.

See `docs/PHASE2.md` for why NPFL / Super Eagles / AFCON / Süper Lig are present but
disabled until a verified key-free source exists.

## How to swap a model

Every model sits behind a provider protocol in `src/playbook/providers/`. To swap:

1. Check the new model's **weights** licence against [docs/MODEL_LICENSES.md](docs/MODEL_LICENSES.md)
   and `models.lock`'s `excluded` list. Non-commercial → stop.
2. Add an entry to `models.lock` with `id`, exact `revision`, `source_url`,
   `sha256`, `licence`, `commercial_use: true`, `min_vram_gb`, `runtime`.
   `assert_pinned()` refuses to download anything without a revision + checksum.
3. Set the new `id` in `config.yaml` under `models.<category>`.
4. Implement/enable the adapter and add a contract test.
5. `playbook models` reports licence/pin/checksum status; `playbook doctor` checks
   hardware fit. Downloads stay disabled until the phase that needs weights sets
   `PLAYBOOK_ALLOW_MODEL_DOWNLOAD=1`.

Pin exact revisions; never float to `@latest` in production.

## Reporting and fixing a factual error

See the plain-language [docs/RUNBOOK.md](docs/RUNBOOK.md). **This works today:**

```bash
playbook report-error "You said Bukayo Saka plays for Chelsea"
playbook show-prompt     # see the correction injected into every agent
playbook status          # quarantined sheets + corrections version
```

The correction is appended permanently to `data/corrections_memory.json`, injected
into Research / Verification / Copy / Visual / QA prompts, quarantines affected
Fact Sheets and re-verifies those stories against live structured data. It is
never silently deleted.

## Repository map

| Path | Purpose |
| --- | --- |
| `docs/research.md` | Survey of open-source projects, licences, adopt/skip decisions, REA inspection log. |
| `docs/MODEL_LICENSES.md` | Model/version/licence/source/restrictions register + excluded non-commercial models. |
| `docs/HARDWARE.md` | Sandbox hardware check, tier detection, GPU-hour estimates, cloud-burst design. |
| `docs/BOOTSTRAP.md` | REA supply-chain verification, setup result, skills installation log. |
| `docs/RUNBOOK.md` | Owner's daily-operation and error-correction runbook. |
| `docs/PHASE2.md` | Phase 2 build notes, architecture, hard rules, commands, test coverage, explicit non-goals. |
| `docs/adr/` | Architecture decision records: fact gate + signed Fact Sheet (0001), corrections memory (0002). |
| `GLOSSARY.md` | Canonical project vocabulary (Story, Fact Sheet, Package, …). |
| `src/playbook/` | Phase 2 application code (agents, providers, schemas, CLI, SQLite, hardware, model lock). |
| `tests/` | 116 pytest tests, including the stale-club regression proof. |
| `models.lock` | Exact revisions, commercial-use licences, SHA-256 status. No weights downloaded. |
| `config.example.yaml` | Documented example config (no secrets). |
| `requirements.txt`, `pyproject.toml`, `.env.example` | Editable install and env-var names (no secrets). |
| `LICENSE` | MIT licence for this repository's own code. |
| `skills-lock.json` | Pinned skill source commits + hashes. |
| `.claude/skills/` | Project-level skills: the five requested (find-skills, grill-me, grill-with-docs, agent-browser, hyperframes-cli) plus the two skills they delegate to (`grilling`, `domain-modeling`). |

**Licence of this repository:** MIT (`LICENSE`). We re-implement ideas from other
projects; we do not copy GPL/AGPL/non-commercial code. Third-party model licences
are recorded separately in `docs/MODEL_LICENSES.md`.
