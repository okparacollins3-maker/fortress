from __future__ import annotations

import json
from pathlib import Path


ROOT = Path("/Users/dxxb/trap-machine/fortress")
CHECKLIST_PATH = ROOT / "reports" / "WAVES_DEEP_RESEARCH_CHECKLIST.json"
TRUSTED_PATH = ROOT / "data" / "waves_manual_brain_trusted.json"
STATUS_PATH = ROOT / "runtime" / "waves" / "waves_all_plugins_status.json"
PARAMS_PATH = ROOT / "data" / "waves_parameters.json"
CONTROL_PATH = ROOT / "data" / "waves_control_map.json"
JSON_OUT = ROOT / "reports" / "TIER1_FULL_SCAN_REVIEW.json"
MD_OUT = ROOT / "reports" / "TIER1_FULL_SCAN_REVIEW.md"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def _plugin_row_map(plugins: list[dict]) -> dict[str, dict]:
    return {row["plugin"]: row for row in plugins}


def _build_review() -> dict:
    checklist = _load_json(CHECKLIST_PATH)
    trusted = _load_json(TRUSTED_PATH)
    status = _load_json(STATUS_PATH)
    params = _load_json(PARAMS_PATH)
    control = _load_json(CONTROL_PATH)

    tier1_rows = [row for row in checklist["plugins"] if row["priority_tier"] == "tier_1_critical"]
    trusted_rows = _plugin_row_map(trusted["plugins"])
    status_rows = _plugin_row_map(status["plugins"])
    param_rows = params["plugins"]
    control_rows = control

    rows: list[dict] = []
    for row in tier1_rows:
        name = row["plugin"]
        trusted_row = trusted_rows.get(name)
        status_row = status_rows.get(name, {})
        param_row = param_rows.get(name, {})
        control_row = control_rows.get(name, {})

        rows.append(
            {
                "plugin": name,
                "host_kind": row["host_kind"],
                "source": row["source"],
                "research": {
                    "profile_written": row["profile_written"],
                    "manual_reviewed": row["manual_reviewed"],
                    "gibson_3d_reviewed": row["gibson_3d_reviewed"],
                    "owsinski_cross_checked": row["owsinski_cross_checked"],
                    "minimum_sources_met": row["minimum_sources_met"],
                    "ear_verified": row["ear_verified"],
                    "complete": row["complete"],
                },
                "trust": {
                    "manual_trusted": trusted_row is not None,
                    "source_status": trusted_row.get("source_status") if trusted_row else None,
                    "review_status": trusted_row.get("review_status") if trusted_row else None,
                },
                "control": {
                    "installed": status_row.get("installed"),
                    "inventory_controllable": status_row.get("controllable"),
                    "runtime_component": status_row.get("component"),
                    "sample_parameter": status_row.get("parameter"),
                    "status_error": status_row.get("error"),
                    "parameter_scan_status": param_row.get("scan_status"),
                    "parameter_count": param_row.get("param_count"),
                    "control_map_params": control_row.get("total_params"),
                    "parameter_count_matches_control_map": (
                        param_row.get("param_count") == control_row.get("total_params")
                        if param_row and control_row
                        else False
                    ),
                },
            }
        )

    rows.sort(key=lambda item: item["plugin"].lower())

    trusted_missing = [row["plugin"] for row in rows if not row["trust"]["manual_trusted"]]

    summary = {
        "total_tier1_plugins": len(rows),
        "research_gate_ready": sum(
            1
            for row in rows
            if row["research"]["manual_reviewed"]
            and row["research"]["gibson_3d_reviewed"]
            and row["research"]["owsinski_cross_checked"]
            and row["research"]["minimum_sources_met"]
        ),
        "manual_trusted": sum(1 for row in rows if row["trust"]["manual_trusted"]),
        "ear_verified": sum(1 for row in rows if row["research"]["ear_verified"]),
        "complete": sum(1 for row in rows if row["research"]["complete"]),
        "installed": sum(1 for row in rows if row["control"]["installed"] is True),
        "inventory_controllable": sum(1 for row in rows if row["control"]["inventory_controllable"] is True),
        "parameter_scan_success": sum(1 for row in rows if row["control"]["parameter_scan_status"] == "success"),
        "control_map_match": sum(1 for row in rows if row["control"]["parameter_count_matches_control_map"]),
        "manual_trust_gap_plugins": trusted_missing,
    }

    meanings = {
        "profile_written": "A plugin entry exists with an explicit theory profile.",
        "manual_reviewed": "Manual language has been reviewed and attached to the plugin entry.",
        "gibson_3d_reviewed": "The plugin has a reviewed spatial interpretation rather than a raw template guess.",
        "owsinski_cross_checked": "A mixing-role/use-case cross-check has been attached. This is contextual support, not plugin-specific book proof.",
        "minimum_sources_met": "At least two authoritative sources are attached to the entry.",
        "manual_trusted": "The plugin is present in the trusted-manual brain dataset and is allowed for manual-backed autonomous reasoning.",
        "ear_verified": "The plugin behavior has been heard in Logic against a real signal and confirmed against the written theory.",
        "complete": "All required gates are satisfied, including ear verification.",
        "inventory_controllable": "The runtime inventory says the plugin is installed and has a controllable component/parameter path.",
        "parameter_scan_success": "The plugin's parameter scan succeeded.",
        "control_map_match": "The control map parameter count matches the parameter-scan count, which means the registry and scan agree structurally.",
    }

    possible_now = [
        "Research-backed strategy and plugin selection across all 50 Tier-1 plugins.",
        "Manual/Gibson/Owsinski/source-gate reasoning across all 50 Tier-1 plugins.",
        "Installed + inventory-controllable Tier-1 coverage across all 50 plugins.",
        "Successful parameter scans and control-map matches across all 50 Tier-1 plugins.",
        "Trusted-manual autonomous reasoning for 44 of the 50 Tier-1 plugins.",
        "Full completion status for CLA-76 only.",
    ]

    not_honest_to_claim_yet = [
        "Human-grade complete validation for all 50 Tier-1 plugins.",
        "Ear-verified sonic truth for 49 of the 50 Tier-1 plugins.",
        "That every Tier-1 plugin has been live-opened, parameter-moved, and re-verified in the current Logic session.",
        "That every Tier-1 plugin is safe for blind autonomous execution without review.",
        "That the Tier-1 set is finished end to end; it is only research-gate complete, not truth-loop complete.",
    ]

    interpretation = {
        "possible_now_meaning": (
            "The brain can reason about all Tier-1 plugins with much higher discipline than before, "
            "and the control layer has parameter/control metadata for all of them. This is enough for "
            "selection, planning, and structured supervised execution."
        ),
        "not_possible_yet_meaning": (
            "The truth loop is still thin. Until ear verification and live control certification are done, "
            "most Tier-1 plugins are still review-first in practice even if their written research is strong."
        ),
    }

    return {
        "scope": "tier_1_critical",
        "generated_on": "2026-03-15",
        "summary": summary,
        "meanings": meanings,
        "possible_now": possible_now,
        "not_honest_to_claim_yet": not_honest_to_claim_yet,
        "interpretation": interpretation,
        "plugins": rows,
    }


def _build_markdown(review: dict) -> str:
    summary = review["summary"]
    lines = [
        "# Tier-1 Full Scan Review",
        "",
        f"Generated: {review['generated_on']}",
        "",
        "## Executive State",
        "",
        f"- Tier-1 plugins: `{summary['total_tier1_plugins']}`",
        f"- Research-gate ready: `{summary['research_gate_ready']}/{summary['total_tier1_plugins']}`",
        f"- Trusted-manual brain coverage: `{summary['manual_trusted']}/{summary['total_tier1_plugins']}`",
        f"- Ear verified: `{summary['ear_verified']}/{summary['total_tier1_plugins']}`",
        f"- Complete: `{summary['complete']}/{summary['total_tier1_plugins']}`",
        f"- Installed: `{summary['installed']}/{summary['total_tier1_plugins']}`",
        f"- Inventory controllable: `{summary['inventory_controllable']}/{summary['total_tier1_plugins']}`",
        f"- Parameter scan success: `{summary['parameter_scan_success']}/{summary['total_tier1_plugins']}`",
        f"- Control-map match: `{summary['control_map_match']}/{summary['total_tier1_plugins']}`",
        "",
        "## What Is Possible Now",
        "",
    ]
    lines.extend([f"- {item}" for item in review["possible_now"]])
    lines.extend(
        [
            "",
            "## What Is Not Honest To Claim Yet",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in review["not_honest_to_claim_yet"]])
    lines.extend(
        [
            "",
            "## What The Statuses Mean",
            "",
        ]
    )
    for key, meaning in review["meanings"].items():
        lines.append(f"- `{key}`: {meaning}")

    lines.extend(
        [
            "",
            "## Trust Gap",
            "",
            "These Tier-1 plugins are research-gate ready but not yet present in the trusted-manual brain set:",
            "",
        ]
    )
    lines.extend([f"- `{name}`" for name in summary["manual_trust_gap_plugins"]])

    lines.extend(
        [
            "",
            "## Plugin Matrix",
            "",
            "| Plugin | Source | Research | Trusted | Ear | Complete | Installed | Controllable | Param Scan | Control Map Match |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in review["plugins"]:
        research = "yes" if (
            row["research"]["manual_reviewed"]
            and row["research"]["gibson_3d_reviewed"]
            and row["research"]["owsinski_cross_checked"]
            and row["research"]["minimum_sources_met"]
        ) else "no"
        lines.append(
            f"| {row['plugin']} | {row['source']} | {research} | "
            f"{'yes' if row['trust']['manual_trusted'] else 'no'} | "
            f"{'yes' if row['research']['ear_verified'] else 'no'} | "
            f"{'yes' if row['research']['complete'] else 'no'} | "
            f"{'yes' if row['control']['installed'] else 'no'} | "
            f"{'yes' if row['control']['inventory_controllable'] else 'no'} | "
            f"{row['control']['parameter_scan_status'] or 'missing'} | "
            f"{'yes' if row['control']['parameter_count_matches_control_map'] else 'no'} |"
        )

    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            f"- {review['interpretation']['possible_now_meaning']}",
            f"- {review['interpretation']['not_possible_yet_meaning']}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    review = _build_review()
    JSON_OUT.write_text(json.dumps(review, indent=2) + "\n")
    MD_OUT.write_text(_build_markdown(review) + "\n")
    print(JSON_OUT)
    print(MD_OUT)


if __name__ == "__main__":
    main()
