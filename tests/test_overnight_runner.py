import json
from pathlib import Path

import tools.overnight_runner as overnight
from src.logic.plugin_control import ParameterSpec
from tools.overnight_runner import (
    BOUNDARY_VALUES,
    CircuitBreaker,
    OvernightRunner,
    RunReport,
    StepResult,
    atomic_write_text,
    build_plugin_scope,
    render_markdown,
    summarize_report,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _base_repo(tmp_path: Path) -> Path:
    root = tmp_path / "fortress"
    plugins = [
        {
            "plugin": "API-2500",
            "priority_tier": "tier_1_critical",
            "technical": {"host_kind": "standard_fx"},
            "mixing_role": "Anchor",
            "character": {"primary": "Punchy glue"},
            "decision_logic": {"use_when": "Bus glue"},
            "gibson_coordinate_map": {"x": 0, "y": 1, "z": 8},
            "authoritative_sources": ["Manual", "Owsinski"],
            "research_completion": {"manual_reviewed": True},
        },
        {
            "plugin": "F6",
            "priority_tier": "tier_2_important",
            "technical": {"host_kind": "standard_fx"},
            "mixing_role": "Surgeon",
            "character": {"primary": "Dynamic EQ"},
            "decision_logic": {"use_when": "Masking control"},
            "gibson_coordinate_map": {"x": 0, "y": 0, "z": 0},
            "authoritative_sources": ["Manual", "Izhaki"],
            "research_completion": {"manual_reviewed": True},
        },
        {
            "plugin": "J37",
            "priority_tier": "tier_3_complete",
            "technical": {"host_kind": "standard_fx"},
            "mixing_role": "Character",
            "character": {"primary": "Tape color"},
            "decision_logic": {"use_when": "Tape color"},
            "gibson_coordinate_map": {"x": 0, "y": -1, "z": 4},
            "authoritative_sources": ["Manual", "Oltheten"],
            "research_completion": {"manual_reviewed": True},
        },
        {
            "plugin": "Clarix LB",
            "priority_tier": "tier_1_critical",
            "technical": {"host_kind": "standard_fx"},
            "mixing_role": "Utility",
            "character": {"primary": "Blocked"},
            "decision_logic": {"use_when": "Never"},
            "gibson_coordinate_map": {"x": 0, "y": 0, "z": 0},
            "authoritative_sources": ["Manual", "Book"],
            "research_completion": {"manual_reviewed": True},
        },
    ]
    _write_json(root / "data" / "waves_explicit_theory_map.json", {"plugins": plugins})
    _write_json(
        root / "runtime" / "waves" / "waves_all_plugins_status.json",
        {
            "plugins": [
                {"plugin": "API-2500", "installed": True, "controllable": True},
                {"plugin": "F6", "installed": True, "controllable": True},
                {"plugin": "J37", "installed": True, "controllable": True},
                {"plugin": "Clarix LB", "installed": True, "controllable": True},
            ]
        },
    )
    _write_json(
        root / "data" / "waves_parameters.json",
        {
            "plugins": {
                "API-2500": {
                    "param_count": 2,
                    "scan_status": "success",
                    "parameters": [
                        {"name": "thresh", "min": 10.0, "max": 11.0},
                        {"name": "bypass", "min": 0.0, "max": 1.0},
                    ],
                },
                "F6": {
                    "param_count": 1,
                    "scan_status": "success",
                    "parameters": [{"name": "gain", "min": -18.0, "max": 18.0}],
                },
                "J37": {
                    "param_count": 1,
                    "scan_status": "success",
                    "parameters": [{"name": "input", "min": 0.0, "max": 10.0}],
                },
            }
        },
    )
    _write_json(
        root / "data" / "waves_control_map.json",
        {
            "API-2500": {
                "total_params": 2,
                "parameters": {
                    "thresh": {"id": 0, "range": [10.0, 11.0], "control_methods": ["au_parameter"]},
                    "bypass": {"id": 1, "range": [0.0, 1.0], "control_methods": ["au_parameter"]},
                },
            },
            "F6": {
                "total_params": 1,
                "parameters": {
                    "gain": {"id": 0, "range": [-18.0, 18.0], "control_methods": ["au_parameter"]},
                },
            },
            "J37": {
                "total_params": 1,
                "parameters": {
                    "input": {"id": 0, "range": [0.0, 10.0], "control_methods": ["au_parameter"]},
                },
            },
        },
    )
    _write_json(
        root / "data" / "waves_plugin_dna.json",
        {
            "plugins": [
                {"plugin": "API-2500", "sonic_identity": {"summary": "Punchy glue"}},
                {"plugin": "F6", "sonic_identity": {"summary": "Dynamic EQ"}},
                {"plugin": "J37", "sonic_identity": {"summary": "Tape color"}},
            ]
        },
    )
    _write_json(root / "data" / "waves_manual_brain_trusted.json", {"plugins": []})
    return root


def test_plugin_discovery_returns_expected_count_and_skips_blocked(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    rows = build_plugin_scope(root)
    assert [row["plugin"] for row in rows] == ["API-2500", "F6", "J37"]


def test_tier_filter_works_for_all_three_tiers(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    assert [row["plugin"] for row in build_plugin_scope(root, tiers=[1])] == ["API-2500"]
    assert [row["plugin"] for row in build_plugin_scope(root, tiers=[2])] == ["F6"]
    assert [row["plugin"] for row in build_plugin_scope(root, tiers=[3])] == ["J37"]


def test_circuit_breaker_trips_at_or_above_75_percent() -> None:
    breaker = CircuitBreaker(window=10, threshold=0.75)
    for passed in [False, False, False, False, False, False, False, False, True, True]:
        breaker.record(passed)
    assert breaker.should_trip() is True


def test_circuit_breaker_does_not_trip_below_75_percent() -> None:
    breaker = CircuitBreaker(window=10, threshold=0.75)
    for passed in [False, False, False, False, False, False, False, True, True, True]:
        breaker.record(passed)
    assert breaker.should_trip() is False


def test_boundary_probe_values_are_exact() -> None:
    assert BOUNDARY_VALUES == [-1, 0, 1, 50, 100, 101, 127, 32767]


def test_lesson_auto_stub_writes_expected_structure(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    lesson_id = runner.create_failure_lesson(
        "API-2500",
        [
            {"step": "cold_insert", "status": "failed", "error": "menu_not_open"},
            {"step": "window_open", "status": "failed", "error": "window_not_detected"},
        ],
    )
    payload = json.loads((root / "research" / "team_lessons.json").read_text())
    lesson = payload["lessons"][0]
    assert lesson_id == lesson["id"]
    assert lesson["title"] == "Overnight runner failure: API-2500"
    assert lesson["scenario"] == "Automated stress run — all steps failed"
    assert lesson["related_plugins"] == ["API-2500"]
    assert lesson["resolved"] is False
    assert lesson["source"] == "overnight_runner_auto"


def test_harness_only_failures_do_not_create_lessons(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    lesson_id = runner.create_failure_lesson(
        "API-2500",
        [
            {"step": "cold_insert", "status": "failed", "error": "menu_not_open", "failure_kind": "harness"},
            {"step": "window_open", "status": "failed", "error": "window_not_detected", "failure_kind": "harness"},
        ],
    )
    assert lesson_id is None
    assert not (root / "research" / "team_lessons.json").exists()


def test_checkpoint_write_is_atomic_and_leaves_no_tmp(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=True)
    report = RunReport(run_id="run", started="2026-03-15T00:00:00+00:00")
    runner.checkpoint(report)
    assert (root / "reports" / "overnight_report.json").exists()
    assert (root / "reports" / "overnight_report.md").exists()
    assert not (root / "reports" / "overnight_report.json.tmp").exists()
    assert not (root / "reports" / "overnight_report.md.tmp").exists()


def test_morning_report_contains_required_sections() -> None:
    report = RunReport(run_id="run", started="2026-03-15T00:00:00+00:00", finished="2026-03-15T01:00:00+00:00")
    report.plugin_results = [
        {
            "plugin_name": "API-2500",
            "priority_tier": "tier_1_critical",
            "host_kind": "standard_fx",
            "theory_context": {
                "mixing_role": "Anchor",
                "gibson_coordinates": {"x": 0, "y": 1, "z": 8},
                "owsinski_use_case": "Bus glue",
                "sonic_signature": "Punchy glue",
            },
            "steps": [
                {"step": "cold_insert", "status": "failed", "error": "menu_not_open", "failure_kind": "harness"},
            ],
        }
    ]
    report.boundary_events = [
        {"plugin": "API-2500", "parameter": "thresh", "value": 32767, "outcome": "execution_error", "mixing_role": "Anchor", "gibson_z": 8, "owsinski_use_case": "Bus glue", "error": "boom"}
    ]
    report.recovery_events = [{"crash_number": 1, "timestamp": "t", "outcome": "recovered"}]
    report.circuit_breaks = [{"timestamp": "t", "failure_rate": 0.8, "recent_results": [False] * 10, "outcome": "recover"}]
    summarize_report(report)
    markdown = render_markdown(report)
    for section in [
        "## Run Summary Table",
        "## Failure Map by Step",
        "## Failure Taxonomy",
        "## Boundary Behavior Map",
        "## Plugin DNA Context For Failures",
        "## Recovery Event Log",
        "## Circuit Break Log",
        "## What Broke The Boundaries",
        "## Non-automatable Gaps",
    ]:
        assert section in markdown


def test_sigint_handler_sets_interrupted_flag() -> None:
    overnight._INTERRUPTED = False
    overnight.handle_sigint(None, None)
    assert overnight._INTERRUPTED is True
    overnight._INTERRUPTED = False


def test_dry_run_writes_report_and_does_not_call_logic(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _base_repo(tmp_path)

    def fail_if_called(self, report):
        raise AssertionError("Logic preflight should not run during dry-run")

    monkeypatch.setattr(OvernightRunner, "ensure_preflight", fail_if_called)
    result = overnight.main(["--dry-run", "--root", str(root)])
    out = capsys.readouterr().out
    assert result == 0
    assert "Estimated runtime" in out
    assert (root / "reports" / "overnight_report.md").exists()


def test_atomic_write_text_renames_tmp_file(tmp_path: Path) -> None:
    target = tmp_path / "sample.txt"
    atomic_write_text(target, "hello")
    assert target.read_text() == "hello"
    assert not (tmp_path / "sample.txt.tmp").exists()


def test_execute_step_with_retries_recovers_retryable_harness_failure(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    runner.set_run_context("retry_test")
    report = RunReport(run_id="retry_test", started="2026-03-15T00:00:00+00:00")
    plugin = {"plugin": "API-2500", "host_kind": "standard_fx", "priority_tier": "tier_1_critical"}
    outcomes = [
        StepResult("cold_insert", "failed", error="menu_not_open"),
        StepResult("cold_insert", "passed", detail="inserted"),
    ]

    def fake_run_step(_plugin, _step_name, _report):
        return outcomes.pop(0)

    monkeypatch.setattr(runner, "run_step", fake_run_step)
    monkeypatch.setattr(runner, "restore_plugin_context", lambda _plugin, _step_name, _report: (True, "restored"))

    result = runner.execute_step_with_retries(plugin, "cold_insert", report)

    assert result.status == "passed"
    assert result.metadata["retry_attempts"] == 1


def test_log_event_writes_run_scoped_history(tmp_path: Path) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    runner.set_run_context("overnight_test_001")
    runner.log_event({"type": "sample", "plugin": "API-2500"})

    latest = (root / "logs" / "overnight_run.jsonl").read_text(encoding="utf-8")
    history = (root / "logs" / "overnight_runs" / "overnight_test_001.jsonl").read_text(encoding="utf-8")

    assert '"run_id": "overnight_test_001"' in latest
    assert '"run_id": "overnight_test_001"' in history


def test_insert_surface_health_requires_mixer_snapshot(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)

    monkeypatch.setattr(runner, "logic_health", lambda: (True, "alive=True windows=2 tracks=ok"))

    class Loader:
        def _prepare_logic(self):
            return None

        def inspect_tracks(self):
            raise RuntimeError("no_mixer")

    monkeypatch.setattr(runner, "loader", lambda: Loader())

    ok, detail = runner.insert_surface_health()

    assert ok is False
    assert detail == "insert_surface_error:no_mixer"


def test_parameter_triplets_use_filtered_actionable_specs(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)

    monkeypatch.setattr(
        runner,
        "actionable_specs",
        lambda _plugin: [
            ParameterSpec("thresh", 10.0, 11.0, ui_rect=(10, 10, 80, 80), ui_control_kind="knob"),
            ParameterSpec("thresh_r", 0.0, 1.0, ui_rect=(10, 10, 80, 80), ui_control_kind="knob"),
            ParameterSpec("vu_meter", 0.0, 1.0, ui_rect=(10, 10, 80, 80), ui_control_kind="knob"),
            ParameterSpec("param_thresh", 10.0, 11.0, ui_rect=(10, 10, 80, 80), ui_control_kind="knob"),
            ParameterSpec("huge_surface", 0.0, 1.0, ui_rect=(0, 0, 900, 220), ui_control_kind="knob"),
            ParameterSpec("auto_makeup", 0.0, 1.0, ui_rect=(10, 10, 20, 20), ui_control_kind="button"),
        ],
    )

    triplets = runner._parameter_triplets("API-2500")

    assert triplets == [("thresh", 10.0, 10.5, 11.0)]


def test_parameter_triplets_fall_back_to_buttons_when_no_continuous_specs_exist(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)

    monkeypatch.setattr(
        runner,
        "actionable_specs",
        lambda _plugin: [
            ParameterSpec("mode", 0.0, 1.0, unit="trigger", ui_rect=(10, 10, 20, 20), ui_control_kind="button"),
            ParameterSpec("mode_on", 0.0, 1.0, unit="trigger", ui_rect=(10, 10, 20, 20), ui_control_kind="button"),
            ParameterSpec("clip_indicator", 0.0, 1.0, ui_rect=(10, 10, 20, 20), ui_control_kind="button"),
        ],
    )

    triplets = runner._parameter_triplets("API-2500")

    assert triplets == [("mode", 0.0, 0.5, 1.0)]


def test_wait_for_visible_insert_slot_recovers_after_transient_out_of_range(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    calls = {"count": 0}

    class Loader:
        def _find_insert_slot_element(self, _track_index, _slot):
            calls["count"] += 1
            if calls["count"] < 3:
                raise RuntimeError("slot_index_out_of_range:1")
            return object()

        def _prepare_logic(self):
            return None

    monkeypatch.setattr(runner, "loader", lambda: Loader())

    assert runner.wait_for_visible_insert_slot(0, 1, timeout_seconds=2.0) is True
    assert calls["count"] == 3


def test_step_slot_change_becomes_unsupported_when_slot_one_never_appears(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    plugin = {"plugin": "API-2500", "host_kind": "standard_fx", "priority_tier": "tier_1_critical"}

    monkeypatch.setattr(runner, "prepare_host", lambda _plugin: overnight.HostBinding(loader_track_index=0, bridge_track_index=1, slot_kind="audio_fx"))
    monkeypatch.setattr(runner, "wait_for_visible_insert_slot", lambda _track_index, _slot, timeout_seconds=3.0: False)

    result = runner.step_slot_change(plugin)

    assert result.status == "unsupported"
    assert result.detail == "slot_1_not_visible_in_mixer"


def test_ensure_preflight_requests_clean_start_when_strip_count_is_high(tmp_path: Path, monkeypatch) -> None:
    root = _base_repo(tmp_path)
    runner = OvernightRunner(root, dry_run=False)
    report = RunReport(run_id="preflight", started="2026-03-19T00:00:00+00:00")
    calls = {"restart": 0}

    monkeypatch.setattr(runner, "insert_surface_health", lambda: (True, "alive=True windows=2 tracks=ok mixer=ok"))
    monkeypatch.setattr(runner, "pre_host_probe", lambda: (True, "standard_audio_track_created:1"))

    class Loader:
        def _fast_strip_count(self):
            return overnight.PERIODIC_RESTART_INTERVAL

    monkeypatch.setattr(runner, "loader", lambda: Loader())

    def fake_restart(_report):
        calls["restart"] += 1
        return True

    monkeypatch.setattr(runner, "scheduled_restart", fake_restart)

    assert runner.ensure_preflight(report) is True
    assert calls["restart"] == 1
