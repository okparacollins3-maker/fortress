import json
from pathlib import Path

from tools.tier1_agent import CommandResult, Tier1Agent


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _base_repo(tmp_path: Path, *, source_count: int = 2) -> Path:
    root = tmp_path / "fortress"
    plugin = "API-550"

    _write_json(
        root / "reports" / "TIER1_NO_EXCUSES_GATE.json",
        {
            "summary": {
                "total_plugins": 1,
                "check_totals": {
                    "manual_trusted": 0,
                    "live_control_passed": 1,
                    "no_excuses_ready": 1,
                },
                "blocker_buckets": {
                    "manual_trusted": [plugin],
                    "live_control_passed": [],
                },
            },
            "plugins": [
                {
                    "plugin": plugin,
                    "host_kind": "standard_fx",
                    "manual_trusted": False,
                    "live_control_passed": True,
                    "inventory_controllable": True,
                    "parameter_scan_success": True,
                    "control_map_match": True,
                    "no_excuses_ready": True,
                }
            ],
        },
    )
    _write_json(
        root / "reports" / "TIER1_CERTIFICATION_CHECKLIST.json",
        {
            "summary": {"check_totals": {"ear_verified": 0}},
            "plugins": [{"plugin": plugin, "source": "explicit_map", "ear_verified": False}],
        },
    )
    _write_json(
        root / "data" / "waves_reverse_engineering_map.json",
        {
            "plugins": [
                {
                    "plugin": plugin,
                    "host_kind": "standard_fx",
                    "manual_grounding": {
                        "source_status": "manual_text",
                        "overview": "Musical API equalizer with proportional Q.",
                    },
                    "theory_grounding": {
                        "mixing_role": "Lead",
                        "gibson_coordinate_map": {"x": 5, "y": 6, "z": 8},
                        "book_grounding": [{"title": "Owsinski"}, {"title": "Izhaki"}],
                    },
                    "reverse_engineering_status": {"manual_ready_for_autonomy": False},
                }
            ]
        },
    )
    authoritative_sources = ["Manual", "Owsinski", "Izhaki"][:source_count]
    _write_json(
        root / "data" / "waves_explicit_theory_map.json",
        {
            "plugins": [
                {
                    "plugin": plugin,
                    "priority_tier": "tier_1_critical",
                    "mixing_role": "Lead",
                    "character": {"primary": "API bite"},
                    "decision_logic": {"use_when": "Need forward API bite."},
                    "authoritative_sources": authoritative_sources,
                    "research_completion": {
                        "manual_reviewed": True,
                        "gibson_3d_reviewed": True,
                        "owsinski_cross_checked": True,
                        "minimum_sources_met": source_count >= 2,
                        "ear_verified": False,
                        "complete": False,
                    },
                }
            ]
        },
    )
    _write_json(
        root / "research" / "waves_manual_semantic_review.json",
        {
            "plugins": [
                {
                    "plugin": plugin,
                    "manual_semantics": {"overview": "API EQ", "control_domains": ["Gain"]},
                    "text_metrics": {"word_count": 1200},
                    "gaps": [],
                }
            ]
        },
    )
    return root


def test_trust_promotion_approves_when_all_required_criteria_pass(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)
    rebuilds: list[str] = []
    agent = Tier1Agent(root=root, dry_run=False)
    agent.rebuild_artifacts = lambda: rebuilds.append("rebuild")

    result = agent.run_trust_phase()

    assert result == 0
    payload = json.loads((root / "data" / "waves_manual_promotion_records.json").read_text())
    assert payload["summary"]["approved"] == 1
    assert payload["plugins"][0]["plugin"] == "API-550"
    assert rebuilds == ["rebuild"]


def test_trust_promotion_blocks_when_open_lesson_exists(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)
    _write_json(
        root / "research" / "team_lessons.json",
        {
            "version": 1,
            "lessons": [
                {
                    "id": "lesson-001",
                    "title": "Do not promote yet",
                    "guardrail": "Hold API-550 until resolved.",
                    "related_plugins": ["API-550"],
                    "resolved": False,
                }
            ],
        },
    )
    agent = Tier1Agent(root=root, dry_run=False)
    agent.rebuild_artifacts = lambda: None

    result = agent.run_trust_phase()

    assert result == 1
    assert not (root / "data" / "waves_manual_promotion_records.json").exists()


def test_trust_promotion_blocks_when_sources_are_insufficient(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=1)
    agent = Tier1Agent(root=root, dry_run=False)
    agent.rebuild_artifacts = lambda: None

    result = agent.run_trust_phase()

    assert result == 1
    assert not (root / "data" / "waves_manual_promotion_records.json").exists()


def test_live_phase_stubs_lesson_on_failure(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)
    gate = json.loads((root / "reports" / "TIER1_NO_EXCUSES_GATE.json").read_text())
    gate["summary"]["check_totals"]["live_control_passed"] = 0
    gate["summary"]["blocker_buckets"]["live_control_passed"] = ["API-550"]
    gate["plugins"][0]["live_control_passed"] = False
    _write_json(root / "reports" / "TIER1_NO_EXCUSES_GATE.json", gate)

    progress_path = root / "runtime" / "waves" / "standard_fx_exhaustive.progress.jsonl"

    def failing_runner(command, cwd):
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        progress_path.write_text(
            json.dumps({"plugin": "API-550", "status": "complete", "plugin_control_failures": 2}) + "\n",
            encoding="utf-8",
        )
        return CommandResult(returncode=1, stdout="", stderr="control automation failed")

    agent = Tier1Agent(root=root, dry_run=False, command_runner=failing_runner)
    agent.rebuild_artifacts = lambda: None

    result = agent.run_live_phase()

    assert result == 1
    lessons = json.loads((root / "research" / "team_lessons.json").read_text())
    assert lessons["lessons"][0]["title"] == "Live control failed for API-550"
    assert lessons["lessons"][0]["source"] == "tier1_agent"


def test_live_batch_phase_records_successful_overnight_proof(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)

    def batch_runner(command, cwd):
        reports_dir = root / "reports" / "overnight_runs"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "overnight_20260319_230000.json").write_text(
            json.dumps(
                {
                    "run_id": "overnight_20260319_230000",
                    "stop_reason": "completed",
                    "plugins_attempted": 1,
                    "plugins_passed": 1,
                    "plugins_partial": 0,
                    "plugins_failed": 0,
                    "logic_crashes": 0,
                    "plugin_results": [
                        {
                            "plugin_name": "API-550",
                            "steps": [
                                {"step": "cold_insert", "status": "passed"},
                                {"step": "slot_change", "status": "unsupported"},
                                {"step": "bypass_toggle", "status": "unsupported"},
                            ],
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return CommandResult(returncode=0, stdout="", stderr="")

    agent = Tier1Agent(root=root, dry_run=False, command_runner=batch_runner)

    result = agent.run_live_batch_phase(batch_size=1, plugin="API-550", max_minutes=6.0)

    assert result == 0
    payload = json.loads((root / "reports" / "TIER1_LIVE_BATCH.json").read_text())
    assert payload["summary"]["passed"] == 1
    assert payload["runs"][0]["plugin"] == "API-550"
    assert payload["runs"][0]["status"] == "passed"
    assert payload["runs"][0]["unsupported_steps"] == ["bypass_toggle", "slot_change"]


def test_ear_phase_approved_writes_record(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)
    rebuilds: list[str] = []
    agent = Tier1Agent(root=root, dry_run=False, input_reader=lambda prompt: "Y")
    agent.rebuild_artifacts = lambda: rebuilds.append("rebuild")

    result = agent.run_ear_phase(session_size=1, plugin="API-550", audio_track_index=0, skip_load=True)

    assert result == 0
    payload = json.loads((root / "data" / "waves_ear_verification_records.json").read_text())
    assert payload["summary"]["approved"] == 1
    assert payload["plugins"][0]["plugin"] == "API-550"
    assert payload["plugins"][0]["status"] == "approved"
    assert rebuilds == ["rebuild"]


def test_ear_phase_rejected_captures_difference_note(tmp_path: Path) -> None:
    root = _base_repo(tmp_path, source_count=2)
    answers = iter(["N", "too dull and farther back than expected"])
    rebuilds: list[str] = []
    agent = Tier1Agent(root=root, dry_run=False, input_reader=lambda prompt: next(answers))
    agent.rebuild_artifacts = lambda: rebuilds.append("rebuild")

    result = agent.run_ear_phase(session_size=1, plugin="API-550", audio_track_index=0, skip_load=True)

    assert result == 0
    lessons = json.loads((root / "research" / "team_lessons.json").read_text())
    lesson = lessons["lessons"][0]
    assert "too dull and farther back than expected" in lesson["problem"]
    assert lesson["source"] == "tier1_agent"
    assert rebuilds == ["rebuild"]
