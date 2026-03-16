#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path("/Users/dxxb/trap-machine/fortress")
EAR_RECORDS_PATH = ROOT / "data/waves_ear_verification_records.json"


def load_json(relative_path: str) -> dict:
    return json.loads((ROOT / relative_path).read_text())


def load_optional_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def score_width(text: str) -> tuple[str, float]:
    low = text.lower()
    if "broadens" in low or "widen" in low or "stereo image" in low or "side expansion" in low:
        return "expands", 0.8
    if "narrow" in low or "mono" in low:
        return "contracts", -0.4
    if "little to no deliberate width increase" in low:
        return "neutral", 0.0
    return "adaptive", 0.15


def score_height(*texts: str) -> tuple[str, float]:
    low = " ".join(texts).lower()
    if any(token in low for token in ("upper mids", "upper-mid", "presence", "air", "bright", "lift")):
        return "upper_lift", 0.7
    if any(token in low for token in ("dark", "darken", "damping", "roll-off", "roll off", "pushes material back")):
        return "darker_lower", -0.5
    if "minimal tonal bias" in low or "neutral" in low:
        return "neutral", 0.0
    if any(token in low for token in ("low-mid", "weight", "punch", "body")):
        return "mid_weight", 0.25
    return "adaptive", 0.1


def score_depth(z_axis: str, primary_role: str) -> tuple[str, float, str]:
    low = z_axis.lower()
    if "front" in low and "mid" not in low:
        return "foreground", 0.85, "foreground"
    if "front mid" in low or "front-mid" in low:
        return "front_mid", 0.4, "foreground"
    if "back" in low:
        return "background", -0.8, "background"
    if "side expansion" in low:
        return "lateral_only", 0.0, "neutral"
    if "neutral" in low:
        return "neutral", 0.0, "neutral"
    if "mid" in low or "middle" in low:
        return "midfield", 0.0, "neutral"
    if primary_role == "space":
        return "background", -0.6, "background"
    if primary_role in {"anchor", "character"}:
        return "foreground", 0.35, "foreground"
    return "adaptive", 0.0, "neutral"


def take_evidence(semantic: dict, limit: int = 3) -> list[dict]:
    evidence = semantic.get("evidence", {}).get("capabilities", [])
    return evidence[:limit]


def build_entry(
    explicit: dict,
    strategy: dict,
    semantic: dict | None,
    dossier: dict | None,
    ear_record: dict | None,
) -> dict:
    explicit_character = explicit.get("character", {})
    explicit_gibson = explicit.get("gibson_3d", {})
    explicit_freq = explicit.get("frequency_response", {})
    decision_logic = explicit.get("decision_logic", {})

    source_status = "missing"
    source_path = None
    confidence = explicit.get("research_confidence", "unknown")
    manual_ready = False
    manual_overview = ""
    processor_classes: list[str] = []
    control_domains: list[str] = []
    evidence = []

    if semantic:
        source_status = semantic.get("source_status", "missing")
        source_path = semantic.get("source_path")
        review = semantic.get("review_status", {})
        confidence = review.get("confidence", confidence)
        manual_ready = bool(review.get("manual_ready_for_autonomy"))
        manual_semantics = semantic.get("manual_semantics", {})
        manual_overview = manual_semantics.get("overview", "")
        processor_classes = list(manual_semantics.get("processor_classes", []))
        control_domains = list(manual_semantics.get("control_domains", []))
        evidence = take_evidence(semantic)

    verified_by_ear = bool(explicit.get("verified_by_ear", False))
    ear_validation_source = None
    last_validated = None
    if ear_record and ear_record.get("status") == "approved":
        verified_by_ear = True
        ear_validation_source = ear_record.get("validated_by", "tier1_agent")
        last_validated = ear_record.get("validation_date")
    if dossier:
        verified_by_ear = bool(dossier.get("ear_verified", False))
        ear_validation_source = dossier.get("validated_by")
        last_validated = dossier.get("validation_date")
        confidence = "high"
        manual_ready = True
        if dossier.get("gibson_3d"):
            explicit_gibson = dossier["gibson_3d"]
        if dossier.get("character"):
            explicit_character = dossier["character"]
        if dossier.get("frequency_response"):
            explicit_freq = dossier["frequency_response"]
        if dossier.get("decision_logic"):
            decision_logic = dossier["decision_logic"]

    x_label, x_score = score_width(explicit_gibson.get("width_impact", ""))
    y_label, y_score = score_height(
        explicit_gibson.get("height_shift", ""),
        explicit_character.get("tonal_shift", ""),
        explicit_freq.get("highs", ""),
    )
    z_label, z_score, foreground_background = score_depth(
        explicit_gibson.get("z_axis_natural", "adaptive"),
        strategy.get("primary_strategy_role", "other"),
    )

    primary_character = explicit_character.get("primary", "context dependent")
    primary_role = strategy.get("primary_strategy_role", "other")

    return {
        "plugin": explicit["plugin"],
        "aliases": list(explicit.get("aliases", [])),
        "priority_tier": explicit.get("priority_tier"),
        "host_kind": explicit.get("technical", {}).get("host_kind", "standard_fx"),
        "validation_status": explicit.get("validation_status"),
        "research_confidence": confidence,
        "sonic_identity": {
            "summary": f"{primary_character}; primary job: {primary_role}.",
            "manual_claim": manual_overview or primary_character,
            "primary_character": primary_character,
            "mix_job": primary_role,
        },
        "gibson_coordinate": {
            "x_axis": {
                "label": x_label,
                "score": x_score,
                "evidence": explicit_gibson.get("width_impact", ""),
            },
            "y_axis": {
                "label": y_label,
                "score": y_score,
                "evidence": explicit_gibson.get("height_shift", "") or explicit_character.get("tonal_shift", ""),
            },
            "z_axis": {
                "label": z_label,
                "score": z_score,
                "evidence": explicit_gibson.get("z_axis_natural", ""),
            },
            "foreground_background": foreground_background,
            "supervisory_bucket": f"{foreground_background}_{primary_role}",
        },
        "supervision_hints": {
            "primary_role": primary_role,
            "secondary_roles": list(strategy.get("secondary_strategy_roles", [])),
            "support_roles": list(strategy.get("support_strategy_roles", [])),
            "track_role_bias": list(strategy.get("track_role_bias", [])),
            "selection_cues": list(strategy.get("selection_cues", [])),
            "avoid_cues": list(strategy.get("avoid_cues", [])),
            "use_when": decision_logic.get("use_when", ""),
            "dont_use_when": decision_logic.get("dont_use_when", ""),
            "safe_starting_moves": list(explicit.get("safe_starting_moves", [])),
        },
        "manual_grounding": {
            "source_status": source_status,
            "source_path": source_path,
            "confidence": confidence,
            "manual_ready_for_autonomy": manual_ready,
            "processor_classes": processor_classes,
            "control_domains": control_domains,
            "overview": manual_overview,
            "evidence": evidence,
        },
        "ear_validation": {
            "required": True,
            "verified": verified_by_ear,
            "validation_source": ear_validation_source,
            "last_validated": last_validated,
            "listen_for": {
                "role_claim": primary_role,
                "depth_claim": foreground_background,
                "character_claim": primary_character,
            },
        },
    }


def main() -> None:
    explicit = load_json("data/waves_explicit_theory_map.json")
    strategy = load_json("data/waves_strategy_map.json")
    semantic = load_json("research/waves_manual_semantic_review.json")
    dossiers = load_json("data/waves_manual_validated_dossiers.json")
    ear_records = load_optional_json(EAR_RECORDS_PATH)

    strategy_lookup = {item["plugin"]: item for item in strategy["plugins"]}
    semantic_lookup = {item["plugin"]: item for item in semantic["plugins"]}
    dossier_lookup = {item["plugin"]: item for item in dossiers.get("plugins", [])}
    ear_record_lookup = {
        item["plugin"]: item
        for item in ear_records.get("plugins", [])
        if item.get("status") == "approved"
    }

    entries = []
    for plugin in explicit["plugins"]:
        entries.append(
            build_entry(
                plugin,
                strategy_lookup[plugin["plugin"]],
                semantic_lookup.get(plugin["plugin"]),
                dossier_lookup.get(plugin["plugin"]),
                ear_record_lookup.get(plugin["plugin"]),
            )
        )

    summary = {
        "plugins": len(entries),
        "tier_1_critical": sum(1 for item in entries if item["priority_tier"] == "tier_1_critical"),
        "manual_ready_for_autonomy": sum(1 for item in entries if item["manual_grounding"]["manual_ready_for_autonomy"]),
        "verified_by_ear": sum(1 for item in entries if item["ear_validation"]["verified"]),
        "foreground_tools": sum(1 for item in entries if item["gibson_coordinate"]["foreground_background"] == "foreground"),
        "background_tools": sum(1 for item in entries if item["gibson_coordinate"]["foreground_background"] == "background"),
        "neutral_tools": sum(1 for item in entries if item["gibson_coordinate"]["foreground_background"] == "neutral"),
    }

    payload = {
        "version": 1,
        "description": "Plugin DNA layer generated from explicit theory map, strategy map, and manual semantic review.",
        "source_artifacts": {
            "explicit_theory_map": str(ROOT / "data/waves_explicit_theory_map.json"),
            "strategy_map": str(ROOT / "data/waves_strategy_map.json"),
            "manual_semantic_review": str(ROOT / "research/waves_manual_semantic_review.json"),
            "manual_validated_dossiers": str(ROOT / "data/waves_manual_validated_dossiers.json"),
            "ear_verification_records": str(EAR_RECORDS_PATH),
        },
        "summary": summary,
        "plugins": entries,
    }

    output = ROOT / "data/waves_plugin_dna.json"
    output.write_text(json.dumps(payload, indent=2))
    print(output)


if __name__ == "__main__":
    main()
