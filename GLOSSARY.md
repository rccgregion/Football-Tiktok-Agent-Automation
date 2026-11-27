# Glossary

Canonical project vocabulary. Definitions only — no implementation details, no specs. Maintained as part of the `grill-with-docs` / `domain-modeling` workflow; update a term the moment it is resolved.

| Term | Meaning |
| --- | --- |
| **Story** | A single candidate news item retrieved from a source, before any claim in it has been checked. |
| **Fact Sheet** | The signed, time-stamped list of claims that passed Verification. The only permitted source of football facts for every downstream agent. |
| **Verified Fact** | A claim in a Fact Sheet with at least one source URL and a verification time. |
| **Rumour** | A claim that could not be confirmed. It must be labelled and phrased as "reports say"; it is never presented as a Verified Fact. |
| **Correction** | A permanent record of a factual mistake. Injected into every relevant run so the same mistake cannot recur. |
| **Hard Gate** | A hand-off that cannot be bypassed: Verification before Copy, and QA before Package. |
| **Copy** | The written output of the Copywriter (hook, on-screen lines, caption, hashtags, keywords, voiceover script, posting slot, comment question). |
| **Visual Spec** | The designer's output: artwork-only prompts plus a layout specification. Contains no rendered text. |
| **Artwork** | Generated imagery that contains no readable text, names, scores, tables, logos or numbers. |
| **Composite** | The finished image: Artwork plus programmatically placed text from the Fact Sheet. |
| **Package** | A ready-to-post folder for one post (poster, video, captions, voiceover, Fact Sheet, QA report and post metadata). |
| **Pillar** | A content category used to balance the calendar (e.g. post-match review, tables/stats, Nigerian/African football). |
| **Source** | A retrieved origin of information: a structured API, a dataset, an RSS feed, or an extracted web page. |
| **Confidence Tag** | One of `OFFICIAL`, `CONFIRMED`, `REPORTED`, `RUMOUR`. Attached to every Story. |
| **Package Only** | The default publishing mode: packages are produced and indexed, but nothing is uploaded. |
| **AI Disclosure** | The permanent `ai_generated: true` marker (and TikTok's `is_aigc` label at publish time) on content with realistic AI imagery, synthetic voice or avatars. |
| **GPU Burst** | Sending an optional heavy image/video job to rented GPU capacity while research and packaging stay on cheap CPU. |
| **Profile** | A hardware tier (`cpu_dev`, `gpu_8g`, `gpu_16g`, `gpu_24g_plus`, `cloud_burst`) that selects model sizes and quantisation. |
| **Candidate Claim** | An unchecked assertion extracted from a Story; the only input to Verification. |
| **Structured Snapshot** | A time-stamped, retrieved bundle of squads/lineups, standings, last results, transfers and match records. Missing fields stay missing — they are never filled from memory. |
| **Structured Check** | The per-claim-type comparison against a Structured Snapshot. Result: verified, omitted (unknown) or rejected (contradiction). |
| **Stale-Club Error** | A `player_club` claim whose club disagrees with the latest squad snapshot. Rejects the whole Story. |
| **Independent Source** | A distinct *publisher*. Two files from one dataset are one publisher, not two confirmations. |
| **Corrections Memory** | The append-only, versioned file of reported mistakes, injected into every relevant agent prompt. |
| **Quarantine** | A permanent SQLite record that a Fact Sheet was withdrawn after a correction. It is never silently cleared. |
| **Signed Fact Sheet** | A Fact Sheet with an HMAC-SHA256 signature over its canonical verified facts, identity and corrections version. Unsigned, tampered or expired sheets are refused downstream. |
| **Idempotent Job** | A stage keyed by `(job_key, stage, input_hash)`; an identical re-run is skipped, a changed input is re-run. |
| **Model Lock** | `models.lock`: exact revisions, commercial-use licences and SHA-256 checksums. Downloads are disabled until a phase needs weights. |
| **Offline Fixture** | Bundled SYNTHETIC data used by `playbook demo` and tests. It is never presented as real football fact. |
