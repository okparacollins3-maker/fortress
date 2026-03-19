from __future__ import annotations

from pathlib import Path

from src.brain.command_center import AutonomousCommandCenter


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def test_command_center_status_reports_active_profile_and_research_counts() -> None:
    center = AutonomousCommandCenter(ROOT)
    status = center.status()

    assert status["active_profile"] == "Underground_Trap"
    assert status["research"]["trusted_plugins"] == 205
    assert status["research"]["complete"] >= 1
    assert status["dna"]["plugins"] == 252


def test_command_center_go_underground_prefers_rs124() -> None:
    center = AutonomousCommandCenter(ROOT)
    plan = center.plan_intent("go underground", track_role="lead_vocal", limit=4)
    plugins = [candidate.plugin for candidate in plan.candidates]

    assert plan.profile == "Underground_Trap"
    assert plan.required_strategy_role == "anchor"
    assert plan.buffer_size == 2048
    assert plan.clipping_allowed is True
    assert plugins[0] == "Abbey Road RS124"


def test_command_center_clean_the_mud_prefers_f6() -> None:
    center = AutonomousCommandCenter(ROOT)
    plan = center.plan_intent("clean the mud", track_role="808", limit=3)

    assert plan.required_strategy_role == "surgeon"
    assert plan.clipping_allowed is False
    assert plan.candidates[0].plugin == "F6"
