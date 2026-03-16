#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import date
from pathlib import Path


BASE = Path("/Users/dxxb/trap-machine/fortress")
TRACKER_PATH = BASE / "research/daily_plugin_validation_tracker.json"
PLAN_PATH = BASE / "research/daily_plugin_validation_plan.json"
TRUSTED_PATH = BASE / "data/waves_manual_brain_trusted.json"
SEMANTIC_SUMMARY_PATH = BASE / "research/waves_manual_semantic_review_summary.md"
OUTPUT_PATH = BASE / "reports/NOW_NEXT_BLOCKED.md"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def parse_semantic_summary(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("- Runtime plugins:"):
            result["runtime_plugins"] = line.split("`")[1]
        elif line.startswith("- Semantic reviews generated:"):
            result["semantic_reviews"] = line.split("`")[1]
        elif line.startswith("- `high`:"):
            result["high"] = line.split("`")[3]
        elif line.startswith("- `medium`:"):
            result["medium"] = line.split("`")[3]
        elif line.startswith("- `low`:"):
            result["low"] = line.split("`")[3]
    return result


def build_markdown() -> str:
    tracker = load_json(TRACKER_PATH)
    plan = load_json(PLAN_PATH)
    trusted = load_json(TRUSTED_PATH)
    semantic = parse_semantic_summary(SEMANTIC_SUMMARY_PATH)

    next_entry = next(
        (item for item in plan.get("plugins", []) if item.get("plugin") == tracker.get("next_plugin")),
        None,
    )
    failed_entry = next(
        (item for item in plan.get("plugins", []) if item.get("status") == "load_failed"),
        None,
    )

    lines = [
        "# FORTRESS Daily Anchor",
        "",
        f"Updated: `{date.today().isoformat()}`",
        "",
        "## Now",
        "",
        f"- Daily validation progress: `{tracker['completed_plugins']}/{tracker['total_plugins']}`",
        f"- Today completed: `{tracker['today_label']}`",
        f"- Trusted manual-backed brain records: `{trusted['summary']['trusted_plugins']}/{semantic.get('runtime_plugins', '252')}`",
        f"- Manual semantic review confidence: `high {semantic.get('high', '?')}` / `medium {semantic.get('medium', '?')}` / `low {semantic.get('low', '?')}`",
        "- Supervision layer is built and ready to feed the decision engine.",
        "",
        "## Next",
        "",
        f"- Next validation target: `{tracker['next_plugin']}`",
        "- Fix the loader path for the next validation target so the daily routine can keep moving.",
        "- After the loader is stable, continue daily dossier validation and promote reviewed plugins into the trusted brain.",
        "- Then build the Week 2 decision engine on top of `MixState + StrategyLayer + SupervisionLayer`.",
        "",
        "## Blocked",
        "",
    ]

    if failed_entry:
        lines.extend(
            [
                f"- Current routine blocker: `{failed_entry['plugin']}` is in state `{failed_entry['status']}`.",
                "- Known live failure mode: insert/menu opening is not reliable enough for the daily routine on that plugin.",
            ]
        )
    else:
        lines.append("- No current load-failed plugin is recorded in the daily plan.")

    lines.extend(
        [
            "- Instruments, surround/multichannel, and immersive host paths are not fully swept yet.",
            "- Spherix/immersive control still depends on a true immersive host path in Logic.",
            "",
            "## Facts",
            "",
            f"- Real runtime Waves plugin inventory: `{semantic.get('runtime_plugins', '252')}`",
            f"- Semantic review records generated: `{semantic.get('semantic_reviews', '252')}`",
            "- Manual corpus ingestion is done; trust promotion is the remaining judgment work.",
            "- Standard FX control foundation exists; the remaining work is reliability on non-standard host paths and higher-level decision logic.",
            "",
            "## Command",
            "",
            "```bash",
            "cd ~/trap-machine/fortress",
            "python3.11 tools/build_daily_anchor.py",
            "```",
            "",
        ]
    )

    if next_entry:
        lines.extend(
            [
                "## Next Plugin Snapshot",
                "",
                f"- Plugin: `{next_entry['plugin']}`",
                f"- Host kind: `{next_entry['host_kind']}`",
                f"- Category: `{next_entry['category']}`",
                f"- Strategy role: `{next_entry['strategy_primary_role']}`",
                f"- Current plan status: `{next_entry['status']}`",
                "",
            ]
        )

    return "\n".join(lines)


def main() -> None:
    OUTPUT_PATH.write_text(build_markdown())
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
