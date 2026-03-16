#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.mix.manual_semantic_review import ManualSemanticReviewer

OUTPUT_JSON = REPO_ROOT / "research/waves_manual_semantic_review.json"
OUTPUT_MD = REPO_ROOT / "research/waves_manual_semantic_review_summary.md"


def build_summary_md(review: dict) -> str:
    summary = review["summary"]
    lines = [
        "# Waves Manual Semantic Review",
        "",
        f"- Runtime plugins: `{summary['runtime_plugins']}`",
        f"- Semantic reviews generated: `{summary['semantic_reviews']}`",
        "",
        "## Source Status Breakdown",
        "",
    ]
    for key, value in sorted(summary["source_status_breakdown"].items()):
        lines.append(f"- `{key}`: `{value}`")
    lines.extend(
        [
            "",
            "## Confidence Breakdown",
            "",
        ]
    )
    for key, value in sorted(summary["confidence_breakdown"].items()):
        lines.append(f"- `{key}`: `{value}`")

    gap_plugins = summary.get("gap_plugins", [])
    lines.extend(
        [
            "",
            "## Plugins With Gaps",
            "",
            f"- Count: `{summary['plugins_with_gaps']}`",
        ]
    )
    if gap_plugins:
        for name in gap_plugins:
            lines.append(f"- `{name}`")
    else:
        lines.append("- None")

    return "\n".join(lines) + "\n"


def main() -> None:
    reviewer = ManualSemanticReviewer()
    review = reviewer.build_all_reviews()
    OUTPUT_JSON.write_text(json.dumps(review, indent=2))
    OUTPUT_MD.write_text(build_summary_md(review))
    print(json.dumps(review["summary"], indent=2))
    print(f"wrote {OUTPUT_JSON}")
    print(f"wrote {OUTPUT_MD}")


if __name__ == "__main__":
    main()
