from __future__ import annotations

import json
from pathlib import Path
import zipfile

from src.brain import SideBrain

FIXTURE_DOCS = Path(__file__).parent / "fixtures" / "docs"


def test_side_brain_ingests_text_and_markdown(tmp_path: Path) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"
    brain = SideBrain(library_root=FIXTURE_DOCS, index_path=index_path)
    report = brain.ingest(
        [
            FIXTURE_DOCS / "compression_notes.txt",
            FIXTURE_DOCS / "eq_notes.md",
        ]
    )

    assert report["document_count"] == 2
    assert report["chunk_count"] >= 2
    assert report["failures"] == []

    payload = json.loads(index_path.read_text(encoding="utf-8"))
    assert payload["document_count"] == 2
    assert payload["chunk_count"] >= 2
    assert payload["documents"][0]["last_modified"]
    assert payload["chunks"][0]["source_type"] in {"txt", "md"}


def test_side_brain_search_returns_relevant_chunk(tmp_path: Path) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"
    brain = SideBrain(library_root=FIXTURE_DOCS, index_path=index_path)
    brain.ingest([FIXTURE_DOCS / "compression_notes.txt", FIXTURE_DOCS / "eq_notes.md"])

    hits = brain.search("compressor attack release", limit=2)

    assert hits
    assert "attack" in hits[0].text.lower()
    assert hits[0].score > 0
    assert hits[0].chunk_id
    assert hits[0].source_path.endswith(".txt")


def test_side_brain_uses_pdf_sidecar_when_pdf_text_is_unavailable(tmp_path: Path) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"
    brain = SideBrain(library_root=FIXTURE_DOCS, index_path=index_path)
    report = brain.ingest([FIXTURE_DOCS / "mastering_smoke.pdf"])
    hits = brain.search("limiter release", limit=1)

    assert report["document_count"] == 1
    assert report["failures"] == []
    assert hits
    assert "limiter" in hits[0].text.lower()
    assert hits[0].source_type == "pdf"


def test_side_brain_builds_context_block(tmp_path: Path) -> None:
    index_path = tmp_path / "runtime" / "side_brain.json"
    brain = SideBrain(library_root=FIXTURE_DOCS, index_path=index_path)
    brain.ingest([FIXTURE_DOCS / "eq_notes.md"])

    context = brain.build_context("high shelf brightness", limit=1)

    assert "[1]" in context
    assert "EQ Notes" in context
    assert "Chunk:" in context
    assert "eq_notes.md" in context


def test_side_brain_extracts_epub_text(tmp_path: Path) -> None:
    epub_path = tmp_path / "book.epub"
    index_path = tmp_path / "runtime" / "side_brain.json"

    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "OPS/chapter1.xhtml",
            (
                "<html><body><h1>Depth Notes</h1>"
                "<p>Diffusion and predelay change perceived depth.</p>"
                "</body></html>"
            ),
        )

    brain = SideBrain(library_root=tmp_path, index_path=index_path)
    report = brain.ingest([epub_path])
    hits = brain.search("diffusion predelay depth", limit=1)

    assert report["document_count"] == 1
    assert report["failures"] == []
    assert hits
    assert hits[0].source_type == "epub"
