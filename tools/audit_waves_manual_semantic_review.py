#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
REVIEW_PATH = REPO_ROOT / "research/waves_manual_semantic_review.json"


def main() -> int:
    if not REVIEW_PATH.exists():
        print(json.dumps({"passed": False, "error": f"missing_review_file:{REVIEW_PATH}"}))
        return 1

    review = json.loads(REVIEW_PATH.read_text())
    plugins = review.get("plugins", [])
    issues: list[str] = []

    if len(plugins) != 252:
        issues.append(f"expected_252_plugins_got_{len(plugins)}")

    names = [plugin.get("plugin") for plugin in plugins]
    if len(set(names)) != len(names):
        issues.append("duplicate_plugin_entries")

    required_top_keys = {"plugin", "source_status", "review_status", "manual_semantics", "evidence"}
    for plugin in plugins:
        missing = sorted(required_top_keys - set(plugin))
        if missing:
            issues.append(f"{plugin.get('plugin','UNKNOWN')}:missing:{','.join(missing)}")
            continue
        if not plugin["review_status"].get("semantic_review_generated"):
            issues.append(f"{plugin['plugin']}:semantic_review_not_generated")
        if not plugin["manual_semantics"].get("overview") and plugin["source_status"] != "bundle_metadata_fallback":
            issues.append(f"{plugin['plugin']}:missing_overview")

    result = {
        "passed": not issues,
        "plugin_count": len(plugins),
        "issues": issues[:50],
        "source_status_breakdown": review.get("summary", {}).get("source_status_breakdown", {}),
        "confidence_breakdown": review.get("summary", {}).get("confidence_breakdown", {}),
    }
    print(json.dumps(result, indent=2))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
