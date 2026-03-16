from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from typing import Any, Iterable, Sequence
import zipfile

from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIBRARY_ROOT = REPO_ROOT / "research" / "side_brain" / "books"
DEFAULT_INDEX_PATH = REPO_ROOT / "runtime" / "side_brain" / "index.json"
SUPPORTED_SUFFIXES = {".txt", ".md", ".pdf", ".epub"}

_PDF_ARTIFACTS = (
    "endstream",
    "endobj",
    "/type /page",
    "flatedecode",
    "xref",
    "startxref",
)


class DocumentExtractionError(RuntimeError):
    """Raised when a source cannot be converted into searchable text."""


class SideBrainIndexError(RuntimeError):
    """Raised when the side-brain index is missing or invalid."""


@dataclass(frozen=True)
class SideBrainSearchHit:
    score: float
    title: str
    source_path: str
    source_type: str
    last_modified: str
    chunk_id: str
    chunk_index: int
    snippet: str
    text: str


def _normalize_space(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _timestamp_to_utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(microsecond=0).isoformat()


def _make_snippet(text: str, max_chars: int = 220) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


def _looks_like_heading(line: str) -> bool:
    stripped = line.strip().strip("#").strip()
    if not stripped:
        return False
    words = stripped.split()
    if len(words) > 10:
        return False
    if re.fullmatch(r"[A-Z0-9 /:&'().-]+", stripped) and any(ch.isalpha() for ch in stripped):
        return True
    return stripped == stripped.title() and sum(ch.isalpha() for ch in stripped) >= 4


def _best_snippet(text: str, query_tokens: Sequence[str], max_chars: int = 220) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if not compact:
        return ""
    lowered = compact.lower()
    positions = [lowered.find(token) for token in query_tokens if token]
    positions = [position for position in positions if position >= 0]
    if not positions:
        return _make_snippet(compact, max_chars=max_chars)
    start = max(0, min(positions) - 60)
    end = min(len(compact), start + max_chars)
    snippet = compact[start:end].strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(compact):
        snippet = snippet.rstrip() + "..."
    return snippet


def _looks_like_extracted_text(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if lowered.startswith("%pdf-"):
        return False
    if any(lowered.count(marker) >= 2 for marker in _PDF_ARTIFACTS):
        return False
    if "\x00" in stripped:
        return False
    alpha_tokens = re.findall(r"[A-Za-z]{2,}", stripped)
    if len(alpha_tokens) < 8:
        return False
    printable = sum(1 for ch in stripped if ch.isprintable() or ch in "\n\t")
    return printable / max(len(stripped), 1) > 0.96


class SideBrain:
    """Local document chunking and retrieval pipeline for Fortress."""

    def __init__(
        self,
        library_root: Path = DEFAULT_LIBRARY_ROOT,
        index_path: Path = DEFAULT_INDEX_PATH,
    ) -> None:
        self.library_root = Path(library_root)
        self.index_path = Path(index_path)

    def ingest(self, sources: Sequence[Path | str] | None = None) -> dict[str, Any]:
        resolved_sources = self.discover_sources(sources)
        self.library_root.mkdir(parents=True, exist_ok=True)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

        documents: list[dict[str, Any]] = []
        chunks: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []

        for source_path in resolved_sources:
            try:
                raw_text = self.extract_text(source_path)
            except DocumentExtractionError as exc:
                failures.append({"source_path": str(source_path), "error": str(exc)})
                continue

            text = _normalize_space(raw_text)
            if not text:
                failures.append(
                    {
                        "source_path": str(source_path),
                        "error": "No searchable text was extracted from this source.",
                    }
                )
                continue

            title = self._infer_title(source_path, text)
            doc_id = self._document_id(source_path)
            chunk_texts = self.chunk_text(text)
            token_count = len(_tokenize(text))
            source_type = source_path.suffix.lower().lstrip(".")
            last_modified = _timestamp_to_utc(source_path.stat().st_mtime)
            documents.append(
                {
                    "doc_id": doc_id,
                    "title": title,
                    "source_path": str(source_path),
                    "source_type": source_type,
                    "last_modified": last_modified,
                    "word_count": token_count,
                    "chunk_count": len(chunk_texts),
                }
            )

            for index, chunk_text in enumerate(chunk_texts):
                term_counts = Counter(_tokenize(chunk_text))
                chunks.append(
                    {
                        "chunk_id": f"{doc_id}:{index}",
                        "doc_id": doc_id,
                        "chunk_index": index,
                        "title": title,
                        "source_path": str(source_path),
                        "source_type": source_type,
                        "last_modified": last_modified,
                        "text": chunk_text,
                        "snippet": _make_snippet(chunk_text),
                        "term_counts": dict(term_counts),
                    }
                )

        payload = {
            "created_at": _utc_now(),
            "library_root": str(self.library_root),
            "document_count": len(documents),
            "chunk_count": len(chunks),
            "documents": documents,
            "chunks": chunks,
            "failures": failures,
        }
        self.index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return {
            "document_count": len(documents),
            "chunk_count": len(chunks),
            "failures": failures,
            "index_path": str(self.index_path),
        }

    def discover_sources(
        self, sources: Sequence[Path | str] | None = None
    ) -> list[Path]:
        if not sources:
            candidates: Iterable[Path] = self.library_root.rglob("*") if self.library_root.exists() else []
        else:
            expanded: list[Path] = []
            for item in sources:
                path = Path(item)
                if path.is_dir():
                    expanded.extend(path.rglob("*"))
                else:
                    expanded.append(path)
            candidates = expanded

        resolved = sorted(
            {
                path.resolve()
                for path in candidates
                if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
            }
        )
        sidecar_paths = {
            sidecar.resolve()
            for pdf_path in resolved
            if pdf_path.suffix.lower() == ".pdf"
            for sidecar in self._pdf_sidecar_candidates(pdf_path)
        }
        return [path for path in resolved if path not in sidecar_paths]

    def extract_text(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".epub":
            return self._extract_epub_text(path)
        if suffix == ".pdf":
            return self._extract_pdf_text(path)
        raise DocumentExtractionError(
            f"Unsupported format '{suffix}'. Supported formats: {sorted(SUPPORTED_SUFFIXES)}"
        )

    def chunk_text(self, text: str, max_chars: int = 900) -> list[str]:
        sections = self._split_sections(text)
        if not sections:
            return []

        chunks: list[str] = []
        current: list[str] = []
        current_size = 0

        for section in sections:
            if len(section) > max_chars:
                section_parts = self._split_long_section(section, max_chars=max_chars)
            else:
                section_parts = [section]

            for part in section_parts:
                additional = len(part) + (2 if current else 0)
                if current and current_size + additional > max_chars:
                    chunks.append("\n\n".join(current).strip())
                    current = [part]
                    current_size = len(part)
                    continue
                current.append(part)
                current_size += additional

        if current:
            chunks.append("\n\n".join(current).strip())
        return chunks

    def load_index(self) -> dict[str, Any]:
        if not self.index_path.exists():
            raise SideBrainIndexError(
                f"Missing side-brain index at {self.index_path}. Run ingest first."
            )
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def search(self, query: str, limit: int = 5) -> list[SideBrainSearchHit]:
        payload = self.load_index()
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        chunks = payload.get("chunks", [])
        if not chunks:
            return []

        doc_map = {
            document["doc_id"]: document for document in payload.get("documents", [])
        }
        document_frequency = Counter()
        for chunk in chunks:
            document_frequency.update(chunk.get("term_counts", {}).keys())

        query_phrase = _normalize_space(query).lower()
        total_chunks = max(len(chunks), 1)
        hits: list[SideBrainSearchHit] = []

        for chunk in chunks:
            term_counts = chunk.get("term_counts", {})
            matched_tokens = 0
            score = 0.0
            for token in query_tokens:
                count = int(term_counts.get(token, 0))
                if not count:
                    continue
                matched_tokens += 1
                idf = math.log((total_chunks + 1) / (document_frequency[token] + 1)) + 1
                score += min(count, 3) * idf

            if not matched_tokens:
                continue

            lowered = chunk["text"].lower()
            if query_phrase and query_phrase in lowered:
                score += 3.0
            if matched_tokens == len(set(query_tokens)):
                score += 1.5

            title_tokens = set(_tokenize(chunk.get("title", "")))
            if title_tokens and title_tokens.intersection(query_tokens):
                score += 0.5

            doc = doc_map.get(chunk["doc_id"], {})
            hits.append(
                SideBrainSearchHit(
                    score=round(score, 4),
                    title=doc.get("title", chunk.get("title", "untitled")),
                    source_path=doc.get("source_path", chunk.get("source_path", "")),
                    source_type=doc.get("source_type", chunk.get("source_type", "")),
                    last_modified=doc.get("last_modified", chunk.get("last_modified", "")),
                    chunk_id=chunk["chunk_id"],
                    chunk_index=int(chunk["chunk_index"]),
                    snippet=_best_snippet(chunk["text"], query_tokens),
                    text=chunk["text"],
                )
            )

        return sorted(
            hits,
            key=lambda item: (-item.score, item.title.lower(), item.chunk_index),
        )[:limit]

    def build_context(self, query: str, limit: int = 3) -> str:
        hits = self.search(query, limit=limit)
        if not hits:
            return ""

        blocks = []
        for index, hit in enumerate(hits, start=1):
            blocks.append(
                f"[{index}] {hit.title}\n"
                f"Source: {Path(hit.source_path).name}\n"
                f"Chunk: {hit.chunk_id}\n"
                f"Excerpt: {hit.snippet}"
            )
        return "\n\n".join(blocks)

    def status(self) -> dict[str, Any]:
        if not self.index_path.exists():
            return {
                "document_count": 0,
                "chunk_count": 0,
                "failures": [],
                "index_path": str(self.index_path),
            }
        payload = self.load_index()
        return {
            "document_count": int(payload.get("document_count", 0)),
            "chunk_count": int(payload.get("chunk_count", 0)),
            "failures": payload.get("failures", []),
            "index_path": str(self.index_path),
        }

    def _document_id(self, path: Path) -> str:
        digest = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:10]
        return f"{_slugify(path.stem)}-{digest}"

    def _infer_title(self, path: Path, text: str) -> str:
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                return stripped.lstrip("#").strip()
            if len(stripped) <= 80 and _looks_like_heading(stripped):
                return stripped
            break
        return path.stem.replace("_", " ").replace("-", " ").strip()

    def _split_sections(self, text: str) -> list[str]:
        lines = text.splitlines()
        sections: list[str] = []
        current: list[str] = []

        for line in lines:
            stripped = line.strip()
            if not stripped:
                if current:
                    sections.append(" ".join(current).strip())
                    current = []
                continue

            if _looks_like_heading(stripped) and current:
                sections.append(" ".join(current).strip())
                current = [stripped]
                continue

            current.append(stripped)

        if current:
            sections.append(" ".join(current).strip())
        return [section for section in sections if section]

    def _split_long_section(self, text: str, max_chars: int = 900) -> list[str]:
        words = text.split()
        if not words:
            return []
        approx_words = max(80, max_chars // 6)
        overlap_words = min(25, approx_words // 4)
        step = max(20, approx_words - overlap_words)
        parts: list[str] = []
        start = 0
        while start < len(words):
            chunk_words = words[start : start + approx_words]
            if not chunk_words:
                break
            parts.append(" ".join(chunk_words))
            if start + approx_words >= len(words):
                break
            start += step
        return parts

    def _extract_pdf_text(self, path: Path) -> str:
        try:
            reader = PdfReader(str(path))
            pages = [(page.extract_text() or "") for page in reader.pages]
            output = _normalize_space("\n\n".join(pages))
            if _looks_like_extracted_text(output):
                return output
        except Exception:
            pass

        commands = [
            ["pdftotext", str(path), "-"],
            ["textutil", "-convert", "txt", "-stdout", str(path)],
        ]
        for command in commands:
            try:
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                continue
            output = (result.stdout or "").strip()
            if result.returncode == 0 and _looks_like_extracted_text(output):
                return output

        for sidecar in self._pdf_sidecar_candidates(path):
            if not sidecar.exists():
                continue
            text = sidecar.read_text(encoding="utf-8", errors="ignore")
            if _looks_like_extracted_text(text):
                return text

        raise DocumentExtractionError(
            "PDF text extraction failed. Use a text-readable PDF with pdftotext "
            "available, or add a sidecar .txt file next to the PDF."
        )

    def _extract_epub_text(self, path: Path) -> str:
        try:
            with zipfile.ZipFile(path) as archive:
                names = [
                    name
                    for name in archive.namelist()
                    if name.lower().endswith((".xhtml", ".html", ".htm", ".xml"))
                ]
                chunks = []
                for name in names:
                    raw = archive.read(name).decode("utf-8", errors="ignore")
                    text = re.sub(r"<[^>]+>", " ", raw)
                    text = re.sub(r"&nbsp;", " ", text, flags=re.IGNORECASE)
                    text = re.sub(r"&amp;", "&", text, flags=re.IGNORECASE)
                    text = re.sub(r"\s+", " ", text)
                    text = text.strip()
                    if text:
                        chunks.append(text)
                output = _normalize_space("\n\n".join(chunks))
                if _looks_like_extracted_text(output):
                    return output
        except Exception as exc:
            raise DocumentExtractionError(f"EPUB extraction failed: {exc}") from exc

        raise DocumentExtractionError(
            "EPUB extraction failed. The archive was readable but no usable text was recovered."
        )

    def _pdf_sidecar_candidates(self, path: Path) -> list[Path]:
        return [
            path.with_suffix(".txt"),
            Path(f"{path}.txt"),
            path.with_name(f"{path.stem}_extracted.txt"),
        ]
