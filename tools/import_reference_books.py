#!/usr/bin/env python3
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
import zipfile

from pypdf import PdfReader


REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DOWNLOADS_DIR = Path("/Users/dxxb/Downloads")
OUTPUT_DIR = REPO_ROOT / "research" / "side_brain" / "books"
INDEX_PATH = REPO_ROOT / "research" / "book_library_index.json"


@dataclass(frozen=True)
class ReferenceBook:
    slug: str
    title: str
    pattern: str
    format_hint: str


BOOKS = [
    ReferenceBook(
        slug="mixing_engineers_handbook",
        title="The Mixing Engineer's Handbook",
        pattern=r"The Mixing Engineers? Handbook .*Anna’s Archive\.(pdf|mobi)$",
        format_hint="pdf",
    ),
    ReferenceBook(
        slug="mixing_audio_izhaki",
        title="Mixing Audio - Concepts, Practices and Tools",
        pattern=r"Mixing Audio - Concepts, Practices and Tools .*Izhaki.*Anna’s Archive\.pdf$",
        format_hint="pdf",
    ),
    ReferenceBook(
        slug="mixing_with_impact",
        title="Mixing with Impact - Learning to Make Musical Choices",
        pattern=r"Mixing with Impact .*Anna’s Archive\.pdf$",
        format_hint="pdf",
    ),
    ReferenceBook(
        slug="modern_recording_techniques",
        title="Modern Recording Techniques",
        pattern=r"Modern Recording Techniques .*Anna’s Archive\.pdf$",
        format_hint="pdf",
    ),
    ReferenceBook(
        slug="music_theory_for_computer_musicians",
        title="Music Theory for Computer Musicians",
        pattern=r"Music Theory for Computer Musicians .*Anna’s Archive\.pdf$",
        format_hint="pdf",
    ),
    ReferenceBook(
        slug="behind_the_glass",
        title="Behind the Glass",
        pattern=r"Behind the Glass.*Anna’s Archive\.epub$",
        format_hint="epub",
    ),
    ReferenceBook(
        slug="zen_and_the_art_of_mixing",
        title="Zen and the Art of MIXING",
        pattern=r"Zen and the Art of MIXING .*Anna’s Archive\.epub$",
        format_hint="epub",
    ),
    ReferenceBook(
        slug="how_music_works",
        title="How Music Works",
        pattern=r"How Music Works .*Anna’s Archive\.mobi$",
        format_hint="mobi",
    ),
]


def _normalize_space(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf(path: Path) -> str:
    reader = PdfReader(str(path))
    return _normalize_space("\n\n".join((page.extract_text() or "") for page in reader.pages))


def _extract_epub(path: Path) -> str:
    chunks = []
    with zipfile.ZipFile(path) as archive:
        names = [
            name
            for name in archive.namelist()
            if name.lower().endswith((".xhtml", ".html", ".htm", ".xml"))
        ]
        for name in names:
            raw = archive.read(name).decode("utf-8", errors="ignore")
            text = re.sub(r"<[^>]+>", " ", raw)
            text = re.sub(r"&nbsp;", " ", text, flags=re.IGNORECASE)
            text = re.sub(r"&amp;", "&", text, flags=re.IGNORECASE)
            text = re.sub(r"\s+", " ", text)
            text = text.strip()
            if text:
                chunks.append(text)
    return _normalize_space("\n\n".join(chunks))


def _extract_text(path: Path) -> tuple[str | None, str | None]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        for sidecar in (
            path.with_suffix(".txt"),
            Path(f"{path}.txt"),
            path.with_name(f"{path.stem}_extracted.txt"),
        ):
            if sidecar.exists():
                return _normalize_space(sidecar.read_text(encoding="utf-8", errors="ignore")), None
        try:
            return _extract_pdf(path), None
        except Exception as exc:
            return None, f"PDF extraction failed: {exc}"
    if suffix == ".epub":
        try:
            return _extract_epub(path), None
        except Exception as exc:
            return None, f"EPUB extraction failed: {exc}"
    return None, "Format not supported locally yet. Provide PDF or EPUB for deterministic extraction."


def _find_source(book: ReferenceBook, downloads_dir: Path) -> Path | None:
    matches = sorted(
        path
        for path in downloads_dir.iterdir()
        if path.is_file() and re.search(book.pattern, path.name)
    )
    return matches[0] if matches else None


def import_books(
    downloads_dir: Path = DOWNLOADS_DIR,
    output_dir: Path = OUTPUT_DIR,
    index_path: Path = INDEX_PATH,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)

    books_payload = []
    imported = 0

    for book in BOOKS:
        source_path = _find_source(book, downloads_dir)
        if source_path is None:
            books_payload.append(
                {
                    "slug": book.slug,
                    "title": book.title,
                    "status": "missing_source",
                    "format_hint": book.format_hint,
                }
            )
            continue

        text, error = _extract_text(source_path)
        if text is None:
            books_payload.append(
                {
                    "slug": book.slug,
                    "title": book.title,
                    "status": "unsupported",
                    "format_hint": book.format_hint,
                    "source_path": str(source_path),
                    "error": error,
                }
            )
            continue

        output_path = output_dir / f"{book.slug}.txt"
        output_path.write_text(text, encoding="utf-8")
        imported += 1
        books_payload.append(
            {
                "slug": book.slug,
                "title": book.title,
                "status": "imported",
                "format_hint": book.format_hint,
                "source_path": str(source_path),
                "text_path": str(output_path),
                "word_count": len(re.findall(r"[A-Za-z0-9']+", text)),
            }
        )

    payload = {
        "version": 1,
        "description": "Locally imported reference books for Fortress side-brain and research harvesting.",
        "summary": {
            "configured_books": len(BOOKS),
            "imported_books": imported,
            "unsupported_books": sum(1 for item in books_payload if item["status"] == "unsupported"),
            "missing_books": sum(1 for item in books_payload if item["status"] == "missing_source"),
        },
        "books": books_payload,
    }
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import local reference books into Fortress.")
    parser.add_argument(
        "--downloads-dir",
        default=str(DOWNLOADS_DIR),
        help="Directory containing the original book files.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_DIR),
        help="Directory where extracted text files will be written.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = import_books(
        downloads_dir=Path(args.downloads_dir),
        output_dir=Path(args.output_dir),
        index_path=INDEX_PATH,
    )
    print(json.dumps(payload["summary"], indent=2))
    print(f"wrote {INDEX_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
