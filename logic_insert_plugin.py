from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any
import re

try:
    from PIL import Image
    import pyautogui
except Exception:  # pragma: no cover - runtime dependency on local Mac GUI env
    Image = None
    pyautogui = None

from src.logic.bridge import (
    LOGIC_APP,
    LOGIC_APP_PATH,
    LOGIC_BUNDLE_ID,
    _preferred_plugin_display_names,
    run_applescript,
    run_jxa,
)

PROJECT_ROOT = Path(__file__).resolve().parent
OCR_TOOL = PROJECT_ROOT / "tools" / "ocr_text.swift"


def _escape_applescript(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _activate_logic() -> None:
    try:
        script = f"""
const se = Application('System Events');
for (const processName of ['Codex', 'Code']) {{
  try {{
    const process = se.applicationProcesses.byName(processName);
    if (process.exists()) {{
      process.visible = false;
    }}
  }} catch (e) {{}}
}}
const logic = Application({json.dumps(LOGIC_APP)});
logic.activate();
delay(0.2);
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
if (matching.length > 0) {{
  try {{
    matching[0].frontmost = true;
  }} catch (e) {{}}
}}
'ok';
"""
        run_jxa(script, timeout=6)
        return
    except Exception:
        pass
    try:
        subprocess.run(
            ["open", "-b", LOGIC_BUNDLE_ID],
            capture_output=True,
            text=True,
            timeout=4,
        )
        time.sleep(0.5)
        run_jxa(
            f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
if (matching.length > 0) {{
  try {{
    matching[0].frontmost = true;
  }} catch (e) {{}}
}}
'ok';
""",
            timeout=4,
        )
    except Exception:
        try:
            subprocess.run(
                ["open", str(LOGIC_APP_PATH)],
                capture_output=True,
                text=True,
                timeout=4,
            )
        except Exception:
            pass


def _logic_window_titles() -> list[str]:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
}} else {{
  const out = [];
  for (const win of process.windows()) {{
    try {{ out.push(String(win.name())); }} catch (e) {{}}
  }}
  JSON.stringify(out);
}}
"""
    try:
        raw = run_jxa(script, timeout=8)
        parsed = json.loads(raw)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _logic_window_snapshot() -> dict[str, Any]:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{front_title: '', windows: []}});
}} else {{
  const windows = [];
  let frontTitle = '';
  try {{
    frontTitle = String(process.frontWindow().name());
  }} catch (e) {{}}
  for (const win of process.windows()) {{
    let name = '';
    let subrole = '';
    let main = false;
    let focused = false;
    try {{ name = String(win.name()); }} catch (e) {{}}
    try {{ subrole = String(win.subrole()); }} catch (e) {{}}
    try {{ main = Boolean(win.attributes.byName('AXMain').value()); }} catch (e) {{}}
    try {{ focused = Boolean(win.attributes.byName('AXFocused').value()); }} catch (e) {{}}
    windows.push({{
      title: name,
      subrole: subrole,
      main: main,
      focused: focused,
    }});
    if (!frontTitle && main && name) {{
      frontTitle = name;
    }}
  }}
  JSON.stringify({{front_title: frontTitle, windows: windows}});
}}
"""
    try:
        raw = run_jxa(script, timeout=8)
        payload = json.loads(raw)
    except Exception:
        return {"front_title": "", "windows": []}
    if not isinstance(payload, dict):
        return {"front_title": "", "windows": []}
    windows = payload.get("windows", [])
    if not isinstance(windows, list):
        windows = []
    return {
        "front_title": str(payload.get("front_title", "")),
        "windows": [
            {
                "title": str(item.get("title", "")),
                "subrole": str(item.get("subrole", "")),
                "main": bool(item.get("main", False)),
                "focused": bool(item.get("focused", False)),
            }
            for item in windows
            if isinstance(item, dict)
        ],
    }


def _logic_menu_accessible(menu_name: str) -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  let found = false;
  for (const item of process.menuBars[0].menuBarItems()) {{
    try {{
      if (String(item.name()) === {json.dumps(menu_name)}) {{
        found = true;
        break;
      }}
    }} catch (e) {{}}
  }}
  JSON.stringify(found);
}}
"""
    try:
        return bool(json.loads(run_jxa(script, timeout=8)))
    except Exception:
        return False


def _show_tracks_window_shortcut() -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  try {{
    se.keystroke('1', {{using: ['command down']}});
    JSON.stringify(true);
  }} catch (e) {{
    JSON.stringify(false);
  }}
}}
"""
    try:
        return bool(json.loads(run_jxa(script, timeout=8)))
    except Exception:
        return False


def _show_mixer_window_shortcut() -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  try {{
    se.keystroke('x');
    JSON.stringify(true);
  }} catch (e) {{
    JSON.stringify(false);
  }}
}}
"""
    try:
        return bool(json.loads(run_jxa(script, timeout=8)))
    except Exception:
        return False


def _create_default_project_window() -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  try {{
    se.keystroke('n', {{using: ['command down']}});
    delay(0.8);
    se.keyCode(36);
    JSON.stringify(true);
  }} catch (e) {{
    JSON.stringify(false);
  }}
}}
"""
    try:
        started = bool(json.loads(run_jxa(script, timeout=10)))
    except Exception:
        return False
    if not started:
        return False
    deadline = time.time() + 3.0
    while time.time() < deadline:
        snapshot = _logic_window_snapshot()
        if any(" - Tracks" in item.get("title", "") for item in snapshot.get("windows", [])):
            return True
        if any("Choose a Project" in item.get("title", "") for item in snapshot.get("windows", [])):
            _accept_choose_project_window()
        time.sleep(0.3)
    return any(" - Tracks" in item.get("title", "") for item in _logic_window_snapshot().get("windows", []))


def _accept_choose_project_window() -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  let chooser = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Choose a Project')) {{
        chooser = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!chooser) {{
    JSON.stringify(false);
  }} else {{
    let chooseButton = null;
    for (const child of chooser.entireContents()) {{
      try {{
        if (String(child.role()) === 'AXButton' && String(child.title()) === 'Choose') {{
          chooseButton = child;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!chooseButton) {{
      JSON.stringify(false);
    }} else {{
      try {{
        chooseButton.actions.byName('AXPress').perform();
        JSON.stringify(true);
      }} catch (e) {{
        JSON.stringify(false);
      }}
    }}
  }}
}}
"""
    try:
        return bool(json.loads(run_jxa(script, timeout=8)))
    except Exception:
        return False


def _close_logic_floating_windows() -> int:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{closed: 0}});
}} else {{
  let closed = 0;
  const shouldKeepOpen = (name) => {{
    const lowered = String(name || '').toLowerCase();
    return lowered.includes(' - tracks') || lowered.includes('mixer');
  }};
  const closeWindow = (win) => {{
    try {{
      try {{ win.actions.byName('AXRaise').perform(); }} catch (e) {{}}
      try {{
        const closeAction = win.actions.byName('AXClose');
        if (closeAction) {{
          closeAction.perform();
          closed += 1;
          delay(0.15);
          return true;
        }}
      }} catch (e) {{}}
      let closeButton = null;
      for (const btn of win.buttons()) {{
        try {{
          if (String(btn.description()) === 'close button') {{
            closeButton = btn;
            break;
          }}
        }} catch (e) {{}}
      }}
      // Do NOT fall back to buttons[0] — could click Save/OK/Cancel on a dialog.
      if (closeButton) {{
        closeButton.actions.byName('AXPress').perform();
        closed += 1;
        delay(0.15);
        return true;
      }}
    }} catch (e) {{}}
    return false;
  }};
  const windows = process.windows();
  for (const win of windows) {{
    try {{
      const name = String(win.name());
      const subrole = String(win.subrole());
      if (subrole === 'AXFloatingWindow' && !shouldKeepOpen(name)) {{
        closeWindow(win);
      }}
    }} catch (e) {{}}
  }}
  for (const win of process.windows()) {{
    try {{
      const name = String(win.name());
      if (!shouldKeepOpen(name)) {{
        closeWindow(win);
      }}
    }} catch (e) {{}}
  }}
  JSON.stringify({{closed: closed}});
}}
"""
    try:
        payload = json.loads(run_jxa(script, timeout=12))
    except Exception:
        payload = {"closed": 0}
    try:
        closed = int(payload.get("closed", 0))
    except Exception:
        closed = 0
    return max(closed, 0)


def _ensure_mixer_visible() -> None:
    titles = _logic_window_titles()
    if any("Mixer" in title for title in titles):
        _focus_mixer_window()
        return
    _activate_logic()
    time.sleep(0.3)
    _focus_tracks_window()
    time.sleep(0.2)
    if _click_logic_menu_item("Window", "Open Mixer"):
        time.sleep(1.0)
    titles = _logic_window_titles()
    if any("Mixer" in title for title in titles):
        _focus_mixer_window()
        return
    if _show_mixer_window_shortcut():
        time.sleep(1.0)
    titles = _logic_window_titles()
    if any("Mixer" in title for title in titles):
        _focus_mixer_window()
        return
    _click_logic_menu_item("Window", "Open Main Window")
    time.sleep(0.8)
    _focus_tracks_window()
    time.sleep(0.2)
    if _click_logic_menu_item("Window", "Open Mixer"):
        time.sleep(1.0)
    titles = _logic_window_titles()
    if any("Mixer" in title for title in titles):
        _focus_mixer_window()
        return
    if _show_mixer_window_shortcut():
        time.sleep(1.0)
    _focus_mixer_window()


def _focus_tracks_window() -> bool:
    _activate_logic()
    time.sleep(0.3)
    snapshot = _logic_window_snapshot()
    if any("Choose a Project" in item.get("title", "") for item in snapshot.get("windows", [])):
        _accept_choose_project_window()
        time.sleep(1.0)
        snapshot = _logic_window_snapshot()
    if any("Choose a Project" in item.get("title", "") for item in snapshot.get("windows", [])):
        _close_logic_floating_windows()
        time.sleep(0.5)
        snapshot = _logic_window_snapshot()
    if not snapshot.get("windows"):
        _create_default_project_window()
        time.sleep(1.2)
        snapshot = _logic_window_snapshot()
    tracks_titles = [item["title"] for item in snapshot.get("windows", []) if " - Tracks" in item.get("title", "")]
    if not tracks_titles:
        _click_logic_menu_item("Window", "Open Main Window")
        deadline_open = time.time() + 3.5
        while time.time() < deadline_open:
            time.sleep(0.3)
            snapshot = _logic_window_snapshot()
            tracks_titles = [item["title"] for item in snapshot.get("windows", []) if " - Tracks" in item.get("title", "")]
            if tracks_titles:
                break
    if not tracks_titles:
        _show_tracks_window_shortcut()
        time.sleep(1.0)
        snapshot = _logic_window_snapshot()
        tracks_titles = [item["title"] for item in snapshot.get("windows", []) if " - Tracks" in item.get("title", "")]
        if not tracks_titles:
            return False

    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes(' - Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify(false);
  }} else {{
    try {{ process.frontWindow = tracks; }} catch (e) {{}}
    try {{ tracks.actions.byName('AXRaise').perform(); }} catch (e) {{}}
    try {{ tracks.attributes.byName('AXMain').value = true; }} catch (e) {{}}
    try {{ tracks.attributes.byName('AXFocused').value = true; }} catch (e) {{}}
    JSON.stringify(true);
  }}
}}
"""
    for _attempt in range(3):
        try:
            run_jxa(script, timeout=8)
        except Exception:
            return False
        deadline = time.time() + 1.2
        while time.time() < deadline:
            time.sleep(0.25)
            snapshot = _logic_window_snapshot()
            front_title = str(snapshot.get("front_title", ""))
            if " - Tracks" in front_title:
                return True
            if any(item.get("main") and " - Tracks" in item.get("title", "") for item in snapshot.get("windows", [])):
                return True
        frame = _tracks_window_frame()
        if frame is not None and pyautogui is not None:
            x, y, width, _height = frame
            _activate_logic()
            time.sleep(0.15)
            pyautogui.click(int(x + max(140, width // 2)), int(y + 14))
            time.sleep(0.35)
            snapshot = _logic_window_snapshot()
            front_title = str(snapshot.get("front_title", ""))
            if " - Tracks" in front_title:
                return True
            if any(item.get("main") and " - Tracks" in item.get("title", "") for item in snapshot.get("windows", [])):
                return True
    return False


def _focus_mixer_window() -> None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  let mixer = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Mixer')) {{
        mixer = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!mixer) {{
    JSON.stringify(false);
  }} else {{
    try {{ mixer.actions.byName('AXRaise').perform(); }} catch (e) {{}}
    try {{ mixer.attributes.byName('AXMain').value = true; }} catch (e) {{}}
    try {{ mixer.attributes.byName('AXFocused').value = true; }} catch (e) {{}}
    JSON.stringify(true);
  }}
}}
"""
    try:
        run_jxa(script, timeout=6)
    except Exception:
        pass


def _capture_screen_quartz(path: Path) -> None:
    """Capture the full screen via Quartz CGDisplay API (no screencapture CLI needed)."""
    import Quartz
    from PIL import Image as _Image
    import io as _io
    displays = Quartz.CGGetActiveDisplayList(10, None, None)[1]
    if not displays:
        raise RuntimeError("No active displays found via Quartz")
    cg_img = Quartz.CGDisplayCreateImage(displays[0])
    if cg_img is None:
        raise RuntimeError("CGDisplayCreateImage returned None")
    bitmapRep = Quartz.CGImageGetWidth(cg_img), Quartz.CGImageGetHeight(cg_img)
    w, h = int(bitmapRep[0]), int(bitmapRep[1])
    import ctypes, ctypes.util
    cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
    cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))
    # Use PyObjC bridge to get raw pixel data via BitmapContext
    color_space = Quartz.CGColorSpaceCreateDeviceRGB()
    buf = (ctypes.c_uint8 * (w * h * 4))()
    ctx = Quartz.CGBitmapContextCreate(
        buf, w, h, 8, w * 4, color_space,
        Quartz.kCGImageAlphaNoneSkipLast | Quartz.kCGBitmapByteOrder32Big
    )
    Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(0, 0, w, h), cg_img)
    import numpy as np
    arr = np.frombuffer(bytes(buf), dtype=np.uint8).reshape(h, w, 4)
    img = _Image.fromarray(arr[:, :, :3], "RGB")
    img.save(str(path))


def _capture_screen(path: Path) -> None:
    """Capture the screen to path. Tries screencapture CLI first; falls back to Quartz."""
    last_error: Exception | None = None
    for attempt in range(3):
        if attempt > 0:
            time.sleep(0.5)
        try:
            subprocess.run(["screencapture", "-x", str(path)], check=True, timeout=10)
            return
        except Exception as exc:
            last_error = exc
    # screencapture CLI failed (e.g. Screen Recording permission not granted to shell).
    # Fall back to direct Quartz capture which works for the Python process.
    try:
        _capture_screen_quartz(path)
        return
    except Exception as exc:
        last_error = exc
    raise last_error or RuntimeError("screencapture failed after retries")


def _capture_screen_region(path: Path, x: int, y: int, w: int, h: int) -> None:
    """Capture a screen region (logical/point coordinates) to path."""
    try:
        subprocess.run(
            ["screencapture", "-x", f"-R{x},{y},{w},{h}", str(path)],
            check=True,
            timeout=10,
        )
        return
    except Exception:
        pass
    # Fallback: full-screen Quartz capture, then crop to region (logical pts → physical px)
    import tempfile, os
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        _capture_screen_quartz(tmp_path)
        from PIL import Image as _Image
        full = _Image.open(str(tmp_path))
        scale = full.width / 1512  # logical → physical scale (Retina = 2x)
        px, py, pw, ph = int(x * scale), int(y * scale), int(w * scale), int(h * scale)
        cropped = full.crop((px, py, px + pw, py + ph))
        cropped.save(str(path))
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass


def _click_logic_menu_item(menu_name: str, item_name: str) -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  process.frontmost = true;
  let targetMenu = null;
  for (const item of process.menuBars[0].menuBarItems()) {{
    try {{
      if (String(item.name()) === {json.dumps(menu_name)}) {{
        targetMenu = item;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!targetMenu) {{
    JSON.stringify(false);
  }} else {{
    let targetItem = null;
    for (const item of targetMenu.menus[0].menuItems()) {{
      try {{
        if (String(item.name()) === {json.dumps(item_name)}) {{
          targetItem = item;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!targetItem) {{
      JSON.stringify(false);
    }} else {{
      targetItem.click();
      JSON.stringify(true);
    }}
  }}
}}
"""
    try:
        return bool(json.loads(run_jxa(script, timeout=8)))
    except Exception:
        return False


def _ocr_rows(path: Path) -> list[dict[str, Any]]:
    if not OCR_TOOL.exists():
        raise RuntimeError(f"missing OCR tool: {OCR_TOOL}")
    result = subprocess.run(
        ["swift", str(OCR_TOOL), str(path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _screen_scale_for_image(path: Path) -> tuple[float, float]:
    if Image is None or pyautogui is None:
        raise RuntimeError("pyautogui/Pillow unavailable for OCR loader")
    image = Image.open(path)
    screen_width, screen_height = pyautogui.size()
    return screen_width / image.width, screen_height / image.height


def _center_from_row(row: dict[str, Any], scale_x: float, scale_y: float) -> tuple[float, float]:
    return (
        (float(row["x"]) + (float(row["width"]) / 2.0)) * scale_x,
        (float(row["y"]) + (float(row["height"]) / 2.0)) * scale_y,
    )


def _text_click_point(row: dict[str, Any], scale_x: float, scale_y: float) -> tuple[float, float]:
    width = float(row["width"])
    x = float(row["x"]) + min(width * 0.35, max(width - 28.0, 12.0))
    y = float(row["y"]) + (float(row["height"]) / 2.0)
    return (x * scale_x, y * scale_y)


def _text_score(text: str, target: str) -> int:
    norm_text = re.sub(r"[^a-z0-9]+", "", text.lower())
    norm_target = re.sub(r"[^a-z0-9]+", "", target.lower())
    if not norm_text or not norm_target:
        return 0
    if norm_text == norm_target:
        return 100
    if norm_text.startswith(norm_target):
        return 95
    if norm_target in norm_text:
        return 80
    return 0


def _normalized_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _find_text_row(rows: list[dict[str, Any]], target: str) -> dict[str, Any] | None:
    target_lower = target.lower().strip()
    scored: list[tuple[int, dict[str, Any]]] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        if not text:
            continue
        score = _text_score(text.lower(), target_lower)
        if score:
            scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], float(item[1].get("y", 0.0)), float(item[1].get("x", 0.0))))
    return scored[0][1] if scored else None


def _find_text_rows(rows: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    target_lower = target.lower().strip()
    scored: list[tuple[int, dict[str, Any]]] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        if not text:
            continue
        score = _text_score(text.lower(), target_lower)
        if score:
            scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], float(item[1].get("y", 0.0)), float(item[1].get("x", 0.0))))
    return [row for _score, row in scored]


def _sorted_menu_rows(rows: list[dict[str, Any]], labels: list[str]) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for label in labels:
        found = _find_text_rows(rows, label)
        for row in found:
            if row not in matched:
                matched.append(row)
    matched.sort(key=lambda row: (float(row.get("y", 0.0)), float(row.get("x", 0.0))))
    return matched


def _find_plugin_row(rows: list[dict[str, Any]], plugin_name: str, *, min_x: float = 0.0) -> dict[str, Any] | None:
    norm_target = _normalized_text(plugin_name)
    target_lower = plugin_name.lower()
    explicit_stereo = "(s" in target_lower or " stereo" in target_lower
    explicit_mono = "(m" in target_lower or " mono" in target_lower
    scored: list[tuple[int, dict[str, Any]]] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        if not text or float(row.get("x", 0.0)) < min_x:
            continue
        norm_text = _normalized_text(text)
        if not norm_text:
            continue
        score = 0
        if norm_text == norm_target:
            score = 120
        elif norm_text.startswith(norm_target):
            score = 110
        elif norm_target in norm_text:
            score = 90
        elif "..." in text and len(norm_text) >= 6 and norm_target.startswith(norm_text):
            score = 72
        if score == 0:
            continue
        lower = text.lower()
        # Prefer direct component rows over format-conversion submenu rows such as
        # "(m->s)" because those can leave the loader hanging in a nested menu.
        if "->" in lower:
            score -= 24
        if explicit_stereo:
            if "(s" in lower or " stereo" in lower:
                score += 12
            if "(m" in lower or " mono" in lower:
                score -= 8
        elif explicit_mono:
            if "(m" in lower or " mono" in lower:
                score += 12
            if "(s" in lower or " stereo" in lower:
                score -= 8
        else:
            if re.search(r"\([ms]\)", lower):
                score += 6
        scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], float(item[1].get("y", 0.0)), float(item[1].get("x", 0.0))))
    return scored[0][1] if scored else None


def _find_best_plugin_row(
    rows: list[dict[str, Any]],
    plugin_names: list[str],
    *,
    min_x: float = 0.0,
) -> dict[str, Any] | None:
    scored: list[tuple[int, dict[str, Any]]] = []
    for index, candidate in enumerate(plugin_names):
        row = _find_plugin_row(rows, candidate, min_x=min_x)
        if row is None:
            continue
        priority = max(0, 50 - (index * 5))
        scored.append((priority, row))
    scored.sort(key=lambda item: (-item[0], float(item[1].get("y", 0.0)), float(item[1].get("x", 0.0))))
    return scored[0][1] if scored else None


def _list_visible_audio_slots() -> list[tuple[int, int]]:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
}} else {{
  let mixerWindow = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Mixer')) {{
        mixerWindow = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!mixerWindow) {{
    JSON.stringify([]);
  }} else {{
    const slots = [];
    const all = mixerWindow.entireContents();
    for (const el of all) {{
      try {{
        if (
          String(el.role()) === 'AXButton'
          && (
            String(el.description()) === 'audio plug-in'
            || String(el.description()) === 'audioPlugIn'
          )
        ) {{
          let pos = [0, 0];
          let size = [0, 0];
          try {{ pos = el.position(); }} catch (e) {{}}
          try {{ size = el.size(); }} catch (e) {{}}
          slots.push({{
            x: Number(pos[0]) + (Number(size[0]) / 2),
            y: Number(pos[1]) + (Number(size[1]) / 2),
          }});
        }}
      }} catch (e) {{}}
    }}
    slots.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
    JSON.stringify(slots);
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=8)
        parsed = json.loads(raw)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    out: list[tuple[int, int]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        try:
            out.append((int(round(float(item["x"]))), int(round(float(item["y"])))))
        except Exception:
            continue
    return out


def _press_selected_strip_insert_menu(slot_index: int = 0) -> str | None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let mixer = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Mixer')) {{
        mixer = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!mixer) {{
    JSON.stringify({{status: 'no_mixer'}});
  }} else {{
    const controls = [];
    const all = mixer.entireContents();
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = String(el.description());
        if (role !== 'AXButton') {{
          continue;
        }}
        if (!(desc === 'list' || desc === 'audio plug-in' || desc === 'audioPlugIn' || desc === 'open')) {{
          continue;
        }}
        let pos = [0, 0];
        let size = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        try {{ size = el.size(); }} catch (e) {{}}
        const x = Number(pos[0]);
        const y = Number(pos[1]);
        const width = Number(size[0]);
        const height = Number(size[1]);
        if (y < 240 || y > 380) {{
          continue;
        }}
        controls.push({{
          ref: el,
          desc: desc,
          x: x,
          y: y,
          width: width,
          height: height,
        }});
      }} catch (e) {{}}
    }}
    controls.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
    if (controls.length === 0) {{
      JSON.stringify({{status: 'no_controls'}});
    }} else {{
      const groups = [];
      for (const control of controls) {{
        const last = groups.length > 0 ? groups[groups.length - 1] : null;
        if (!last || Math.abs(last.anchorX - control.x) > 28) {{
          groups.push({{anchorX: control.x, items: [control]}});
        }} else {{
          last.items.push(control);
        }}
      }}
      const group = groups[groups.length - 1];
      let candidates = group.items.filter((item) => item.desc === 'list');
      if (candidates.length === 0) {{
        candidates = group.items.filter(
          (item) => item.desc === 'audio plug-in' || item.desc === 'audioPlugIn'
        );
      }}
      if (candidates.length === 0) {{
        candidates = group.items.filter((item) => item.desc === 'open');
      }}
      candidates.sort((a, b) => a.y - b.y);
      const index = Math.min(Math.max({slot_index}, 0), Math.max(candidates.length - 1, 0));
      const target = candidates[index];
      if (!target) {{
        JSON.stringify({{status: 'no_target'}});
      }} else {{
        try {{
          target.ref.actions.byName('AXPress').perform();
          JSON.stringify({{
            status: 'ok',
            desc: target.desc,
            x: target.x,
            y: target.y,
            width: target.width,
            height: target.height,
          }});
        }} catch (e) {{
          JSON.stringify({{status: 'press_failed', message: String(e)}});
        }}
      }}
    }}
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=8)
        payload = json.loads(raw)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("status")) != "ok":
        return None
    return (
        f"{payload.get('desc', '')};"
        f"x={int(round(float(payload.get('x', 0))))};"
        f"y={int(round(float(payload.get('y', 0))))}"
    )


def _press_selected_track_audio_fx_menu(slot_index: int = 0) -> str | None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify({{status: 'no_tracks'}});
  }} else {{
    const controls = [];
    const all = tracks.entireContents();
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = String(el.description());
        if (role !== 'AXButton') {{
          continue;
        }}
        if (!(desc === 'list' || desc === 'audio plug-in' || desc === 'audioPlugIn' || desc === 'open')) {{
          continue;
        }}
        let pos = [0, 0];
        let size = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        try {{ size = el.size(); }} catch (e) {{}}
        const x = Number(pos[0]);
        const y = Number(pos[1]);
        // Left inspector audio FX rows for the selected track.
        if (x < 430 || x > 470 || y < 258 || y > 318) {{
          continue;
        }}
        controls.push({{
          ref: el,
          desc: desc,
          x: x,
          y: y,
          width: Number(size[0]),
          height: Number(size[1]),
        }});
      }} catch (e) {{}}
    }}
    controls.sort((a, b) => (a.y === b.y ? a.x - b.x : a.y - b.y));
    if (controls.length === 0) {{
      JSON.stringify({{status: 'no_controls'}});
    }} else {{
      const rows = [];
      for (const control of controls) {{
        const last = rows.length > 0 ? rows[rows.length - 1] : null;
        if (!last || Math.abs(last.anchorY - control.y) > 8) {{
          rows.push({{anchorY: control.y, items: [control]}});
        }} else {{
          last.items.push(control);
        }}
      }}
      const index = Math.min(Math.max({slot_index}, 0), Math.max(rows.length - 1, 0));
      const row = rows[index];
      let target = null;
      if (row) {{
        let candidates = row.items.filter((item) => item.desc === 'list');
        if (candidates.length === 0) {{
          candidates = row.items.filter(
            (item) => item.desc === 'audio plug-in' || item.desc === 'audioPlugIn'
          );
        }}
        if (candidates.length === 0) {{
          candidates = row.items.filter((item) => item.desc === 'open');
        }}
        target = candidates.length > 0 ? candidates[0] : null;
      }}
      if (!target) {{
        JSON.stringify({{status: 'no_target'}});
      }} else {{
        JSON.stringify({{
          status: 'ok',
          desc: target.desc,
          x: target.x,
          y: target.y,
          width: target.width,
          height: target.height,
        }});
      }}
    }}
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=4)
        payload = json.loads(raw)
    except Exception:
        payload = None
    if isinstance(payload, dict) and str(payload.get("status")) == "ok":
        return (
            f"tracks:{payload.get('desc', '')};"
            f"x={int(round(float(payload.get('x', 0))))};"
            f"y={int(round(float(payload.get('y', 0))))}"
        )
    estimated = _estimated_selected_track_audio_fx_menu_positions()
    if 0 <= slot_index < len(estimated):
        x, y = estimated[slot_index]
        return f"tracks:estimated-list;x={x};y={y}"
    return None


def _coords_from_opener(opener: str) -> tuple[int, int] | None:
    try:
        parts = {part.split("=", 1)[0]: part.split("=", 1)[1] for part in opener.split(";") if "=" in part}
        return int(parts["x"]), int(parts["y"])
    except Exception:
        return None


def _selected_track_fx_contains(display_names: list[str]) -> bool:
    names_json = json.dumps(display_names)
    script = f"""
const displayNames = {names_json};
const normalized = (value) => String(value || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
const wanted = displayNames.map(normalized).filter(Boolean);
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(false);
}} else {{
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify(false);
  }} else {{
    let matched = false;
    for (const el of tracks.entireContents()) {{
      try {{
        if (String(el.role()) !== 'AXGroup') {{
          continue;
        }}
        let pos = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        const x = Number(pos[0]);
        const y = Number(pos[1]);
        if (x < 390 || x > 460 || y < 250 || y > 380) {{
          continue;
        }}
        const desc = normalized((() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})());
        if (!desc) {{
          continue;
        }}
        if (wanted.some((name) => desc.includes(name) || name.includes(desc))) {{
          matched = true;
          break;
        }}
      }} catch (e) {{}}
    }}
    JSON.stringify(matched);
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=3)
        return bool(json.loads(raw))
    except Exception:
        return False


def _wait_for_selected_track_fx(display_names: list[str], timeout_seconds: float = 1.5) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _selected_track_fx_contains(display_names):
            return True
        time.sleep(0.25)
    return _selected_track_fx_contains(display_names)


def _press_selected_track_audio_fx_open(
    slot_index: int = 0,
    *,
    display_names: list[str] | None = None,
) -> bool:
    if display_names and _press_docked_mixer_audio_fx_open_matching(display_names):
        return True
    if _press_docked_mixer_audio_fx_open(slot_index):
        return True
    opener = _press_selected_track_audio_fx_menu(slot_index)
    coords = _coords_from_opener(opener or "")
    if coords is None:
        return False
    if pyautogui is None:
        return False
    _activate_logic()
    time.sleep(0.2)
    pyautogui.click(max(coords[0] - 12, 0), coords[1] + 8)
    return True


def _press_selected_instrument_slot_menu() -> str | None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify({{status: 'no_tracks'}});
  }} else {{
    let target = null;
    const all = tracks.entireContents();
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = String(el.description());
        if (role !== 'AXButton' || desc !== 'list') {{
          continue;
        }}
        let pos = [0, 0];
        let size = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        try {{ size = el.size(); }} catch (e) {{}}
        const x = Number(pos[0]);
        const y = Number(pos[1]);
        // Selected software-instrument strip in the left inspector.
        if (x < 410 || x > 424 || y < 306 || y > 316) {{
          continue;
        }}
        target = {{
          ref: el,
          x: x,
          y: y,
          width: Number(size[0]),
          height: Number(size[1]),
        }};
        break;
      }} catch (e) {{}}
    }}
    if (!target) {{
      JSON.stringify({{status: 'no_target'}});
    }} else {{
      try {{
        target.ref.actions.byName('AXPress').perform();
        JSON.stringify({{
          status: 'ok',
          mode: 'press',
          x: target.x,
          y: target.y,
          width: target.width,
          height: target.height,
        }});
      }} catch (e) {{
        JSON.stringify({{status: 'press_failed', message: String(e)}});
      }}
    }}
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=12)
        payload = json.loads(raw)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("status")) != "ok":
        return None
    return (
        f"instrument:{payload.get('mode', '')};"
        f"x={int(round(float(payload.get('x', 0))))};"
        f"y={int(round(float(payload.get('y', 0))))}"
    )


def _press_selected_instrument_slot_open() -> bool:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify({{status: 'no_tracks'}});
  }} else {{
    let target = null;
    const all = tracks.entireContents();
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = String(el.description());
        if (role !== 'AXButton' || desc !== 'open') {{
          continue;
        }}
        let pos = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        const x = Number(pos[0]);
        const y = Number(pos[1]);
        if (x < 378 || x > 392 || y < 306 || y > 316) {{
          continue;
        }}
        target = el;
        break;
      }} catch (e) {{}}
    }}
    if (!target) {{
      JSON.stringify({{status: 'no_target'}});
    }} else {{
      try {{
        target.actions.byName('AXPress').perform();
        JSON.stringify({{status: 'ok'}});
      }} catch (e) {{
        JSON.stringify({{status: 'press_failed', message: String(e)}});
      }}
    }}
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=12)
        payload = json.loads(raw)
    except Exception:
        return False
    return isinstance(payload, dict) and str(payload.get("status")) == "ok"


def _mixer_window_frame() -> tuple[int, int, int, int] | None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(null);
}} else {{
  let mixer = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Mixer')) {{
        mixer = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!mixer) {{
    JSON.stringify(null);
  }} else {{
    let pos = [0, 0];
    let size = [0, 0];
    try {{ pos = mixer.position(); }} catch (e) {{}}
    try {{ size = mixer.size(); }} catch (e) {{}}
    JSON.stringify({{
      x: Number(pos[0]),
      y: Number(pos[1]),
      width: Number(size[0]),
      height: Number(size[1]),
    }});
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=6)
        parsed = json.loads(raw)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    try:
        return (
            int(round(float(parsed["x"]))),
            int(round(float(parsed["y"]))),
            int(round(float(parsed["width"]))),
            int(round(float(parsed["height"]))),
        )
    except Exception:
        return None


def _tracks_window_frame() -> tuple[int, int, int, int] | None:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify(null);
}} else {{
  let tracks = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks) {{
    JSON.stringify(null);
  }} else {{
    let pos = [0, 0];
    let size = [0, 0];
    try {{ pos = tracks.position(); }} catch (e) {{}}
    try {{ size = tracks.size(); }} catch (e) {{}}
    JSON.stringify({{
      x: Number(pos[0]),
      y: Number(pos[1]),
      width: Number(size[0]),
      height: Number(size[1]),
    }});
  }}
}}
"""
    try:
        raw = run_jxa(script, timeout=6)
        parsed = json.loads(raw)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    try:
        return (
            int(round(float(parsed["x"]))),
            int(round(float(parsed["y"]))),
            int(round(float(parsed["width"]))),
            int(round(float(parsed["height"]))),
        )
    except Exception:
        return None


def _floating_window_frames() -> list[tuple[str, int, int, int, int]]:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
}} else {{
  const out = [];
  for (const win of process.windows()) {{
    try {{
      const name = String(win.name());
      let pos = [0, 0];
      let size = [0, 0];
      try {{ pos = win.position(); }} catch (e) {{}}
      try {{ size = win.size(); }} catch (e) {{}}
      out.push({{
        name: name,
        x: Number(pos[0]),
        y: Number(pos[1]),
        width: Number(size[0]),
        height: Number(size[1]),
      }});
    }} catch (e) {{}}
  }}
  JSON.stringify(out);
}}
"""
    try:
        raw = run_jxa(script, timeout=6)
        parsed = json.loads(raw)
    except Exception:
        return []
    frames: list[tuple[str, int, int, int, int]] = []
    if not isinstance(parsed, list):
        return frames
    for item in parsed:
        if not isinstance(item, dict):
            continue
        try:
            frames.append(
                (
                    str(item["name"]),
                    int(round(float(item["x"]))),
                    int(round(float(item["y"]))),
                    int(round(float(item["width"]))),
                    int(round(float(item["height"]))),
                )
            )
        except Exception:
            continue
    return frames


def _close_non_tracks_windows() -> None:
    if pyautogui is None:
        return
    for _ in range(4):
        closed_any = False
        for name, x, y, width, height in _floating_window_frames():
            lower = name.lower()
            if "tracks" in lower or "mixer" in lower:
                continue
            target_x = int(x + max(min(width * 0.5, 80), 24))
            target_y = int(y + max(min(height * 0.08, 32), 18))
            _activate_logic()
            time.sleep(0.1)
            pyautogui.click(target_x, target_y)
            time.sleep(0.1)
            pyautogui.hotkey("command", "w")
            time.sleep(0.35)
            closed_any = True
        if not closed_any:
            break


def _estimated_audio_slot_centers() -> list[tuple[int, int]]:
    frame = _mixer_window_frame()
    if frame is None:
        return []
    mixer_x, mixer_y, _width, _height = frame
    return [
        (mixer_x + 192, mixer_y + 95),
        (mixer_x + 192, mixer_y + 112),
        (mixer_x + 192, mixer_y + 129),
        (mixer_x + 192, mixer_y + 146),
    ]


def _estimated_selected_track_audio_fx_menu_positions() -> list[tuple[int, int]]:
    frame = _tracks_window_frame()
    if frame is None:
        return []
    tracks_x, tracks_y, _width, _height = frame
    base_x = tracks_x + 452
    base_y = tracks_y + 232
    row_step = 17
    return [(base_x, base_y + (row_step * index)) for index in range(4)]


def _find_docked_mixer_audio_fx_row(
    slot_index: int = 0,
) -> tuple[dict[str, Any], float, float] | None:
    if pyautogui is None or Image is None or not OCR_TOOL.exists():
        return None

    for attempt in range(2):
        with tempfile.TemporaryDirectory(prefix="fortress-docked-mixer-") as tmpdir:
            capture = Path(tmpdir) / "docked-mixer.png"
            _capture_screen(capture)
            rows = _ocr_rows(capture)
            scale_x, scale_y = _screen_scale_for_image(capture)

            audio_fx_row = _find_text_row(rows, "Audio FX")
            sends_row = _find_text_row(rows, "Sends")
            if audio_fx_row is None and sends_row is None:
                if attempt == 0:
                    _activate_logic()
                    _click_logic_menu_item("View", "Show Mixer")
                    time.sleep(0.9)
                continue

            if audio_fx_row is not None:
                region_y = float(audio_fx_row.get("y", 0.0))
                anchor_x = float(audio_fx_row.get("x", 0.0)) + float(audio_fx_row.get("width", 0.0))
                min_y = region_y - 30.0
                max_y = region_y + 190.0
            else:
                region_y = float(sends_row.get("y", 0.0))
                anchor_x = float(sends_row.get("x", 0.0)) + 150.0
                min_y = region_y - 180.0
                max_y = region_y - 30.0
            min_x = anchor_x + 60.0
            ignored_exact = {
                "audio fx",
                "input",
                "sends",
                "output",
                "group",
                "automation",
                "pan",
                "db",
                "single",
                "tracks",
                "all",
                "read",
                "off",
            }
            candidates: list[dict[str, Any]] = []
            for row in rows:
                text = str(row.get("text", "")).strip()
                if not text:
                    continue
                lower = text.lower()
                if lower in ignored_exact:
                    continue
                if lower.startswith("bus ") or lower in {"st out", "0,0"}:
                    continue
                x = float(row.get("x", 0.0))
                y = float(row.get("y", 0.0))
                width = float(row.get("width", 0.0))
                if x < min_x or y < min_y or y > max_y or width < 70.0:
                    continue
                if any(token in lower for token in {"bus ", "st out", "read", "limit", "space d", "chan eq"}):
                    continue
                if not re.search(r"[a-z]", lower):
                    continue
                candidates.append(row)

            if not candidates:
                if attempt == 0:
                    _activate_logic()
                    _click_logic_menu_item("View", "Show Mixer")
                    time.sleep(0.9)
                continue

            candidates.sort(key=lambda row: (float(row.get("x", 0.0)), float(row.get("y", 0.0))))
            columns: list[list[dict[str, Any]]] = []
            for row in candidates:
                if not columns or abs(float(columns[-1][0].get("x", 0.0)) - float(row.get("x", 0.0))) > 120.0:
                    columns.append([row])
                else:
                    columns[-1].append(row)
            for column in columns:
                column.sort(key=lambda row: float(row.get("y", 0.0)))
                if slot_index < len(column):
                    return column[slot_index], scale_x, scale_y
            return columns[0][0], scale_x, scale_y
    return None


def _normalized_plugin_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _find_docked_mixer_audio_fx_row_matching(
    display_names: list[str],
) -> tuple[dict[str, Any], float, float] | None:
    if pyautogui is None or Image is None or not OCR_TOOL.exists():
        return None
    wanted = [_normalized_plugin_text(name) for name in display_names if name]
    if not wanted:
        return None

    for attempt in range(2):
        with tempfile.TemporaryDirectory(prefix="fortress-docked-mixer-match-") as tmpdir:
            capture = Path(tmpdir) / "docked-mixer-match.png"
            _capture_screen(capture)
            rows = _ocr_rows(capture)
            scale_x, scale_y = _screen_scale_for_image(capture)

            sends_row = _find_text_row(rows, "Sends")
            if sends_row is None:
                if attempt == 0:
                    _activate_logic()
                    _click_logic_menu_item("View", "Show Mixer")
                    time.sleep(0.9)
                continue

            min_x = float(sends_row.get("x", 0.0)) + 210.0
            min_y = float(sends_row.get("y", 0.0)) - 180.0
            max_y = float(sends_row.get("y", 0.0)) - 20.0
            best: dict[str, Any] | None = None
            best_score = -1
            for row in rows:
                text = str(row.get("text", "")).strip()
                if not text:
                    continue
                normalized = _normalized_plugin_text(text)
                if not normalized:
                    continue
                x = float(row.get("x", 0.0))
                y = float(row.get("y", 0.0))
                width = float(row.get("width", 0.0))
                if x < min_x or y < min_y or y > max_y or width < 60.0:
                    continue
                score = 0
                for name in wanted:
                    if normalized == name:
                        score = max(score, 1000)
                    elif normalized in name or name in normalized:
                        score = max(score, min(len(normalized), len(name)))
                if score > best_score:
                    best = row
                    best_score = score
            if best is not None and best_score > 0:
                return best, scale_x, scale_y
            if attempt == 0:
                _activate_logic()
                _click_logic_menu_item("View", "Show Mixer")
                time.sleep(0.9)
    return None


def _press_docked_mixer_audio_fx_menu(slot_index: int = 0) -> str | None:
    located = _find_docked_mixer_audio_fx_row(slot_index)
    if located is None or pyautogui is None:
        return None
    row, scale_x, scale_y = located
    point = (
        int((float(row.get("x", 0.0)) + float(row.get("width", 0.0)) - 4.0) * scale_x),
        int((float(row.get("y", 0.0)) + (float(row.get("height", 0.0)) / 2.0)) * scale_y),
    )
    _activate_logic()
    time.sleep(0.2)
    pyautogui.click(*point)
    return f"docked:menu;x={point[0]};y={point[1]};label={row.get('text', '')}"


def _press_docked_mixer_audio_fx_open(slot_index: int = 0) -> bool:
    located = _find_docked_mixer_audio_fx_row(slot_index)
    if located is None or pyautogui is None:
        return False
    row, scale_x, scale_y = located
    point = _center_from_row(row, scale_x, scale_y)
    _activate_logic()
    time.sleep(0.2)
    pyautogui.click(*point)
    return True


def _press_docked_mixer_audio_fx_open_matching(display_names: list[str]) -> bool:
    located = _find_docked_mixer_audio_fx_row_matching(display_names)
    if located is None or pyautogui is None:
        return False
    row, scale_x, scale_y = located
    point = _center_from_row(row, scale_x, scale_y)
    _activate_logic()
    time.sleep(0.2)
    pyautogui.click(*point)
    return True


def _menu_visible(rows: list[dict[str, Any]]) -> bool:
    for row in rows:
        text = str(row.get("text", "")).lower()
        if "audio units" in text or "au instruments" in text:
            return True
    return False


def _visible_plugin_rows(rows: list[dict[str, Any]], min_x: float) -> list[str]:
    items: list[str] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        if not text:
            continue
        if float(row.get("x", 0.0)) < min_x:
            continue
        lower = text.lower()
        if "(" not in text and lower not in {"recent", "no plug-in"}:
            continue
        items.append(text)
    return sorted(set(items))


def _click_format_row(
    rows: list[dict[str, Any]],
    scale_x: float,
    scale_y: float,
) -> bool:
    for label in ("Stereo", "Dual Mono", "Mono"):
        candidates = _find_text_rows(rows, label)
        if not candidates:
            continue
        target = candidates[0]
        pyautogui.click(*_text_click_point(target, scale_x, scale_y))
        return True
    return False


def _insert_waves_plugin_via_ocr(
    plugin_name: str,
    *,
    slot_x: int | None = None,
    slot_y: int | None = None,
    slot_index: int = 0,
    slot_kind: str = "audio_fx",
    vendor: str = "Waves",
) -> str | None:
    if pyautogui is None or Image is None:
        return None
    if not OCR_TOOL.exists():
        return None
    display_names = _preferred_plugin_display_names(plugin_name)

    _activate_logic()
    time.sleep(0.35)
    if pyautogui is not None:
        pyautogui.press("esc")
        time.sleep(0.1)
    _close_non_tracks_windows()
    _ensure_mixer_visible()

    with tempfile.TemporaryDirectory(prefix="fortress-insert-") as tmpdir:
        tmp = Path(tmpdir)

        rows: list[dict[str, Any]] = []
        menu_path = tmp / "menu-open.png"
        menu_opened = False
        opener = ""
        if slot_x is not None and slot_y is not None:
            candidate_slots = [(int(slot_x), int(slot_y))]
            for target_slot in candidate_slots:
                for _ in range(2):
                    pyautogui.click(*target_slot)
                    time.sleep(0.75)
                    _capture_screen(menu_path)
                    rows = _ocr_rows(menu_path)
                    if _menu_visible(rows):
                        menu_opened = True
                        opener = f"coords:{target_slot[0]},{target_slot[1]}"
                        break
                if menu_opened:
                    break
        else:
            for _ in range(3):
                if slot_kind == "instrument":
                    opener = _press_selected_instrument_slot_menu() or ""
                else:
                    opener = _press_selected_track_audio_fx_menu(slot_index) or ""
                    if not opener:
                        estimated = _estimated_selected_track_audio_fx_menu_positions()
                        if 0 <= slot_index < len(estimated):
                            ex, ey = estimated[slot_index]
                            pyautogui.click(ex, ey)
                            opener = f"tracks:estimated-direct;x={ex};y={ey}"
                    if not opener:
                        opener = _press_docked_mixer_audio_fx_menu(slot_index) or ""
                    if opener.startswith("tracks:"):
                        coords = _coords_from_opener(opener)
                        if coords is not None:
                            pyautogui.click(coords[0], coords[1])
                if not opener:
                    if slot_kind == "instrument":
                        pyautogui.click(417, 311)
                    else:
                        slots = _list_visible_audio_slots()
                        if not slots:
                            slots = _estimated_audio_slot_centers()
                        if slot_index >= len(slots):
                            return f"no_audio_plugin_slot_index:{slot_index}"
                        pyautogui.click(*slots[slot_index])
                time.sleep(0.75)
                _capture_screen(menu_path)
                rows = _ocr_rows(menu_path)
                if _menu_visible(rows):
                    menu_opened = True
                    break
                pyautogui.press("esc")
                time.sleep(0.2)
        if not menu_opened:
            if slot_kind == "audio_fx" and _wait_for_selected_track_fx(display_names):
                open_pressed = _press_selected_track_audio_fx_open(slot_index)
                if open_pressed:
                    time.sleep(2.0)
                return (
                    "ok;"
                    "trigger=tracks_audio_fx_fallback;"
                    "inserted_hint=True;"
                    f"open_pressed={open_pressed};"
                    f"opener={opener}"
                )
            return "menu_not_open"

        scale_x, scale_y = _screen_scale_for_image(menu_path)
        root_menu_label = "AU Instruments" if slot_kind == "instrument" else "Audio Units"
        audio_units_row = _find_text_row(rows, root_menu_label)
        if audio_units_row is None:
            return f"missing_root_menu:{root_menu_label}"
        audio_units_center = _center_from_row(audio_units_row, scale_x, scale_y)
        pyautogui.moveTo(*audio_units_center, duration=0.08)
        time.sleep(0.8)

        vendor_path = tmp / "vendor-open.png"
        _capture_screen(vendor_path)
        vendor_rows = _ocr_rows(vendor_path)
        scale_x, scale_y = _screen_scale_for_image(vendor_path)
        target_vendor = vendor
        vendor_row = _find_text_row(vendor_rows, target_vendor)
        if vendor_row is None:
            pyautogui.click(*audio_units_center)
            time.sleep(0.2)
            pyautogui.press("right")
            time.sleep(0.6)
            _capture_screen(vendor_path)
            vendor_rows = _ocr_rows(vendor_path)
            scale_x, scale_y = _screen_scale_for_image(vendor_path)
            vendor_row = _find_text_row(vendor_rows, target_vendor)
        if vendor_row is None:
            return f"missing_vendor:{target_vendor}"
        vendor_rows_ordered = _sorted_menu_rows(vendor_rows, ["Apple", "Waves", "Xfer Records"])
        if vendor_rows_ordered:
            top_vendor = vendor_rows_ordered[0]
            top_vendor_center = _center_from_row(top_vendor, scale_x, scale_y)
            down_presses = 0
            for index, row in enumerate(vendor_rows_ordered):
                text = str(row.get("text", "")).strip().lower()
                if target_vendor.lower() in text:
                    down_presses = index
                    break
            pyautogui.moveTo(*top_vendor_center, duration=0.08)
            pyautogui.click(*top_vendor_center)
            time.sleep(0.1)
            pyautogui.press("home")
            time.sleep(0.1)
            for _ in range(down_presses):
                pyautogui.press("down")
                time.sleep(0.05)
        else:
            vendor_center = _center_from_row(vendor_row, scale_x, scale_y)
            pyautogui.moveTo(*vendor_center, duration=0.08)
            pyautogui.click(*vendor_center)
            time.sleep(0.1)

        plugin_path = tmp / "plugin-list.png"
        pyautogui.press("right")
        time.sleep(0.35)
        _capture_screen(plugin_path)
        plugin_rows = _ocr_rows(plugin_path)
        scale_x, scale_y = _screen_scale_for_image(plugin_path)
        plugin_hover = (
            int(
                round(
                    (_center_from_row(vendor_row, scale_x, scale_y)[0])
                    + max(
                        180.0,
                        min(360.0, float(vendor_row.get("width", 0.0)) * scale_x * 1.8),
                    )
                )
            ),
            int(round((_center_from_row(vendor_row, scale_x, scale_y)[1]) + 10.0)),
        )
        last_visible_plugins: tuple[str, ...] | None = None
        repeated_visible_count = 0
        stalled_advance_mode = 0
        for _ in range(30):
            _capture_screen(plugin_path)
            plugin_rows = _ocr_rows(plugin_path)
            scale_x, scale_y = _screen_scale_for_image(plugin_path)
            target_row = _find_best_plugin_row(
                plugin_rows,
                display_names,
                min_x=float(waves_row.get("x", 0.0)) + 80.0,
            )
            visible_plugins = tuple(_visible_plugin_rows(plugin_rows, float(waves_row.get("x", 0.0)) + 80.0))
            if target_row is not None:
                if slot_kind == "instrument":
                    pyautogui.click(*_center_from_row(target_row, scale_x, scale_y))
                else:
                    pyautogui.click(*_text_click_point(target_row, scale_x, scale_y))
                time.sleep(0.8)
                verify_path = tmp / "post-click.png"
                _capture_screen(verify_path)
                verify_rows = _ocr_rows(verify_path)
                if _menu_visible(verify_rows):
                    verify_scale_x, verify_scale_y = _screen_scale_for_image(verify_path)
                    if not _click_format_row(verify_rows, verify_scale_x, verify_scale_y):
                        pyautogui.press("enter")
                    time.sleep(1.8)
                    _capture_screen(verify_path)
                    verify_rows = _ocr_rows(verify_path)
                else:
                    time.sleep(1.8)
                    _capture_screen(verify_path)
                    verify_rows = _ocr_rows(verify_path)
                open_pressed = False
                if slot_kind == "instrument":
                    open_pressed = _press_selected_instrument_slot_open()
                    if open_pressed:
                        time.sleep(2.0)
                        _capture_screen(verify_path)
                        verify_rows = _ocr_rows(verify_path)
                elif slot_kind == "audio_fx":
                    deadline = time.time() + 4.0
                    while _menu_visible(verify_rows) and time.time() < deadline:
                        time.sleep(0.25)
                        _capture_screen(verify_path)
                        verify_rows = _ocr_rows(verify_path)
                    if _menu_visible(verify_rows):
                        pyautogui.press("esc")
                        time.sleep(0.3)
                        _capture_screen(verify_path)
                        verify_rows = _ocr_rows(verify_path)
                    inserted_hint = _wait_for_selected_track_fx(display_names)
                    open_pressed = _press_selected_track_audio_fx_open(
                        slot_index,
                        display_names=display_names,
                    )
                    if open_pressed:
                        time.sleep(2.0)
                        _capture_screen(verify_path)
                        verify_rows = _ocr_rows(verify_path)
                else:
                    inserted_hint = False
                if not _menu_visible(verify_rows):
                    inserted_hint = any(_find_text_row(verify_rows, name) is not None for name in display_names)
                if not inserted_hint and slot_kind == "audio_fx":
                    inserted_hint = _selected_track_fx_contains(display_names)
                return (
                    "ok;"
                    "trigger=ocr_waves_menu;"
                    f"inserted_hint={inserted_hint};"
                    f"open_pressed={open_pressed};"
                    f"opener={opener}"
                )
            if not visible_plugins and not _menu_visible(plugin_rows):
                if slot_kind == "audio_fx" and _selected_track_fx_contains(display_names):
                    open_pressed = _press_selected_track_audio_fx_open(
                        slot_index,
                        display_names=display_names,
                    )
                    return (
                        "ok;"
                        "trigger=tracks_audio_fx_scan_fallback;"
                        "inserted_hint=True;"
                        f"open_pressed={open_pressed};"
                        f"opener={opener}"
                )
                return "menu_not_open"
            if visible_plugins and visible_plugins == last_visible_plugins:
                repeated_visible_count += 1
            else:
                repeated_visible_count = 0
                stalled_advance_mode = 0
            last_visible_plugins = visible_plugins
            if repeated_visible_count >= 2:
                pyautogui.moveTo(*plugin_hover, duration=0.05)
                pyautogui.click()
                time.sleep(0.1)
                if stalled_advance_mode == 0:
                    pyautogui.scroll(-220)
                elif stalled_advance_mode == 1:
                    for _ in range(8):
                        pyautogui.press("down")
                        time.sleep(0.04)
                elif stalled_advance_mode == 2:
                    pyautogui.press("pagedown")
                else:
                    break
                stalled_advance_mode += 1
                repeated_visible_count = 0
                last_visible_plugins = None
                time.sleep(0.6)
                continue
            pyautogui.moveTo(*plugin_hover, duration=0.05)
            pyautogui.click()
            time.sleep(0.05)
            pyautogui.scroll(-35)
            time.sleep(0.5)
        return "missing_target"


def _insert_plugin_legacy_jxa(plugin_name: str) -> str:
    safe_name = plugin_name.replace("\\", "\\\\").replace("'", "\\'")

    script = f"""
try {{
const logic = Application('{LOGIC_BUNDLE_ID}');
logic.activate();
delay(0.25);

const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  'no_process';
}} else {{
  process.frontmost = true;
  const windows = process.windows();
  if (windows.length === 0) {{
    'no_window';
  }} else {{
    let targetWindow = null;
    for (const win of windows) {{
      try {{
        if (String(win.name()).includes(' - Tracks')) {{
          targetWindow = win;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!targetWindow) {{
      targetWindow = windows[0];
    }}

    const all = targetWindow.entireContents();
    const slots = [];
    for (const el of all) {{
      try {{
        if (
          String(el.role()) === 'AXButton'
          && (
            String(el.description()) === 'audio plug-in'
            || String(el.description()) === 'audioPlugIn'
          )
        ) {{
          let pos = [0, 0];
          try {{ pos = el.position(); }} catch (e) {{}}
          slots.push({{
            ref: el,
            x: Number(pos[0]),
            y: Number(pos[1]),
          }});
        }}
      }} catch (e) {{}}
    }}
    let targetSlot = null;
    let slotPos = [0, 0];
    if (slots.length > 0) {{
      slots.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
      targetSlot = slots[0].ref;
      slotPos = [slots[0].x, slots[0].y];
    }}
    if (!targetSlot) {{
      JSON.stringify({{
        status: 'no_audio_plugin_slot',
        trigger: '',
        inserted_hint: false,
        open_pressed: false,
      }});
    }} else {{
      let triggerButton = targetSlot;
      let triggerKind = 'audio plug-in';
      let bestList = null;
      let bestListScore = 999999;
      for (const el of all) {{
        try {{
          if (String(el.role()) === 'AXButton' && String(el.description()) === 'list') {{
            let pos = [0, 0];
            try {{ pos = el.position(); }} catch (e) {{}}
            const dx = Math.abs(Number(pos[0]) - Number(slotPos[0]));
            const dy = Number(pos[1]) - Number(slotPos[1]);
            if (Math.abs(dy) > 8) {{
              continue;
            }}
            const score = dx + (Math.abs(dy) * 3);
            if (score < bestListScore && dx < 90) {{
              bestListScore = score;
              bestList = el;
            }}
          }}
        }} catch (e) {{}}
      }}
      if (bestList) {{
        triggerButton = bestList;
        triggerKind = 'list';
      }}

      if (triggerKind === 'audio plug-in') {{
        let usedLegacyAction = false;
        try {{
          const actions = triggerButton.actions();
          if (actions.length > 1) {{
            actions[1].perform();
            usedLegacyAction = true;
          }}
        }} catch (e) {{}}
        if (!usedLegacyAction) {{
          triggerButton.actions.byName('AXPress').perform();
        }} else {{
          triggerKind = 'audio plug-in-legacy-action';
        }}
      }} else {{
        triggerButton.actions.byName('AXPress').perform();
      }}
      delay(0.35);

      let searchInjected = false;
      try {{
        const searchElements = targetWindow.entireContents();
        for (const el of searchElements) {{
          try {{
            if (String(el.role()) === 'AXTextField' && String(el.description()) === 'FOCUS_SET_TEST') {{
              el.value = '{safe_name}';
              searchInjected = true;
              break;
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}

      if (!searchInjected) {{
        const app = Application.currentApplication();
        app.includeStandardAdditions = true;
        try {{
          app.setTheClipboardTo('{safe_name}');
          delay(0.05);
          se.keystroke('v', {{using: ['command down']}});
        }} catch (e) {{
          se.keystroke('{safe_name}');
        }}
      }}
      delay(0.12);
      se.keyCode(36);
      if (searchInjected) {{
        delay(0.18);
        se.keyCode(36);
      }}
      delay(0.6);

      const windowTitles = [];
      for (const win of process.windows()) {{
        try {{ windowTitles.push(String(win.name())); }} catch (e) {{}}
      }}

      JSON.stringify({{
        status: 'ok',
        trigger: triggerKind,
        inserted_hint: false,
        open_pressed: false,
        windows: windowTitles,
      }});
    }}
  }}
}}
}} catch (e) {{
  JSON.stringify({{
    status: 'exception',
    message: String(e),
  }});
}}
"""
    try:
        raw = run_jxa(script, timeout=30).strip()
    except Exception as exc:
        return f"error:{exc}"
    if not raw:
        return "unknown"
    if not raw.lstrip().startswith("{"):
        return raw
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        return raw
    status = str(payload.get("status", "unknown"))
    if status == "exception":
        return f"exception:{payload.get('message', 'unknown')}"
    return (
        f"{status};"
        f"trigger={payload.get('trigger', '')};"
        f"inserted_hint={bool(payload.get('inserted_hint'))};"
        f"open_pressed={bool(payload.get('open_pressed'))}"
    )


def insert_plugin(
    plugin_name: str,
    *,
    slot_x: int | None = None,
    slot_y: int | None = None,
    slot_index: int = 0,
    slot_kind: str = "audio_fx",
    vendor: str = "Waves",
) -> str:
    ocr_result = _insert_waves_plugin_via_ocr(
        plugin_name,
        slot_x=slot_x,
        slot_y=slot_y,
        slot_index=slot_index,
        slot_kind=slot_kind,
        vendor=vendor,
    )
    if ocr_result is not None:
        return ocr_result
    return _insert_plugin_legacy_jxa(plugin_name)


def open_current_plugin(
    plugin_name: str | None = None,
    *,
    slot_index: int = 0,
    slot_kind: str = "audio_fx",
) -> str:
    if slot_kind == "instrument":
        ok = _press_selected_instrument_slot_open()
    else:
        display_names = _preferred_plugin_display_names(plugin_name) if plugin_name else None
        ok = _press_selected_track_audio_fx_open(slot_index, display_names=display_names)
    return "ok" if ok else "failed"


def list_window_titles() -> list[str]:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
}} else {{
  const out = [];
  for (const win of process.windows()) {{
    try {{ out.push(String(win.name())); }} catch (e) {{}}
  }}
  JSON.stringify(out);
}}
"""
    for _ in range(3):
        try:
            raw = run_jxa(script, timeout=5)
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                return []
            return [str(item) for item in parsed]
        except Exception:
            pass
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description="Insert plugin into first visible audio plug-in slot.")
    parser.add_argument("plugin_name", help="Plugin name to type in Logic insert search")
    parser.add_argument("--slot-x", type=int, default=None)
    parser.add_argument("--slot-y", type=int, default=None)
    parser.add_argument("--slot-index", type=int, default=0, help="0-based visible empty audio slot index")
    parser.add_argument(
        "--slot-kind",
        choices=("audio_fx", "instrument"),
        default="audio_fx",
        help="Target a standard audio FX slot or the selected software instrument slot",
    )
    parser.add_argument(
        "--open-only",
        action="store_true",
        help="Only press the current slot's open button instead of inserting a new plugin.",
    )
    args = parser.parse_args()
    if (args.slot_x is None) != (args.slot_y is None):
        parser.error("Provide both --slot-x and --slot-y when using coordinate mode.")

    if args.open_only:
        result = open_current_plugin(
            args.plugin_name,
            slot_index=args.slot_index,
            slot_kind=args.slot_kind,
        )
    else:
        result = insert_plugin(
            args.plugin_name,
            slot_x=args.slot_x,
            slot_y=args.slot_y,
            slot_index=args.slot_index,
            slot_kind=args.slot_kind,
        )
    print(f"insert_result={result}")
    titles = list_window_titles()
    print(f"window_count={len(titles)}")
    for title in titles:
        print(f"- {title}")


if __name__ == "__main__":
    main()
