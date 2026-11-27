# Bootstrap verification log (section 0)

**Date:** 2026-11-17 · **Branch:** `arena/bfc09f01-football-tiktok-agent-automati`

## 0.1 REA supply-chain check — performed *before* running anything

The brief required: "check the package's npm page, publisher, repository and install scripts. If anything looks off or the package can't be verified, stop and tell me instead of running it."

| Check | Evidence | Verdict |
| --- | --- | --- |
| npm page | https://www.npmjs.com/package/rea-agents — `rea-agents` 6.9.0, Public, MIT, 35 versions, 42 dependencies, published 5 days earlier, ~326,578 weekly downloads. README quick start is exactly `npx rea-agents setup`. | ✅ |
| Publisher | Registry `maintainers`: `morluto <morluto@hotmail.com>`. `dist-tags.latest = 6.9.0`, published 2026-11-12T09:53:32Z by `GitHub Actions <npm-oidc-no-reply@github.com>` via **npm trusted publishing (OIDC)**. Consistent across 2.3.0 → 6.9.0; no maintainer takeover. | ✅ |
| Repository | `git+https://github.com/morluto/rea.git`; `api.github.com/repos/morluto/rea` returns MIT, owner `morluto`, not a fork, not archived. GitHub release tag `rea-agents-6.9.0` exists (2026-11-12T08:59:13Z). | ✅ |
| Provenance / signatures | `https://registry.npmjs.org/-/npm/v1/attestations/rea-agents@6.9.0` returns a publish attestation + `https://slsa.dev/provenance/v1`. Decoded SLSA subject is `pkg:npm/rea-agents@6.9.0`, built from `https://github.com/morluto/rea`, `.github/workflows/release.yml`, `refs/heads/main`, run `43187370366`. Two npm registry signatures present. | ✅ |
| Tarball integrity | Downloaded `rea-agents-6.9.0.tgz` (41,851,672 bytes). Computed SHA-512 `KqDn1UR5BMqHoQ3MGAnPuWiSKwgdFaz1L/uUNgrKt+1W8kPtgYP8AWEOXIF1lDIOBVyPuYIIst2iamo1Wf3r8g==` — **exactly** matches `dist.integrity`. | ✅ |
| Install scripts | Shipped `package.json` has **no** `preinstall` / `install` / `postinstall`. Only `prepack`, `prepare`, `prepublishOnly` (build-time hooks that do not run on a registry tarball install). `prepare` only patches dev deps / installs Husky when `src/` exists. Bundled `node_modules` contain no install hooks. Historical 1.2.0–2.0.0 had a benign `node scripts/prepare-node-pty.mjs` postinstall; 6.9.0 does not. `install.sh` is a manual installer with a truncation guard, TLS-pinned GitHub API lookup, exact-version pin and `--dry-run`; it does not pipe arbitrary remote code into a shell. | ✅ |
| Behaviour scan | Grepped `scripts/` and `dist/` for `curl`/`wget`, credential env reads, `eval`, base64 payloads and unexpected child processes. No exfiltration or obfuscation found. Offline analysis is the documented default. | ✅ |
| Advisories | GitHub security advisories for the repo: 0. Snyk: no direct or transitive vulnerabilities for the 6.x line. Public trust trackers report "Provenance Attested / no known advisories". | ✅ |
| Known lookalike | Issue [#2424](https://github.com/morluto/rea/issues/2424) documents a **fake** `rea-tools/rea` repo distributing a trojan Windows `.exe`. That is a different owner/channel. We installed only from `registry.npmjs.org/rea-agents`; the official README itself warns about the copycat. | ✅ (avoided) |

**Verdict: nothing looked off; the package was verified, so we proceeded.**

### Environment blocker and the safe workaround

`rea-agents@6.9.0` declares `engines.node: "^22.23.4 || ^24.22.1 || >=26.12.1"`; the sandbox ships **Node v22.22.3**, which the CLI's `runtime-admission.mjs` rejects for every command. Rather than modify system Node, we pinned and checksum-verified `node-linux-x64@24.22.3` from the allowed npm registry into `/tmp` (outside the repo, not committed):

```
sha512: KHsob+Fv9YerATvYujMbiyJqnRCvLtrcr/eTNqRqiOSGp97EOiRP1yP47+knGgQ/xnc3XY8xzkW587dlZzNqRA==
```

Then ran with `PATH=/tmp/node24/package/bin:$PATH npm_config_yes=true npx rea-agents@latest setup`.

### Install / verification result

- `--version` → `6.9.0`. `setup` → `status: ready`, `plannedActions: []`, `appliedActions: []`, no agent clients detected, no config files changed. `doctor.healthy: true`, `environment_healthy: false` (expected: no external providers configured).
- `doctor` reports Ghidra, IDA, JADX and Kuna all `configured: false` / `available: false`. **No native decompilers, disassemblers, firmware tools or dynamic instrumentation backends were installed or enabled.**
- No Hopper install (`--install-hopper` defaults to false), no desktop-build provider, no `frida` backend enabled. `npx` did resolve the optional `frida` dependency (deprecation warning for `prebuild-install`); it is an unused optional native dep — production installs will use `--omit=optional`.
- Functional smoke tests of the relevant inspectors: JS/Electron static analysis ✅, ZIP archive inventory/extract ✅, SQLite schema+row inspection ✅, HAR offline inspection ✅ (and a malformed HAR was correctly rejected). CDP live-browser inspection was **not** run — no Chromium/Playwright browser is installed here.

### Relevant tool families (for any future project-scoped registration)

REA exposes `REA_MCP_TOOL_FAMILIES`. If/when we register an MCP client, only these are advertised:
`direct, enhanced, browser, electron, javascript-runtime, application, session, artifact`.
Excluded: `native, managed, firmware, android, pcap, flutter, frida, apktool, jeb, adb` — the user explicitly said native decompilers/disassemblers/firmware/WASM-EVM tooling is not needed.

## 0.2 Research

See [research.md](research.md). Licence facts were pulled from the GitHub API and model cards; closed-source services were studied only through public docs. No GPL/AGPL/non-commercial code was copied.

## 0.3 Skills (project-level only)

The repo had **no** `.claude/`, `.cursor/`, `.gemini/` or `.codex/` folder, so `.claude/` was created (by the skills CLI). Active agent folder: `.claude/`, installed with `npx skills add ... -y --agent claude-code` (project scope, never `-g`).

| # | Skill | Source | Installed? | Why |
| --- | --- | --- | --- | --- |
| 1 | `find-skills` | `vercel-labs/skills` (MIT) | ✅ | Brief says install; the project will hit unfamiliar tasks (OCR, video, TikTok API). |
| 2 | `grill-me` | `mattpocock/skills` (MIT) | ✅ | Brief says install; used to cross-examine the owner on edge cases/architecture before each phase. Read its SKILL.md before generating the Phase 2 question list. |
| 3 | `grill-with-docs` | `mattpocock/skills` (MIT) | ✅ | **Conditional, now satisfied.** After writing `/docs` the repo has meaningful docs (research report, model licence register, hardware/model selection, runbook skeleton, README). It will keep ADRs/glossary aligned with those docs. |
| 4 | `agent-browser` | `vercel-labs/agent-browser` (Apache-2.0) | ✅ | Brief says install; dashboard verification, previewing generated pages, checking web sources. Note: a browser binary is still required at runtime (not present in this sandbox). |
| 5 | `hyperframes-cli` | `heygen-com/hyperframes` (Apache-2.0) | ✅ | Brief says install; programmatic lower-thirds, tickers, studio overlays, captions and frame rendering in the video phases. |

**Two supporting skills were also installed as required dependencies.** `grill-me/SKILL.md` contains only `Call the Skill tool with "grilling"`, and `grill-with-docs/SKILL.md` contains only `Call the Skill tool twice, for "grilling" and "domain-modeling"`. Without these, both installed skills are inert stubs:

| Skill | Source | Why |
| --- | --- | --- |
| `grilling` | `mattpocock/skills` (MIT) | The actual interview method (design tree, frontier rounds, numbered questions with recommended answers). Read and applied to produce the Phase 2 question list. |
| `domain-modeling` | `mattpocock/skills` (MIT) | Required by `grill-with-docs`; used to create `GLOSSARY.md` and `docs/adr/0001-fact-gate-and-signed-fact-sheet.md`. |

These are dependencies of the five requested skills, not extra choices — no other skill from the 37 in `mattpocock/skills` was installed.

Verification: `npx skills ls` shows all 7 project skills scoped to `Claude Code`, `find .claude/skills -name SKILL.md` returns 7 files, and `skills-lock.json` pins each source commit + hash. `git check-ignore -q .claude/skills/find-skills/SKILL.md` returns 1 (not ignored), so the skill files are committed. No global (`-g`) installs were performed.

## Repo state at end of Phase 1

- `README.md`, `GLOSSARY.md`, `docs/research.md`, `docs/MODEL_LICENSES.md`, `docs/HARDWARE.md`, `docs/BOOTSTRAP.md`, `docs/RUNBOOK.md`, `docs/adr/0001-*.md`, `config.example.yaml`, `.gitignore`, `skills-lock.json`, `.claude/skills/**`.
- **No application code yet at the end of Phase 1.** The owner approved Phase 1 and the Phase 2 build on 2026-11-17; Phase 2 code now lives in `src/playbook/` (see [PHASE2.md](PHASE2.md)). This file remains the Phase 1 bootstrap log.
