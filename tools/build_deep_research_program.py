from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPLICIT_PATH = ROOT / "data" / "waves_explicit_theory_map.json"
OUTPUT_PATH = ROOT / "research" / "waves_research_program.json"
TEMPLATE_PATH = ROOT / "research" / "THEORY_ENTRY_TEMPLATE.json"

SCHEDULE = [
    ("weekend_1_saturday_block_1", 20),
    ("weekend_1_saturday_block_2", 20),
    ("weekend_1_saturday_block_3", 20),
    ("weekend_1_saturday_block_4", 10),
    ("weekend_1_sunday_block_1", 20),
    ("weekend_1_sunday_block_2", 20),
    ("weekend_1_sunday_block_3", 20),
    ("weekend_1_sunday_block_4", 10),
    ("weeknight_monday", 20),
    ("weeknight_tuesday", 20),
    ("weeknight_wednesday", 20),
    ("weeknight_thursday", 20),
    ("weekend_2_friday", 20),
    ("weekend_2_saturday_finish", 12),
]


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    explicit = _load_json(EXPLICIT_PATH)
    template = _load_json(TEMPLATE_PATH)
    plugins = explicit["plugins"]

    tier_order = {"tier_1_critical": 0, "tier_2_important": 1, "tier_3_complete": 2}
    ordered = sorted(plugins, key=lambda entry: (tier_order[entry["priority_tier"]], entry["plugin"].lower()))

    schedule_blocks = []
    offset = 0
    for block_name, count in SCHEDULE:
        assigned = ordered[offset : offset + count]
        schedule_blocks.append(
            {
                "block": block_name,
                "plugin_count": len(assigned),
                "plugins": [entry["plugin"] for entry in assigned],
            }
        )
        offset += count

    payload = {
        "version": 1,
        "description": "Deep research execution program for explicit Waves theory entries.",
        "summary": {
            "total_plugins": len(ordered),
            "tier_1_critical": sum(1 for entry in ordered if entry["priority_tier"] == "tier_1_critical"),
            "tier_2_important": sum(1 for entry in ordered if entry["priority_tier"] == "tier_2_important"),
            "tier_3_complete": sum(1 for entry in ordered if entry["priority_tier"] == "tier_3_complete"),
            "scheduled_blocks": len(schedule_blocks),
            "template_fields": sorted(template.keys()),
        },
        "schedule": schedule_blocks,
        "plugins": [
            {
                "plugin": entry["plugin"],
                "priority_tier": entry["priority_tier"],
                "validation_status": entry["validation_status"],
                "estimated_minutes": 7 if entry["priority_tier"] == "tier_1_critical" else 5,
                "research_completion": entry["research_completion"],
            }
            for entry in ordered
        ],
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    print(json.dumps(payload["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
