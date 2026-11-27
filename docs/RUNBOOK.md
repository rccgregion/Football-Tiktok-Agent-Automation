# Owner's runbook (plain language)

**Last updated:** 2026-11-17 · **Phase 2 of 8 built, awaiting approval**

> ✅ **What works today:** the fact pipeline. Research collects stories, Verification
> checks every claim against structured data and two independent sources, signs a
> Fact Sheet, and `playbook report-error "<what was wrong>"` permanently fixes a
> mistake. **116 tests pass**, including the stale-club regression proof. Run
> `playbook demo` to see it.
>
> ⚠️ **What does not exist yet:** posters, videos, captions, packages, the daily
> index, the dashboard, scheduling and publishing. Nothing in this repo can post
> to TikTok, and `publishing.mode` is `package_only`. Those are Phases 3–8 and
> each needs your approval before we start. See [PHASE2.md](PHASE2.md).

## What the system will do each day, in plain words

1. **Every 30 minutes** it quietly reads football news and official data — club sites, league sites, RSS feeds, and a football data service. It does not ask an AI to "remember" who plays where.
2. **Three to six times a day** it picks a balanced mix of stories: breaking news, match reviews, previews, tables/stats, tactical takes, debates, history, labelled rumours, Nigerian/African football, and international football. It avoids posting the same story twice and respects the per-league and per-topic caps in `config.yaml`.
3. **Before anything is written**, a checker confirms every player, club, manager and statistic against structured squad/standings data and at least two independent sources. Anything it cannot confirm is dropped or labelled a rumour. The result is a signed **Fact Sheet** — the only thing the writers are allowed to read.
4. A writer produces the hook, caption, hashtags and voiceover script. A designer produces artwork **without any words in it**. A renderer then places the verified words on top of the artwork like a printed poster. An OCR check reads the finished image back and compares it with the intended words.
5. A final QA gate re-checks the caption, the on-image words and the video script against the Fact Sheet, then marks the item **PASS**, **FIX** (one automatic repair) or **REJECT** with a reason.
6. Every PASS item becomes a folder in `output/YYYY-MM-DD/<slug>/` containing the poster, video, captions, voiceover, Fact Sheet, QA report and a `post.json`. A daily `index.html` shows everything with thumbnails, ready for you to post by hand.
7. Once a week it reads your performance numbers (views, watch time, likes, shares, comments, follows) and writes a short "what worked" report, then gently adjusts which topics and posting times it favours.

## Your daily routine (once built)

| When | What you do | Command / place |
| --- | --- | --- |
| **Today** | See the fact pipeline work end-to-end with synthetic data. | `playbook demo` |
| **Today** | Check what was rejected and why. | `playbook demo` output (`stale_club_error`, `correction_guard`, `stale`) |
| **Today** | Check the cache, corrections and cost ledger. | `playbook status` |
| **Today** | Confirm the correction text is being told to every agent. | `playbook show-prompt` |
| Morning (Phase 4+) | Open yesterday's packages and eyeball them. | `output/YYYY-MM-DD/index.html` |
| Morning (Phase 6+) | Check the dashboard for rejections and their reasons. | `http://localhost:8000` |
| Before posting | Confirm the AI label is on. Every package will have `ai_generated: true` in `post.json`; TikTok's own AI-generated label must also be switched on. | `post.json` (Phase 4+) |
| When you post | By default we **only prepare packages** — you upload them yourself. Nothing is published automatically. | `publishing.mode: package_only` |
| Weekly (Phase 8+) | Drop your analytics CSV into `data/analytics/` and read `output/weekly/insights-YYYY-WW.md`. | Phase 8+ |
| Any time (Phase 6+) | Something looks wrong? Use the kill switch. | `playbook kill-switch on` |

**The kill switch** (Phase 6) will stop all scheduling immediately without deleting
anything already produced. **`--dry-run`** exists on `playbook run` today and writes
nothing. `playbook demo` resets the volatile cache so it is reproducible, but it
**never** resets the permanent corrections memory.

## How to report a factual error (the important bit)

If you ever see a wrong club, a stale shirt number, an old manager, a made-up score, or any other football mistake:

1. **Write down exactly what was wrong**, in your own words. Example: *"The Super Eagles post said Ahmed Musa still plays for Leicester City — that is out of date."*
2. Run this **now** (it works today):
   ```bash
   playbook report-error "The Super Eagles post said Ahmed Musa still plays for Leicester City — that is out of date."
   ```
   (A dashboard "Report an error" box will arrive in Phase 6.)
3. What happens automatically:
   - The correction is added **permanently** to `data/corrections_memory.json` (it is never silently deleted).
   - It is injected into **every** future run of the Research, Verification, Copywriter, Visual Director and QA agents, so the same mistake cannot be repeated. Check with `playbook show-prompt`.
   - Any Fact Sheet containing the bad claim is marked `QUARANTINED` in the SQLite database and re-run through Verification against live structured data. The old sheet stays quarantined forever; a re-verified one gets a new id.
   - You get a short report listing which items were affected and whether they were fixed or dropped. `playbook status` shows the quarantine count and corrections version.
4. If the error came from a source that is simply unreliable, you can also lower that source's trust level in `config.yaml` under `sources.<id>.trust` or disable it with `enabled: false`.

**Two rules to remember:**
- Never "fix" a mistake by editing the caption by hand and re-posting only that caption — the correction must go through `report_error` so the memory learns it.
- Never ask the AI to just "be more careful next time". The correction memory is what makes the fix stick.

## If something breaks

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `playbook demo` shows 0 stories | A correction was reported that touches the affected clubs/players | **Expected** — this is the "never repeat" rule working. `playbook show-prompt` shows why. |
| Lots of `stale_club_error` / `structured_check_failed` | A source went stale, or a league has no structured data | **The gate working.** Fix the source; never bypass it. Add a verified CC0 source for the league. |
| Lots of `stale` discards | Story older than the pillar's `staleness_hours` | Expected. Widen `caps.default_news_staleness_hours` only if you really want older news. |
| `playbook run --live` returns no stories | `rss: []` in config — no feed is allowlisted yet | Expected and safe. Add allowlisted feeds whose terms permit reading. |
| TLS certificate error on live data | Private CA behind a proxy | `PLAYBOOK_CA_BUNDLE=/path/to/ca.pem` (or `SSL_CERT_FILE`). TLS verification is never disabled. |
| Any "unverified claim" | The model tried to use memory | This is the gate working. Do not bypass it; fix the source instead. |
| No posters / no video | Phases 3–5 are not built yet | Expected. `playbook doctor` reports the truth. |
| TikTok posts stay private | App has not passed TikTok's compliance audit | Expected. Keep `package_only` until audited (Phase 8). |
| A package is missing the AI label | QA misconfiguration | Treat as REJECT; re-run QA before posting (Phase 4+). |

## What you must never do

- Never turn off the Verification gate to "get more content out".
- Never put a real player's face, a real pundit's voice, a club badge or match footage into generated content without the rights.
- Never strip AI-generated metadata or switch off TikTok's AI label.
- Never commit `.env`, API keys or TikTok tokens to Git.
- Never let `auto_publish` be enabled before the TikTok app is registered **and** audited.

## Who to ask

Phase 1 ended with a consolidated decision list; you answered it on 2026-11-17
(8 GB GPU, no API keys, top-5 Europe + UCL first, `package_only`, cloud burst later).
Phase 2 was built from those answers and is now **awaiting your approval**.

Before Phase 3 starts you will get one more consolidated decision list (poster
style/brand kit, whether to enable any RSS feeds, font licences, whether to spend
any GPU time, and the cloud-burst provider you deferred). Phase 3 will not start
until you answer it.
