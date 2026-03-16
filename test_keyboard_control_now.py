#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
from typing import List

if "PYTEST_CURRENT_TEST" in os.environ and os.environ.get("FORTRESS_LIVE_LOGIC_TEST") != "1":
    import pytest

    pytest.skip("live Logic test skipped; set FORTRESS_LIVE_LOGIC_TEST=1 to enable", allow_module_level=True)


from waves_verified_control import VerifiedWavesController


def logic_window_titles() -> List[str]:
    script = r'''
const se = Application('System Events');
const matches = se.applicationProcesses.whose({bundleIdentifier: 'com.apple.logic10'});
const process = matches.length > 0 ? matches[0] : null;
if (!process || !process.exists()) {
  JSON.stringify([]);
} else {
  const out = [];
  for (const win of process.windows()) {
    try { out.push(String(win.name())); } catch (e) {}
  }
  JSON.stringify(out);
}
'''
    try:
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", script],
            capture_output=True,
            text=True,
            timeout=6,
        )
    except Exception:
        return []
    if result.returncode != 0:
        return []
    try:
        payload = json.loads((result.stdout or "").strip() or "[]")
    except Exception:
        return []
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Immediate keyboard-value Waves control test")
    parser.add_argument("--plugin", default="H-Reverb")
    parser.add_argument("--parameter", default="mix")
    parser.add_argument("--target", type=float, default=75.0)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Strict success requires verification",
    )
    parser.add_argument(
        "--auto-open",
        action="store_true",
        help="Try automatic plugin-window open before keyboard control.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()

    print("Keyboard Control Smoke Test")
    print(f"- plugin: {args.plugin}")
    print(f"- parameter: {args.parameter}")
    print(f"- target: {args.target}")

    titles = logic_window_titles()
    print(f"- logic_windows: {len(titles)}")
    for title in titles:
        print(f"  - {title}")

    controller = VerifiedWavesController(strict=bool(args.strict))
    if args.auto_open:
        controller.controller._ensure_logic_frontmost()  # noqa: SLF001
        controller.controller._attempt_open_plugin_window(args.plugin)  # noqa: SLF001
        titles = logic_window_titles()
        print("- logic_windows_after_auto_open:")
        for title in titles:
            print(f"  - {title}")

    result = controller.set_parameter_verified(
        args.plugin,
        args.parameter,
        args.target,
        methods_override=["keyboard_value"],
    )

    print("\nResult")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
