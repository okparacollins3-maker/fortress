from __future__ import annotations

from pathlib import Path
import zipfile

from tools.import_reference_books import import_books


def test_import_reference_books_imports_pdf_and_epub_and_reports_mobi(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    output_dir = tmp_path / "books"
    index_path = tmp_path / "book_library_index.json"

    (downloads / "The Mixing Engineers Handbook -- Bobby Owsinski -- 3 -- Anna’s Archive.pdf").write_bytes(
        b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
    )
    (downloads / "The Mixing Engineers Handbook -- Bobby Owsinski -- 3 -- Anna’s Archive.txt").write_text(
        "Owsinski book text about foundation, depth, and mixing choices.",
        encoding="utf-8",
    )

    epub_path = downloads / "Behind the Glass -- Anna’s Archive.epub"
    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "OPS/chapter1.xhtml",
            "<html><body><h1>Producer Notes</h1><p>Depth and character matter.</p></body></html>",
        )

    (downloads / "How Music Works -- Anna’s Archive.mobi").write_text("fake mobi", encoding="utf-8")

    payload = import_books(
        downloads_dir=downloads,
        output_dir=output_dir,
        index_path=index_path,
    )

    imported = {item["slug"]: item for item in payload["books"] if item["status"] == "imported"}
    unsupported = {item["slug"]: item for item in payload["books"] if item["status"] == "unsupported"}

    assert "mixing_engineers_handbook" in imported
    assert Path(imported["mixing_engineers_handbook"]["text_path"]).exists()
    assert "behind_the_glass" in imported
    assert Path(imported["behind_the_glass"]["text_path"]).exists()
    assert "how_music_works" in unsupported
    assert index_path.exists()
