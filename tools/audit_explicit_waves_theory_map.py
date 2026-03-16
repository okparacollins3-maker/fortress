from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATUS_PATH = ROOT / "runtime" / "waves" / "waves_all_plugins_status.json"
EXPLICIT_PATH = ROOT / "data" / "waves_explicit_theory_map.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def audit() -> dict:
    status = _load_json(STATUS_PATH)
    explicit = _load_json(EXPLICIT_PATH)

    real_inventory = {
        entry["plugin"]
        for entry in status["plugins"]
        if entry.get("controllable") is True
    }
    explicit_plugins = explicit["plugins"]
    explicit_names = {entry["plugin"] for entry in explicit_plugins}

    missing_from_explicit = sorted(real_inventory - explicit_names)
    not_in_inventory = sorted(explicit_names - real_inventory)
    missing_required_fields = sorted(
        entry["plugin"]
        for entry in explicit_plugins
        if not all(
            key in entry
            for key in (
                "plugin",
                "category",
                "subcategory",
                "manufacturer_family",
                "character",
                "gibson_3d",
                "frequency_response",
                "owsinski_applications",
                "decision_logic",
                "technical",
                "validation_status",
                "research_confidence",
            )
        )
    )
    curated_count = sum(1 for entry in explicit_plugins if entry["validation_status"] == "curated_seed")
    generated_count = sum(
        1 for entry in explicit_plugins if entry["validation_status"] == "generated_candidate"
    )
    checks = {
        "explicit_map_exists": EXPLICIT_PATH.exists(),
        "covers_all_real_plugins": not missing_from_explicit,
        "contains_only_real_plugins": not not_in_inventory,
        "all_entries_have_required_fields": not missing_required_fields,
        "explicit_entry_count_is_252": len(explicit_plugins) == len(real_inventory) == 252,
        "curated_seed_count_is_at_least_60": curated_count >= 60,
        "generated_candidate_count_matches_remaining_plugins": generated_count == len(real_inventory) - curated_count,
    }
    return {
        "passed": all(checks.values()),
        "summary": {
            "real_inventory_count": len(real_inventory),
            "explicit_entry_count": len(explicit_plugins),
            "curated_seed_count": curated_count,
            "generated_candidate_count": generated_count,
        },
        "checks": checks,
        "issues": {
            "missing_from_explicit": missing_from_explicit,
            "not_in_inventory": not_in_inventory,
            "missing_required_fields": missing_required_fields,
        },
    }


def main() -> int:
    report = audit()
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
