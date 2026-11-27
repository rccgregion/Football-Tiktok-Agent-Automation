"""Research Agent: freshness, dedupe, caps, corrections injection, idempotency."""
from __future__ import annotations

from conftest import NOW

from playbook.models import ResearchInput
from playbook.pipeline import build_context, run_phase2
from playbook.research.agent import recommend_pillar, virality_score


def ctx(tmp_path, now=NOW):
    return build_context(
        offline=True,
        db_path=tmp_path / "playbook.db",
        corrections_path=tmp_path / "corrections.json",
        now=now,
    )


def test_offline_research_produces_stories_and_discards_stale(tmp_path, config):
    context = ctx(tmp_path)
    out = context.research.run(ResearchInput(now=NOW, since_hours=168, max_items=50))
    assert len(out.stories) >= 5
    assert any(r.reason_code == "stale" for r in out.discarded)
    assert all(not story.is_stale(NOW) for story in out.stories)
    assert all(story.sources for story in out.stories)
    assert all(story.recommended_pillar in {p.id for p in config.pillars}
               for story in out.stories)


def test_pillar_keywords_match_config_pillars(config):
    ids = {p.id for p in config.pillars}
    for headline in ("Official: club confirmed a transfer", "Reports say a link",
                     "Tactical formation analysis", "Premier League table points"):
        assert recommend_pillar(headline) in ids


def test_virality_score_responds_to_trust_and_keywords():
    class Item:
        headline = "Official record breaking Champions League final"
        summary = ""

    class Low:
        headline = "A quiet friendly"
        summary = ""

    assert virality_score(Item(), 0.95) > virality_score(Low(), 0.2)


def test_duplicate_headlines_are_discarded(tmp_path):
    context = ctx(tmp_path)
    out = context.research.run(ResearchInput(now=NOW, since_hours=168))
    headlines = [s.headline.casefold() for s in out.stories]
    assert len(headlines) == len(set(headlines))


def test_recent_duplicate_check_uses_sqlite(tmp_path):
    context = ctx(tmp_path)
    first = context.research.run(ResearchInput(now=NOW, since_hours=168))
    second = context.research.run(ResearchInput(now=NOW, since_hours=168))
    assert any(r.reason_code == "duplicate_recent" for r in second.discarded)
    assert len(first.stories) > len(second.stories)


def test_league_cap_is_enforced(tmp_path):
    context = ctx(tmp_path)
    context.config.caps.max_per_league_per_day = 2
    out = context.research.run(ResearchInput(now=NOW, since_hours=168))
    assert len(out.stories) == 2
    assert any(r.reason_code == "league_cap" for r in out.discarded)


def test_corrections_are_injected_into_research_prompt(tmp_path):
    context = ctx(tmp_path)
    assert "CORRECTIONS MEMORY: empty" in context.research.system_prompt
    context.corrections.add("We wrongly said Bukayo Saka plays for Chelsea",
                            affected_entities=["Bukayo Saka"])
    prompt = context.research.system_prompt
    assert "CORRECTIONS MEMORY (authoritative, permanent" in prompt
    assert "Bukayo Saka plays for Chelsea" in prompt


def test_research_correction_guard_requires_official_source(tmp_path):
    context = ctx(tmp_path)
    context.corrections.add("We wrongly said Bukayo Saka plays for Chelsea",
                            affected_entities=["Bukayo Saka"])
    out = context.research.run(ResearchInput(now=NOW, since_hours=168))
    assert any(r.reason_code == "correction_guard" for r in out.discarded)
    # The OFFICIAL story about Saka is still allowed (authoritative source).
    assert any("Bukayo Saka" in s.headline for s in out.stories)


def test_run_phase2_is_idempotent_and_resumable(tmp_path):
    context = ctx(tmp_path)
    first = run_phase2(context, ResearchInput(now=NOW, since_hours=168))
    assert first["skipped"] is False
    assert first["verification"].fact_sheets
    second = run_phase2(context, ResearchInput(now=NOW, since_hours=168))
    assert second["skipped"] is True
    forced = run_phase2(context, ResearchInput(now=NOW, since_hours=168), force=True)
    assert forced["skipped"] is False


def test_run_phase2_records_costs_and_hardware(tmp_path):
    context = ctx(tmp_path)
    result = run_phase2(context, ResearchInput(now=NOW, since_hours=168))
    assert result["costs"]["items_retrieved_item"] > 0
    assert result["costs"]["gpu_hours_gpu_h"] == 0.0
    assert result["hardware"]["profile"] == "gpu_8g"
    assert result["gpu_estimate_voiceover_3_posts"]["low_gpu_hours"] > 0


def test_since_hours_filters_old_items(tmp_path):
    # With a 1-hour window, only the freshest fixture item is a candidate.
    context = ctx(tmp_path)
    out = context.research.run(ResearchInput(now=NOW, since_hours=1))
    assert all((NOW - s.published_at).total_seconds() <= 3600 for s in out.stories)
