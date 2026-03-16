from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from src.brain.lessons import (
    DEFAULT_LESSONS_EXPORT_ROOT,
    DEFAULT_LESSONS_REGISTRY_PATH,
    LessonsLedger,
    LessonsLedgerError,
    format_lesson_hits,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fortress team lessons and mistake memory")
    parser.add_argument(
        "--registry-path",
        default=str(DEFAULT_LESSONS_REGISTRY_PATH),
        help="JSON registry for structured lessons.",
    )
    parser.add_argument(
        "--export-root",
        default=str(DEFAULT_LESSONS_EXPORT_ROOT),
        help="Markdown export directory for optional side-brain ingestion.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add = subparsers.add_parser("add", help="Record a new lesson learned")
    add.add_argument("--title", required=True, help="Short lesson title")
    add.add_argument("--scenario", default="", help="What situation produced the issue")
    add.add_argument("--problem", required=True, help="What went wrong")
    add.add_argument("--cause", required=True, help="Root cause")
    add.add_argument("--fix", required=True, help="What solved it")
    add.add_argument("--guardrail", required=True, help="How we avoid the repeat")
    add.add_argument("--tag", action="append", default=[], help="Lesson tag; repeat for multiple")
    add.add_argument("--plugin", action="append", default=[], help="Related plugin; repeat for multiple")
    add.add_argument("--file", action="append", default=[], help="Related file; repeat for multiple")
    add.add_argument("--resolved", action="store_true", help="Mark the lesson as already resolved.")
    add.add_argument("--source", default="manual", help="Origin of the lesson, for example manual or overnight_runner_auto.")

    query = subparsers.add_parser("query", help="Search past lessons")
    query.add_argument("text", help="Search query")
    query.add_argument("--top-k", type=int, default=5, help="Number of hits to return")

    list_cmd = subparsers.add_parser("list", help="List recent lessons")
    list_cmd.add_argument("--limit", type=int, default=20, help="Number of lessons to return")

    show = subparsers.add_parser("show", help="Show a single lesson")
    show.add_argument("lesson_id", help="Lesson id")

    subparsers.add_parser("status", help="Show lesson registry status")
    return parser


def run(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ledger = LessonsLedger(
        registry_path=Path(args.registry_path),
        export_root=Path(args.export_root),
    )

    if args.command == "add":
        result = ledger.add_lesson(
            title=args.title,
            scenario=args.scenario,
            problem=args.problem,
            root_cause=args.cause,
            fix=args.fix,
            guardrail=args.guardrail,
            tags=args.tag,
            related_plugins=args.plugin,
            related_files=args.file,
            resolved=args.resolved,
            source=args.source,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "query":
        print(format_lesson_hits(ledger.query(args.text, limit=args.top_k)))
        return 0

    if args.command == "list":
        print(json.dumps(ledger.list_lessons(limit=args.limit), indent=2))
        return 0

    if args.command == "show":
        try:
            print(json.dumps(ledger.get_lesson(args.lesson_id), indent=2))
            return 0
        except LessonsLedgerError as exc:
            print(str(exc))
            return 1

    if args.command == "status":
        print(json.dumps(ledger.status(), indent=2))
        return 0

    parser.print_help()
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
