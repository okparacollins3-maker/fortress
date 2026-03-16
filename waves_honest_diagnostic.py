#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.logic.safety import assert_safe_output_path


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _find_latest(paths: List[Path]) -> Optional[Path]:
    existing = [p for p in paths if p.exists()]
    if not existing:
        return None
    return max(existing, key=lambda p: p.stat().st_mtime)


def _is_numeric(value: Any) -> bool:
    try:
        float(value)
        return True
    except Exception:
        return False


def _count_midi_plugins(mappings: Dict[str, Any]) -> int:
    plugins = set()
    for key, row in mappings.items():
        if isinstance(row, dict):
            plugin = row.get("plugin")
            if isinstance(plugin, str) and plugin.strip():
                plugins.add(plugin.strip())
                continue
        if isinstance(key, str) and "." in key:
            plugins.add(key.split(".", 1)[0])
    return len(plugins)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Honest Waves controllability diagnostic.")
    parser.add_argument(
        "--runtime-dir",
        default="runtime/waves",
        help="Path containing waves runtime reports (default: runtime/waves).",
    )
    parser.add_argument(
        "--data-dir",
        default="data",
        help="Path containing waves data files (default: data).",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Print report as pretty JSON in addition to summary text.",
    )
    return parser


def main() -> None:
    args = _build_parser().parse_args()

    runtime_dir = Path(args.runtime_dir).expanduser()
    data_dir = Path(args.data_dir).expanduser()

    runtime_candidates = [
        runtime_dir,
        Path.cwd() / "runtime" / "waves",
        Path(__file__).resolve().parent / "runtime" / "waves",
        Path("~/trap-machine/fortress/runtime/waves").expanduser(),
        Path("/Users/dxxb/trap-machine/fortress/runtime/waves"),
    ]
    for candidate in runtime_candidates:
        if (candidate / "waves_all_plugins_status.json").exists():
            runtime_dir = candidate
            break
    else:
        for candidate in runtime_candidates:
            if candidate.exists():
                runtime_dir = candidate
                break

    data_candidates = [
        data_dir,
        Path.cwd() / "data",
        Path(__file__).resolve().parent / "data",
        Path("~/trap-machine/fortress/data").expanduser(),
        Path("/Users/dxxb/trap-machine/fortress/data"),
    ]
    for candidate in data_candidates:
        if (candidate / "waves_midi_mappings.json").exists():
            data_dir = candidate
            break
    else:
        for candidate in data_candidates:
            if candidate.exists():
                data_dir = candidate
                break

    status_path = runtime_dir / "waves_all_plugins_status.json"
    au_paths = [
        runtime_dir / "au_full_probe_report_final.json",
        runtime_dir / "au_full_probe_report_retry.json",
        runtime_dir / "au_full_probe_report.json",
    ]
    latest_stress = _find_latest(list(runtime_dir.glob("stress_report_*.json")))
    midi_path = data_dir / "waves_midi_mappings.json"

    status = _load_json(status_path)
    au_report = _load_json(_find_latest([p for p in au_paths if p.exists()]) or Path(""))
    stress = _load_json(latest_stress) if latest_stress else None
    midi = _load_json(midi_path)

    summary = status.get("summary", {}) if isinstance(status, dict) else {}
    installed_total = int(summary.get("installed_total", 0) or 0)
    discoverable_total = int(summary.get("controllable_total", 0) or 0)
    blocked_total = int(summary.get("blocked_total", 0) or 0)
    unknown_total = int(summary.get("unknown_total", 0) or 0)
    blocked_plugins = list(summary.get("blocked_plugins", [])) if isinstance(summary.get("blocked_plugins"), list) else []

    au_rows: List[Dict[str, Any]] = []
    au_summary: Dict[str, Any] = {}
    if isinstance(au_report, dict):
        rows = au_report.get("rows")
        if isinstance(rows, list):
            au_rows = [row for row in rows if isinstance(row, dict)]
        if isinstance(au_report.get("summary"), dict):
            au_summary = dict(au_report["summary"])

    au_ok = [row for row in au_rows if row.get("ok") is True]
    au_failed = [row for row in au_rows if row.get("ok") is False]

    au_numeric_readbacks = [
        row
        for row in au_ok
        if _is_numeric(row.get("before")) and _is_numeric(row.get("after"))
    ]
    au_changed = [
        row
        for row in au_numeric_readbacks
        if not math.isclose(float(row["before"]), float(row["after"]), abs_tol=1e-6)
    ]
    au_noop = [
        row
        for row in au_numeric_readbacks
        if math.isclose(float(row["before"]), float(row["after"]), abs_tol=1e-6)
    ]
    au_missing_readback = [row for row in au_ok if row not in au_numeric_readbacks]

    live_summary = stress.get("live_summary", {}) if isinstance(stress, dict) else {}
    open_attempts = stress.get("live_open_attempts", []) if isinstance(stress, dict) else []
    if not isinstance(open_attempts, list):
        open_attempts = []
    open_errors = [row for row in open_attempts if isinstance(row, dict)]
    open_timeout_count = sum(
        1
        for row in open_errors
        if "timed out after" in str(row.get("open_result", ""))
    )
    open_no_window_mentions = sum(
        1
        for row in open_errors
        if "no_window" in str(row.get("open_result", ""))
    )

    midi_mapping_count = len(midi) if isinstance(midi, dict) else 0
    midi_plugin_count = _count_midi_plugins(midi or {}) if isinstance(midi, dict) else 0

    actually_verified_now = len(au_changed)
    potentially_controllable = discoverable_total

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "status_path": str(status_path.resolve()) if status_path.exists() else None,
            "au_report_path": str((_find_latest([p for p in au_paths if p.exists()]) or Path("")).resolve())
            if _find_latest([p for p in au_paths if p.exists()])
            else None,
            "stress_report_path": str(latest_stress.resolve()) if latest_stress else None,
            "midi_mapping_path": str(midi_path.resolve()) if midi_path.exists() else None,
        },
        "headline": {
            "installed_total": installed_total,
            "discoverable_total": discoverable_total,
            "actually_verified_now": actually_verified_now,
            "potentially_controllable": potentially_controllable,
            "blocked_total": blocked_total,
            "unknown_total": unknown_total,
        },
        "au_probe": {
            "rows_total": len(au_rows),
            "ok_total": len(au_ok),
            "failed_total": len(au_failed),
            "numeric_readback_total": len(au_numeric_readbacks),
            "changed_total": len(au_changed),
            "noop_total": len(au_noop),
            "missing_readback_total": len(au_missing_readback),
            "failed_plugins": [row.get("plugin") for row in au_failed],
            "summary": au_summary,
        },
        "logic_ui_open": {
            "live_summary": live_summary,
            "open_attempts_total": len(open_errors),
            "open_timeouts": open_timeout_count,
            "open_no_window_mentions": open_no_window_mentions,
            "attempt_samples": open_errors[:10],
        },
        "midi": {
            "mapping_entries": midi_mapping_count,
            "mapped_plugin_count": midi_plugin_count,
        },
        "blocked_plugins": blocked_plugins,
        "unknown_plugins": [
            row.get("plugin")
            for row in (status.get("plugins", []) if isinstance(status, dict) else [])
            if isinstance(row, dict) and row.get("controllable") is None
        ],
    }

    output_name = f"honest_diagnostic_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    output_path = assert_safe_output_path(runtime_dir / output_name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("Waves Honest Diagnostic")
    print(f"- generated_utc: {report['timestamp_utc']}")
    print(f"- installed: {installed_total}")
    print(f"- discoverable: {discoverable_total}")
    print(f"- actually_verified_now: {actually_verified_now}")
    print(f"- potentially_controllable: {potentially_controllable}")
    print(f"- blocked: {blocked_total}")
    print(f"- unknown: {unknown_total}")
    print("")
    print("AU Path Reality")
    print(f"- au_ok: {len(au_ok)}")
    print(f"- au_numeric_readbacks: {len(au_numeric_readbacks)}")
    print(f"- au_changed: {len(au_changed)}")
    print(f"- au_noop: {len(au_noop)}")
    print(f"- au_missing_readback: {len(au_missing_readback)}")
    print("")
    print("Logic UI Open Reality")
    print(f"- live_plugins_opened: {int(live_summary.get('plugins', 0) or 0)}")
    print(f"- open_attempts: {len(open_errors)}")
    print(f"- open_timeouts: {open_timeout_count}")
    print(f"- open_no_window_mentions: {open_no_window_mentions}")
    print("")
    print("MIDI Reality")
    print(f"- mapping_entries: {midi_mapping_count}")
    print(f"- mapped_plugins: {midi_plugin_count}")
    print("")
    if blocked_plugins:
        print("Blocked Plugins")
        for name in blocked_plugins:
            print(f"- {name}")
        print("")

    print(f"Report saved: {output_path.resolve()}")

    if args.pretty:
        print("")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
