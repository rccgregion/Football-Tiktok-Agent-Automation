"""Every agent A-J has its own prompt and pydantic input/output schema."""
from __future__ import annotations

from pydantic import BaseModel

from playbook.agents import AGENT_SPECS, implemented_agents, load_prompt
from playbook.research.prompts import SYSTEM_PROMPT as RESEARCH_PROMPT
from playbook.verification.prompts import SYSTEM_PROMPT as VERIFICATION_PROMPT


def test_all_ten_agents_are_registered():
    assert len(AGENT_SPECS) == 10
    assert [spec.key for spec in AGENT_SPECS] == list("ABCDEFGHIJ")
    assert [spec.phase for spec in AGENT_SPECS] == [2, 2, 3, 3, 3, 4, 5, 6, 7, 8]


def test_every_agent_has_its_own_nontrivial_prompt():
    seen = set()
    for spec in AGENT_SPECS:
        assert spec.prompt_file not in seen
        seen.add(spec.prompt_file)
        assert len(spec.prompt) > 200
        assert "{corrections}" in spec.prompt
        assert "HARD RULE" in spec.prompt or "HARD RULES" in spec.prompt or "STATUS" in spec.prompt


def test_every_agent_has_pydantic_input_and_output_schemas():
    for spec in AGENT_SPECS:
        assert issubclass(spec.input_schema, BaseModel), spec.key
        assert issubclass(spec.output_schema, BaseModel), spec.key
        assert spec.input_schema.__name__ != spec.output_schema.__name__


def test_phase_two_agents_are_the_only_implemented_ones():
    assert [spec.key for spec in implemented_agents()] == ["A", "B"]
    assert all(spec.module for spec in implemented_agents())
    assert all(not spec.module for spec in AGENT_SPECS if not spec.implemented)


def test_prompt_files_are_the_single_source_of_truth():
    assert RESEARCH_PROMPT == load_prompt("a_research.md")
    assert VERIFICATION_PROMPT == load_prompt("b_verification.md")
    assert "HARD GATE" in VERIFICATION_PROMPT
    assert "NEVER state a football fact from model memory" in RESEARCH_PROMPT


def test_schema_chain_order():
    from playbook.agents.registry import SCHEMA_CHAIN

    assert [model.__name__ for model in SCHEMA_CHAIN] == [
        "Story", "FactSheet", "Copy", "VisualSpec", "Assets", "Package"
    ]


def test_downstream_agents_declare_ai_safety_rules():
    for key in ("D", "E", "F", "G", "H", "I", "J"):
        spec = next(spec for spec in AGENT_SPECS if spec.key == key)
        assert "AI" in spec.prompt or "ai_generated" in spec.prompt or "Fact Sheet" in spec.prompt


def test_no_agent_prompt_asks_an_image_model_to_render_text():
    for spec in AGENT_SPECS:
        if spec.key in ("D", "E"):
            assert "NEVER render text" in spec.prompt or "programmatically" in spec.prompt
