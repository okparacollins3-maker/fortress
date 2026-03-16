from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LESSONS_REGISTRY_PATH = REPO_ROOT / "research" / "team_lessons.json"
DEFAULT_LESSONS_EXPORT_ROOT = REPO_ROOT / "research" / "side_brain" / "books" / "team_lessons"


class LessonsLedgerError(RuntimeError):
    """Raised when the lessons ledger is missing or invalid."""


@dataclass(frozen=True)
class LessonSearchHit:
    lesson_id: str
    score: float
    title: str
    tags: tuple[str, ...]
    guardrail: str
    fix: str
    updated_at: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _normalize_sequence(values: Sequence[str] | None) -> list[str]:
    if not values:
        return []
    cleaned = []
    seen = set()
    for value in values:
        for part in str(value).split(","):
            item = _normalize_text(part)
            if not item:
                continue
            lowered = item.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            cleaned.append(item)
    return cleaned


def _make_snippet(text: str, max_chars: int = 180) -> str:
    compact = _normalize_text(text)
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


class LessonsLedger:
    """Structured project memory so repeated mistakes turn into reusable guardrails."""

    def __init__(
        self,
        registry_path: Path = DEFAULT_LESSONS_REGISTRY_PATH,
        export_root: Path = DEFAULT_LESSONS_EXPORT_ROOT,
    ) -> None:
        self.registry_path = Path(registry_path)
        self.export_root = Path(export_root)

    def _empty_payload(self) -> dict[str, Any]:
        timestamp = _utc_now()
        return {
            "version": 1,
            "created_at": timestamp,
            "updated_at": timestamp,
            "lessons": [],
        }

    def load(self) -> dict[str, Any]:
        if not self.registry_path.exists():
            return self._empty_payload()
        return json.loads(self.registry_path.read_text(encoding="utf-8"))

    def save(self, payload: dict[str, Any]) -> None:
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        self.export_root.mkdir(parents=True, exist_ok=True)
        payload["updated_at"] = _utc_now()
        self.registry_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def status(self) -> dict[str, Any]:
        payload = self.load()
        lessons = payload.get("lessons", [])
        tag_counter = Counter(tag for lesson in lessons for tag in lesson.get("tags", []))
        return {
            "lesson_count": len(lessons),
            "registry_path": str(self.registry_path),
            "export_root": str(self.export_root),
            "exported_markdown_count": len(list(self.export_root.glob("*.md"))) if self.export_root.exists() else 0,
            "top_tags": [tag for tag, _count in tag_counter.most_common(8)],
        }

    def list_lessons(self, limit: int = 20) -> list[dict[str, Any]]:
        payload = self.load()
        lessons = sorted(
            payload.get("lessons", []),
            key=lambda item: (item.get("updated_at", ""), item.get("id", "")),
            reverse=True,
        )
        output = []
        for lesson in lessons[:limit]:
            output.append(
                {
                    "id": lesson["id"],
                    "title": lesson["title"],
                    "tags": list(lesson.get("tags", [])),
                    "guardrail": lesson["guardrail"],
                    "resolved": bool(lesson.get("resolved", False)),
                    "updated_at": lesson["updated_at"],
                }
            )
        return output

    def get_lesson(self, lesson_id: str) -> dict[str, Any]:
        payload = self.load()
        for lesson in payload.get("lessons", []):
            if lesson["id"] == lesson_id:
                return lesson
        raise LessonsLedgerError(f"Unknown lesson id: {lesson_id}")

    def add_lesson(
        self,
        *,
        title: str,
        scenario: str = "",
        problem: str,
        root_cause: str,
        fix: str,
        guardrail: str,
        tags: Sequence[str] | None = None,
        related_plugins: Sequence[str] | None = None,
        related_files: Sequence[str] | None = None,
        resolved: bool = False,
        source: str = "manual",
    ) -> dict[str, Any]:
        payload = self.load()
        lessons = list(payload.get("lessons", []))

        normalized_tags = _normalize_sequence(tags)
        normalized_plugins = _normalize_sequence(related_plugins)
        normalized_files = _normalize_sequence(related_files)

        duplicate_query = " ".join([title, problem, root_cause, guardrail]).strip()
        possible_duplicates = [
            {
                "id": hit.lesson_id,
                "title": hit.title,
                "score": hit.score,
                "guardrail": hit.guardrail,
            }
            for hit in self.query(duplicate_query, limit=3, lessons=lessons)
            if hit.score >= 6.0
        ]

        lesson_id = self._next_id(lessons, title)
        timestamp = _utc_now()
        document_path = self.export_root / f"{lesson_id}.md"
        lesson = {
            "id": lesson_id,
            "title": _normalize_text(title),
            "scenario": _normalize_text(scenario),
            "problem": _normalize_text(problem),
            "root_cause": _normalize_text(root_cause),
            "fix": _normalize_text(fix),
            "guardrail": _normalize_text(guardrail),
            "tags": normalized_tags,
            "related_plugins": normalized_plugins,
            "related_files": normalized_files,
            "resolved": bool(resolved),
            "source": _normalize_text(source) or "manual",
            "created_at": timestamp,
            "updated_at": timestamp,
            "document_path": str(document_path),
        }
        lessons.append(lesson)
        payload["lessons"] = lessons
        self._write_markdown(lesson)
        self.save(payload)

        return {
            "saved": True,
            "lesson": lesson,
            "possible_duplicates": possible_duplicates,
            "side_brain_sync_hint": "Run `python3.11 main.py brain ingest` to re-index exported lesson markdown.",
        }

    def query(
        self,
        text: str,
        limit: int = 5,
        *,
        lessons: Sequence[dict[str, Any]] | None = None,
    ) -> list[LessonSearchHit]:
        records = list(lessons) if lessons is not None else list(self.load().get("lessons", []))
        query_tokens = _tokenize(text)
        if not query_tokens:
            return []

        hits: list[LessonSearchHit] = []
        phrase = _normalize_text(text).lower()
        for lesson in records:
            title = lesson.get("title", "")
            tags = tuple(lesson.get("tags", []))
            search_fields = {
                "title": title,
                "scenario": lesson.get("scenario", ""),
                "problem": lesson.get("problem", ""),
                "root_cause": lesson.get("root_cause", ""),
                "fix": lesson.get("fix", ""),
                "guardrail": lesson.get("guardrail", ""),
                "tags": " ".join(tags),
                "related_plugins": " ".join(lesson.get("related_plugins", [])),
                "related_files": " ".join(lesson.get("related_files", [])),
            }
            score = 0.0
            for token in query_tokens:
                if token in _tokenize(search_fields["title"]):
                    score += 4.0
                if token in _tokenize(search_fields["guardrail"]):
                    score += 3.0
                if token in _tokenize(search_fields["fix"]):
                    score += 2.5
                if token in _tokenize(search_fields["problem"]):
                    score += 2.0
                if token in _tokenize(search_fields["root_cause"]):
                    score += 2.0
                if token in _tokenize(search_fields["scenario"]):
                    score += 1.5
                if token in _tokenize(search_fields["tags"]):
                    score += 4.5
                if token in _tokenize(search_fields["related_plugins"]):
                    score += 3.0
                if token in _tokenize(search_fields["related_files"]):
                    score += 1.5

            combined_text = " ".join(search_fields.values()).lower()
            if phrase and phrase in combined_text:
                score += 6.0
            if score <= 0:
                continue

            hits.append(
                LessonSearchHit(
                    lesson_id=lesson["id"],
                    score=round(score, 2),
                    title=title,
                    tags=tags,
                    guardrail=lesson.get("guardrail", ""),
                    fix=lesson.get("fix", ""),
                    updated_at=lesson.get("updated_at", ""),
                )
            )

        hits.sort(key=lambda item: (-item.score, item.updated_at, item.lesson_id), reverse=False)
        return hits[:limit]

    def _next_id(self, lessons: Sequence[dict[str, Any]], title: str) -> str:
        next_number = len(lessons) + 1
        return f"lesson-{next_number:03d}-{_slugify(title)[:36]}"

    def _write_markdown(self, lesson: dict[str, Any]) -> None:
        self.export_root.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# {lesson['title']}",
            "",
            f"- Lesson ID: {lesson['id']}",
            f"- Created: {lesson['created_at']}",
            f"- Tags: {', '.join(lesson.get('tags', [])) or 'none'}",
            f"- Related plugins: {', '.join(lesson.get('related_plugins', [])) or 'none'}",
            f"- Related files: {', '.join(lesson.get('related_files', [])) or 'none'}",
            f"- Resolved: {'yes' if lesson.get('resolved', False) else 'no'}",
            f"- Source: {lesson.get('source', 'manual')}",
            "",
            "## Scenario",
            lesson.get("scenario") or "Not specified.",
            "",
            "## Problem",
            lesson["problem"],
            "",
            "## Root Cause",
            lesson["root_cause"],
            "",
            "## Fix",
            lesson["fix"],
            "",
            "## Guardrail",
            lesson["guardrail"],
            "",
        ]
        document_path = Path(lesson["document_path"])
        document_path.write_text("\n".join(lines), encoding="utf-8")


def format_lesson_hits(hits: Sequence[LessonSearchHit]) -> str:
    if not hits:
        return "No matching lessons found."

    lines: list[str] = []
    for index, hit in enumerate(hits, start=1):
        lines.append(f"{index}. {hit.title} [score={hit.score}]")
        lines.append(f"   id: {hit.lesson_id}")
        lines.append(f"   tags: {', '.join(hit.tags) or 'none'}")
        lines.append(f"   guardrail: {_make_snippet(hit.guardrail)}")
        lines.append(f"   fix: {_make_snippet(hit.fix)}")
    return "\n".join(lines)
