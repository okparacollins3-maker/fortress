from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_structural_harvest_covers_all_explicit_plugins() -> None:
    explicit = _load("data/waves_explicit_theory_map.json")
    plugins = explicit["plugins"]

    assert len(plugins) == 252
    for entry in plugins:
        assert entry.get("mixing_role"), f"{entry['plugin']} missing mixing_role"
        coordinate = entry.get("gibson_coordinate_map", {})
        assert isinstance(coordinate.get("x"), int), f"{entry['plugin']} missing x-coordinate"
        assert isinstance(coordinate.get("y"), int), f"{entry['plugin']} missing y-coordinate"
        assert isinstance(coordinate.get("z"), int), f"{entry['plugin']} missing z-coordinate"
        assert coordinate.get("z_label"), f"{entry['plugin']} missing z label"
        harvest = entry.get("research_harvest", {})
        assert harvest.get("mixing_role_confidence"), f"{entry['plugin']} missing harvest confidence"


def test_structural_harvest_matches_expected_known_plugins() -> None:
    explicit = _load("data/waves_explicit_theory_map.json")
    plugins = {entry["plugin"]: entry for entry in explicit["plugins"]}

    api_2500 = plugins["API-2500"]
    assert api_2500["mixing_role"] == "Foundation"
    assert api_2500["gibson_coordinate_map"]["z"] > 0

    api_550 = plugins["API-550"]
    assert api_550["gibson_coordinate_map"]["y"] > 0

    ar_plates = plugins["ARPlates"]
    assert ar_plates["mixing_role"] in {"Pad", "Fill"}
    assert ar_plates["gibson_coordinate_map"]["z"] < 0

    cla_76 = plugins["CLA-76"]
    assert cla_76["mixing_role"] in {"Lead", "Rhythm", "Foundation"}
    assert cla_76["control_axis_hints"]
