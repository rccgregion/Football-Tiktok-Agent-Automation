# Model licences and selection

**Last reviewed:** 2026-11-17 (model landscape changes monthly — re-run this review before any production model swap)
**Rule:** every model in the production path must permit commercial use. Any non-commercial-only model is flagged below and **excluded from the production path**. Code licence ≠ weights licence ≠ training-data licence.
**Verification at install time:** the Phase 5 model download script will pin an exact revision, record the source URL and SHA-256, and refuse to activate a model whose licence tag is missing, `other`, or non-commercial. This document is the human-readable allow-list.

## Production allow-list (hardware decision resolved: `gpu_8g`, 2026-11-17)

| Category | Model / version | Licence | Source URL | Restrictions / notes | Production path? | Fits hardware |
| --- | --- | --- | --- | --- | --- | --- |
| LLM (copy, reasoning, verification) | **Qwen3-8B** (pinned revision) | Apache-2.0 (weights) | https://huggingface.co/Qwen/Qwen3-8B · https://github.com/QwenLM/Qwen3 | Apache-2.0; no revenue/user cap. Newer Qwen3.8 *Max* releases use a custom Qwen licence — do **not** float to `@latest`. 8.2B params, 32K native context. | **Yes — default** | Q4 quant ≈ 5–6 GB VRAM; CPU-only possible but slow. |
| LLM (low-spec fallback) | **Qwen3-4B** or **Qwen3-1.7B** quantised | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-4B | Same permissive terms. | Yes | 2–4 GB VRAM / CPU via llama.cpp. |
| LLM (alternate) | **DeepSeek-V3** class | MIT | https://github.com/deepseek-ai/DeepSeek-V3 | MIT; very large, cloud-GPU only. | Yes (optional) | 80 GB+ multi-GPU. |
| LLM (alternate) | **Mistral Small 3.1** | Apache-2.0 | https://github.com/mistralai/mistral-inference | Apache-2.0; upstream reference repo is archived — use a maintained runtime (vLLM/Ollama). | Yes (optional) | ~24 GB VRAM fp16. |
| LLM runtime | Ollama / vLLM / llama.cpp | MIT / Apache-2.0 / MIT | https://github.com/ollama/ollama · https://github.com/vllm-project/vllm · https://github.com/ggml-org/llama.cpp | Permissive. | Yes | CPU → multi-GPU. |
| Embeddings / dedupe | **BAAI/bge-m3** (or `bge-small-en-v1.5` on CPU) | MIT (code); verify card tag | https://huggingface.co/BAAI/bge-m3 · https://github.com/FlagOpen/FlagEmbedding | MIT code. 100+ languages, 8192 tokens, dense+sparse. Recheck the HF `license:` tag at download. | **Yes — default** | ~2 GB VRAM / CPU for small variant. |
| Vector store | sqlite-vec / Chroma / Qdrant | Apache-2.0 | https://github.com/asg017/sqlite-vec · https://github.com/chroma-core/chroma · https://github.com/qdrant/qdrant | Permissive. | Yes (sqlite-vec default) | CPU. |
| Image (artwork only) | **FLUX.1 [schnell]** (12B, 1–4 steps) | **Apache-2.0** | https://huggingface.co/black-forest-labs/FLUX.1-schnell · https://github.com/black-forest-labs/flux | Model card: "Released under the apache-2.0 licence, the model can be used for personal, scientific, and commercial purposes." Out-of-scope use clauses (disinformation, harm) align with our QA gate. HF weights are gated behind a free login — record the revision. | **Yes — default** | ~24 GB bf16, ~12–16 GB fp8; cloud burst on smaller cards. |
| Image (newer alternative) | **Qwen-Image** / **Z-Image Turbo** | Apache-2.0 | https://huggingface.co/Qwen/Qwen-Image · https://huggingface.co/Tongyi-MAI/Z-Image-Turbo | Apache-2.0 per 2026 comparisons; ~16 GB VRAM, ~1 s on H100. Re-verify card tag before pinning. | Yes (optional) | 16 GB+ VRAM. |
| Image (legacy fallback) | SDXL 1.0 | CreativeML Open RAIL++-M | https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0 | Commercial use allowed with use-based restrictions; not our first choice. | Yes (fallback) | 8–12 GB VRAM. |
| Image runner | `diffusers` | Apache-2.0 | https://github.com/huggingface/diffusers | Permissive. | Yes | — |
| Upscale | **Real-ESRGAN** (code) | BSD-3-Clause | https://github.com/xinntao/Real-ESRGAN | **Weights licence must be checked separately** before enabling 2160×3840 export. | Yes (after weights check) | 2–4 GB VRAM. |
| OCR QA | PaddleOCR / Tesseract | Apache-2.0 / Apache-2.0 | https://github.com/PaddlePaddle/PaddleOCR · https://github.com/tesseract-ocr/tesseract | Permissive. | Yes | CPU. |
| ASR / captions | **faster-whisper** (small/base on CPU) | MIT | https://github.com/SYSTRAN/faster-whisper | CTranslate2, 8-bit CPU quant. | **Yes — default** | CPU / 1–2 GB. |
| ASR / word timestamps | **WhisperX** | BSD-2-Clause | https://github.com/m-bain/whisperX | BSD-2-Clause. Optional pyannote diarisation weights are gated and unused. | Yes | <8 GB VRAM for large-v2, much less for small. |
| TTS (voiceover) | **Kokoro-82M v1.0** (`496dba11…`) | Apache-2.0 | https://huggingface.co/hexgrad/Kokoro-82M · https://github.com/hexgrad/kokoro | Apache-licensed weights, 54 stock voices / 8 languages, trained on permissive + attributed CC-BY audio. Model card publishes a SHA-256 — use it. | **Yes — default** | **CPU**, ~2 GB RAM. |
| TTS (alternate) | Chatterbox | MIT | https://github.com/resemble-ai/chatterbox | MIT; output watermarking / terms to confirm at ship time. Stock voices only. | Yes (optional) | 4–6 GB VRAM. |
| TTS (CPU fallback) | Piper (rhasspy) | MIT (archived repo) | https://github.com/rhasspy/piper | **Caution:** some 2026 comparisons report active forks under GPL-3.0. Verify fork + individual voice-model licences before use. | Conditional | CPU. |
| Video b-roll | **Wan2.1-T2V-1.3B** | Apache-2.0 | https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B · https://github.com/Wan-Video/Wan2.1 | Apache-2.0 code/weights family. 8.19 GB VRAM; ~4 min for a 5 s 480P clip on RTX 4090. Atmosphere only, never real people. | **Yes — default** | 8 GB+ VRAM / cloud burst. |
| Video b-roll (alternate) | LTX-Video / Wan2.2 5B | Apache-2.0 | https://github.com/Lightricks/LTX-Video · https://github.com/Wan-Video/Wan2.1 | Apache-2.0; verify each checkpoint's own card. | Yes (optional) | 8–24 GB VRAM. |
| Motion graphics | HyperFrames + ffmpeg | Apache-2.0 / LGPL-GPL (ffmpeg build) | https://github.com/heygen-com/hyperframes · https://ffmpeg.org/ | Ship an LGPL ffmpeg build; do not bundle a GPL build in a distributed image without review. | Yes | CPU + headless browser. |
| Studio presenters (Phase 2) | **MuseTalk v1.5** (candidate) | MIT code; weights declared commercially usable (CreativeML Open RAIL-M) | https://github.com/TMElyralab/MuseTalk | **Conditional.** Bundled sample media is non-commercial research only. Companion weights (sd-vae-ft-mse, whisper-tiny, DWPose, face-parse-bisent) each have their own licences — complete the audit before Phase 7. Presenters must be original fictional characters. | Not yet (Phase 7 gate) | ~4 GB VRAM fp16. |
| Studio presenters (Phase 2 alt) | LatentSync / LivePortrait | Apache-2.0 / verify | https://github.com/bytedance/LatentSync | Verify weights + training-data terms. No lookalikes of real people. | Not yet | 8–18 GB VRAM. |

## 🚩 Non-commercial / restricted — **excluded from the production path**

| Model | Licence / restriction | Why excluded | Source |
| --- | --- | --- | --- |
| FLUX.1 [dev], FLUX.2 [dev], FLUX.1-Fill/Kontext/Krea [dev] | FLUX [dev] Non-Commercial License (v1.1.1 / v2.0) | Commercial deployment requires a paid BFL licence. Every tutorial uses `[dev]` — our pipeline must not. | https://github.com/black-forest-labs/flux · https://localaimaster.com/blog/local-image-model-licenses-commercial-use |
| Coqui XTTS v2 | Coqui Public Model License 1.0 (non-commercial) | Also a voice-cloning pathway we do not want. | https://github.com/coqui-ai/TTS · https://localaimaster.com/blog/best-local-tts-models |
| F5-TTS | Code MIT / **weights CC-BY-NC** | Non-commercial weights. | https://localaimaster.com/blog/best-local-tts-models |
| Voxtral (Mistral) | CC BY-NC 4.0 | Commercial use needs a separate licence. | https://texttolab.com/blog/open-source-text-to-speech |
| Fish Speech / OpenAudio S1-mini, Breeze TTS 2 | CC-BY-NC-SA / research-only | Non-commercial. | https://localaimaster.com/blog/best-local-tts-models · https://www.cartesia.ai/learn/open-source-tts |
| MiniMax H3 (open weights) | Community licence excluding US/EU/UK/KR | Territory restrictions unsuitable for a Lagos-based but globally distributed TikTok account. | https://fuser.studio/articles/best-open-source-video-models |
| Wav2Lip (OSS release) | OSS version not commercially usable (LRS2-trained) | Excluded from Phase 7. | https://tomodahinata.com/en/blog/ai-lip-sync-talking-head-model-selection-guide-2026 |
| SadTalker (production use) | Code Apache-2.0 **with third-party exclusions**; face-reconstruction weights trained on the Basel Face Model (non-commercial research only) | Code licence does not cover weights/training data. Concept only. | https://github.com/OpenTalker/SadTalker · https://free.ai/video/talking-head/ |
| Any "clone this pundit's voice" model | Various | Policy: stock voices or the owner's own consenting voice only. Never clone real public figures, players, pundits or presenters. | Project rule (section 3) |

## Copyleft / non-permissive **code** kept at arm's length

| Component | Licence | How we use it | Constraint |
| --- | --- | --- | --- |
| SearXNG | AGPL-3.0 | Unmodified Docker service, JSON API only | No code copied/linked. Modifying it triggers AGPL network-use source obligations. |
| ComfyUI | GPL-3.0 | Optional standalone GPU service | No code copied/linked; `diffusers` is the production path. |
| Postiz | AGPL-3.0 | **Not used** | AGPL — only the content-calendar *concept* was studied. |
| Remotion | Custom company licence | **Not used** | HyperFrames (Apache-2.0) replaces it. |
| ffmpeg (GPL builds) | GPL-2.0+ | CLI subprocess | Ship an LGPL build; keep it as an external binary, not linked code. |
| REA (`rea-agents`) | MIT | Bootstrap/QA inspection tool only | Not part of the runtime pipeline; native decompiler backends stay disabled. |

## Selection rationale (quality → licence → hardware)

1. **LLM:** Qwen3-8B pinned under Apache-2.0 is the cleanest commercial licence with strong tool-calling/JSON behaviour and a small quantised footprint suitable for a cheap CPU box + optional GPU. Newer 2026 leaders (GLM/Kimi/DeepSeek-V4) are MIT or strong, but their sizes push them to cloud burst. We pin an exact revision rather than `@latest` because some later Qwen3.8 releases switched to a custom licence. Sources: [1](https://www.morphllm.com/best-open-source-llm), [2](https://huggingface.co/blog/daya-shankar/open-source-llms), [3](https://huggingface.co/Qwen/Qwen3-8B).
2. **Image:** FLUX.1 [schnell] is explicitly Apache-2.0 for commercial use and generates in 1–4 steps, which minimises GPU-hours per post. Qwen-Image / Z-Image Turbo are the Apache-2.0 upgrade path if text-free art quality needs a bump. `[dev]` variants are excluded. Source: [4](https://huggingface.co/black-forest-labs/FLUX.1-schnell).
3. **TTS:** Kokoro-82M v1.0 is Apache-2.0, CPU-capable, ships a published SHA-256, and its training data is permissive/attributed — the best fit for "research and packaging on cheap CPU". Sources: [5](https://huggingface.co/hexgrad/Kokoro-82M), [6](https://www.cartesia.ai/learn/open-source-tts).
4. **Video:** Wan2.1/Wan2.2 are Apache-2.0 with a 1.3B consumer-GPU checkpoint; we use them only for short, non-person b-roll. Source: [7](https://fuser.studio/articles/best-open-source-video-models), [8](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B).
5. **Avatar:** deferred to Phase 7 with a licence audit gate. MuseTalk (MIT code, commercially usable weights) is the leading candidate, but dependency licences must be checked first. Source: [9](https://tomodahinata.com/en/blog/ai-lip-sync-talking-head-model-selection-guide-2026).

> **Phase 2 update (2026-11-17):** `models.lock` now exists at the repo root, and
> `src/playbook/models_lock.py` enforces exact revisions, commercial-use licence
> tags and SHA-256 verification (`playbook models` reports the status). Downloads
> are **still disabled** and **no model weights have been downloaded** — every
> entry with an unknown revision/checksum is marked
> `pending_before_first_download` and cannot be used. Nothing in this file is a
> claim that a model has been installed or benchmarked on the owner's hardware.
