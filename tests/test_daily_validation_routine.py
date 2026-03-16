from pathlib import Path

from src.mix.daily_validation_routine import DailyValidationRoutine


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def test_build_plan_counts_manual_dossiers_as_complete() -> None:
    routine = DailyValidationRoutine(ROOT)
    plan = routine.build_plan()

    assert plan["summary"]["total_plugins"] == 252
    assert plan["summary"]["completed_plugins"] >= 1
    assert plan["summary"]["next_plugin"] is not None


def test_plugin_context_returns_host_and_defaults() -> None:
    routine = DailyValidationRoutine(ROOT)
    context = routine.plugin_context("CLA-76")

    assert context["host_kind"] == "standard_fx"
    assert context["primary_role_default"] in {"anchor", "character", "surgeon", "space", "scope", "source"}
    assert context["z_axis_default"] in {"front", "mid", "back", "depends"}


def test_questions_for_plugin_are_fixed_eight() -> None:
    routine = DailyValidationRoutine(ROOT)
    questions = routine.questions_for_plugin("CLA-76")

    assert len(questions) == 8
    assert questions[0].id == "load_open_status"
    assert questions[-1].id == "notes"


def test_tracker_snapshot_has_expected_fields() -> None:
    routine = DailyValidationRoutine(ROOT)
    tracker = routine.tracker_snapshot()

    assert tracker["title"] == "FORTRESS PLUGIN VALIDATION PROGRESS"
    assert tracker["completed_plugins"] >= 1
    assert tracker["total_plugins"] == 252
    assert tracker["next_plugin"] is not None
    assert "scheduled target" in tracker["next_session_label"] or tracker["next_session_label"] == "All plugins completed"


def test_render_tracker_contains_visual_lines() -> None:
    routine = DailyValidationRoutine(ROOT)
    output = routine.render_tracker()

    assert "FORTRESS PLUGIN VALIDATION PROGRESS" in output
    assert "TODAY:" in output
    assert "STREAK:" in output
    assert "NEXT:" in output
