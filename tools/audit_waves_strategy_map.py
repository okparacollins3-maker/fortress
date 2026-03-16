from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def main() -> None:
    strategy = _load("data/waves_strategy_map.json")
    explicit = _load("data/waves_explicit_theory_map.json")

    explicit_names = {entry["plugin"] for entry in explicit["plugins"]}
    strategy_plugins = strategy["plugins"]
    strategy_names = {entry["plugin"] for entry in strategy_plugins}

    uncovered = sorted(explicit_names - strategy_names)
    extra = sorted(strategy_names - explicit_names)
    invalid_primary = sorted(
        entry["plugin"]
        for entry in strategy_plugins
        if entry["primary_strategy_role"] not in {"surgeon", "character", "anchor", "space", "scope", "source"}
    )

    report = {
        "passed": not uncovered and not extra and not invalid_primary,
        "explicit_plugin_count": len(explicit_names),
        "strategy_plugin_count": len(strategy_names),
        "uncovered_plugins": uncovered,
        "unexpected_plugins": extra,
        "invalid_primary_roles": invalid_primary,
        "summary": strategy["summary"],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
