from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_explicit_map_priority_tiers_cover_all_real_plugins() -> None:
    explicit = _load("data/waves_explicit_theory_map.json")
    counts = {"tier_1_critical": 0, "tier_2_important": 0, "tier_3_complete": 0}
    for entry in explicit["plugins"]:
        counts[entry["priority_tier"]] += 1
        assert "research_completion" in entry
        assert "quality_gates" in entry
        assert "authoritative_sources" in entry
    assert counts["tier_1_critical"] == 50
    assert counts["tier_2_important"] == 100
    assert counts["tier_3_complete"] == 102


def test_research_program_schedule_covers_all_plugins() -> None:
    program = _load("research/waves_research_program.json")
    total = sum(block["plugin_count"] for block in program["schedule"])
    assert total == 252
    assert program["summary"]["tier_1_critical"] == 50
    assert program["summary"]["tier_2_important"] == 100
    assert program["summary"]["tier_3_complete"] == 102
