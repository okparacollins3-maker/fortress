from __future__ import annotations

import json

import autonomy
from logic_insert_robust import _extract_top_plugin_from_autonomy_plan, _find_track_index_by_name


def test_extract_top_plugin_from_autonomy_plan() -> None:
    plan = {
        "candidates": [
            {"plugin": "Abbey Road RS124"},
            {"plugin": "API-2500"},
        ]
    }

    assert _extract_top_plugin_from_autonomy_plan(plan) == "Abbey Road RS124"


def test_find_track_index_by_name_matches_visible_track() -> None:
    tracks = [
        {"track_index": 0, "track_name": "Lead Vocal"},
        {"track_index": 1, "track_name": "808"},
    ]

    assert _find_track_index_by_name(tracks, "lead vocal") == 0


def test_autonomy_execute_pipes_plan_to_loader(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    class _Completed:
        def __init__(self) -> None:
            self.returncode = 0
            self.stdout = json.dumps({"success": True, "plugin": "Abbey Road RS124"})
            self.stderr = ""

    def _fake_run(command, cwd, input, text, capture_output):
        captured["command"] = command
        captured["cwd"] = cwd
        captured["input"] = input
        captured["text"] = text
        captured["capture_output"] = capture_output
        return _Completed()

    monkeypatch.setattr(autonomy.subprocess, "run", _fake_run)

    exit_code = autonomy.main(
        [
            "execute",
            "go underground",
            "--track-role",
            "lead_vocal",
            "--track-name",
            "Lead Vocal",
            "--limit",
            "3",
        ]
    )
    output = capsys.readouterr().out
    payload = json.loads(output)

    assert exit_code == 0
    assert payload["plan"]["candidates"][0]["plugin"] == "Abbey Road RS124"
    assert payload["execution"]["success"] is True
    assert "--autonomy-plan" in captured["command"]
    assert "--track-name" in captured["command"]
    assert "Lead Vocal" in captured["command"]
    assert '"normalized_intent": "go_underground"' in str(captured["input"])
