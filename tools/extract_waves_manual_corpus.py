from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = ROOT / "reports" / "waves_local_manuals_inventory_2026-03-14.json"
TEXT_DIR = ROOT / "research" / "waves_manual_text"
INDEX_PATH = ROOT / "research" / "waves_manual_corpus_index.json"
SUMMARY_PATH = ROOT / "research" / "waves_manual_corpus_summary.md"


ALIASES = {
    "ARPlates": ("abbey road reverb plates", "abbey road plates"),
    "RVox": ("rvox", "renaissance vox"),
    "IR-L": ("ir-l", "ir-1"),
    "WavesTune": ("waves tune",),
    "WavesTune LT": ("waves tune", "waves tune lt"),
    "Waves Tune Real-Time": ("waves tune real-time",),
    "Dorrough Surround 5.0": ("dorrough",),
    "Dorrough Surround 5.1": ("dorrough",),
    "CLA Nx": ("cla nx", "nx"),
    "Abbey Road Studio 3": ("abbey road studio 3",),
}

PENALTY_TOKENS = (
    "headmodelinghelp",
    "waves360",
    "system guide",
    "setupguide",
    "interfacemanual",
)


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def plugin_tokens(plugin: str) -> tuple[str, ...]:
    base = [plugin]
    base.extend(ALIASES.get(plugin, ()))
    return tuple(normalize(item) for item in base)


def score_pdf(plugin: str, pdf_path: str) -> tuple[int, int, str]:
    path = Path(pdf_path)
    name = path.stem.lower()
    normalized_name = normalize(name)
    tokens = plugin_tokens(plugin)
    score = 0
    for token in tokens:
        if not token:
            continue
        if token == normalized_name:
            score += 200
        elif token in normalized_name:
            score += 80
    for token in PENALTY_TOKENS:
        if token in normalized_name:
            score -= 40
    # Prefer shorter direct paths in the plugin bundle over nested helper docs.
    depth_penalty = len(path.parts)
    return (-score, depth_penalty, str(path))


def choose_best_pdf(plugin: str, pdfs: Iterable[str]) -> str | None:
    candidates = sorted(set(pdfs))
    if not candidates:
        return None
    ranked = sorted(candidates, key=lambda item: score_pdf(plugin, item))
    return ranked[0]


def extract_pdf_text(pdf_path: Path) -> dict[str, object]:
    reader = PdfReader(str(pdf_path))
    pages: list[dict[str, object]] = []
    full_text_parts: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text = text.replace("\x00", "").strip()
        pages.append(
            {
                "page_number": index,
                "char_count": len(text),
                "word_count": len(text.split()),
            }
        )
        full_text_parts.append(text)
    full_text = "\n\n".join(part for part in full_text_parts if part)
    return {
        "page_count": len(reader.pages),
        "text": full_text,
        "pages": pages,
        "char_count": len(full_text),
        "word_count": len(full_text.split()),
        "line_count": len(full_text.splitlines()),
    }


def top_heading_candidates(text: str, limit: int = 12) -> list[str]:
    headings: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if len(stripped) < 3 or len(stripped) > 80:
            continue
        if stripped.lower() == stripped:
            continue
        if stripped.count(" ") > 10:
            continue
        if any(char.isdigit() for char in stripped[:2]):
            continue
        if stripped in headings:
            continue
        headings.append(stripped)
        if len(headings) >= limit:
            break
    return headings


def main() -> int:
    inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
    TEXT_DIR.mkdir(parents=True, exist_ok=True)

    index_entries: list[dict[str, object]] = []
    total_pages = 0
    total_words = 0
    total_chars = 0
    extracted = 0
    missing = 0
    failures = 0

    for item in inventory["plugins"]:
        plugin = item["plugin"]
        best_pdf = choose_best_pdf(plugin, item["pdfs"])
        text_path = TEXT_DIR / f"{slugify(plugin)}.txt"
        if best_pdf is None:
            index_entries.append(
                {
                    "plugin": plugin,
                    "status": "missing_pdf",
                    "manual_path": None,
                    "text_path": None,
                    "page_count": 0,
                    "char_count": 0,
                    "word_count": 0,
                    "headings": [],
                }
            )
            missing += 1
            continue

        try:
            extracted_pdf = extract_pdf_text(Path(best_pdf))
            text_path.write_text(extracted_pdf["text"], encoding="utf-8")
            headings = top_heading_candidates(extracted_pdf["text"])
            index_entries.append(
                {
                    "plugin": plugin,
                    "status": "extracted",
                    "manual_path": best_pdf,
                    "text_path": str(text_path),
                    "page_count": extracted_pdf["page_count"],
                    "char_count": extracted_pdf["char_count"],
                    "word_count": extracted_pdf["word_count"],
                    "line_count": extracted_pdf["line_count"],
                    "headings": headings,
                }
            )
            extracted += 1
            total_pages += int(extracted_pdf["page_count"])
            total_words += int(extracted_pdf["word_count"])
            total_chars += int(extracted_pdf["char_count"])
        except Exception as exc:
            index_entries.append(
                {
                    "plugin": plugin,
                    "status": "extract_failed",
                    "manual_path": best_pdf,
                    "text_path": None,
                    "page_count": 0,
                    "char_count": 0,
                    "word_count": 0,
                    "headings": [],
                    "error": str(exc),
                }
            )
            failures += 1

    payload = {
        "summary": {
            "runtime_plugins": len(inventory["plugins"]),
            "extracted_plugins": extracted,
            "missing_pdf_plugins": missing,
            "failed_extractions": failures,
            "total_pages": total_pages,
            "total_words": total_words,
            "total_characters": total_chars,
        },
        "plugins": index_entries,
    }
    INDEX_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    missing_plugins = [entry["plugin"] for entry in index_entries if entry["status"] == "missing_pdf"]
    failed_plugins = [entry["plugin"] for entry in index_entries if entry["status"] == "extract_failed"]
    summary_lines = [
        "# Waves Manual Corpus Summary",
        "",
        f"- Runtime plugins: `{payload['summary']['runtime_plugins']}`",
        f"- Extracted manuals: `{payload['summary']['extracted_plugins']}`",
        f"- Missing manuals: `{payload['summary']['missing_pdf_plugins']}`",
        f"- Failed extractions: `{payload['summary']['failed_extractions']}`",
        f"- Total pages: `{payload['summary']['total_pages']}`",
        f"- Total words: `{payload['summary']['total_words']}`",
        f"- Total characters: `{payload['summary']['total_characters']}`",
        "",
        "## Missing Manuals",
        "",
    ]
    if missing_plugins:
        summary_lines.extend(f"- `{name}`" for name in missing_plugins)
    else:
        summary_lines.append("- none")
    summary_lines.extend(["", "## Failed Extractions", ""])
    if failed_plugins:
        summary_lines.extend(f"- `{name}`" for name in failed_plugins)
    else:
        summary_lines.append("- none")
    SUMMARY_PATH.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    print(INDEX_PATH)
    print(json.dumps(payload["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
