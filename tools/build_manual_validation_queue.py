#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SEMANTIC_REVIEW_PATH = REPO_ROOT / "research/waves_manual_semantic_review.json"
EXPLICIT_MAP_PATH = REPO_ROOT / "data/waves_explicit_theory_map.json"
MANUAL_DOSSIERS_PATH = REPO_ROOT / "data/waves_manual_validated_dossiers.json"
OUTPUT_JSON = REPO_ROOT / "research/waves_manual_validation_queue.json"
OUTPUT_MD = REPO_ROOT / "research/waves_manual_validation_queue.md"

PRIORITY_WEIGHT = {
    "tier_1_critical": 0,
    "tier_2_important": 1,
    "tier_3_complete": 2,
}
CONFIDENCE_WEIGHT = {
    "low": 0,
    "medium": 1,
    "high": 2,
}


def score_item(item: dict, explicit_lookup: dict[str, dict]) -> tuple[int, int, int, str]:
    explicit = explicit_lookup.get(item["plugin"], {})
    tier = explicit.get("priority_tier", "tier_3_complete")
    gap_count = len(item.get("gaps", []))
    control_count = item.get("control_count", 0)
    return (
        PRIORITY_WEIGHT.get(tier, 3),
        CONFIDENCE_WEIGHT.get(item["confidence"], 3),
        gap_count if gap_count else (0 if control_count else 1),
        item["plugin"],
    )


def build_markdown(queue: list[dict]) -> str:
    lines = [
        "# Waves Manual Validation Queue",
        "",
        "Plugins not approved for autonomous brain usage yet.",
        "",
    ]
    for item in queue:
        lines.append(f"## {item['plugin']}")
        lines.append("")
        lines.append(f"- Priority tier: `{item['priority_tier']}`")
        lines.append(f"- Confidence: `{item['confidence']}`")
        lines.append(f"- Source status: `{item['source_status']}`")
        lines.append(f"- Capabilities: `{', '.join(item['capabilities']) or 'none'}`")
        lines.append(f"- Gaps: `{'; '.join(item['gaps']) or 'none'}`")
        for reason in item["confidence_reasons"]:
            lines.append(f"- Reason: {reason}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    review = json.loads(SEMANTIC_REVIEW_PATH.read_text())
    explicit = json.loads(EXPLICIT_MAP_PATH.read_text())
    manual_dossiers = {
        entry["plugin"] for entry in json.loads(MANUAL_DOSSIERS_PATH.read_text())["plugins"]
    }
    explicit_lookup = {entry["plugin"]: entry for entry in explicit["plugins"]}

    queue = []
    for plugin in review["plugins"]:
        if plugin["plugin"] in manual_dossiers:
            continue
        if plugin["review_status"]["manual_ready_for_autonomy"]:
            continue
        explicit_entry = explicit_lookup.get(plugin["plugin"], {})
        queue.append(
            {
                "plugin": plugin["plugin"],
                "priority_tier": explicit_entry.get("priority_tier", "unknown"),
                "confidence": plugin["review_status"]["confidence"],
                "source_status": plugin["source_status"],
                "capabilities": plugin["manual_semantics"].get("core_capabilities", []),
                "control_count": len(plugin["manual_semantics"].get("control_domains", [])),
                "gaps": plugin.get("gaps", []),
                "confidence_reasons": plugin["review_status"].get("confidence_reasons", []),
            }
        )

    queue.sort(key=lambda item: score_item(item, explicit_lookup))

    payload = {
        "version": 1,
        "description": "Plugins requiring manual validation before autonomous use.",
        "summary": {
            "queue_count": len(queue),
            "tier_1_critical": sum(1 for item in queue if item["priority_tier"] == "tier_1_critical"),
            "tier_2_important": sum(1 for item in queue if item["priority_tier"] == "tier_2_important"),
            "tier_3_complete": sum(1 for item in queue if item["priority_tier"] == "tier_3_complete"),
        },
        "plugins": queue,
    }
    OUTPUT_JSON.write_text(json.dumps(payload, indent=2))
    OUTPUT_MD.write_text(build_markdown(queue))
    print(json.dumps(payload["summary"], indent=2))
    print(f"wrote {OUTPUT_JSON}")
    print(f"wrote {OUTPUT_MD}")


if __name__ == "__main__":
    main()
