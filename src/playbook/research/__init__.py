"""Agent A — Research."""
from .agent import ResearchAgent, recommend_pillar, virality_score
from .prompts import SYSTEM_PROMPT as RESEARCH_SYSTEM_PROMPT

__all__ = ["ResearchAgent", "recommend_pillar", "virality_score", "RESEARCH_SYSTEM_PROMPT"]
