from __future__ import annotations

import json
from pathlib import Path

from src.mix.strategy_layer import StrategyLayer


ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_strategy_map_covers_all_real_runtime_plugins() -> None:
    strategy = _load("data/waves_strategy_map.json")
    explicit = _load("data/waves_explicit_theory_map.json")

    strategy_names = {entry["plugin"] for entry in strategy["plugins"]}
    explicit_names = {entry["plugin"] for entry in explicit["plugins"]}

    assert len(strategy_names) == 252
    assert strategy_names == explicit_names


def test_strategy_map_assigns_expected_roles_to_core_plugins() -> None:
    strategy = _load("data/waves_strategy_map.json")
    profiles = {entry["plugin"]: entry for entry in strategy["plugins"]}

    assert profiles["F6"]["primary_strategy_role"] == "surgeon"
    assert profiles["CLA-76"]["primary_strategy_role"] == "anchor"
    assert profiles["Abbey Road Saturator"]["primary_strategy_role"] == "character"
    assert profiles["H-Reverb"]["primary_strategy_role"] == "space"
    assert profiles["WLM"]["primary_strategy_role"] == "scope"
    assert profiles["CODEX"]["primary_strategy_role"] == "source"


def test_strategy_layer_recommends_plugins_by_role_and_track_bias() -> None:
    layer = StrategyLayer(ROOT)

    vocal_anchors = {profile.plugin for profile in layer.plugins_for_role("anchor", track_role="lead_vocal", limit=10)}
    assert {"CLA-2A", "RVox"} & vocal_anchors

    bass_surgeons = {profile.plugin for profile in layer.plugins_for_role("surgeon", track_role="bass", limit=10)}
    assert "F6" in bass_surgeons

    vocal_space = {profile.plugin for profile in layer.plugins_for_role("space", track_role="lead_vocal", limit=10)}
    assert {"H-Reverb", "Abbey Road Chambers"} & vocal_space


def test_strategy_layer_recommend_for_goal_uses_tags() -> None:
    layer = StrategyLayer(ROOT)
    picks = layer.recommend_for_goal(
        "character",
        track_role="drum_bus",
        desired_tags=("harmonic_glue", "tape"),
        limit=5,
    )
    names = {profile.plugin for profile in picks}
    assert "J37" in names
