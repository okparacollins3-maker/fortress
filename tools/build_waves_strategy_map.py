from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
EXPLICIT_MAP_PATH = ROOT / "data" / "waves_explicit_theory_map.json"
ROLE_CATALOG_PATH = ROOT / "data" / "mixing_strategy_roles.json"
MANUAL_INDEX_PATH = ROOT / "research" / "waves_manual_corpus_index.json"
OUTPUT_PATH = ROOT / "data" / "waves_strategy_map.json"

CORE_ROLES = ("surgeon", "character", "anchor", "space")
SUPPORT_ROLES = ("scope", "source")
ALL_ROLES = CORE_ROLES + SUPPORT_ROLES

CATEGORY_BASE_SCORES: dict[str, dict[str, int]] = {
    "Eq": {"surgeon": 9},
    "Dynamic Eq": {"surgeon": 10, "anchor": 2},
    "Utility": {"surgeon": 8},
    "Restoration": {"surgeon": 10},
    "Phase Alignment": {"surgeon": 8, "scope": 2},
    "Compressor": {"anchor": 9, "character": 2},
    "Dynamics": {"anchor": 8, "surgeon": 2},
    "Limiter": {"anchor": 8, "scope": 2},
    "Vocal Processor": {"anchor": 7, "surgeon": 3},
    "Bass Enhancement": {"anchor": 6, "character": 4},
    "Reverb": {"space": 10},
    "Delay": {"space": 9, "character": 2},
    "Stereo Imager": {"space": 8, "scope": 1},
    "Surround Or Multichannel": {"space": 9},
    "Immersive Processor": {"space": 9},
    "Saturation": {"character": 10, "anchor": 1},
    "Creative Fx": {"character": 8, "space": 3},
    "Amp Or Guitar Fx": {"character": 8, "source": 4},
    "Enhancer": {"character": 7, "anchor": 2, "space": 1},
    "Channel Strip": {"surgeon": 4, "anchor": 5, "character": 3},
    "Metering Or Mastering": {"scope": 9, "anchor": 1},
    "Metering": {"scope": 10},
    "Instrument": {"source": 10, "character": 3},
    "Generic Processor": {"surgeon": 2, "anchor": 2, "character": 2, "space": 1},
}

ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "surgeon": (
        "surgical",
        "masking",
        "cleanup",
        "correction",
        "notch",
        "repair",
        "restore",
        "phase",
        "align",
        "noise",
        "de-ess",
        "problem solving",
        "gate",
        "frequency problem",
        "clarity",
        "utility",
    ),
    "character": (
        "harmonic",
        "saturation",
        "tape",
        "tube",
        "vibe",
        "character",
        "warm",
        "aggressive",
        "color",
        "distortion",
        "attitude",
        "excitement",
        "analog",
        "grit",
    ),
    "anchor": (
        "leveling",
        "glue",
        "compression",
        "dynamics",
        "punch",
        "control",
        "ceiling",
        "loudness",
        "density",
        "stable",
        "bus",
        "limiter",
        "rider",
        "peak",
        "hold",
        "weight",
    ),
    "space": (
        "reverb",
        "delay",
        "depth",
        "stereo",
        "room",
        "chamber",
        "echo",
        "width",
        "spatial",
        "predelay",
        "tail",
        "imaging",
        "surround",
        "immersive",
        "panner",
        "back",
        "front to back",
    ),
    "scope": (
        "meter",
        "loudness",
        "monitor",
        "reference",
        "analysis",
        "translation",
        "phase meter",
    ),
    "source": (
        "instrument",
        "sampler",
        "synth",
        "guitar",
        "amp",
        "cab",
        "voicing",
        "electric piano",
        "bass instrument",
    ),
}

PLUGIN_OVERRIDES: dict[str, dict[str, Any]] = {
    "F6": {"primary": "surgeon", "secondary": ["anchor"]},
    "Q10": {"primary": "surgeon"},
    "REQ": {"primary": "surgeon", "secondary": ["anchor"]},
    "InPhase": {"primary": "surgeon", "support": ["scope"]},
    "CLA-2A": {"primary": "anchor", "secondary": ["character"]},
    "CLA-76": {"primary": "anchor", "secondary": ["character"]},
    "API-2500": {"primary": "anchor", "secondary": ["character"]},
    "RComp": {"primary": "anchor"},
    "MV2": {"primary": "anchor"},
    "RVox": {"primary": "anchor", "secondary": ["surgeon"]},
    "SSL EV2 Channel": {"primary": "anchor", "secondary": ["surgeon", "character"]},
    "Scheps Omni Channel": {"primary": "surgeon", "secondary": ["anchor", "character"]},
    "Abbey Road Saturator": {"primary": "character"},
    "J37": {"primary": "character", "secondary": ["anchor"]},
    "Vitamin": {"primary": "character", "secondary": ["anchor", "space"]},
    "H-Reverb": {"primary": "space", "secondary": ["character"]},
    "Abbey Road Chambers": {"primary": "space", "secondary": ["character"]},
    "H-Delay": {"primary": "space", "secondary": ["character"]},
    "S1": {"primary": "space", "support": ["scope"]},
    "WLM": {"primary": "scope"},
    "WLM Plus": {"primary": "scope"},
    "L2": {"primary": "anchor", "support": ["scope"]},
    "CODEX": {"primary": "source", "secondary": ["character"]},
    "CR8 Sampler": {"primary": "source"},
    "COSMOS": {"primary": "scope"},
}


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _flatten_text(entry: dict[str, Any]) -> str:
    parts: list[str] = [
        entry.get("plugin", ""),
        entry.get("category", ""),
        entry.get("subcategory", ""),
        entry.get("manufacturer_family", ""),
        entry.get("character", {}).get("primary", ""),
        entry.get("character", {}).get("harmonic_profile", ""),
        entry.get("character", {}).get("tonal_shift", ""),
        entry.get("decision_logic", {}).get("use_when", ""),
        entry.get("decision_logic", {}).get("dont_use_when", ""),
        " ".join(entry.get("owsinski_applications", {}).get("primary", [])),
        " ".join(entry.get("owsinski_applications", {}).get("secondary", [])),
    ]
    return " ".join(part for part in parts if part).lower()


def _score_entry(entry: dict[str, Any]) -> dict[str, int]:
    scores = {role: 0 for role in ALL_ROLES}
    category = entry.get("category", "")
    for role, value in CATEGORY_BASE_SCORES.get(category, {}).items():
        scores[role] += value

    text = _flatten_text(entry)
    for role, keywords in ROLE_KEYWORDS.items():
        for keyword in keywords:
            if keyword in text:
                scores[role] += 1

    applications = entry.get("owsinski_applications", {})
    primary_apps = applications.get("primary", [])
    secondary_apps = applications.get("secondary", [])
    if any(role in {"lead_vocal", "bass", "kick", "snare", "mix_bus", "drum_bus", "vocal_bus"} for role in primary_apps):
        scores["anchor"] += 1
    if any(role in {"fx_long", "fx_short", "pads", "backing_vocal", "adlib"} for role in primary_apps + secondary_apps):
        scores["space"] += 1

    return scores


def _apply_override(
    plugin: str,
    primary_role: str,
    secondary_roles: list[str],
    support_roles: list[str],
    scores: dict[str, int],
) -> tuple[str, list[str], list[str]]:
    override = PLUGIN_OVERRIDES.get(plugin)
    if not override:
        return primary_role, secondary_roles, support_roles

    primary_role = override.get("primary", primary_role)
    for role in override.get("secondary", []):
        if role != primary_role and role not in secondary_roles:
            secondary_roles.append(role)
    for role in override.get("support", []):
        if role != primary_role and role not in support_roles:
            support_roles.append(role)
    scores[primary_role] += 3
    return primary_role, secondary_roles, support_roles


def _clean_cues(text: str) -> list[str]:
    items = []
    for part in text.split(","):
        cue = part.strip().replace("  ", " ")
        if cue and cue not in items:
            items.append(cue)
    return items[:6]


def _build_plugin_entry(
    entry: dict[str, Any],
    manual_index: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    plugin = entry["plugin"]
    scores = _score_entry(entry)

    primary_role = max(
        ALL_ROLES,
        key=lambda role: (scores[role], role in CORE_ROLES, role),
    )
    secondary_roles = [
        role
        for role in CORE_ROLES
        if role != primary_role and scores[role] >= 4
    ]
    support_roles = [
        role
        for role in SUPPORT_ROLES
        if role != primary_role and scores[role] >= 4
    ]

    primary_role, secondary_roles, support_roles = _apply_override(
        plugin,
        primary_role,
        secondary_roles,
        support_roles,
        scores,
    )

    track_role_bias = []
    for role_entry in entry.get("track_roles", []):
        role = role_entry.get("role")
        if role and role not in track_role_bias:
            track_role_bias.append(role)

    decision_logic = entry.get("decision_logic", {})
    selection_cues = _clean_cues(decision_logic.get("use_when", ""))
    avoid_cues = _clean_cues(decision_logic.get("dont_use_when", ""))

    decision_tags = []
    for cue in selection_cues:
        tag = cue.replace(" ", "_").replace("-", "_")
        if tag not in decision_tags:
            decision_tags.append(tag)
    if entry.get("category"):
        decision_tags.append(entry["category"].lower().replace(" ", "_"))
    if entry.get("subcategory"):
        decision_tags.append(entry["subcategory"].lower().replace(" ", "_").replace("/", "_"))
    decision_tags = list(dict.fromkeys(decision_tags))[:10]

    manual = manual_index.get(plugin, {})
    research_completion = entry.get("research_completion", {})

    return {
        "plugin": plugin,
        "aliases": entry.get("aliases", []),
        "primary_strategy_role": primary_role,
        "secondary_strategy_roles": secondary_roles,
        "support_strategy_roles": support_roles,
        "strategy_scores": {role: scores[role] for role in ALL_ROLES},
        "decision_tags": decision_tags,
        "track_role_bias": track_role_bias,
        "selection_cues": selection_cues,
        "avoid_cues": avoid_cues,
        "manual_corpus_status": manual.get("status", "unknown"),
        "manual_text_available": bool(manual.get("text_path")),
        "manual_text_path": manual.get("text_path"),
        "manual_page_count": manual.get("page_count"),
        "validation_status": entry.get("validation_status"),
        "research_confidence": entry.get("research_confidence"),
        "research_complete": research_completion.get("complete", False),
        "verified_by_ear": entry.get("verified_by_ear", False),
        "evidence": {
            "category": entry.get("category"),
            "subcategory": entry.get("subcategory"),
            "character_primary": entry.get("character", {}).get("primary"),
            "use_when": decision_logic.get("use_when"),
            "dont_use_when": decision_logic.get("dont_use_when"),
            "manufacturer_family": entry.get("manufacturer_family"),
        },
    }


def build_strategy_map() -> dict[str, Any]:
    explicit = _load_json(EXPLICIT_MAP_PATH)
    role_catalog = _load_json(ROLE_CATALOG_PATH)
    manual_index = {
        entry["plugin"]: entry
        for entry in _load_json(MANUAL_INDEX_PATH)["plugins"]
    }

    plugins = [
        _build_plugin_entry(entry, manual_index)
        for entry in explicit["plugins"]
    ]
    plugins.sort(key=lambda item: item["plugin"].lower())

    primary_counter = Counter(entry["primary_strategy_role"] for entry in plugins)
    support_counter = Counter(
        role
        for entry in plugins
        for role in entry["support_strategy_roles"]
    )
    validation_counter = Counter(entry["validation_status"] for entry in plugins)
    manual_counter = Counter(entry["manual_corpus_status"] for entry in plugins)

    return {
        "version": 1,
        "description": "Supervision-layer strategy map derived from the explicit Waves theory map and local manual corpus index.",
        "source_artifacts": {
            "explicit_theory_map": str(EXPLICIT_MAP_PATH.relative_to(ROOT)),
            "manual_corpus_index": str(MANUAL_INDEX_PATH.relative_to(ROOT)),
            "strategy_role_catalog": str(ROLE_CATALOG_PATH.relative_to(ROOT)),
        },
        "summary": {
            "total_plugins": len(plugins),
            "primary_role_counts": dict(primary_counter),
            "support_role_counts": dict(support_counter),
            "validation_status_counts": dict(validation_counter),
            "manual_status_counts": dict(manual_counter),
            "plugins_with_manual_text": sum(1 for entry in plugins if entry["manual_text_available"]),
            "plugins_without_manual_text": sum(1 for entry in plugins if not entry["manual_text_available"]),
            "workflow_order": role_catalog["workflow_order"],
        },
        "plugins": plugins,
    }


def main() -> None:
    strategy_map = build_strategy_map()
    OUTPUT_PATH.write_text(
        json.dumps(strategy_map, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT_PATH}")
    print(json.dumps(strategy_map["summary"], indent=2))


if __name__ == "__main__":
    main()
