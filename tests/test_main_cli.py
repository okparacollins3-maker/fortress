from __future__ import annotations

from pathlib import Path

import main
import pytest


FIXTURE_DOCS = Path(__file__).parent / "fixtures" / "docs"
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_main_brain_status(tmp_path: Path, capsys) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"

    exit_code = main.main(
        [
            "brain",
            "--library-root",
            str(tmp_path / "books"),
            "--index-path",
            str(index_path),
            "status",
        ]
    )

    captured = capsys.readouterr()

    assert exit_code == 0
    assert '"document_count": 0' in captured.out
    assert str(index_path) in captured.out


def test_main_brain_ingest_and_query(tmp_path: Path, capsys) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"

    ingest_exit = main.main(
        [
            "brain",
            "--library-root",
            str(FIXTURE_DOCS),
            "--index-path",
            str(index_path),
            "ingest",
            str(FIXTURE_DOCS / "compression_notes.txt"),
        ]
    )
    ingest_output = capsys.readouterr()

    query_exit = main.main(
        [
            "brain",
            "--library-root",
            str(FIXTURE_DOCS),
            "--index-path",
            str(index_path),
            "query",
            "vocal threshold ratio",
        ]
    )
    query_output = capsys.readouterr()

    assert ingest_exit == 0
    assert '"document_count": 1' in ingest_output.out
    assert query_exit == 0
    assert "Compression Notes" in query_output.out
    assert "chunk:" in query_output.out.lower()
    assert "threshold" in query_output.out.lower()


def test_main_brain_context(tmp_path: Path, capsys) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"

    main.main(
        [
            "brain",
            "--library-root",
            str(FIXTURE_DOCS),
            "--index-path",
            str(index_path),
            "ingest",
            str(FIXTURE_DOCS / "eq_notes.md"),
        ]
    )
    capsys.readouterr()

    exit_code = main.main(
        [
            "brain",
            "--library-root",
            str(FIXTURE_DOCS),
            "--index-path",
            str(index_path),
            "context",
            "high shelf brightness",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "[1]" in captured.out
    assert "EQ Notes" in captured.out
    assert "Chunk:" in captured.out


def test_main_brain_help_freezes_stable_contract(capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main.main(["brain", "--help"])

    captured = capsys.readouterr()

    assert exc_info.value.code == 0
    assert "{ingest,query,context,status}" in captured.out


def test_main_brain_invalid_subcommand_exits_nonzero(capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main.main(["brain", "bogus"])

    captured = capsys.readouterr()

    assert exc_info.value.code != 0
    assert "invalid choice" in captured.err


def test_main_brain_missing_required_query_argument_exits_nonzero(capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main.main(["brain", "query"])

    captured = capsys.readouterr()

    assert exc_info.value.code != 0
    assert "the following arguments are required" in captured.err


def test_main_lessons_status(capsys, tmp_path: Path) -> None:
    exit_code = main.main(
        [
            "lessons",
            "--registry-path",
            str(tmp_path / "team_lessons.json"),
            "--export-root",
            str(tmp_path / "team_lessons"),
            "status",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert '"lesson_count": 0' in captured.out


def test_main_defaults_to_interactive_mode(monkeypatch, capsys) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt: "quit")

    exit_code = main.main([])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "FORTRESS CLI" in captured.out
    assert "Goodbye!" in captured.out


def test_main_top_level_help_exits_zero(capsys) -> None:
    exit_code = main.main(["--help"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Top-level commands:" in captured.out
    assert "python main.py brain ..." in captured.out


def test_main_autonomy_status(capsys) -> None:
    exit_code = main.main(["autonomy", "status"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert '"active_profile": "Underground_Trap"' in captured.out
    assert '"logic_laws"' in captured.out
    assert '"trusted_plugins": 205' in captured.out


def test_main_autonomy_plan(capsys) -> None:
    exit_code = main.main(
        ["autonomy", "plan", "go underground", "--track-role", "lead_vocal", "--limit", "3"]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert '"normalized_intent": "go_underground"' in captured.out
    assert '"plugin": "Abbey Road RS124"' in captured.out


def test_main_autonomy_execute(monkeypatch, capsys) -> None:
    import autonomy as autonomy_cli

    class _Completed:
        def __init__(self) -> None:
            self.returncode = 0
            self.stdout = '{"success": true, "plugin": "Abbey Road RS124"}'
            self.stderr = ""

    monkeypatch.setattr(autonomy_cli.subprocess, "run", lambda *args, **kwargs: _Completed())

    exit_code = main.main(
        [
            "autonomy",
            "execute",
            "go underground",
            "--track-role",
            "lead_vocal",
            "--track-name",
            "Lead Vocal",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert '"execution"' in captured.out
    assert '"plugin": "Abbey Road RS124"' in captured.out


# ── Atmos integration tests ───────────────────────────────────────────────────

def test_main_atmos_module_available() -> None:
    """Atmos module must be importable from main."""
    assert main._ATMOS_AVAILABLE is True


def test_handle_atmos_command_returns_matched_for_valid_command() -> None:
    result = main.handle_atmos_command("move the vocal hard left")
    assert result["matched"] is True
    assert result["param_key"] == "x_position"
    assert result["value"] == 0.0
    assert result["track"] == main._ATMOS_DEFAULT_TRACK


def test_handle_atmos_command_uses_default_track_when_no_hint() -> None:
    result = main.handle_atmos_command("enable binaural")
    assert result["matched"] is True
    assert result["param_key"] == "binaural_mode"
    assert result["value"] == 1.0
    assert result["track"] == main._ATMOS_DEFAULT_TRACK


def test_handle_atmos_command_unmatched_returns_not_matched() -> None:
    result = main.handle_atmos_command("add 808 kick")
    assert result["matched"] is False


def test_main_atmos_command_routed_correctly(monkeypatch, capsys) -> None:
    """Typing an Atmos command in interactive mode calls handle_atmos_command."""
    captured_calls = []

    def _mock_handle(text):
        captured_calls.append(text)
        return {"matched": True, "param_key": "x_position", "value": 0.0,
                "track": "FRTRS_ATMOS_OBJ", "result": {"ok": True}}

    monkeypatch.setattr(main, "handle_atmos_command", _mock_handle)

    inputs = iter(["move the vocal hard left", "quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    exit_code = main.main([])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert len(captured_calls) == 1
    assert captured_calls[0] == "move the vocal hard left"
    assert "[ATMOS]" in out


def test_main_atmos_ok_shows_success(monkeypatch, capsys) -> None:
    """Successful Atmos command shows success output."""
    monkeypatch.setattr(main, "handle_atmos_command", lambda t: {
        "matched": True, "param_key": "binaural_mode", "value": 1.0,
        "track": "FRTRS_ATMOS_OBJ", "result": {"ok": True}
    })
    inputs = iter(["enable binaural", "quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    main.main([])
    out = capsys.readouterr().out
    assert "binaural" in out.lower()


def test_main_atmos_needs_value_shows_clarification(monkeypatch, capsys) -> None:
    """When Atmos returns needs_value, we show the clarification prompt."""
    monkeypatch.setattr(main, "handle_atmos_command", lambda t: {
        "matched": True, "param_key": "spread", "needs_value": True,
        "clarification": "What value for spread?"
    })
    inputs = iter(["set spread", "quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    main.main([])
    out = capsys.readouterr().out
    assert "spread" in out.lower()


def test_main_atmos_help_text_includes_spatial_commands() -> None:
    """Help text must mention at least one Atmos example command."""
    assert any(kw in main.HELP_TEXT.lower() for kw in ("binaural", "spread", "ceiling", "atmos"))
