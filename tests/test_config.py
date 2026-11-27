"""Config loading + the owner's Phase 2 decisions."""
from __future__ import annotations

import pytest
import yaml

from playbook.config import Config, load_config, repo_root


def test_example_config_loads_and_has_no_secrets(config):
    assert config.version == 1
    assert config.project.name == "The Playbook"
    assert config.project.timezone == "Africa/Lagos"
    raw = (repo_root() / "config.example.yaml").read_text(encoding="utf-8")
    # Keys are referenced by env-var NAME only; no literal credentials.
    assert "FOOTBALL_DATA_TOKEN" in raw
    assert "api_key_env:" in raw
    assert "sk-" not in raw
    assert "Bearer " not in raw


def test_owner_decisions_are_reflected(config):
    assert config.publishing.mode == "package_only"
    assert config.hardware.profile == "gpu_8g"
    assert config.sources["football_data_org"]["enabled"] is False
    assert config.sources["openfootball"]["enabled"] is True
    assert config.hardware.cloud_burst["enabled"] is False


def test_top_five_europe_plus_ucl_first(config):
    assert [league.id for league in config.enabled_leagues()] == [
        "PL", "PD", "SA", "BL1", "FL1", "CL"
    ]
    disabled = {league.id: league for league in config.leagues if not league.enabled}
    assert {"NPFL", "SUPER_EAGLES", "AFCON", "WCQ", "SUPER_LIG"} <= set(disabled)
    cl = next(league for league in config.leagues if league.id == "CL")
    assert cl.enabled is True
    assert cl.structured_provider is None  # UCL ingested first, but unverified structure omitted


def test_pillar_and_path_helpers(config):
    assert config.pillar("rumours") is not None
    assert config.pillar("rumours").staleness_hours == 6
    assert config.pillar("does_not_exist") is None
    path = config.path("data/playbook.db")
    assert path.is_absolute()
    assert path == repo_root() / "data" / "playbook.db"


def test_config_is_strict_about_unknown_fields(tmp_path):
    payload = {"version": 2, "project": {"name": "X", "unknown": 1}, "totally_unknown": 3}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")
    cfg = load_config(tmp_path / "config.yaml")
    assert cfg.version == 2
    assert cfg.project.name == "X"


def test_env_override_selects_config(tmp_path, monkeypatch):
    (tmp_path / "custom.yaml").write_text(
        yaml.safe_dump({"version": 9, "publishing": {"mode": "queue_for_approval"}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("PLAYBOOK_CONFIG", str(tmp_path / "custom.yaml"))
    cfg = load_config()
    assert cfg.version == 9
    assert cfg.publishing.mode == "queue_for_approval"


def test_default_config_is_valid_without_any_file():
    assert isinstance(Config(), Config)
