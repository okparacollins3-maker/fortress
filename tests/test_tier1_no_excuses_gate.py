from __future__ import annotations

from tools.build_tier1_no_excuses_gate import build_rows, build_summary


def test_tier1_no_excuses_gate_covers_all_tier1_plugins() -> None:
    rows = build_rows()
    summary = build_summary(rows)

    assert len(rows) == 50
    assert summary["total_plugins"] == 50
    assert summary["check_totals"]["inventory_controllable"] == 50
    assert summary["check_totals"]["parameter_scan_success"] == 50
    assert summary["check_totals"]["control_map_match"] == 50
    assert summary["check_totals"]["book_backed"] == 50


def test_tier1_no_excuses_gate_surfaces_exact_blockers() -> None:
    rows = build_rows()
    summary = build_summary(rows)

    blockers = set(summary["not_ready_plugins"])
    assert blockers == {
        "Abbey Road RS124",
        "Abbey Road Saturator",
        "API-550",
        "API-560",
        "Clarity Vx",
        "MV2",
        "REQ",
        "Sibilance",
    }
    assert summary["check_totals"]["no_excuses_ready"] == 42
    assert set(summary["blocker_buckets"]["manual_trusted"]) == {
        "API-550",
        "API-560",
        "Clarity Vx",
        "MV2",
        "REQ",
        "Sibilance",
    }
    assert set(summary["blocker_buckets"]["live_control_passed"]) == {
        "Abbey Road RS124",
        "Abbey Road Saturator",
    }
