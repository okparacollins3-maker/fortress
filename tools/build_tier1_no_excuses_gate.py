#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
from pathlib import Path
import sys


def _find_repo_root() -> Path:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, cwd=Path(__file__).parent,
        )
        if r.returncode == 0:
            d = Path(r.stdout.strip())
            if not d.is_absolute():
                d = (Path(__file__).parent / d).resolve()
            return d.parent
    except Exception:
        pass
    return Path(__file__).resolve().parent.parent


ROOT = _find_repo_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_tier1_certification_checklist import build_rows as build_tier1_cert_rows


REVERSE_PATH = ROOT / "data" / "waves_reverse_engineering_map.json"
JSON_OUTPUT = ROOT / "reports" / "TIER1_NO_EXCUSES_GATE.json"
MD_OUTPUT = ROOT / "reports" / "TIER1_NO_EXCUSES_GATE.md"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build_rows() -> list[dict]:
    certification_rows = {row["plugin"]: row for row in build_tier1_cert_rows()}
    reverse_map = _load_json(REVERSE_PATH)
    reverse_rows = {row["plugin"]: row for row in reverse_map["plugins"]}

    rows: list[dict] = []
    for plugin in sorted(certification_rows):
        cert = certification_rows[plugin]
        reverse = reverse_rows[plugin]
        book_grounding_count = len(reverse["theory_grounding"]["book_grounding"])
        row = {
            "plugin": plugin,
            "host_kind": cert["host_kind"],
            "fusion_grade": reverse["fusion_grade"],
            "manual_source": reverse["manual_grounding"]["source_status"],
            "manual_trusted": cert["manual_trusted"],
            "research_ready": cert["research_ready"],
            "book_backed": book_grounding_count >= 2,
            "book_grounding_count": book_grounding_count,
            "inventory_controllable": cert["inventory_controllable"],
            "parameter_scan_success": cert["parameter_scan_success"],
            "control_map_match": cert["control_map_match"],
            "live_control_passed": cert["live_sweep_passed_conservative"],
            "next_action": reverse["reverse_engineering_status"]["next_action"],
        }
        blocker_reasons = [
            check_name
            for check_name in (
                "research_ready",
                "book_backed",
                "manual_trusted",
                "inventory_controllable",
                "parameter_scan_success",
                "control_map_match",
                "live_control_passed",
            )
            if not row[check_name]
        ]
        row["blocker_reasons"] = blocker_reasons
        row["no_excuses_ready"] = not blocker_reasons
        rows.append(row)
    return rows


def build_summary(rows: list[dict]) -> dict:
    checks = (
        "research_ready",
        "book_backed",
        "manual_trusted",
        "inventory_controllable",
        "parameter_scan_success",
        "control_map_match",
        "live_control_passed",
        "no_excuses_ready",
    )
    blocker_buckets: dict[str, list[str]] = {check: [] for check in checks[:-1]}
    for row in rows:
        for blocker in row["blocker_reasons"]:
            blocker_buckets[blocker].append(row["plugin"])

    return {
        "total_plugins": len(rows),
        "check_totals": {check: sum(1 for row in rows if row[check]) for check in checks},
        "blocker_buckets": blocker_buckets,
        "not_ready_plugins": [row["plugin"] for row in rows if not row["no_excuses_ready"]],
    }


def render_markdown(rows: list[dict], summary: dict) -> str:
    lines = [
        "# Tier-1 No-Excuses Gate",
        "",
        "This report is the hard gate for the tier-1 plugin set. A plugin passes only if it is research-ready, book-backed, trusted, controllable, scan-backed, map-matched, and live-control clean.",
        "",
        "## Summary",
        "",
        f"- Total tier-1 plugins: `{summary['total_plugins']}`",
        f"- Research ready: `{summary['check_totals']['research_ready']}/{summary['total_plugins']}`",
        f"- Book backed: `{summary['check_totals']['book_backed']}/{summary['total_plugins']}`",
        f"- Manual trusted: `{summary['check_totals']['manual_trusted']}/{summary['total_plugins']}`",
        f"- Inventory controllable: `{summary['check_totals']['inventory_controllable']}/{summary['total_plugins']}`",
        f"- Parameter scan success: `{summary['check_totals']['parameter_scan_success']}/{summary['total_plugins']}`",
        f"- Control map match: `{summary['check_totals']['control_map_match']}/{summary['total_plugins']}`",
        f"- Live control passed: `{summary['check_totals']['live_control_passed']}/{summary['total_plugins']}`",
        f"- No-excuses ready: `{summary['check_totals']['no_excuses_ready']}/{summary['total_plugins']}`",
        "",
        "## Checklist",
        "",
        "| Plugin | Research | Books | Trusted | Controllable | Param Scan | Control Match | Live Pass | Ready | Blockers |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {plugin} | {research_ready} | {book_backed} ({book_grounding_count}) | {manual_trusted} | {inventory_controllable} | {parameter_scan_success} | {control_map_match} | {live_control_passed} | {no_excuses_ready} | {blockers} |".format(
                plugin=row["plugin"],
                research_ready="yes" if row["research_ready"] else "no",
                book_backed="yes" if row["book_backed"] else "no",
                book_grounding_count=row["book_grounding_count"],
                manual_trusted="yes" if row["manual_trusted"] else "no",
                inventory_controllable="yes" if row["inventory_controllable"] else "no",
                parameter_scan_success="yes" if row["parameter_scan_success"] else "no",
                control_map_match="yes" if row["control_map_match"] else "no",
                live_control_passed="yes" if row["live_control_passed"] else "no",
                no_excuses_ready="yes" if row["no_excuses_ready"] else "no",
                blockers=", ".join(row["blocker_reasons"]) or "none",
            )
        )

    lines.extend(["", "## Blockers", ""])
    for blocker, plugins in summary["blocker_buckets"].items():
        if not plugins:
            continue
        lines.append(f"- `{blocker}`: {', '.join(f'`{name}`' for name in plugins)}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    rows = build_rows()
    summary = build_summary(rows)
    JSON_OUTPUT.write_text(json.dumps({"summary": summary, "plugins": rows}, indent=2), encoding="utf-8")
    MD_OUTPUT.write_text(render_markdown(rows, summary), encoding="utf-8")
    print(JSON_OUTPUT)
    print(MD_OUTPUT)


if __name__ == "__main__":
    main()
