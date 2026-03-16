from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_explicit_waves_map_covers_real_runtime_plugins() -> None:
    explicit = _load("data/waves_explicit_theory_map.json")
    status = _load("runtime/waves/waves_all_plugins_status.json")

    real_inventory = {
        entry["plugin"]
        for entry in status["plugins"]
        if entry.get("controllable") is True
    }
    explicit_plugins = explicit["plugins"]
    explicit_names = {entry["plugin"] for entry in explicit_plugins}

    assert len(real_inventory) == 252
    assert len(explicit_plugins) == 252
    assert explicit_names == real_inventory


def test_explicit_waves_map_has_curated_and_generated_entries() -> None:
    explicit = _load("data/waves_explicit_theory_map.json")
    statuses = {}
    for entry in explicit["plugins"]:
        statuses[entry["validation_status"]] = statuses.get(entry["validation_status"], 0) + 1
        assert "character" in entry
        assert "gibson_3d" in entry
        assert "frequency_response" in entry
        assert "owsinski_applications" in entry
        assert "decision_logic" in entry
        assert "technical" in entry

    assert statuses["curated_seed"] >= 60
    assert statuses["generated_candidate"] == 252 - statuses["curated_seed"]
