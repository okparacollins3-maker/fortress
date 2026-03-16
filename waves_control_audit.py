from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

from src.logic.bridge import LogicBridge


def main() -> None:
    bridge = LogicBridge(strict_verify=False)
    profiles = bridge._load_waves_profiles()  # noqa: SLF001 - explicit audit usage

    # Deduplicate aliases by canonical registry key.
    unique_profiles: dict[str, object] = {}
    for profile in profiles:
        key = re.sub(r"[^a-z0-9]+", "_", profile.name.strip().lower()).strip("_")
        if key not in unique_profiles:
            unique_profiles[key] = profile

    kind_counts: Counter[str] = Counter()
    total_controls = 0
    controls_missing_rect = 0
    controls_with_trigger_range = 0

    for profile in unique_profiles.values():
        for spec in profile.parameters.values():
            total_controls += 1
            kind_counts[(spec.ui_control_kind or "unknown").lower()] += 1
            if spec.ui_rect is None:
                controls_missing_rect += 1
            if spec.minimum == 0.0 and spec.maximum == 1.0:
                controls_with_trigger_range += 1

    largest = sorted(
        unique_profiles.values(),
        key=lambda item: len(item.parameters),
        reverse=True,
    )[:10]

    payload = {
        "summary": {
            "profile_count": len(unique_profiles),
            "total_controls": total_controls,
            "controls_missing_rect": controls_missing_rect,
            "controls_unit_range_0_1": controls_with_trigger_range,
        },
        "kind_counts": dict(kind_counts),
        "largest_profiles": [
            {"plugin": profile.name, "controls": len(profile.parameters)}
            for profile in largest
        ],
    }

    output = Path("runtime") / "waves" / "control_audit.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("Waves Control Audit")
    for key, value in payload["summary"].items():
        print(f"- {key}: {value}")
    print("- kind_counts:")
    for kind, count in sorted(kind_counts.items(), key=lambda item: (-item[1], item[0])):
        print(f"  - {kind}: {count}")
    print(f"- output: {output.resolve()}")


if __name__ == "__main__":
    main()
