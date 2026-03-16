from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
THEORY_PATH = ROOT / "data" / "waves_theory_map.json"
ROLE_PATH = ROOT / "data" / "mixing_roles.json"
RULE_PATH = ROOT / "data" / "mixing_rules.json"
TEMPLATE_PATH = ROOT / "data" / "waves_family_templates.json"
BACKLOG_PATH = ROOT / "data" / "waves_mapping_backlog.json"
STATUS_PATH = ROOT / "runtime" / "waves" / "waves_all_plugins_status.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def audit() -> dict:
    theory = _load_json(THEORY_PATH)
    roles = _load_json(ROLE_PATH)
    rules = _load_json(RULE_PATH)
    templates = _load_json(TEMPLATE_PATH)
    backlog = _load_json(BACKLOG_PATH)
    status = _load_json(STATUS_PATH)

    inventory_names = {entry["plugin"] for entry in status["plugins"]}
    theory_names = {entry["plugin"] for entry in theory["plugins"]}
    template_names = {entry["family"] for entry in templates["families"]}
    backlog_entries = backlog["plugins"]

    missing_theory_inventory = sorted(name for name in theory_names if name not in inventory_names)
    backlog_inventory = {entry["plugin"] for entry in backlog_entries}
    missing_from_backlog = sorted(inventory_names - backlog_inventory)
    uncovered = sorted(
        entry["plugin"]
        for entry in backlog_entries
        if entry["coverage_source"] not in {
            "explicit_plugin_map",
            "family_template",
            "intentional_exclusion",
        }
    )
    missing_template_family = sorted(
        entry["plugin"]
        for entry in backlog_entries
        if entry["coverage_source"] == "family_template"
        and entry["family"] not in template_names
    )

    checks = {
        "core_files_present": all(
            path.exists()
            for path in (
                THEORY_PATH,
                ROLE_PATH,
                RULE_PATH,
                TEMPLATE_PATH,
                BACKLOG_PATH,
            )
        ),
        "explicit_theory_entries_match_inventory": not missing_theory_inventory,
        "inventory_backlog_complete": not missing_from_backlog,
        "every_plugin_has_week1_coverage_state": not uncovered,
        "all_template_assignments_have_real_template": not missing_template_family,
        "explicit_plugin_map_depth_meets_week1_target": len(theory["plugins"]) >= 60,
        "role_model_present": len(roles["roles"]) >= 10,
        "rule_model_present": len(rules["rules"]) >= 8,
    }

    passed = all(checks.values())
    return {
        "passed": passed,
        "summary": {
            "inventory_total": len(inventory_names),
            "explicit_plugin_maps": len(theory["plugins"]),
            "family_templates": len(templates["families"]),
            "backlog_total": len(backlog_entries),
            "coverage_sources": backlog["summary"]["coverage_sources"],
            "host_kinds": backlog["summary"]["host_kinds"],
            "tiers": backlog["summary"]["tiers"],
        },
        "checks": checks,
        "issues": {
            "missing_theory_inventory": missing_theory_inventory,
            "missing_from_backlog": missing_from_backlog,
            "uncovered_plugins": uncovered,
            "missing_template_family": missing_template_family,
        },
    }


def main() -> int:
    report = audit()
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
