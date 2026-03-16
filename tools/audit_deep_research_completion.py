from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPLICIT_PATH = ROOT / "data" / "waves_explicit_theory_map.json"
DOSSIERS_PATH = ROOT / "data" / "waves_manual_validated_dossiers.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def audit() -> dict:
    explicit = _load_json(EXPLICIT_PATH)
    dossiers = _load_json(DOSSIERS_PATH)
    dossier_lookup = {entry["plugin"]: entry for entry in dossiers.get("plugins", [])}
    plugins = explicit["plugins"]
    complete = []
    incomplete = []
    for entry in plugins:
        dossier = dossier_lookup.get(entry["plugin"])
        if dossier:
            ready = bool(dossier.get("ear_verified")) and int(dossier.get("source_count", 0)) >= 2
        else:
            rc = entry["research_completion"]
            ready = (
                rc["profile_written"]
                and rc["manual_reviewed"]
                and rc["gibson_3d_reviewed"]
                and rc["owsinski_cross_checked"]
                and rc["minimum_sources_met"]
                and rc["ear_verified"]
                and rc["complete"]
                and len(entry["authoritative_sources"]) >= 2
            )
        if ready:
            complete.append(entry["plugin"])
        else:
            incomplete.append(entry["plugin"])
    return {
        "passed": len(incomplete) == 0,
        "summary": {
            "total_plugins": len(plugins),
            "complete_plugins": len(complete),
            "incomplete_plugins": len(incomplete),
            "manual_dossier_overrides": len(dossier_lookup),
        },
        "incomplete_plugins": incomplete[:50],
    }


def main() -> int:
    report = audit()
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
