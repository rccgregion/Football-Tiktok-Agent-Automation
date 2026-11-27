"""Command-line entry point for The Playbook (Phase 2).

Examples
--------
  python -m playbook demo
  python -m playbook run --offline --leagues PL
  python -m playbook report-error "You said Bukayo Saka plays for Chelsea"
  python -m playbook status
  python -m playbook doctor
  python -m playbook hardware
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .config import load_config, repo_root
from .db import Database
from .hardware import detect, estimate_gpu_hours
from .logging_config import get_logger
from .models import ResearchInput
from .models_lock import lock_status
from .pipeline import build_context, run_phase2
from .report_error import report_error
from .verification.corrections import CorrectionsStore, prompt_block
from .verification.signing import verify_fact_sheet

log = get_logger("playbook.cli")


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


def _default_paths(offline: bool) -> tuple[Path, Path]:
    """One runtime DB + one corrections memory for demo, run, report-error, status."""
    root = repo_root() / "data"
    return root / "playbook.db", root / "corrections_memory.json"


def cmd_demo(args: argparse.Namespace) -> int:
    default_db, default_corr = _default_paths(offline=True)
    db_path = Path(args.db) if args.db else default_db
    corr_path = Path(args.corrections) if args.corrections else default_corr
    ctx = build_context(offline=True, db_path=db_path, corrections_path=corr_path)
    # A demo starts from a clean run cache so it is reproducible. The permanent
    # corrections memory is a separate file and is NEVER reset.
    ctx.db.reset_volatile()
    result = run_phase2(ctx, ResearchInput(since_hours=168, max_items=50), force=True)
    r, v = result["research"], result["verification"]

    print("=" * 72)
    print("THE PLAYBOOK — PHASE 2 OFFLINE DEMO (synthetic data, NOT real football facts)")
    print("=" * 72)
    print(f"Corrections memory version   : {r.corrections_version} (permanent; survives demo resets)")
    print(f"Stories accepted by Research : {len(r.stories)}")
    print(f"Stories discarded            : {len(r.discarded)}")
    for rejection in r.discarded:
        print(f"  - [{rejection.reason_code}] {rejection.detail}")
    print(f"Signed Fact Sheets           : {len(v.fact_sheets)}")
    print(f"Stories rejected by hard gate: {len(v.rejected)}")
    for rejection in v.rejected:
        print(f"  - [{rejection.reason_code}] {rejection.detail}")
    print("-" * 72)
    for sheet in v.fact_sheets:
        story = ctx.db.get_story(sheet.story_id)
        print(f"FACT SHEET {sheet.fact_sheet_id}  ({story.headline if story else sheet.story_id})")
        print(f"  signature valid: {verify_fact_sheet(sheet)}  sources: {len(sheet.sources)}")
        for fact in sheet.verified_facts:
            print(f"  + [{fact.claim_type}] {fact.statement} -> {fact.value} "
                  f"({fact.independent_source_count} independent sources)")
        for omitted in sheet.omitted_claims:
            print(f"  - OMITTED: {omitted}")
        for rumour in sheet.rumours:
            print(f"  ~ {rumour}")
    print("-" * 72)
    print(f"Hardware: {ctx.hardware.profile} / GPU present: {ctx.hardware.gpu_present}")
    print(f"GPU estimate (3 voiceover posts/day): "
          f"{result['gpu_estimate_voiceover_3_posts']['low_gpu_hours']}-"
          f"{result['gpu_estimate_voiceover_3_posts']['high_gpu_hours']} GPU-h")
    print(f"Cost ledger: {result['costs']}")
    print(f"DB counts: {result['db_counts']}")
    print("=" * 72)
    print("No model weights downloaded. No API keys used. No football fact came from model memory.")

    report_path = Path(db_path).parent / "phase2_demo_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps({
            "research": r.model_dump(mode="json"),
            "verification": v.model_dump(mode="json"),
            "hardware": result["hardware"],
            "costs": result["costs"],
            "db_counts": result["db_counts"],
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Machine-readable report: {report_path}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    offline = not args.live
    db_path, corr_path = _default_paths(offline=offline)
    ctx = build_context(config_path=args.config, offline=offline,
                        db_path=db_path, corrections_path=corr_path)
    result = run_phase2(ctx, ResearchInput(
        leagues=args.leagues or [], since_hours=args.since_hours,
        max_items=args.max_items, dry_run=args.dry_run,
    ))
    if result.get("skipped"):
        print(f"Idempotent skip: {result['reason']}")
        return 0
    _print_json({
        "run_id": result["research"].run_id,
        "stories": [s.model_dump(mode="json") for s in result["research"].stories],
        "discarded": [d.model_dump(mode="json") for d in result["research"].discarded],
        "fact_sheets": [f.model_dump(mode="json") for f in result["verification"].fact_sheets],
        "rejected": [d.model_dump(mode="json") for d in result["verification"].rejected],
        "costs": result["costs"],
    })
    return 0


def cmd_report_error(args: argparse.Namespace) -> int:
    result = report_error(
        args.text,
        config_path=args.config,
        db_path=args.db,
        corrections_path=args.corrections,
        rerun=not args.no_rerun,
    )
    print(f"Correction recorded permanently: {result['correction_id']} (v{result['version']})")
    print(f"Affected entities: {', '.join(result['affected_entities']) or '(none detected)'}")
    print(f"Quarantined Fact Sheets: {len(result['quarantined_fact_sheets'])}")
    for item in result["rerun"]:
        print(f"  rerun [{item['action']}] {item.get('story_id', '')} "
              f"{item.get('reason_code', '')} {item.get('detail', '')}".rstrip())
    print("This correction is now injected into Research, Verification, Copy, Visual and QA prompts.")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db_path = Path(args.db) if args.db else cfg.path("data/playbook.db")
    db = Database(db_path)
    store = CorrectionsStore(args.corrections or cfg.verification.corrections_memory_path)
    memory = store.load()
    _print_json({
        "db_path": str(db_path),
        "counts": db.counts(),
        "costs": db.cost_summary(),
        "corrections_version": memory.version,
        "active_corrections": [c.model_dump(mode="json") for c in memory.active()],
        "publishing_mode": cfg.publishing.mode,
        "hardware_profile": cfg.hardware.profile,
    })
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    hw = detect(cfg.hardware.profile)
    checks: dict[str, Any] = {
        "python": sys.version.split()[0],
        "config_loaded": True,
        "hardware": hw.as_dict(),
        "fact_sheet_signing": cfg.verification.fact_sheet_signing,
        "publishing_mode": cfg.publishing.mode,
        "enabled_leagues": [league.id for league in cfg.enabled_leagues()],
        "api_keys_required": False,
        "model_weights_downloaded": False,
        "pytest_dev_dependency": True,
    }
    try:
        import pydantic  # noqa: F401
        import yaml  # noqa: F401
        import feedparser  # noqa: F401
        checks["core_dependencies"] = "ok"
    except ImportError as exc:
        checks["core_dependencies"] = f"MISSING: {exc.name}"
    try:
        import pytest  # noqa: F401
        checks["pytest"] = "ok"
    except ImportError:
        checks["pytest"] = "MISSING (pip install -e '.[dev]')"
    _print_json(checks)
    return 0


def cmd_hardware(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    hw = detect(cfg.hardware.profile)
    _print_json({
        "detected": hw.as_dict(),
        "estimates": {
            f"{mode}_{n}_posts": estimate_gpu_hours(n, mode)
            for mode in ("voiceover", "voiceover_broll", "studio")
            for n in (3, 6)
        },
    })
    return 0


def cmd_show_prompt(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    store = CorrectionsStore(args.corrections or cfg.verification.corrections_memory_path)
    print(prompt_block(store.load()))
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    _print_json(lock_status(args.lock))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="playbook", description="The Playbook — Phase 2 data layer")
    parser.add_argument("--config", help="path to config.yaml (defaults to config.example.yaml)")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="offline end-to-end demo with synthetic fixtures")
    demo.add_argument("--db", help="database path (defaults to data/playbook.db)")
    demo.add_argument("--corrections", help="corrections memory path")
    demo.set_defaults(func=cmd_demo)

    run = sub.add_parser("run", help="run Research + Verification")
    run.add_argument("--live", action="store_true", help="use live open-source providers (default: offline)")
    run.add_argument("--leagues", nargs="*", default=[], help="league ids to include")
    run.add_argument("--since-hours", type=int, default=48)
    run.add_argument("--max-items", type=int, default=50)
    run.add_argument("--dry-run", action="store_true")
    run.set_defaults(func=cmd_run)

    err = sub.add_parser("report-error", help='report_error "<what was wrong>"')
    err.add_argument("text", help="what was wrong, in plain language")
    err.add_argument("--db", help="database path")
    err.add_argument("--corrections", help="corrections memory path")
    err.add_argument("--no-rerun", action="store_true", help="record + quarantine only")
    err.set_defaults(func=cmd_report_error)

    status = sub.add_parser("status", help="database / corrections / cost status")
    status.add_argument("--db")
    status.add_argument("--corrections")
    status.set_defaults(func=cmd_status)

    sub.add_parser("doctor", help="dependency + config + hardware check").set_defaults(func=cmd_doctor)
    sub.add_parser("hardware", help="hardware detection + GPU-hour estimates").set_defaults(func=cmd_hardware)

    models = sub.add_parser("models", help="model lock: licences, pins, checksum status")
    models.add_argument("--lock", help="path to models.lock")
    models.set_defaults(func=cmd_models)

    prompt = sub.add_parser("show-prompt", help="print the injected corrections block")
    prompt.add_argument("--corrections")
    prompt.set_defaults(func=cmd_show_prompt)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
