from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from logic_insert_robust import LogicInsertLoader

PROJECT_ROOT = Path(__file__).resolve().parent
RUNTIME_DIR = PROJECT_ROOT / "runtime" / "waves"

REMAINING_STANDARD_FX = [
    "WavesTune LT",
    "Dorrough Surround 5.0",
    "Dorrough Surround 5.1",
    "Spherix Immersive Compressor",
    "Spherix Immersive Limiter",
]


def _find_empty_slots(loader: LogicInsertLoader, count: int) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for track in loader.inspect_tracks():
        for slot_index, row in enumerate(track.get("rows", [])):
            if row.get("state") != "empty":
                continue
            found.append((int(track["track_index"]), slot_index))
            if len(found) >= count:
                return found
    return found


def _host_requirement(plugin_name: str) -> str:
    lowered = plugin_name.lower()
    if "dorrough surround" in lowered:
        return "surround"
    if "spherix" in lowered or "immersive" in lowered:
        return "immersive"
    return "stereo"


def run() -> dict[str, object]:
    loader = LogicInsertLoader()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results: list[dict[str, object]] = []

    empty_slots = _find_empty_slots(loader, 8)
    empty_iter = iter(empty_slots)

    for plugin in REMAINING_STANDARD_FX:
        host_requirement = _host_requirement(plugin)
        if host_requirement != "stereo":
            results.append(
                {
                    "plugin": plugin,
                    "status": "blocked",
                    "reason": f"requires_{host_requirement}_host_path",
                }
            )
            continue
        try:
            track_index, slot = next(empty_iter)
        except StopIteration:
            results.append(
                {
                    "plugin": plugin,
                    "status": "blocked",
                    "reason": "no_empty_stereo_slots_available",
                }
            )
            continue

        result = loader.load_plugin(plugin, slot=slot, track_index=track_index)
        results.append(
            {
                "plugin": plugin,
                "status": "success" if result.get("success") else "failed",
                "track_index": track_index,
                "slot": slot,
                "result": result,
            }
        )

    summary = {
        "timestamp_utc": timestamp,
        "completed": sum(1 for item in results if item["status"] == "success"),
        "blocked": sum(1 for item in results if item["status"] == "blocked"),
        "failed": sum(1 for item in results if item["status"] == "failed"),
        "results": results,
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    output = RUNTIME_DIR / f"finish_standard_fx_{timestamp}.json"
    output.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    print(f"\nSaved {output}")
    return summary


if __name__ == "__main__":
    run()
