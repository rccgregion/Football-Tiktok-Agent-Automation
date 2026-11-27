# Hardware check, model sizing and GPU-hour estimates

**Measured:** 2026-11-17 in the Arena build sandbox. **This is the development sandbox, not the owner's production machine.** The Phase‑2 decision list asks for the real machine's specs before we lock model sizes.

## 1. What this sandbox actually has

| Item | Observed | Consequence |
| --- | --- | --- |
| CPU | 2 × Intel Xeon @ 2.60 GHz (2 vCPU, KVM) | Fine for research/copy/packaging; too small for image/video generation. |
| RAM | 3.8 GiB total, ~3.6 GiB available | Qwen3-8B Q4 and FLUX do **not** fit. Kokoro, faster-whisper small, Pillow, SQLite, FastAPI do fit. |
| GPU | **None** (`nvidia-smi` absent, no `/dev/nvidia*`) | All image/upscale/b-roll/avatar work must be cloud-GPU burst or deferred. |
| Disk | 21 GB total, 20 GB free | Enough for docs/code/fixtures; not enough for 12B+ checkpoints. |
| OS / Python / Node | Linux 6.1 x86_64 · Python 3.11.2 · Node v22.22.3 · npm 10.9.8 | Python 3.11 ✅. Node is **below** REA 6.9.0's engine floor; see [BOOTSTRAP.md](BOOTSTRAP.md). |
| Missing tooling | `docker`, `ffmpeg`, `ollama`, Chromium/Playwright browser | Docker Compose, video rendering, local LLM and CDP inspection can't be exercised here yet. |

**Conclusion:** Phase 1 (bootstrap, research, docs, skills) and Phase 2 (data layer, Research/Verification agents, tests) can be built and tested entirely on this CPU box. Phases 3–7 need either the owner's GPU or cloud burst. This is exactly the cheap-CPU / burst-GPU split the brief asks for.

## 2. Hardware tiers and automatic model selection

`hardware.py` (Phase 2) will detect VRAM via `nvidia-smi`/torch, total RAM, CPU count and disk, then select a profile. Config can override any value.

| Profile | Detect | LLM | Image | Upscale | TTS / ASR | Video b-roll | Avatar |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `cpu_dev` (this sandbox) | no GPU, <8 GB RAM | 1.7B Q4 via llama.cpp, or external OpenAI-compatible endpoint | **disabled** (stub/placeholder art) | disabled | Kokoro CPU + faster-whisper small | disabled | disabled |
| `gpu_8g` | 8 GB VRAM | Qwen3-4B/8B Q4 | FLUX.1 schnell fp8 (~12 GB → offload) or SDXL | Real-ESRGAN | Kokoro + WhisperX small | Wan2.1-T2V-1.3B (8.19 GB, offload) | MuseTalk v1.5 fp16 (~4 GB) |
| `gpu_16g` | 16 GB VRAM | Qwen3-8B Q5/Q8 | FLUX.1 schnell fp8 / Qwen-Image | Real-ESRGAN | Chatterbox optional | Wan2.1 1.3B | MuseTalk v1.5 |
| `gpu_24g_plus` | ≥24 GB VRAM | Qwen3-14B/32B or vLLM | FLUX.1 schnell bf16 | Real-ESRGAN | Chatterbox | Wan2.2 5B | LatentSync / MuseTalk |
| `cloud_burst` | no local GPU + provider configured | research/copy on CPU; generation jobs queued to RunPod / Vast / Modal / Kaggle-Colab batch | full | full | CPU or cloud | full | full |

Rules: detect → pick profile → pin exact model revisions from `models.lock` → verify licence tag + SHA-256 → only then enqueue GPU jobs. Every job records `gpu_seconds`, `profile`, `model_revision` and an estimated cost so `cost_per_post` is measurable rather than guessed.

## 3. Estimated GPU-hours per post

Derived from published model-card timings, **not measured on the owner's hardware**. We will replace these with measured numbers after the first 5 sample packages.

| Step | Basis | Est. GPU-time / post (RTX 4090 class) |
| --- | --- | --- |
| Poster artwork, 1–3 FLUX.1 [schnell] 4-step images at 1080×1920 | 1–4 step distillation; seconds per image | 0.02–0.05 GPU-h |
| 4K upscale to 2160×3840 (optional) | single Real-ESRGAN pass | 0.005–0.02 GPU-h |
| 3–6 carousel slides | text-only Pillow compositing → **CPU, 0 GPU** | 0 |
| Voiceover TTS (20–45 s) | Kokoro-82M, CPU-capable | 0 (CPU) |
| Word-timed captions (WhisperX/faster-whisper) | short audio, small model | 0.005–0.01 GPU-h |
| OCR QA, QA gate, packaging, daily index | CPU | 0 |
| Video assembly (ffmpeg + HyperFrames) | 15–60 s 9:16 H.264 | 0.01–0.03 GPU-h (mostly CPU) |
| **Voiceover format total** | | **≈ 0.04–0.11 GPU-h/post** |
| 2–3 atmosphere b-roll clips | Wan2.1-T2V-1.3B: ~4 min per 5 s 480P clip on RTX 4090 | 0.13–0.25 GPU-h |
| **Voiceover + generated b-roll total** | | **≈ 0.17–0.36 GPU-h/post** |
| Studio presenters (Phase 7) | MuseTalk v1.5, 2 fictional presenters, 30–45 s total, real-time-ish inference | +0.10–0.25 GPU-h |
| **Studio format total** | | **≈ 0.3–0.6 GPU-h/post** |

At 3–6 posts/day that is roughly **0.5–3.6 GPU-hours/day**. Cost is `GPU-hours × your provider's hourly rate` — we deliberately do not hard-code a dollar rate because rented-GPU pricing changes weekly; `config.yaml` will hold `gpu_hourly_rate` and the dashboard will show actual measured cost per post. Research, copy, verification and packaging stay on cheap CPU.

## 4. Cloud GPU burst design (provider choice deferred to Phase 3)

**Owner decision (2026-11-17):** the target machine has a single **8 GB VRAM**
GPU (`hardware.profile: gpu_8g`); the cloud-burst *provider* choice is deferred
to Phase 3. Phase 2 therefore implements detection + estimates only
(`src/playbook/hardware.py`), with `cloud_burst.enabled: false` and **no provider
adapters**. The design below is the intended Phase 3 shape, not built code.

- `GPUJob` is a plain JSON envelope: `job_id`, `profile`, `model_revision`, `input_artifacts`, `output_paths`, `max_gpu_seconds`, `checksum`.
- A `BurstProvider` interface has adapters for RunPod / Vast / Modal and a "free batch" mode (Kaggle/Colab) that runs a single batch script and writes outputs to object storage.
- CPU workers never wait on the GPU: they enqueue, mark the package `assets_pending`, and a callback/webhook resumes the idempotent job chain.
- Kill switch and dry-run apply to burst jobs too; `max_gpu_seconds` and a per-day budget cap prevent runaway spend.
- All heavy jobs are optional: with `cloud_burst: false` the system still produces poster-only packages.

## 5. What we could not verify here

- Real GPU/VRAM on the owner's machine → **needed before model sizes are locked**.
- ffmpeg/Docker/Chromium behaviour → Phase 3/5/6 verification, plus `agent-browser` for the dashboard preview and CDP inspection.
- Actual generation latency/VRAM on the chosen GPU → measured during the 5 sample packages.
- Whether a TikTok developer app is registered/audited → publishing stays `package_only`.
