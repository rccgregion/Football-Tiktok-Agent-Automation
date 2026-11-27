"""Hardware abstraction + GPU-hour estimates.

Phase 2 is CPU-only: no model weights, no GPU calls. This module detects what
is available and reports documented estimates so later phases can decide
between local 8 GB VRAM and a (Phase 3) cloud-GPU burst. Cloud provider choice
is deliberately NOT implemented yet — the owner deferred it to Phase 3.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any

# Estimates from docs/HARDWARE.md. Ranges in GPU-hours per finished post.
GPU_HOURS_PER_POST: dict[str, tuple[float, float]] = {
    "voiceover": (0.04, 0.11),
    "broll": (0.17, 0.36),
    "studio_presenter": (0.30, 0.60),
}
POSTS_PER_DAY = (3, 6)


@dataclass
class HardwareInfo:
    cpu_count: int
    memory_bytes: int
    gpu_present: bool
    vram_bytes: int | None
    gpu_name: str | None
    nvidia_smi: bool
    python_version: str
    platform: str
    profile: str
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "cpu_count": self.cpu_count,
            "memory_gib": round(self.memory_bytes / (1024**3), 2) if self.memory_bytes else None,
            "gpu_present": self.gpu_present,
            "vram_gib": round(self.vram_bytes / (1024**3), 2) if self.vram_bytes else None,
            "gpu_name": self.gpu_name,
            "nvidia_smi": self.nvidia_smi,
            "python_version": self.python_version,
            "platform": self.platform,
            "profile": self.profile,
            "notes": self.notes,
        }


def _memory_bytes() -> int:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return 0


def _nvidia_vram() -> tuple[int | None, str | None]:
    if not shutil.which("nvidia-smi"):
        return None, None
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total,name", "--format=csv,noheader,nounits"],
            text=True, timeout=10,
        ).strip().splitlines()[0]
        mb, name = [part.strip() for part in out.split(",", 1)]
        return int(float(mb)) * 1024 * 1024, name
    except (subprocess.SubprocessError, ValueError, IndexError, OSError):
        return None, None


def recommended_profile(vram_bytes: int | None) -> str:
    if vram_bytes is None:
        return "cpu_dev"
    gib = vram_bytes / (1024**3)
    if gib < 8:
        return "cpu_dev"
    if gib < 16:
        return "gpu_8g"
    if gib < 24:
        return "gpu_16g"
    return "gpu_24g_plus"


def detect(configured_profile: str = "auto") -> HardwareInfo:
    vram, gpu_name = _nvidia_vram()
    has_smi = shutil.which("nvidia-smi") is not None
    auto = recommended_profile(vram)
    profile = auto if configured_profile == "auto" else configured_profile
    notes: list[str] = []
    if not has_smi:
        notes.append("nvidia-smi not found; assuming CPU-only (no model weights downloaded in Phase 2)")
    if profile.startswith("gpu_") and vram is None:
        notes.append("configured GPU profile but no GPU detected — later GPU stages will refuse to run")
    if profile == "gpu_8g":
        notes.append("8 GB VRAM: FLUX.1-schnell / Wan2.1-T2V-1.3B are viable; larger models need Phase 3 burst")
    if profile == "cloud_burst":
        notes.append("cloud burst provider is deferred to Phase 3; not implemented")
    return HardwareInfo(
        cpu_count=os.cpu_count() or 1,
        memory_bytes=_memory_bytes(),
        gpu_present=vram is not None,
        vram_bytes=vram,
        gpu_name=gpu_name,
        nvidia_smi=has_smi,
        python_version=platform.python_version(),
        platform=platform.platform(),
        profile=profile,
        notes=notes,
    )


def estimate_gpu_hours(posts_per_day: int, mode: str = "voiceover") -> dict[str, float]:
    """Documented range for a day's batch. `mode` accumulates all enabled stages."""
    if posts_per_day < 1:
        raise ValueError("posts_per_day must be >= 1")
    stages = {
        "voiceover": ["voiceover"],
        "voiceover_broll": ["voiceover", "broll"],
        "studio": ["voiceover", "broll", "studio_presenter"],
    }
    if mode not in stages:
        raise ValueError(f"unknown mode {mode!r}; choose from {sorted(stages)}")
    low = sum(GPU_HOURS_PER_POST[stage][0] for stage in stages[mode]) * posts_per_day
    high = sum(GPU_HOURS_PER_POST[stage][1] for stage in stages[mode]) * posts_per_day
    return {
        "posts_per_day": posts_per_day,
        "mode": mode,
        "low_gpu_hours": round(low, 3),
        "high_gpu_hours": round(high, 3),
        "per_post_low": round(low / posts_per_day, 3),
        "per_post_high": round(high / posts_per_day, 3),
    }
