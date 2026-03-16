#!/usr/bin/env python3.11
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from logic_insert_plugin import (  # noqa: E402
    _activate_logic,
    _close_logic_floating_windows,
    _focus_tracks_window,
    _logic_menu_accessible,
    _logic_window_snapshot,
)
from logic_insert_robust import LogicInsertLoader  # noqa: E402


def dump_snapshot(label: str) -> dict[str, object]:
    snapshot = _logic_window_snapshot()
    print(f"\n[{label}]")
    print(f"front_title: {snapshot.get('front_title', '')}")
    windows = snapshot.get("windows", [])
    if not windows:
        print("windows: <none>")
        return snapshot
    for index, item in enumerate(windows, start=1):
        title = str(item.get("title", ""))
        subrole = str(item.get("subrole", ""))
        main = bool(item.get("main", False))
        focused = bool(item.get("focused", False))
        print(
            f"  {index:02d}. title={title!r} subrole={subrole!r} "
            f"main={main} focused={focused}"
        )
    return snapshot


def main() -> int:
    print("FORTRESS Logic UI Diagnostic")
    print("=" * 32)
    _activate_logic()
    time.sleep(0.3)

    dump_snapshot("initial")
    closed = _close_logic_floating_windows()
    print(f"\nclosed_windows: {closed}")
    time.sleep(0.3)
    dump_snapshot("after_close")

    focus_ok = _focus_tracks_window()
    print(f"\ntracks_focus_ok: {focus_ok}")
    time.sleep(0.3)
    dump_snapshot("after_focus")

    track_menu_ok = _logic_menu_accessible("Track")
    print(f"\ntrack_menu_accessible: {track_menu_ok}")

    loader = LogicInsertLoader.__new__(LogicInsertLoader)
    loader.open_window_after_load = False
    loader.debug = True
    sheet_result: dict[str, object] = {"ok": False, "error": ""}
    try:
        loader._open_new_tracks_sheet()
        sheet_result["ok"] = True
    except Exception as exc:  # pragma: no cover - live GUI diagnostic
        sheet_result["error"] = str(exc)
    finally:
        try:
            if loader._sheet_is_visible():
                loader._dismiss_new_tracks_sheet()
        except Exception:
            pass

    print("\nnew_tracks_probe:")
    print(json.dumps(sheet_result, indent=2))
    dump_snapshot("final")
    return 0 if bool(sheet_result.get("ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
