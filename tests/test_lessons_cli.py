from __future__ import annotations

import json
from pathlib import Path

import main

REPO_ROOT = Path(__file__).resolve().parents[1]


def _add_lesson(registry_path: Path, export_root: Path, capsys, *, title: str, problem: str) -> dict:
    exit_code = main.main(
        [
            "lessons",
            "--registry-path",
            str(registry_path),
            "--export-root",
            str(export_root),
            "add",
            "--title",
            title,
            "--scenario",
            "Stereo widening made the chorus feel bigger but mono collapsed.",
            "--problem",
            problem,
            "--cause",
            "We pushed width before checking phase and center anchor stability.",
            "--fix",
            "Pull back width, check mono, and fix phase before widening again.",
            "--guardrail",
            "Always do phase and mono checks before any width move.",
            "--tag",
            "mixing",
            "--tag",
            "stereo",
            "--plugin",
            "S1",
            "--file",
            str(REPO_ROOT / "src" / "mix" / "supervision_layer.py"),
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    return json.loads(captured.out)


def test_lessons_add_query_and_side_brain_export(tmp_path: Path, capsys) -> None:
    registry_path = tmp_path / "team_lessons.json"
    export_root = tmp_path / "team_lessons"
    index_path = tmp_path / "side_brain.json"

    added = _add_lesson(
        registry_path,
        export_root,
        capsys,
        title="Phase before width",
        problem="The mix got wider in stereo but hollow and weak in mono.",
    )

    lesson = added["lesson"]
    assert lesson["id"].startswith("lesson-001-")
    assert Path(lesson["document_path"]).exists()

    query_exit = main.main(
        [
            "lessons",
            "--registry-path",
            str(registry_path),
            "--export-root",
            str(export_root),
            "query",
            "mono phase width",
        ]
    )
    query_output = capsys.readouterr()

    assert query_exit == 0
    assert "Phase before width" in query_output.out
    assert "guardrail:" in query_output.out.lower()

    ingest_exit = main.main(
        [
            "brain",
            "--library-root",
            str(export_root),
            "--index-path",
            str(index_path),
            "ingest",
        ]
    )
    ingest_output = capsys.readouterr()

    brain_query_exit = main.main(
        [
            "brain",
            "--library-root",
            str(export_root),
            "--index-path",
            str(index_path),
            "query",
            "mono phase width",
        ]
    )
    brain_query_output = capsys.readouterr()

    assert ingest_exit == 0
    assert '"document_count": 1' in ingest_output.out
    assert brain_query_exit == 0
    assert "Phase before width" in brain_query_output.out


def test_lessons_duplicate_detection_and_status(tmp_path: Path, capsys) -> None:
    registry_path = tmp_path / "team_lessons.json"
    export_root = tmp_path / "team_lessons"

    _add_lesson(
        registry_path,
        export_root,
        capsys,
        title="Phase before width",
        problem="Stereo excitement made the center collapse.",
    )

    duplicate = _add_lesson(
        registry_path,
        export_root,
        capsys,
        title="Check mono before widening",
        problem="The chorus felt exciting wide but translation fell apart in mono.",
    )

    assert duplicate["possible_duplicates"]
    assert duplicate["possible_duplicates"][0]["title"] == "Phase before width"

    status_exit = main.main(
        [
            "lessons",
            "--registry-path",
            str(registry_path),
            "--export-root",
            str(export_root),
            "status",
        ]
    )
    status_output = capsys.readouterr()

    list_exit = main.main(
        [
            "lessons",
            "--registry-path",
            str(registry_path),
            "--export-root",
            str(export_root),
            "list",
            "--limit",
            "5",
        ]
    )
    list_output = capsys.readouterr()

    assert status_exit == 0
    assert '"lesson_count": 2' in status_output.out
    assert '"exported_markdown_count": 2' in status_output.out
    assert list_exit == 0
    assert "Check mono before widening" in list_output.out
    assert "Phase before width" in list_output.out
