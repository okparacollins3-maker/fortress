from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load_json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_waves_theory_map_has_core_plugins_and_required_fields() -> None:
    data = _load_json("data/waves_theory_map.json")
    plugins = data["plugins"]
    assert len(plugins) >= 60
    names = {entry["plugin"] for entry in plugins}
    assert {
        "F6",
        "CLA-76",
        "CLA-2A",
        "API-2500",
        "H-Reverb",
        "Abbey Road Chambers",
        "Scheps Omni Channel",
        "RVox",
        "Q10",
        "RVerb",
        "Vocal Rider",
    }.issubset(names)

    cla_76 = next(entry for entry in plugins if entry["plugin"] == "CLA-76")
    assert cla_76["category"] == "compressor"
    assert cla_76["topology"] == "fet"
    assert "forwardness" in cla_76["mix_goals"]
    assert "safe_starting_moves" in cla_76
    assert "avoid_when" in cla_76

    rvox = next(entry for entry in plugins if entry["plugin"] == "RVox")
    assert "Renaissance Vox" in rvox["aliases"]


def test_mixing_roles_cover_anchor_and_low_end_roles() -> None:
    data = _load_json("data/mixing_roles.json")
    roles = {entry["role"]: entry for entry in data["roles"]}
    assert "lead_vocal" in roles
    assert "kick" in roles
    assert "bass" in roles
    assert "mix_bus" in roles
    assert roles["lead_vocal"]["anchor_priority"] > roles["pads"]["anchor_priority"]
    assert roles["kick"]["default_position"]["width"] == "mono"


def test_mixing_rules_cover_anchor_masking_and_loudness() -> None:
    data = _load_json("data/mixing_rules.json")
    rules = {entry["id"]: entry for entry in data["rules"]}
    assert "select_sonic_anchor_lead_vocal" in rules
    assert "kick_bass_low_end_masking" in rules
    assert "master_bus_loudness_guardrail" in rules
    assert rules["kick_bass_low_end_masking"]["priority"] > 90


def test_waves_mapping_backlog_covers_full_inventory_and_core_tiers() -> None:
    data = _load_json("data/waves_mapping_backlog.json")
    summary = data["summary"]
    assert summary["total_plugins"] == 259
    assert summary["mapped_core_plugins"] >= 60
    assert summary["tiers"]["tier_1_core_mapped"] >= 60
    assert summary["tiers"]["tier_3_instruments"] == 13
    assert summary["tiers"]["tier_6_skip_or_blocked"] == 7
    assert summary["coverage_sources"]["explicit_plugin_map"] >= 60


def test_waves_family_templates_cover_backlog_families() -> None:
    templates = _load_json("data/waves_family_templates.json")
    backlog = _load_json("data/waves_mapping_backlog.json")
    template_names = {entry["family"] for entry in templates["families"]}
    backlog_names = {entry["family"] for entry in backlog["plugins"]}
    assert backlog_names.issubset(template_names)
