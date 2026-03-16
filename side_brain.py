from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from src.brain import DEFAULT_INDEX_PATH, DEFAULT_LIBRARY_ROOT, SideBrain, SideBrainIndexError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fortress side-brain document pipeline")
    parser.add_argument(
        "--library-root",
        default=str(DEFAULT_LIBRARY_ROOT),
        help="Directory used when ingest is run without explicit paths.",
    )
    parser.add_argument(
        "--index-path",
        default=str(DEFAULT_INDEX_PATH),
        help="JSON index output path.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="Ingest supported documents into the local index")
    ingest.add_argument("paths", nargs="*", help="Files or directories to ingest")

    query = subparsers.add_parser("query", help="Search the side-brain index")
    query.add_argument("text", help="Search query")
    query.add_argument("--top-k", type=int, default=5, help="Number of hits to return")
    query.add_argument(
        "--context",
        action="store_true",
        help="Print a compact RAG-style context block instead of scored hits.",
    )

    context = subparsers.add_parser("context", help="Print a compact context block")
    context.add_argument("text", help="Search query")
    context.add_argument("--top-k", type=int, default=3, help="Number of chunks to include")

    subparsers.add_parser("status", help="Show current index status")
    return parser


def _print_hits(brain: SideBrain, text: str, top_k: int) -> int:
    hits = brain.search(text, limit=top_k)
    if not hits:
        print("No matching chunks found.")
        return 0

    for index, hit in enumerate(hits, start=1):
        print(f"{index}. {hit.title} [score={hit.score}]")
        print(f"   source: {Path(hit.source_path).name}")
        print(f"   chunk: {hit.chunk_id}")
        print(f"   snippet: {hit.snippet}")
    return 0


def _print_context(brain: SideBrain, text: str, top_k: int) -> int:
    context = brain.build_context(text, limit=top_k)
    print(context or "No matching chunks found.")
    return 0


def run(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    brain = SideBrain(
        library_root=Path(args.library_root),
        index_path=Path(args.index_path),
    )

    if args.command == "ingest":
        report = brain.ingest(args.paths)
        print(json.dumps(report, indent=2))
        return 0

    if args.command == "query":
        try:
            if args.context:
                return _print_context(brain, args.text, args.top_k)
            return _print_hits(brain, args.text, args.top_k)
        except SideBrainIndexError as exc:
            print(str(exc))
            return 1

    if args.command == "context":
        try:
            return _print_context(brain, args.text, args.top_k)
        except SideBrainIndexError as exc:
            print(str(exc))
            return 1

    if args.command == "status":
        print(json.dumps(brain.status(), indent=2))
        return 0

    parser.print_help()
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
