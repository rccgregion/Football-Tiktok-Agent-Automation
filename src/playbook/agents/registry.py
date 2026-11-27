"""Declarative registry of agents A-J.

Keeping the registry in one place makes it cheap to prove (in tests) that every
agent has its own prompt and pydantic input/output schema, and that the shared
schema chain is coherent — even before later phases are implemented.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Type

from pydantic import BaseModel

from ..models import (
    Assets,
    Copy,
    CopyInput,
    FactSheet,
    Package,
    QAReport,
    ResearchInput,
    ResearchOutput,
    Story,
    VerificationInput,
    VerificationOutput,
    VisualSpec,
)

PROMPTS_DIR = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class AgentSpec:
    key: str
    name: str
    phase: int
    prompt_file: str
    input_schema: Type[BaseModel]
    output_schema: Type[BaseModel]
    module: str | None = None
    implemented: bool = False

    @property
    def prompt(self) -> str:
        return load_prompt(self.prompt_file)


def load_prompt(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


AGENT_SPECS: tuple[AgentSpec, ...] = (
    AgentSpec("A", "Research", 2, "a_research.md",
              ResearchInput, ResearchOutput,
              "playbook.research.agent:ResearchAgent", True),
    AgentSpec("B", "Verification (hard gate)", 2, "b_verification.md",
              VerificationInput, VerificationOutput,
              "playbook.verification.agent:VerificationAgent", True),
    AgentSpec("C", "Copywriter", 3, "c_copywriter.md", CopyInput, Copy),
    AgentSpec("D", "Visual Director", 3, "d_visual_director.md", Copy, VisualSpec),
    AgentSpec("E", "Poster Renderer + OCR QA", 3, "e_poster_renderer_ocr.md", VisualSpec, Assets),
    AgentSpec("F", "Packager + QA gate", 4, "f_packager_qa.md", Assets, Package),
    AgentSpec("G", "Voiceover Video", 5, "g_voiceover_video.md", CopyInput, Assets),
    AgentSpec("H", "Orchestrator + Dashboard", 6, "h_orchestrator.md", ResearchInput, Package),
    AgentSpec("I", "Studio Presenters", 7, "i_studio_presenter.md", CopyInput, Assets),
    AgentSpec("J", "Analytics + Publishing", 8, "j_analytics_publishing.md", Package, QAReport),
)

# The chain the master build prompt requires. Story -> FactSheet -> Copy ->
# VisualSpec -> Assets -> Package. A/B outputs contain the first two links.
SCHEMA_CHAIN: tuple[Type[BaseModel], ...] = (
    Story, FactSheet, Copy, VisualSpec, Assets, Package,
)


def implemented_agents() -> tuple[AgentSpec, ...]:
    return tuple(spec for spec in AGENT_SPECS if spec.implemented)
