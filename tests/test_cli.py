"""CLI smoke tests (all runtime state in tmp_path)."""
from __future__ import annotations

import json

from playbook.cli import build_parser, main


def test_parser_requires_a_command():
    parser = build_parser()
    args = parser.parse_args(["demo"])
    assert args.command == "demo"


def test_doctor_and_hardware(capsys):
    assert main(["doctor"]) == 0
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["api_keys_required"] is False
    assert payload["model_weights_downloaded"] is False
    assert payload["publishing_mode"] == "package_only"
    assert payload["core_dependencies"] == "ok"
    assert payload["enabled_leagues"] == ["PL", "PD", "SA", "BL1", "FL1", "CL"]

    assert main(["hardware"]) == 0
    out2 = json.loads(capsys.readouterr().out)
    assert "voiceover_3_posts" in out2["estimates"]
    assert out2["estimates"]["studio_6_posts"]["high_gpu_hours"] > 0


def test_show_prompt_is_empty_without_corrections(tmp_path, capsys):
    assert main(["show-prompt", "--corrections", str(tmp_path / "c.json")]) == 0
    assert "CORRECTIONS MEMORY: empty" in capsys.readouterr().out


def test_demo_then_report_error_loop(tmp_path, capsys):
    db = tmp_path / "playbook.db"
    corrections = tmp_path / "corrections.json"
    assert main(["demo", "--db", str(db), "--corrections", str(corrections)]) == 0
    out = capsys.readouterr().out
    assert "THE PLAYBOOK — PHASE 2 OFFLINE DEMO" in out
    assert "stale_club_error" in out
    assert "signature valid: True" in out
    assert "RUMOUR (unconfirmed)" in out
    assert "No model weights downloaded" in out

    assert main(["report-error", "We wrongly said Bukayo Saka plays for Chelsea",
                 "--db", str(db), "--corrections", str(corrections),
                 "--no-rerun"]) == 0
    err_out = capsys.readouterr().out
    assert "Correction recorded permanently" in err_out
    assert "Quarantined Fact Sheets:" in err_out

    assert main(["status", "--db", str(db), "--corrections", str(corrections)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["corrections_version"] == 1
    assert status["counts"]["quarantine"] >= 1
    assert status["publishing_mode"] == "package_only"


def test_demo_report_is_machine_readable(tmp_path, capsys):
    db = tmp_path / "playbook.db"
    assert main(["demo", "--db", str(db), "--corrections", str(tmp_path / "c.json")]) == 0
    capsys.readouterr()
    report = json.loads((tmp_path / "phase2_demo_report.json").read_text(encoding="utf-8"))
    assert report["research"]["stories"]
    assert report["verification"]["fact_sheets"]
    assert report["hardware"]["profile"] == "gpu_8g"
