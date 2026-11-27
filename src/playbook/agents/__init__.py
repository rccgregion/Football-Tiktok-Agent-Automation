"""Agent registry: A-J, their prompts and their pydantic input/output schemas.

Phase 2 implements A (Research) and B (Verification). C-J are declared here
with real prompts and real schemas so the shared schema chain
Story -> FactSheet -> Copy -> VisualSpec -> Assets -> Package is type-stable,
but their implementations are intentionally Phase 3-8 stubs.
"""
from __future__ import annotations

from .registry import AGENT_SPECS, AgentSpec, implemented_agents, load_prompt

__all__ = ["AGENT_SPECS", "AgentSpec", "implemented_agents", "load_prompt"]
