from __future__ import annotations

import json
from pathlib import Path

from src.mix.waves_reverse_engineering import build_reverse_engineering_map, build_reverse_engineering_report


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_reverse_engineering_builder_covers_runtime_plugins() -> None:
    payload = build_reverse_engineering_map(ROOT)

    assert payload["summary"]["total_plugins"] == 252
    assert payload["summary"]["plugins_with_runtime_status"] == 252
    assert payload["summary"]["plugins_with_parameter_scan_success"] == 252
    assert payload["summary"]["plugins_with_control_map"] == 252
    assert payload["summary"]["plugins_with_manual_semantics"] == 252
    assert payload["summary"]["plugins_with_book_grounding"] == 252


def test_reverse_engineering_artifact_matches_builder_summary() -> None:
    built = build_reverse_engineering_map(ROOT)
    stored = _load("data/waves_reverse_engineering_map.json")

    assert stored["summary"] == built["summary"]
    assert len(stored["plugins"]) == len(built["plugins"]) == 252


def test_reverse_engineering_known_plugins_have_expected_evidence() -> None:
    payload = _load("data/waves_reverse_engineering_map.json")
    plugins = {entry["plugin"]: entry for entry in payload["plugins"]}

    cla_76 = plugins["CLA-76"]
    assert cla_76["fusion_grade"] == "ear_verified"
    assert cla_76["trusted_override"]["trust_level"] == "HIGH"
    assert cla_76["reverse_engineering_status"]["next_action"] == "locked"

    api_2500 = plugins["API-2500"]
    assert api_2500["fusion_grade"] in {"manual_grounded", "ear_verified"}
    assert api_2500["theory_grounding"]["mixing_role"] == "Foundation"
    assert api_2500["runtime_surface"]["parameter_count"] >= 60
    assert any(control["name"] == "attack" for control in api_2500["primary_controls"])

    chambers = plugins["Abbey Road Chambers"]
    assert chambers["theory_grounding"]["gibson_coordinate_map"]["z"] < 0
    assert chambers["theory_grounding"]["book_grounding"]

    emo_iem = plugins["EMO-IEM"]
    assert emo_iem["manual_grounding"]["source_status"] in {
        "bundle_metadata_fallback",
        "manual_text",
        "manual_text_recovered_partial",
    }
    if emo_iem["manual_grounding"]["source_status"] == "bundle_metadata_fallback":
        assert emo_iem["fusion_grade"] == "metadata_backfill"


def test_reverse_engineering_report_highlights_remaining_queue() -> None:
    payload = _load("data/waves_reverse_engineering_map.json")
    report = build_reverse_engineering_report(payload)

    assert report["summary"]["plugins_requiring_ear_validation"] >= 1
    assert len(report["queues"]["top_priority_ear_validation"]) >= 1
    assert "EMO-IEM" in report["queues"]["metadata_backfill"]
