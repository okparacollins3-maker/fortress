#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SEMANTIC_REVIEW_PATH = REPO_ROOT / "research/waves_manual_semantic_review.json"
MANUAL_DOSSIERS_PATH = REPO_ROOT / "data/waves_manual_validated_dossiers.json"
PROMOTION_RECORDS_PATH = REPO_ROOT / "data/waves_manual_promotion_records.json"
OUTPUT_PATH = REPO_ROOT / "data/waves_manual_brain_trusted.json"


def _load_manual_dossiers() -> dict[str, dict]:
    dossiers = json.loads(MANUAL_DOSSIERS_PATH.read_text())["plugins"]
    return {entry["plugin"]: entry for entry in dossiers}


def _load_manual_promotions() -> dict[str, dict]:
    if not PROMOTION_RECORDS_PATH.exists():
        return {}
    promotions = json.loads(PROMOTION_RECORDS_PATH.read_text()).get("plugins", [])
    approved = [entry for entry in promotions if entry.get("status") == "approved"]
    return {entry["plugin"]: entry for entry in approved}


def _manual_dossier_to_brain_entry(dossier: dict, review_lookup: dict[str, dict]) -> dict:
    base = review_lookup.get(dossier["plugin"], {})
    return {
        "plugin": dossier["plugin"],
        "source_status": "manual_validated_dossier",
        "source_path": str(MANUAL_DOSSIERS_PATH),
        "review_status": {
            "semantic_review_generated": True,
            "human_line_by_line_reviewed": True,
            "confidence": "high",
            "manual_ready_for_autonomy": True,
            "confidence_reasons": [
                "Curated manual validation dossier overrides generic semantic-review trust.",
                f"Validated by: {dossier['validated_by']}",
                f"Confidence score: {dossier['confidence_score']}"
            ],
            "trust_level": dossier["trust_level"],
            "confidence_score": dossier["confidence_score"],
            "validation_date": dossier["validation_date"],
            "validated_by": dossier["validated_by"]
        },
        "text_metrics": base.get("text_metrics", {}),
        "manual_structure": base.get("manual_structure", {}),
        "manual_semantics": {
            "overview": dossier["decision_logic"]["use_when"],
            "processor_classes": [dossier["category"], dossier["subcategory"]],
            "core_capabilities": [
                "compression",
                "transient shaping",
                "saturation"
            ],
            "control_domains": [
                "Attack",
                "Release",
                "Ratio",
                "Mix",
                "Trim"
            ],
            "component_variants": ["Bluey", "Blacky"],
            "routing_and_host_notes": [
                "Use on mono/stereo insert tracks as a foreground dynamics processor.",
                "Parallel compression use case is explicitly validated."
            ]
        },
        "project_context": {
            **base.get("project_context", {}),
            "manual_dossier_override": True
        },
        "evidence": {
            **base.get("evidence", {}),
            "manual_dossier": dossier
        },
        "gaps": []
    }


def _manual_promotion_to_brain_entry(promotion: dict, review_lookup: dict[str, dict]) -> dict:
    base = review_lookup[promotion["plugin"]]
    review = base.get("review_status", {})
    promoted_reasons = list(review.get("confidence_reasons", []))
    promoted_reasons.append(promotion["reason"])
    return {
        "plugin": promotion["plugin"],
        "source_status": "manual_text_promotion_record",
        "source_path": base.get("source_path"),
        "review_status": {
            "semantic_review_generated": True,
            "human_line_by_line_reviewed": False,
            "confidence": "high",
            "manual_ready_for_autonomy": True,
            "confidence_reasons": promoted_reasons,
            "trust_level": promotion.get("trust_level", "HIGH"),
            "promotion_date": promotion.get("promotion_date"),
            "promoted_by": promotion.get("promoted_by", "tier1_agent"),
            "promotion_criteria": promotion.get("criteria", {}),
        },
        "text_metrics": base.get("text_metrics", {}),
        "manual_structure": base.get("manual_structure", {}),
        "manual_semantics": base.get("manual_semantics", {}),
        "project_context": {
            **base.get("project_context", {}),
            "manual_promotion_override": True,
        },
        "evidence": {
            **base.get("evidence", {}),
            "promotion_record": promotion,
        },
        "gaps": [],
    }


def main() -> None:
    review = json.loads(SEMANTIC_REVIEW_PATH.read_text())
    review_lookup = {plugin["plugin"]: plugin for plugin in review["plugins"]}
    manual_dossiers = _load_manual_dossiers()
    manual_promotions = _load_manual_promotions()
    trusted = [
        plugin
        for plugin in review["plugins"]
        if plugin["review_status"]["confidence"] == "high"
        and plugin["source_status"] == "manual_text"
        and not plugin["gaps"]
    ]
    trusted_lookup = {plugin["plugin"]: plugin for plugin in trusted}
    for plugin_name, dossier in manual_dossiers.items():
        trusted_lookup[plugin_name] = _manual_dossier_to_brain_entry(dossier, review_lookup)
    for plugin_name, promotion in manual_promotions.items():
        trusted_lookup[plugin_name] = _manual_promotion_to_brain_entry(promotion, review_lookup)

    trusted_plugins = sorted(trusted_lookup.values(), key=lambda item: item["plugin"])
    payload = {
        "version": 1,
        "description": "High-confidence manual-backed Waves knowledge approved for autonomous brain usage.",
        "source_review": str(SEMANTIC_REVIEW_PATH),
        "manual_dossiers": str(MANUAL_DOSSIERS_PATH),
        "manual_promotions": str(PROMOTION_RECORDS_PATH),
        "summary": {
            "trusted_plugins": len(trusted_plugins),
            "semantic_review_high_confidence": len(trusted),
            "manual_validated_overrides": len(manual_dossiers),
            "manual_promotion_overrides": len(manual_promotions),
            "excluded_plugins": len(review["plugins"]) - len(trusted_plugins),
        },
        "plugins": trusted_plugins,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2))
    print(json.dumps(payload["summary"], indent=2))
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
