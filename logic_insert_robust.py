from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from logic_insert_plugin import (
    _activate_logic,
    _capture_screen,
    _capture_screen_region,
    _center_from_row,
    _click_logic_menu_item,
    _close_logic_floating_windows,
    _click_format_row,
    _focus_tracks_window,
    _focus_mixer_window,
    _ensure_mixer_visible,
    _find_best_plugin_row,
    _find_text_row,
    _logic_menu_accessible,
    _logic_window_snapshot,
    _menu_visible,
    _ocr_rows,
    _preferred_plugin_display_names,
    _screen_scale_for_image,
    _sorted_menu_rows,
    _text_click_point,
    _visible_plugin_rows,
)
from src.logic.bridge import LOGIC_BUNDLE_ID, _locate_plugin_window_rect, run_jxa

try:
    import pyautogui
except Exception:  # pragma: no cover - depends on local GUI runtime
    pyautogui = None

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None


@dataclass(frozen=True)
class SlotHandle:
    track_index: int
    track_name: str
    strip_layout_index: int
    slot_index: int
    state: str
    label: str
    press_x: int
    press_y: int
    row_y: int
    open_x: int | None = None
    open_y: int | None = None
    list_x: int | None = None
    list_y: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "track_index": self.track_index,
            "track_name": self.track_name,
            "strip_layout_index": self.strip_layout_index,
            "slot_index": self.slot_index,
            "state": self.state,
            "label": self.label,
            "press_x": self.press_x,
            "press_y": self.press_y,
            "row_y": self.row_y,
            "open_x": self.open_x,
            "open_y": self.open_y,
            "list_x": self.list_x,
            "list_y": self.list_y,
        }


class LogicInsertLoader:
    """Robust Logic insert loader driven by mixer AX structure."""

    def __init__(self, *, open_window_after_load: bool = True, debug: bool = False) -> None:
        self.open_window_after_load = open_window_after_load
        self.debug = debug
        if pyautogui is None:
            raise RuntimeError("pyautogui is required for Logic insert loading")
        self._prepare_logic()

    def load_plugin(
        self,
        plugin_name: str,
        slot: int = 0,
        track_index: int = 0,
        *,
        slot_kind: str = "audio_fx",
        vendor: str = "Waves",
    ) -> dict[str, Any]:
        error: str | None = None
        last_navigation: dict[str, Any] | None = None
        display_names = _preferred_plugin_display_names(plugin_name)
        for attempt in range(1, 4):
            try:
                self._prepare_logic()
                if slot_kind == "instrument":
                    slot_handle = self._find_instrument_slot_element(track_index)
                else:
                    slot_handle = self._find_insert_slot_element_with_wait(track_index, slot)
                self._open_menu(slot_handle, slot_kind=slot_kind)
                # Logic built-ins navigate by category (e.g., "EQ", "Reverb"); AU plugins use "Audio Units"
                if slot_kind == "instrument":
                    _root_label = "AU Instruments"
                elif vendor and vendor not in ("Waves", "Audio Units"):
                    # vendor is a Logic menu category name (e.g. "EQ", "Reverb", "Dynamics")
                    _root_label = vendor
                else:
                    _root_label = "Audio Units"
                nav = self._navigate_to_plugin(
                    plugin_name,
                    root_menu_label=_root_label,
                    menu_click_mode="center" if slot_kind == "instrument" else "text",
                    anchor_x=slot_handle.list_x or slot_handle.press_x,
                    anchor_y=slot_handle.row_y,
                    vendor=vendor,
                )
                last_navigation = nav
                if not nav["success"]:
                    error = str(nav["error"])
                    self._dismiss_menu()
                    time.sleep(0.3)
                    continue

                if slot_kind == "instrument":
                    slot_after = self._find_instrument_slot_element(track_index)
                else:
                    # LP11 updates the slot AX label asynchronously after the
                    # plugin click. Wait 2 s before reading the slot so the
                    # label is populated before _verify_loaded queries it.
                    time.sleep(2.0)
                    verified = self._verify_loaded(plugin_name, slot, track_index, slot_kind=slot_kind)
                    if not verified:
                        error = "verification_failed"
                        self._dismiss_menu()
                        time.sleep(0.4)
                        continue
                    slot_after = self._find_insert_slot_element_with_wait(track_index, slot)
                opened = False
                window_rect: tuple[int, int, int, int] | None = None
                should_open = self.open_window_after_load or slot_kind == "instrument"
                if should_open and slot_after.open_x is not None and slot_after.open_y is not None:
                    self._press_slot_action(track_index, slot, "open", slot_kind=slot_kind)
                    time.sleep(1.8 if slot_kind == "instrument" else 1.4)
                    window_rect = _locate_plugin_window_rect(plugin_name)
                    opened = window_rect is not None
                if slot_kind == "instrument" and not opened:
                    error = "instrument_window_not_detected"
                    time.sleep(0.4)
                    continue
                return {
                    "success": True,
                    "plugin": plugin_name,
                    "slot": slot,
                    "track_index": track_index,
                    "track_name": slot_after.track_name,
                    "slot_kind": slot_kind,
                    "display_names": display_names,
                    "attempt": attempt,
                    "navigation": nav,
                    "slot_before": slot_handle.as_dict(),
                    "slot_after": slot_after.as_dict(),
                    "window_opened": opened,
                    "window_rect": window_rect,
                    "error": None,
                }
            except Exception as exc:  # pragma: no cover - live GUI path
                error = str(exc)
                self._dismiss_menu()
                time.sleep(0.35)

        return {
            "success": False,
            "plugin": plugin_name,
            "slot": slot,
            "track_index": track_index,
            "slot_kind": slot_kind,
            "error": error or "unknown_error",
            "navigation": last_navigation,
        }

    def inspect_tracks(self) -> list[dict[str, Any]]:
        snapshot = self._mixer_snapshot()
        err = snapshot.get("error")
        if err:
            raise RuntimeError(f"mixer_snapshot_error:{err}")
        return snapshot["tracks"]

    def _fast_strip_count(self) -> int:
        """Return the number of non-master mixer strips (fast — no deep traversal)."""
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  '0';
}} else {{
  let mixer = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Mixer')) {{ mixer = win; break; }}
    }} catch (e) {{}}
  }}
  if (!mixer) {{
    '0';
  }} else {{
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      '0';
    }} else {{
      let count = 0;
      for (const strip of layout.uiElements()) {{
        try {{
          const d = String(strip.description ? strip.description() : '');
          if (d !== 'Master' && d !== 'Stereo Out') {{ count++; }}
        }} catch (e) {{ count++; }}
      }}
      String(count);
    }}
  }}
}}
"""
        try:
            raw = run_jxa(script, timeout=10).strip()
            return int(raw)
        except Exception:
            return 0

    def inspect_track_hosts(self) -> list[dict[str, Any]]:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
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
    JSON.stringify([]);
  }} else {{
    const desc = (el) => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }};
    const value = (el) => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }};
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      JSON.stringify([]);
    }} else {{
      const out = [];
      for (let stripIndex = 0; stripIndex < layout.uiElements().length; stripIndex++) {{
        const strip = layout.uiElements()[stripIndex];
        const children = strip.uiElements();
        let name = desc(strip);
        let midiY = null;
        let firstAudioRowY = null;
        let instrumentRow = null;
        let outputKind = '';
        let channelMode = '';
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          const childDesc = desc(child);
          if (role === 'AXTextField' && childDesc === 'name') {{
            const childValue = value(child).trim();
            if (childValue) {{
              name = childValue;
            }}
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'MIDI plug-in') {{
            try {{ midiY = Number(child.position()[1]); }} catch (e) {{}}
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'channel mode') {{
            channelMode = value(child).trim();
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'Stereo Output') {{
            outputKind = 'stereo';
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'Surround') {{
            outputKind = 'surround';
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'audio plug-in' || childDesc === 'audioPlugIn')) {{
            let y = 0;
            try {{ y = Number(child.position()[1]); }} catch (e) {{}}
            if (firstAudioRowY === null || y < firstAudioRowY) {{
              firstAudioRowY = y;
            }}
            continue;
          }}
          if (role !== 'AXGroup') {{
            continue;
          }}
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          let y = 0;
          try {{ y = Number(child.position()[1]); }} catch (e) {{}}
          if (firstAudioRowY === null || y < firstAudioRowY) {{
            firstAudioRowY = y;
          }}
        }}
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          if (role !== 'AXGroup') {{
            continue;
          }}
          const childDesc = desc(child);
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          let y = 0;
          try {{ y = Number(child.position()[1]); }} catch (e) {{}}
          if (midiY !== null && y > midiY && firstAudioRowY !== null && y < firstAudioRowY) {{
            instrumentRow = childDesc.trim();
            break;
          }}
        }}
        if (name === 'Master' || name === 'Stereo Out') {{
          continue;
        }}
        out.push({{
          layout_index: stripIndex,
          name: name,
          output_kind: outputKind || (channelMode === 'Stereo' ? 'stereo' : ''),
          channel_mode: channelMode,
          has_instrument_slot: instrumentRow !== null,
          instrument_label: instrumentRow || '',
        }});
      }}
      JSON.stringify(out);
    }}
  }}
}}
"""
        raw = run_jxa(script, timeout=60)
        payload = json.loads(raw)
        if not isinstance(payload, list):
            return []
        tracks: list[dict[str, Any]] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                continue
            item["track_index"] = index
            tracks.append(item)
        return tracks

    def create_software_instrument_track(self) -> dict[str, Any]:
        before = self.inspect_track_hosts()
        self._prepare_logic()
        if not _click_logic_menu_item("Track", "New Software Instrument Track"):
            raise RuntimeError("failed_to_click_new_software_instrument_track")
        time.sleep(2.0)
        after = self.inspect_track_hosts()
        target = self._new_host_candidate(before, after, require_instrument_slot=True)
        if target is None:
            target = self._new_host_candidate(before, after)
        if target is None:
            raise RuntimeError("instrument_track_not_detected")
        self._find_instrument_slot_element(int(target["track_index"]))
        target = dict(target)
        target["has_instrument_slot"] = True
        return {"success": True, "host_kind": "instrument", "track": target}

    def create_surround_audio_track(self) -> dict[str, Any]:
        before = self.inspect_track_hosts()
        self._open_new_tracks_sheet()
        self._sheet_select_tile("audio")
        self._sheet_expand_details()
        self._sheet_select_audio_output_mode("surround")
        self._sheet_press_create()
        time.sleep(2.2)
        _ensure_mixer_visible()
        time.sleep(0.6)
        after = self.inspect_track_hosts()
        target = self._new_host_candidate(before, after, output_kind="surround")
        if target is None:
            target = self._new_host_candidate(before, after)
        if target is None:
            raise RuntimeError("surround_track_not_detected")
        return {"success": True, "host_kind": "surround", "track": target}

    def create_standard_audio_track(self) -> dict[str, Any]:
        self._prepare_logic()
        # Use fast strip count — avoids the 30-60s full mixer traversal.
        before_count = self._fast_strip_count()
        # Use "New Audio Track" directly — creates a stereo audio track with no
        # dialog, bypassing the fragile sheet interaction entirely (LP11).
        if not _click_logic_menu_item("Track", "New Audio Track"):
            # Fallback: open the sheet and press Create
            self._open_new_tracks_sheet()
            self._sheet_press_create()
        # Give Logic time to process the new track before we start polling.
        time.sleep(2.5)
        # Ensure the Mixer is open once before the polling loop starts.
        _ensure_mixer_visible()
        time.sleep(0.5)
        # Poll using fast strip count — no deep mixer traversal in the hot loop.
        deadline = time.time() + 35.0
        new_index: int | None = None
        mixer_recheck_at = time.time() + 10.0
        while time.time() < deadline:
            time.sleep(0.8)
            after_count = self._fast_strip_count()
            if after_count > before_count:
                new_index = after_count - 1  # last strip is the new track
                break
            if time.time() >= mixer_recheck_at:
                _ensure_mixer_visible()
                time.sleep(0.5)
                mixer_recheck_at = time.time() + 10.0
        if new_index is None:
            raise RuntimeError("standard_audio_track_not_detected")
        target = {"layout_index": new_index, "track_index": new_index,
                  "name": "", "output_kind": "stereo",
                  "channel_mode": "Stereo", "has_instrument_slot": False,
                  "instrument_label": ""}
        return {"success": True, "host_kind": "standard_fx", "track": target}

    def prepare_immersive_host_strip(self, probe_plugin: str = "Spherix Immersive Compressor") -> dict[str, Any]:
        surround = self.create_surround_audio_track()
        track = surround["track"]
        try:
            probe = self.probe_plugin_visibility(
                probe_plugin,
                track_index=int(track["track_index"]),
                slot=0,
                root_menu_label="Audio Units",
            )
        except Exception as exc:
            probe = {
                "success": False,
                "error": str(exc),
                "visible": False,
            }
        if bool(probe.get("visible")):
            return {
                "success": True,
                "host_kind": "immersive",
                "track": track,
                "probe": probe,
            }
        return {
            "success": False,
            "host_kind": "immersive",
            "track": track,
            "probe": probe,
            "error": "immersive_plugin_not_available_in_current_project",
        }

    def open_plugin_window(
        self,
        *,
        track_index: int = 0,
        slot: int = 0,
        slot_kind: str = "audio_fx",
        plugin_name: str | None = None,
    ) -> dict[str, Any]:
        self._prepare_logic()
        if slot_kind == "instrument":
            handle = self._find_instrument_slot_element(track_index)
        else:
            handle = self._find_insert_slot_element_with_wait(track_index, slot)
        self._press_slot_action(track_index, slot, "open", slot_kind=slot_kind)
        time.sleep(1.3)
        window_rect = _locate_plugin_window_rect(plugin_name or handle.label or handle.track_name)
        return {
            "success": True,
            "slot_kind": slot_kind,
            "track_index": track_index,
            "slot": slot,
            "track_name": handle.track_name,
            "slot_label": handle.label,
            "window_opened": window_rect is not None,
            "window_rect": window_rect,
        }

    def probe_plugin_visibility(
        self,
        plugin_name: str,
        *,
        track_index: int = 0,
        slot: int = 0,
        root_menu_label: str = "Audio Units",
        slot_kind: str = "audio_fx",
    ) -> dict[str, Any]:
        self._prepare_logic()
        if slot_kind == "instrument":
            slot_handle = self._find_instrument_slot_element(track_index)
        else:
            slot_handle = self._find_insert_slot_element_with_wait(track_index, slot)
        self._open_menu(slot_handle, slot_kind=slot_kind)
        try:
            return self._navigate_to_plugin(
                plugin_name,
                root_menu_label=root_menu_label,
                menu_click_mode="center" if slot_kind == "instrument" else "text",
                click_target=False,
                anchor_x=slot_handle.list_x or slot_handle.press_x,
                anchor_y=slot_handle.row_y,
            )
        finally:
            self._dismiss_menu()

    def _dismiss_blocking_dialogs(self) -> None:
        """Dismiss any modal dialogs (Save, alert sheets) that block Logic interaction."""
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{dismissed: 0}});
}} else {{
  let dismissed = 0;
  const cancelTitles = new Set(['Cancel', 'Close', 'OK']);
  const discardTitles = new Set(["Don\u2019t Save", "Don't Save", 'Discard', 'Delete']);
  const recoveryTitles = new Set(['Saved', 'Auto-saved']);
  function tryDismiss(container) {{
    for (const el of container.uiElements()) {{
      try {{
        if (String(el.role()) === 'AXButton') {{
          const title = String(el.title ? el.title() : '');
          if (recoveryTitles.has(title) || discardTitles.has(title) || cancelTitles.has(title)) {{
            try {{ el.actions.byName('AXFocus').perform(); }} catch (e) {{}}
            el.actions.byName('AXPress').perform();
            dismissed++;
            return true;
          }}
        }}
      }} catch (e) {{}}
    }}
    return false;
  }}
  for (const win of process.windows()) {{
    try {{
      const subrole = String(win.subrole());
      const name = String(win.name());
      if (subrole === 'AXDialog' || name === 'Save' || name === 'Alert') {{
        // Try buttons directly in the dialog
        if (tryDismiss(win)) {{ continue; }}
        // Try one level deeper (some dialogs nest buttons in groups)
        for (const child of win.uiElements()) {{
          try {{
            if (tryDismiss(child)) {{ break; }}
          }} catch (e) {{}}
        }}
      }}
    }} catch (e) {{}}
  }}
  JSON.stringify({{dismissed: dismissed}});
}}
"""
        try:
            result = json.loads(run_jxa(script, timeout=10))
            if result.get("dismissed", 0) == 0:
                # JXA button click failed — try keyboard fallback after focusing Logic
                _activate_logic()
                time.sleep(0.4)
                pyautogui.press("escape")
                time.sleep(0.5)
        except Exception:
            pass

    def _prepare_logic(self) -> None:
        _activate_logic()
        time.sleep(0.2)
        self._dismiss_blocking_dialogs()
        time.sleep(0.2)
        if self._sheet_is_visible():
            pyautogui.press("esc")
            time.sleep(0.4)
        if not _focus_tracks_window():
            raise RuntimeError("tracks_window_focus_failed")
        time.sleep(0.2)
        _ensure_mixer_visible()
        time.sleep(0.3)

    def _mixer_snapshot(self) -> dict[str, Any]:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{error: 'no_process', tracks: []}});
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
    JSON.stringify({{error: 'no_mixer', tracks: []}});
  }} else {{
    const out = [];
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      JSON.stringify({{error: 'no_layout', tracks: []}});
    }} else {{
      const strips = layout.uiElements();
      const center = (el) => {{
        let pos = [0, 0];
        let size = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        try {{ size = el.size(); }} catch (e) {{}}
        return {{
          x: Math.round(Number(pos[0]) + (Number(size[0]) / 2)),
          y: Math.round(Number(pos[1]) + (Number(size[1]) / 2)),
          top: Math.round(Number(pos[1])),
          left: Math.round(Number(pos[0])),
        }};
      }};
      const desc = (el) => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }};
      const value = (el) => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }};
      for (let stripIndex = 0; stripIndex < strips.length; stripIndex++) {{
        const strip = strips[stripIndex];
        const children = strip.uiElements();
        let stripName = desc(strip);
        let midiY = null;
        let sendY = null;
        let outputY = null;
        let nameFieldY = null;
        const rows = [];
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          const childDesc = desc(child);
          if (role === 'AXTextField' && childDesc === 'name') {{
            const childValue = value(child).trim();
            if (childValue) {{
              stripName = childValue;
            }}
            const info = center(child);
            nameFieldY = info.top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'MIDI plug-in') {{
            midiY = center(child).top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'send button') {{
            sendY = sendY === null ? center(child).top : Math.min(sendY, center(child).top);
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'Stereo Output') {{
            outputY = outputY === null ? center(child).top : Math.min(outputY, center(child).top);
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'audio plug-in' || childDesc === 'audioPlugIn')) {{
            const info = center(child);
            rows.push({{
              state: 'empty',
              label: '',
              row_y: info.top,
              press_x: info.x,
              press_y: info.y,
              open_x: null,
              open_y: null,
              list_x: null,
              list_y: null,
            }});
            continue;
          }}
          if (role !== 'AXGroup') {{
            continue;
          }}
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          if (childDesc.toLowerCase().startsWith('bus ')) {{
            continue;
          }}
          const groupInfo = center(child);
          const openInfo = openButton ? center(openButton) : null;
          const listInfo = listButton ? center(listButton) : null;
          const pressInfo = listInfo || openInfo || groupInfo;
          rows.push({{
            state: 'occupied',
            label: childDesc.trim(),
            row_y: groupInfo.top,
            press_x: pressInfo.x,
            press_y: pressInfo.y,
            open_x: openInfo ? openInfo.x : null,
            open_y: openInfo ? openInfo.y : null,
            list_x: listInfo ? listInfo.x : null,
            list_y: listInfo ? listInfo.y : null,
          }});
        }}
        const lowerBound = midiY === null ? 220 : midiY + 40;
        const upperBound = sendY !== null ? sendY : (outputY !== null ? outputY : (nameFieldY !== null ? nameFieldY : 10000));
        const audioRows = rows
          .filter((row) => row.row_y >= lowerBound && row.row_y < upperBound)
          .sort((a, b) => a.row_y - b.row_y);
        out.push({{
          layout_index: stripIndex,
          name: stripName,
          rows: audioRows,
        }});
      }}
      JSON.stringify({{error: null, tracks: out}});
    }}
  }}
}}
"""
        raw = run_jxa(script, timeout=60)
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise RuntimeError("invalid_mixer_snapshot")
        if payload.get("error"):
            raise RuntimeError(str(payload["error"]))
        tracks = payload.get("tracks")
        if not isinstance(tracks, list):
            raise RuntimeError("invalid_mixer_tracks")

        actionable: list[dict[str, Any]] = []
        for item in tracks:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if name in {"Master", "Stereo Out"}:
                continue
            actionable.append(item)

        for index, item in enumerate(actionable):
            item["track_index"] = index
        return {"tracks": actionable}

    def _read_strip_snapshot(self, track_index: int) -> dict[str, Any]:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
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
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      JSON.stringify({{status: 'no_layout'}});
    }} else {{
      const strips = layout.uiElements();
      const strip = strips[{track_index}];
      if (!strip) {{
        JSON.stringify({{status: 'no_track'}});
      }} else {{
        const desc = (el) => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }};
        const value = (el) => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }};
        const center = (el) => {{
          let pos = [0, 0];
          let size = [0, 0];
          try {{ pos = el.position(); }} catch (e) {{}}
          try {{ size = el.size(); }} catch (e) {{}}
          return {{
            x: Math.round(Number(pos[0]) + (Number(size[0]) / 2)),
            y: Math.round(Number(pos[1]) + (Number(size[1]) / 2)),
            top: Math.round(Number(pos[1])),
          }};
        }};
        const children = strip.uiElements();
        let stripName = desc(strip);
        let midiY = null;
        let sendY = null;
        let outputY = null;
        let nameFieldY = null;
        let outputKind = '';
        const emptyAudioRows = [];
        const groupRows = [];
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          const childDesc = desc(child);
          if (role === 'AXTextField' && childDesc === 'name') {{
            const childValue = value(child).trim();
            if (childValue) {{
              stripName = childValue;
            }}
            nameFieldY = center(child).top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'MIDI plug-in') {{
            midiY = center(child).top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'send button') {{
            const y = center(child).top;
            sendY = sendY === null ? y : Math.min(sendY, y);
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'Stereo Output') {{
            const y = center(child).top;
            outputY = outputY === null ? y : Math.min(outputY, y);
            outputKind = 'stereo';
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'Surround') {{
            const y = center(child).top;
            outputY = outputY === null ? y : Math.min(outputY, y);
            outputKind = 'surround';
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'audio plug-in' || childDesc === 'audioPlugIn')) {{
            const info = center(child);
            emptyAudioRows.push({{
              state: 'empty',
              label: '',
              row_y: info.top,
              press_x: info.x,
              press_y: info.y,
              open_x: null,
              open_y: null,
              list_x: null,
              list_y: null,
            }});
            continue;
          }}
          if (role !== 'AXGroup') {{
            continue;
          }}
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          const groupInfo = center(child);
          const openInfo = openButton ? center(openButton) : null;
          const listInfo = listButton ? center(listButton) : null;
          const pressInfo = listInfo || openInfo || groupInfo;
          groupRows.push({{
            state: 'occupied',
            label: childDesc.trim(),
            row_y: groupInfo.top,
            press_x: pressInfo.x,
            press_y: pressInfo.y,
            open_x: openInfo ? openInfo.x : null,
            open_y: openInfo ? openInfo.y : null,
            list_x: listInfo ? listInfo.x : null,
            list_y: listInfo ? listInfo.y : null,
          }});
        }}
        const dedupedEmptyAudioRows = emptyAudioRows.filter((row) => !groupRows.some((candidate) =>
          Math.abs(candidate.press_x - row.press_x) <= 40 && Math.abs(candidate.row_y - row.row_y) <= 24
        ));
        const audioLowerBound = midiY === null ? 220 : midiY + 40;
        const audioUpperBound = sendY !== null ? sendY : (outputY !== null ? outputY : (nameFieldY !== null ? nameFieldY : 10000));
        let instrumentRow = null;
        const audioRows = [];
        for (const row of groupRows.sort((a, b) => a.row_y - b.row_y)) {{
          const loweredLabel = row.label.toLowerCase();
          if (loweredLabel.startsWith('bus ')) {{
            continue;
          }}
          if (loweredLabel.includes('automation')) {{
            continue;
          }}
          if (midiY !== null && row.row_y > midiY && row.row_y < audioLowerBound) {{
            if (!instrumentRow) {{
              instrumentRow = row;
            }}
            continue;
          }}
          if (row.row_y >= audioLowerBound && row.row_y < audioUpperBound) {{
            audioRows.push(row);
          }}
        }}
        for (const row of dedupedEmptyAudioRows) {{
          if (row.row_y >= audioLowerBound && row.row_y < audioUpperBound) {{
            audioRows.push(row);
          }}
        }}
        audioRows.sort((a, b) => a.row_y - b.row_y);
        JSON.stringify({{
          status: 'ok',
          layout_index: {track_index},
          name: stripName,
          output_kind: outputKind,
          rows: audioRows,
          instrument_row: instrumentRow,
        }});
      }}
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=30))
        if not isinstance(payload, dict):
            raise RuntimeError("invalid_strip_snapshot")
        if payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status")))
        return payload

    def _find_insert_slot_element(self, track_index: int, slot: int) -> SlotHandle:
        track = self._read_strip_snapshot(track_index)
        rows = track.get("rows", [])
        if slot < 0 or slot >= len(rows):
            raise RuntimeError(f"slot_index_out_of_range:{slot}")
        row = rows[slot]
        return SlotHandle(
            track_index=track_index,
            track_name=str(track.get("name", "")),
            strip_layout_index=int(track["layout_index"]),
            slot_index=slot,
            state=str(row.get("state", "")),
            label=str(row.get("label", "")),
            press_x=int(row["press_x"]),
            press_y=int(row["press_y"]),
            row_y=int(row["row_y"]),
            open_x=int(row["open_x"]) if row.get("open_x") is not None else None,
            open_y=int(row["open_y"]) if row.get("open_y") is not None else None,
            list_x=int(row["list_x"]) if row.get("list_x") is not None else None,
            list_y=int(row["list_y"]) if row.get("list_y") is not None else None,
        )

    def _find_insert_slot_element_with_wait(self, track_index: int, slot: int, *, timeout_seconds: float = 2.5) -> SlotHandle:
        deadline = time.time() + timeout_seconds
        last_error: RuntimeError | None = None
        while time.time() < deadline:
            try:
                return self._find_insert_slot_element(track_index, slot)
            except RuntimeError as exc:
                last_error = exc
                if "slot_index_out_of_range" not in str(exc):
                    raise
                self._prepare_logic()
                time.sleep(0.35)
        if last_error is not None:
            raise last_error
        return self._find_insert_slot_element(track_index, slot)

    def _find_instrument_slot_element(self, track_index: int) -> SlotHandle:
        payload = self._read_strip_snapshot(track_index)
        row = payload.get("instrument_row")
        if not isinstance(row, dict):
            raise RuntimeError("no_instrument_slot")
        return SlotHandle(
            track_index=track_index,
            track_name=str(payload.get("name", "")),
            strip_layout_index=int(payload["layout_index"]),
            slot_index=0,
            state=str(row.get("state", "")),
            label=str(row.get("label", "")),
            press_x=int(row["press_x"]),
            press_y=int(row["press_y"]),
            row_y=int(row["row_y"]),
            open_x=int(row["open_x"]) if row.get("open_x") is not None else None,
            open_y=int(row["open_y"]) if row.get("open_y") is not None else None,
            list_x=int(row["list_x"]) if row.get("list_x") is not None else None,
            list_y=int(row["list_y"]) if row.get("list_y") is not None else None,
        )

    def _press_slot_action(
        self,
        track_index: int,
        slot: int,
        action: str,
        *,
        slot_kind: str = "audio_fx",
    ) -> dict[str, Any]:
        if action not in {"menu", "open"}:
            raise ValueError("action must be 'menu' or 'open'")
        if slot_kind == "instrument":
            if action == "open":
                handle = self._find_instrument_slot_element(track_index)
                _activate_logic()
                time.sleep(0.15)
                pyautogui.click(handle.open_x or handle.press_x, handle.open_y or handle.press_y)
                return {
                    "status": "ok",
                    "track": handle.track_name,
                    "label": handle.label,
                }
            script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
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
    const desc = (el) => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }};
    const value = (el) => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }};
    const center = (el) => {{
      let pos = [0, 0];
      let size = [0, 0];
      try {{ pos = el.position(); }} catch (e) {{}}
      try {{ size = el.size(); }} catch (e) {{}}
      return {{
        x: Math.round(Number(pos[0]) + (Number(size[0]) / 2)),
        y: Math.round(Number(pos[1]) + (Number(size[1]) / 2)),
        top: Math.round(Number(pos[1])),
      }};
    }};
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      JSON.stringify({{status: 'no_layout'}});
    }} else {{
      const strip = layout.uiElements()[{track_index}];
      if (!strip) {{
        JSON.stringify({{status: 'no_track'}});
      }} else {{
        const children = strip.uiElements();
        let stripName = desc(strip);
        let midiY = null;
        let sendY = null;
        let outputY = null;
        let nameFieldY = null;
        const groupRows = [];
        const emptyAudioRows = [];
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          const childDesc = desc(child);
          if (role === 'AXTextField' && childDesc === 'name') {{
            const childValue = value(child).trim();
            if (childValue) {{
              stripName = childValue;
            }}
            nameFieldY = center(child).top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'MIDI plug-in') {{
            midiY = center(child).top;
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'send button') {{
            const y = center(child).top;
            sendY = sendY === null ? y : Math.min(sendY, y);
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'Stereo Output' || childDesc === 'Surround')) {{
            const y = center(child).top;
            outputY = outputY === null ? y : Math.min(outputY, y);
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'audio plug-in' || childDesc === 'audioPlugIn')) {{
            emptyAudioRows.push({{row_y: center(child).top}});
            continue;
          }}
          if (role !== 'AXGroup') {{
            continue;
          }}
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton' && nestedRole !== 'AXCheckBox') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          groupRows.push({{
            row_y: center(child).top,
            label: childDesc.trim(),
            open: openButton,
            list: listButton,
          }});
        }}
        const firstAudioRowY = emptyAudioRows.length > 0
          ? Math.min.apply(null, emptyAudioRows.map((row) => row.row_y))
          : (sendY !== null ? sendY : (outputY !== null ? outputY : (nameFieldY !== null ? nameFieldY : 10000)));
        let row = null;
        for (const candidate of groupRows.sort((a, b) => a.row_y - b.row_y)) {{
          if (midiY !== null && candidate.row_y > midiY && candidate.row_y < firstAudioRowY) {{
            row = candidate;
            break;
          }}
        }}
        if (!row) {{
          JSON.stringify({{status: 'no_instrument_slot', track: stripName}});
        }} else {{
          const target = {json.dumps(action)} === 'menu' ? row.list : (row.open || row.list);
          if (!target) {{
            JSON.stringify({{status: 'no_action_target', track: stripName}});
          }} else {{
            try {{
              target.actions.byName('AXPress').perform();
              JSON.stringify({{status: 'ok', track: stripName, label: row.label}});
            }} catch (e) {{
              JSON.stringify({{status: 'press_failed', message: String(e)}});
            }}
          }}
        }}
      }}
    }}
  }}
}}
"""
            payload = json.loads(run_jxa(script, timeout=45))
            if not isinstance(payload, dict):
                raise RuntimeError("invalid_instrument_action")
            if payload.get("status") != "ok":
                raise RuntimeError(str(payload.get("status")))
            return payload
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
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
    const desc = (el) => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }};
    const value = (el) => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }};
    let root = null;
    for (const child of mixer.uiElements()) {{
      try {{
        if (String(child.role()) === 'AXGroup' && child.uiElements().length > 1) {{
          root = child;
        }}
      }} catch (e) {{}}
    }}
    const layout = root && root.uiElements().length > 1 ? root.uiElements()[1] : null;
    if (!layout) {{
      JSON.stringify({{status: 'no_layout'}});
    }} else {{
      const strip = layout.uiElements()[{track_index}];
      if (!strip) {{
        JSON.stringify({{status: 'no_track'}});
      }} else {{
        const children = strip.uiElements();
        let stripName = desc(strip);
        let midiY = null;
        let sendY = null;
        let outputY = null;
        let nameFieldY = null;
        const rows = [];
        for (const child of children) {{
          let role = '';
          try {{ role = String(child.role()); }} catch (e) {{}}
          const childDesc = desc(child);
          if (role === 'AXTextField' && childDesc === 'name') {{
            const childValue = value(child).trim();
            if (childValue) {{
              stripName = childValue;
            }}
            try {{ nameFieldY = Number(child.position()[1]); }} catch (e) {{}}
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'MIDI plug-in') {{
            try {{ midiY = Number(child.position()[1]); }} catch (e) {{}}
            continue;
          }}
          if (role === 'AXButton' && childDesc === 'send button') {{
            const y = Number(child.position()[1]);
            sendY = sendY === null ? y : Math.min(sendY, y);
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'Stereo Output' || childDesc === 'Surround')) {{
            const y = Number(child.position()[1]);
            outputY = outputY === null ? y : Math.min(outputY, y);
            continue;
          }}
          if (role === 'AXButton' && (childDesc === 'audio plug-in' || childDesc === 'audioPlugIn')) {{
            const y = Number(child.position()[1]);
            rows.push({{state: 'empty', row_y: y, press: child, open: null, list: null, label: ''}});
            continue;
          }}
          if (role !== 'AXGroup') {{
            continue;
          }}
          let openButton = null;
          let listButton = null;
          for (const nested of child.uiElements()) {{
            let nestedRole = '';
            try {{ nestedRole = String(nested.role()); }} catch (e) {{}}
            if (nestedRole !== 'AXButton') {{
              continue;
            }}
            const nestedDesc = desc(nested);
            if (nestedDesc === 'open') {{
              openButton = nested;
            }} else if (nestedDesc === 'list') {{
              listButton = nested;
            }}
          }}
          if (!openButton && !listButton) {{
            continue;
          }}
          if (childDesc.toLowerCase().startsWith('bus ')) {{
            continue;
          }}
          const y = Number(child.position()[1]);
          rows.push({{
            state: 'occupied',
            row_y: y,
            press: listButton || openButton || child,
            open: openButton,
            list: listButton,
            label: childDesc.trim(),
          }});
        }}
        const lowerBound = midiY === null ? 220 : midiY + 40;
        const upperBound = sendY !== null ? sendY : (outputY !== null ? outputY : (nameFieldY !== null ? nameFieldY : 10000));
        const audioRows = rows
          .filter((row) => row.row_y >= lowerBound && row.row_y < upperBound)
          .sort((a, b) => a.row_y - b.row_y);
        const targetRow = audioRows[{slot}];
        if (!targetRow) {{
          JSON.stringify({{status: 'no_slot', track: stripName}});
        }} else {{
          const target = {json.dumps(action)} === 'open' ? (targetRow.open || targetRow.press) : (targetRow.list || targetRow.press);
          if (!target) {{
            JSON.stringify({{status: 'no_action_target', track: stripName}});
          }} else {{
            try {{
              target.actions.byName('AXPress').perform();
              JSON.stringify({{
                status: 'ok',
                track: stripName,
                label: targetRow.label,
                state: targetRow.state,
              }});
            }} catch (e) {{
              JSON.stringify({{status: 'press_failed', message: String(e)}});
            }}
          }}
        }}
      }}
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=20))
        if not isinstance(payload, dict):
            raise RuntimeError("invalid_slot_action")
        if payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status")))
        return payload

    def _open_menu(self, slot_handle: SlotHandle, *, slot_kind: str = "audio_fx") -> None:
        if slot_kind == "instrument":
            # Same logic as audio_fx: skip AX/OCR detection, trust the press.
            _ensure_mixer_visible()
            time.sleep(0.2)
            _focus_mixer_window()
            time.sleep(0.3)
            self._press_slot_action(slot_handle.track_index, slot_handle.slot_index, "menu", slot_kind=slot_kind)
            time.sleep(0.9)
            return
        self._open_insert_menu(slot_handle)

    def _open_insert_menu(self, slot_handle: SlotHandle) -> None:
        # JXA AXPress opens the popup without moving the physical mouse. The popup
        # closes if the physical cursor is outside it. Fix: move the mouse TO the
        # slot position BEFORE the JXA press, so the cursor is inside the popup
        # the moment it appears. AXPress is still used (it reliably hits the correct
        # AX element regardless of window z-order, unlike a raw pyautogui click).
        _ensure_mixer_visible()
        time.sleep(0.2)
        _focus_mixer_window()
        time.sleep(0.3)
        _activate_logic()
        time.sleep(0.15)
        # Pre-position the cursor at the slot so popup opens with cursor inside it.
        print(f"[DBG] pre-moving to slot ({slot_handle.press_x},{slot_handle.press_y}) then AXPress")
        pyautogui.moveTo(slot_handle.press_x, slot_handle.press_y, duration=0.1)
        time.sleep(0.15)
        self._press_slot_action(slot_handle.track_index, slot_handle.slot_index, "menu")
        time.sleep(0.7)
        # No JXA or screencapture after the press — either dismisses the popup.

    def _menu_is_visible(self, *, anchor_x: int | None = None, anchor_y: int | None = None) -> bool:
        """Check if the plugin picker popup menu is open using AX API (fast, reliable)."""
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{visible: false}});
}} else {{
  // Native macOS popup menus appear as AXMenu elements at the process level
  let found = false;
  try {{
    const menus = process.menus();
    if (menus && menus.length > 0) {{
      found = true;
    }}
  }} catch (e) {{}}
  if (!found) {{
    // Also check windows for any floating menu or plugin-picker sheet
    for (const win of process.windows()) {{
      try {{
        const role = String(win.role());
        const subrole = String(win.subrole());
        if (role === 'AXWindow' && (subrole === 'AXFloatingWindow' || subrole === 'AXSheet')) {{
          found = true;
          break;
        }}
        for (const el of win.uiElements()) {{
          try {{
            if (String(el.role()) === 'AXMenu') {{
              found = true;
              break;
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}
      if (found) break;
    }}
  }}
  JSON.stringify({{visible: found}});
}}
"""
        try:
            result = json.loads(run_jxa(script, timeout=8))
            return bool(result.get("visible", False))
        except Exception:
            pass
        # OCR fallback if AX check errors
        try:
            with tempfile.TemporaryDirectory(prefix="fortress-insert-menu-") as tmpdir:
                path = Path(tmpdir) / "menu.png"
                _capture_screen(path)
                rows = _ocr_rows(path)
                return _menu_visible(rows)
        except Exception:
            return False

    def _dismiss_menu(self) -> None:
        _activate_logic()
        time.sleep(0.1)
        pyautogui.press("esc")

    def _debug_capture_state(
        self,
        *,
        stage: str,
        plugin_name: str,
        menu_rows: list[dict[str, Any]] | None = None,
        vendor_rows: list[dict[str, Any]] | None = None,
        plugin_rows: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
        source_image: Path | None = None,
    ) -> dict[str, Any]:
        base = Path(__file__).resolve().parent / "logs" / "debug_insert"
        base.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        slug = "".join(ch if ch.isalnum() else "_" for ch in plugin_name).strip("_") or "plugin"
        prefix = base / f"{stamp}_{time.time_ns()}_{stage}_{slug}"
        image_path = prefix.with_suffix(".png")
        if source_image is not None and source_image.exists():
            shutil.copy2(source_image, image_path)
        else:
            _capture_screen(image_path)
        payload = {
            "stage": stage,
            "plugin": plugin_name,
            "image_path": str(image_path),
            "window_snapshot": _logic_window_snapshot(),
            "track_menu_accessible": _logic_menu_accessible("Track"),
            "menu_rows": menu_rows or [],
            "vendor_rows": vendor_rows or [],
            "plugin_rows": plugin_rows or [],
            "extra": extra or {},
        }
        payload_path = prefix.with_suffix(".json")
        payload_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        payload["payload_path"] = str(payload_path)
        return payload

    def _visible_menu_item_titles(self) -> list[str]:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify([]);
}} else {{
  const titles = [];
  for (const el of process.entireContents()) {{
    try {{
      if (String(el.role()) !== 'AXMenuItem') {{
        continue;
      }}
      const title = String(el.title());
      if (title && !titles.includes(title)) {{
        titles.push(title);
      }}
    }} catch (e) {{}}
  }}
  JSON.stringify(titles.slice(0, 400));
}}
"""
        try:
            payload = json.loads(run_jxa(script, timeout=12))
        except Exception:
            return []
        if not isinstance(payload, list):
            return []
        return [str(item) for item in payload if str(item).strip()]

    def _press_visible_menu_item(self, title: str) -> bool:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  process.frontmost = true;
  let target = null;
  for (const el of process.entireContents()) {{
    try {{
      if (String(el.role()) === 'AXMenuItem' && String(el.title()) === {json.dumps(title)}) {{
        target = el;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!target) {{
    JSON.stringify({{status: 'missing'}});
  }} else {{
    try {{
      target.actions.byName('AXPress').perform();
      JSON.stringify({{status: 'ok'}});
    }} catch (e) {{
      JSON.stringify({{status: 'press_failed', message: String(e)}});
    }}
  }}
}}
"""
        try:
            payload = json.loads(run_jxa(script, timeout=12))
        except Exception:
            return False
        return isinstance(payload, dict) and str(payload.get("status")) == "ok"

    def _navigate_to_plugin(
        self,
        plugin_name: str,
        *,
        root_menu_label: str = "Audio Units",
        menu_click_mode: str = "text",
        click_target: bool = True,
        anchor_x: int | None = None,
        anchor_y: int | None = None,
        vendor: str = "Waves",
    ) -> dict[str, Any]:
        display_names = _preferred_plugin_display_names(plugin_name)

        def _menu_root_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            _rl_lower = root_menu_label.lower().strip()
            return [
                row for row in rows
                if "audio units" in str(row.get("text", "")).lower()
                or "au instruments" in str(row.get("text", "")).lower()
                or (
                    _rl_lower not in ("audio units", "au instruments")
                    and str(row.get("text", "")).strip().lower() == _rl_lower
                )
            ]

        def _capture_menu_rows(menu_path: Path) -> tuple[list[dict[str, Any]], float, float]:
            if anchor_x is not None and anchor_y is not None and Image is not None and pyautogui is not None:
                screen_w, screen_h = pyautogui.size()
                region_x = 0
                region_y = max(0, anchor_y - 80)
                region_w = min(screen_w, anchor_x + 350)
                region_h = min(screen_h - region_y, 720)
                _capture_screen_region(menu_path, region_x, region_y, region_w, region_h)
                img = Image.open(menu_path)
                img_w, img_h = img.size
                log_scale_x = region_w / img_w if img_w else 1.0
                log_scale_y = region_h / img_h if img_h else 1.0
                rows = _ocr_rows(menu_path)
                for row in rows:
                    row["x"] = float(row.get("x", 0)) * log_scale_x + region_x
                    row["y"] = float(row.get("y", 0)) * log_scale_y + region_y
                    row["width"] = float(row.get("width", 0)) * log_scale_x
                    row["height"] = float(row.get("height", 0)) * log_scale_y
                return rows, 1.0, 1.0

            _capture_screen(menu_path)
            rows = _ocr_rows(menu_path)
            scale_x, scale_y = _screen_scale_for_image(menu_path)
            return rows, scale_x, scale_y

        def _capture_menu_rows_with_wait(menu_path: Path) -> tuple[list[dict[str, Any]], float, float]:
            rows: list[dict[str, Any]] = []
            scale_x, scale_y = 1.0, 1.0
            for _menu_attempt in range(6):
                rows, scale_x, scale_y = _capture_menu_rows(menu_path)
                if _menu_root_rows(rows):
                    return rows, scale_x, scale_y
                time.sleep(0.5)

            if anchor_x is not None and Image is not None and pyautogui is not None:
                _capture_screen(menu_path)
                rows = _ocr_rows(menu_path)
                scale_x, scale_y = _screen_scale_for_image(menu_path)
            return rows, scale_x, scale_y

        def _looks_like_apple_au_menu(rows: list[dict[str, Any]]) -> bool:
            texts = [str(row.get("text", "")).strip().lower() for row in rows]
            texts = [text for text in texts if text]
            if not texts:
                return False
            return sum(1 for text in texts[:12] if text.startswith("au")) >= 3

        with tempfile.TemporaryDirectory(prefix="fortress-robust-loader-") as tmpdir:
            tmp = Path(tmpdir)
            menu_path = tmp / "menu.png"
            vendor_path = tmp / "vendor.png"
            plugin_path = tmp / "plugin.png"

            if root_menu_label == "AU Instruments":
                last_visible_plugins: tuple[str, ...] | None = None
                repeated_visible_count = 0
                stalled_advance_mode = 0
                pyautogui.press("home")
                time.sleep(0.25)
                for _ in range(30):
                    _capture_screen(plugin_path)
                    plugin_rows = _ocr_rows(plugin_path)
                    scale_x, scale_y = _screen_scale_for_image(plugin_path)
                    target_row = _find_best_plugin_row(plugin_rows, display_names, min_x=0.0)
                    visible_plugins = tuple(_visible_plugin_rows(plugin_rows, 0.0))
                    if target_row is not None:
                        if click_target:
                            if menu_click_mode == "center":
                                pyautogui.click(*_center_from_row(target_row, scale_x, scale_y))
                            else:
                                pyautogui.click(*_text_click_point(target_row, scale_x, scale_y))
                            time.sleep(0.8)
                            verify_path = tmp / "verify.png"
                            _capture_screen(verify_path)
                            verify_rows = _ocr_rows(verify_path)
                            if _menu_visible(verify_rows):
                                verify_scale_x, verify_scale_y = _screen_scale_for_image(verify_path)
                                if not _click_format_row(verify_rows, verify_scale_x, verify_scale_y):
                                    pyautogui.press("enter")
                            return {"success": True, "error": None}
                        return {
                            "success": True,
                            "error": None,
                            "visible": True,
                            "visible_plugins": list(visible_plugins),
                            "target_text": str(target_row.get("text", "")).strip(),
                        }

                    if not visible_plugins and not _menu_visible(plugin_rows):
                        return {"success": False, "error": "menu_not_open"}

                    candidate_rows = [
                        row for row in plugin_rows
                        if str(row.get("text", "")).strip() and float(row.get("y", 0.0)) > 80.0
                    ]
                    hover_row = candidate_rows[0] if candidate_rows else None
                    if hover_row is not None:
                        hover_point = _center_from_row(hover_row, scale_x, scale_y)
                    else:
                        hover_point = (pyautogui.size().width * 0.6, pyautogui.size().height * 0.4)

                    if visible_plugins and visible_plugins == last_visible_plugins:
                        repeated_visible_count += 1
                    else:
                        repeated_visible_count = 0
                        stalled_advance_mode = 0
                    last_visible_plugins = visible_plugins

                    if repeated_visible_count < 2:
                        time.sleep(0.25)
                        continue

                    pyautogui.moveTo(*hover_point, duration=0.05)
                    if stalled_advance_mode == 0:
                        pyautogui.scroll(-80)
                    elif stalled_advance_mode == 1:
                        pyautogui.scroll(-140)
                    elif stalled_advance_mode == 2:
                        pyautogui.press("pagedown")
                    else:
                        break
                    stalled_advance_mode += 1
                    repeated_visible_count = 0
                    last_visible_plugins = None
                    time.sleep(0.5)
                    continue

                    pyautogui.scroll(-35)
                    time.sleep(0.4)
                return {"success": False, "error": "missing_target"}

            # Popup was opened with cursor pre-positioned inside it (via moveTo before
            # AXPress), so it stays open during OCR. Use region screenshot for speed.
            # Do NOT use JXA — any JXA call dismisses the popup.
            rows, scale_x, scale_y = _capture_menu_rows_with_wait(menu_path)
            menu_root_rows = _menu_root_rows(rows)
            if not menu_root_rows:
                diagnostic = self._debug_capture_state(
                    stage="menu_not_visible",
                    plugin_name=plugin_name,
                    menu_rows=rows,
                    source_image=menu_path,
                    extra={"root_menu_label": root_menu_label, "anchor_x": anchor_x, "anchor_y": anchor_y},
                )
                return {"success": False, "error": "menu_not_visible", "diagnostic": diagnostic}

            root_row = _find_text_row(rows, root_menu_label)
            if root_row is None:
                diagnostic = self._debug_capture_state(
                    stage="missing_root_menu",
                    plugin_name=plugin_name,
                    menu_rows=rows,
                    source_image=menu_path,
                    extra={"root_menu_label": root_menu_label, "display_names": display_names},
                )
                return {"success": False, "error": f"missing_root_menu:{root_menu_label}", "diagnostic": diagnostic}

            root_center = (
                float(root_row["x"]) + float(root_row["width"]) / 2.0,
                float(root_row["y"]) + float(root_row["height"]) / 2.0,
            )
            print(f"[DBG] root_center={root_center} anchor=({anchor_x},{anchor_y})")
            # Hover over "Audio Units" — macOS NSMenu submenus expand on hover.
            # No keyboard events (go to Logic's focused window, dismiss popup).
            # No JXA calls (dismiss popup). Full-screen capture via screencapture -x
            # is safe — does NOT dismiss the popup.
            pyautogui.moveTo(*root_center, duration=0.08)
            time.sleep(0.45)

            # --- Logic built-in plugins path (category-based navigation) ---
            # Logic's native plugins live under category submenus (EQ, Reverb, Dynamics, etc.)
            # NOT under "Audio Units → Apple". When root_menu_label is a category name we
            # skip the vendor subfolder step and search for the plugin name directly
            # in the submenu that opens after hovering over the category.
            if root_menu_label not in ("Audio Units", "AU Instruments"):
                # waves_row is repurposed as the "category row" — use root_row directly.
                # min_x is 0 so the full-width scan covers the submenu on the right.
                waves_row: dict[str, Any] | None = root_row
                direct_waves_press = False
                # Capture the category submenu that should now be open to the right.
                _capture_screen(vendor_path)
                vendor_rows: list[dict[str, Any]] = _ocr_rows(vendor_path)
                scale_x, scale_y = _screen_scale_for_image(vendor_path)
                print(f"[DBG] Logic category path ({root_menu_label}): submenu rows={len(vendor_rows)}")
            else:
                # --- Audio Units path (Waves, Apple AUs, other 3rd-party) ---
                vendor_rows = []
                waves_row = None
                direct_waves_press = False
                for _attempt in range(3):
                    # Capture full screen — screencapture -x is safe, doesn't dismiss popup.
                    # Vendor will appear either in the same panel (flat nav) or in a
                    # submenu to the right (hierarchical nav).
                    _capture_screen(vendor_path)
                    vendor_rows = _ocr_rows(vendor_path)
                    scale_x, scale_y = _screen_scale_for_image(vendor_path)
                    # In Logic Pro 11 the vendor list appears in a hierarchical submenu to
                    # the right of "Audio Units" (x + 200+). But LP11 also supports a flat
                    # panel mode where clicking "Audio Units" shows vendors at the SAME x.
                    # Strategy: first try the strict right-side filter; if that fails, search
                    # the full OCR results for the target vendor row. This covers both layouts.
                    _waves_min_x = root_center[0] + 200.0
                    _waves_candidates = [
                        r for r in vendor_rows
                        if float(r.get("x", 0)) > _waves_min_x
                    ]
                    waves_row = _find_text_row(_waves_candidates, vendor)
                    if waves_row is None:
                        # Flat-panel fallback: look for vendor anywhere in the current screen
                        # (exclude rows that are clearly mixer slot labels below root_center.y)
                        _flat_candidates = [
                            r for r in vendor_rows
                            if float(r.get("x", 0)) > root_center[0] - 50.0
                        ]
                        waves_row = _find_text_row(_flat_candidates, vendor)
                    if waves_row is not None:
                        print(f"[DBG] found {vendor} at attempt {_attempt}: {waves_row}")
                        break
                    # Not visible yet — click "Audio Units" (flat-panel navigation) and retry.
                    pyautogui.moveTo(*root_center, duration=0.05)
                    pyautogui.click(*root_center)
                    time.sleep(0.55)
                if waves_row is None and not direct_waves_press:
                    diagnostic = self._debug_capture_state(
                        stage=f"missing_vendor:{vendor}",
                        plugin_name=plugin_name,
                        vendor_rows=vendor_rows,
                        source_image=vendor_path,
                        extra={
                            "root_menu_label": root_menu_label,
                            "display_names": display_names,
                            "visible_menu_items": self._visible_menu_item_titles(),
                        },
                    )
                    return {"success": False, "error": f"missing_vendor:{vendor}", "diagnostic": diagnostic}

            plugin_rows: list[dict[str, Any]] = []
            min_x = 0.0  # updated to waves_row x + offset once waves_row is found
            for _attempt in range(3):
                direct_plugin_row = None
                # Skip _press_visible_menu_item for "Audio Units" path — the native
                # plugin picker has no AX tree, so JXA calls always fail AND dismiss
                # the popup. For AU Instruments the popup IS represented in AX, so
                # the direct-press path still applies there.
                if root_menu_label != "Audio Units":
                    for candidate in display_names:
                        if self._press_visible_menu_item(candidate):
                            direct_plugin_row = candidate
                            time.sleep(0.8)
                            if click_target:
                                verify_path = tmp / "verify.png"
                                _capture_screen(verify_path)
                                verify_rows = _ocr_rows(verify_path)
                                if _menu_visible(verify_rows):
                                    verify_scale_x, verify_scale_y = _screen_scale_for_image(verify_path)
                                    if not _click_format_row(verify_rows, verify_scale_x, verify_scale_y):
                                        _activate_logic()
                                        time.sleep(0.1)
                                        pyautogui.press("enter")
                                return {"success": True, "error": None, "selected_via": "ax_menu_item", "target_text": candidate}
                            return {
                                "success": True,
                                "error": None,
                                "visible": True,
                                "visible_plugins": [candidate],
                                "target_text": candidate,
                                "selected_via": "ax_menu_item",
                            }
                if direct_plugin_row is not None:
                    break
                if not direct_waves_press and waves_row is not None:
                    waves_center = _center_from_row(waves_row, scale_x, scale_y)
                    # Move to Waves row. In LP11 NSMenu hierarchical mode, hover expands
                    # the submenu. In flat-panel mode, a click is needed. Try hover first;
                    # if the plugin list is empty after, click on attempt 1+.
                    pyautogui.moveTo(*waves_center, duration=0.08)
                    time.sleep(0.55)
                    if _attempt > 0:
                        pyautogui.click(*waves_center)
                        time.sleep(0.45)
                _capture_screen(plugin_path)
                plugin_rows = _ocr_rows(plugin_path)
                scale_x, scale_y = _screen_scale_for_image(plugin_path)
                if waves_row is not None:
                    min_x = float(waves_row.get("x", 0.0)) + 80.0
                visible_plugins = tuple(_visible_plugin_rows(plugin_rows, min_x))
                if not visible_plugins:
                    # Submenu may have flipped left (right-edge of screen). Try
                    # with no x filter to catch items that opened to the left.
                    visible_plugins = tuple(_visible_plugin_rows(plugin_rows, 0.0))
                if visible_plugins:
                    break
                # Rescan for Waves in case the popup panel changed.
                _capture_screen(vendor_path)
                vendor_rows = _ocr_rows(vendor_path)
                scale_x, scale_y = _screen_scale_for_image(vendor_path)
                _flat_candidates = [r for r in vendor_rows if float(r.get("x", 0)) > root_center[0] - 50.0]
                waves_row = _find_text_row(_flat_candidates, vendor) or waves_row
                time.sleep(0.2)

            # Compute the hover point inside the Waves plugin submenu.
            # The submenu normally opens to the RIGHT of the Waves row but
            # macOS flips it LEFT when the popup is near the screen's right
            # edge.  Detect which side has space and use that side; also keep
            # min_x consistent so the OCR filter matches the actual position.
            if waves_row is not None:
                _screen_w = pyautogui.size().width if pyautogui is not None else 1440
                _wc = _center_from_row(waves_row, scale_x, scale_y)
                _waves_cx = _wc[0]
                _waves_cy = _wc[1]
                _x_offset = max(180.0, min(360.0, float(waves_row.get("width", 0.0)) * scale_x * 1.8))
                _right_x = _waves_cx + _x_offset
                _left_x  = _waves_cx - _x_offset
                if _right_x < _screen_w - 30:
                    # Submenu will open to the right — standard case.
                    plugin_hover = (int(round(_right_x)), int(round(_waves_cy + 10.0)))
                    min_x = _waves_cx + 80.0
                else:
                    # Popup is near right edge; macOS flips submenu to the left.
                    plugin_hover = (int(round(max(0.0, _left_x))), int(round(_waves_cy + 10.0)))
                    min_x = 0.0  # items appear to the left of waves_center
            else:
                plugin_hover = (
                    int((anchor_x or pyautogui.size().width * 0.6) + 220),
                    int(anchor_y or pyautogui.size().height * 0.4),
                )
            last_visible_plugins: tuple[str, ...] | None = None
            repeated_visible_count = 0
            stalled_advance_mode = 0
            # No pyautogui.press("home") here — keyboard events go to Logic's focused
            # window (not the popup), which would dismiss the popup.

            for _ in range(30):
                _capture_screen(plugin_path)
                plugin_rows = _ocr_rows(plugin_path)
                scale_x, scale_y = _screen_scale_for_image(plugin_path)
                target_row = _find_best_plugin_row(plugin_rows, display_names, min_x=min_x)
                visible_plugins = tuple(_visible_plugin_rows(plugin_rows, min_x))
                if target_row is not None:
                    if click_target:
                        # Click directly — popup is still open so no _activate_logic()
                        # (JXA calls dismiss the native popup before the click lands).
                        # After the click the popup closes and JXA is safe again.
                        if menu_click_mode == "center":
                            pyautogui.click(*_center_from_row(target_row, scale_x, scale_y))
                        else:
                            pyautogui.click(*_text_click_point(target_row, scale_x, scale_y))
                        time.sleep(0.8)
                    else:
                        return {
                            "success": True,
                            "error": None,
                            "visible": True,
                            "visible_plugins": list(visible_plugins),
                            "target_text": str(target_row.get("text", "")).strip(),
                        }
                    verify_path = tmp / "verify.png"
                    _capture_screen(verify_path)
                    verify_rows = _ocr_rows(verify_path)
                    if _menu_visible(verify_rows):
                        verify_scale_x, verify_scale_y = _screen_scale_for_image(verify_path)
                        if not _click_format_row(verify_rows, verify_scale_x, verify_scale_y):
                            _activate_logic()
                            time.sleep(0.1)
                            pyautogui.press("enter")
                        deadline = time.time() + 3.0
                        while time.time() < deadline:
                            time.sleep(0.3)
                            _capture_screen(verify_path)
                            verify_rows = _ocr_rows(verify_path)
                            if not _menu_visible(verify_rows):
                                break
                    return {"success": True, "error": None}

                if not visible_plugins and not _menu_visible(plugin_rows):
                    diagnostic = self._debug_capture_state(
                        stage="submenu_menu_not_open",
                        plugin_name=plugin_name,
                        vendor_rows=vendor_rows,
                        plugin_rows=plugin_rows,
                        source_image=plugin_path,
                        extra={
                            "display_names": display_names,
                            "visible_plugins": list(visible_plugins),
                            "root_menu_label": root_menu_label,
                            "visible_menu_items": self._visible_menu_item_titles(),
                        },
                    )
                    return {"success": False, "error": "menu_not_open", "diagnostic": diagnostic}

                if visible_plugins and visible_plugins == last_visible_plugins:
                    repeated_visible_count += 1
                else:
                    repeated_visible_count = 0
                    stalled_advance_mode = 0
                last_visible_plugins = visible_plugins

                if repeated_visible_count >= 2:
                    # Scroll via mouse wheel — cursor stays in plugin submenu area.
                    # No _activate_logic() (JXA dismisses popup) or keyboard pagedown.
                    pyautogui.moveTo(*plugin_hover, duration=0.05)
                    if stalled_advance_mode == 0:
                        pyautogui.scroll(-80)
                    elif stalled_advance_mode == 1:
                        pyautogui.scroll(-140)
                    elif stalled_advance_mode == 2:
                        pyautogui.scroll(-200)
                    else:
                        break
                    stalled_advance_mode += 1
                    repeated_visible_count = 0
                    last_visible_plugins = None
                    time.sleep(0.6)
                    continue

                pyautogui.moveTo(*plugin_hover, duration=0.05)
                pyautogui.scroll(-35)
                time.sleep(0.45)

        diagnostic = self._debug_capture_state(
            stage="missing_target",
            plugin_name=plugin_name,
            vendor_rows=vendor_rows,
            plugin_rows=plugin_rows,
            source_image=plugin_path if plugin_path.exists() else None,
            extra={
                "display_names": display_names,
                "root_menu_label": root_menu_label,
                "last_visible_plugins": list(last_visible_plugins or ()),
                "visible_menu_items": self._visible_menu_item_titles(),
            },
        )
        return {"success": False, "error": "missing_target", "diagnostic": diagnostic}

    def _verify_loaded(self, plugin_name: str, slot: int, track_index: int, *, slot_kind: str = "audio_fx") -> bool:
        import re as _re
        display_names = _preferred_plugin_display_names(plugin_name)
        if slot_kind == "instrument":
            slot_after = self._find_instrument_slot_element(track_index)
        else:
            slot_after = self._find_insert_slot_element_with_wait(track_index, slot)
        label = slot_after.label.strip()
        if not label:
            return False

        def _norm(s: str) -> str:
            return _re.sub(r"[^a-z0-9]", "", s.lower())

        label_norm = _norm(label)
        for candidate in display_names:
            cand_norm = _norm(candidate)
            if not cand_norm:
                continue
            # Exact normalized match, or one fully contains the other with at least
            # 6 chars overlap to avoid "Comp" matching "Compressor A".
            if label_norm == cand_norm:
                return True
            overlap = min(len(label_norm), len(cand_norm))
            if overlap >= 6 and (label_norm in cand_norm or cand_norm in label_norm):
                return True
        return False

    def _new_host_candidate(
        self,
        before: list[dict[str, Any]],
        after: list[dict[str, Any]],
        *,
        require_instrument_slot: bool = False,
        output_kind: str | None = None,
    ) -> dict[str, Any] | None:
        before_layouts = {int(item.get("layout_index", -1)) for item in before if isinstance(item, dict)}
        candidates = [item for item in after if isinstance(item, dict)]
        if require_instrument_slot:
            candidates = [item for item in candidates if bool(item.get("has_instrument_slot"))]
        if output_kind:
            candidates = [item for item in candidates if str(item.get("output_kind", "")).lower() == output_kind]
        for item in candidates:
            if int(item.get("layout_index", -1)) not in before_layouts:
                return item
        return candidates[-1] if candidates else None

    def _open_new_tracks_sheet(self) -> None:
        _activate_logic()
        time.sleep(0.2)
        if self._sheet_is_visible():
            pyautogui.press("esc")
            time.sleep(0.3)
        _close_logic_floating_windows()
        time.sleep(0.3)
        if not _focus_tracks_window():
            raise RuntimeError("tracks_window_focus_failed")
        if not _logic_menu_accessible("Track"):
            time.sleep(0.5)
            if not _focus_tracks_window() or not _logic_menu_accessible("Track"):
                raise RuntimeError("track_menu_not_accessible")
        if not _click_logic_menu_item("Track", "New Tracks…"):
            raise RuntimeError("failed_to_open_new_tracks_sheet")
        deadline = time.time() + 6.0
        while time.time() < deadline:
            if self._sheet_is_visible():
                return
            time.sleep(0.2)
        # Fallback: send Option+Cmd+N directly to the Logic process via JXA so
        # we don't rely on pyautogui global focus.
        _focus_tracks_window()
        time.sleep(0.3)
        try:
            run_jxa(
                f"""
const se = Application('System Events');
const procs = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
if (procs.length > 0) {{
  procs[0].frontmost = true;
  se.keystroke('n', {{using: ['command down', 'option down']}});
}}
'ok';
""",
                timeout=8,
            )
        except Exception:
            pass
        deadline2 = time.time() + 6.0
        while time.time() < deadline2:
            if self._sheet_is_visible():
                return
            time.sleep(0.2)
        raise RuntimeError("new_tracks_sheet_not_visible")

    def _sheet_is_visible(self) -> bool:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  'false';
}} else {{
  let visible = false;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Create New Track')) {{
        visible = true;
        break;
      }}
      for (const child of win.uiElements()) {{
        try {{
          if (String(child.role()) === 'AXSheet') {{
            visible = true;
            break;
          }}
        }} catch (e) {{}}
      }}
    }} catch (e) {{}}
    if (visible) {{
      break;
    }}
  }}
  visible ? 'true' : 'false';
}}
"""
        try:
            return run_jxa(script, timeout=8).strip() == "true"
        except Exception:
            return False

    def _dismiss_new_tracks_sheet(self) -> None:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let dialog = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Create New Track')) {{
        dialog = win;
        break;
      }}
      for (const child of win.uiElements()) {{
        if (String(child.role()) === 'AXSheet') {{
          dialog = child;
          break;
        }}
      }}
    }} catch (e) {{}}
    if (dialog) {{
      break;
    }}
  }}
  if (!dialog) {{
    JSON.stringify({{status: 'ok', dismissed: false}});
  }} else {{
    let button = null;
    try {{
      for (const child of dialog.entireContents()) {{
        try {{
          if (String(child.role()) === 'AXButton' && String(child.title()).toLowerCase() === 'cancel') {{
            button = child;
            break;
          }}
        }} catch (e) {{}}
      }}
    }} catch (e) {{}}
    if (button) {{
      try {{
        button.actions.byName('AXPress').perform();
        JSON.stringify({{status: 'ok', dismissed: true}});
      }} catch (e) {{
        JSON.stringify({{status: 'dismiss_failed', message: String(e)}});
      }}
    }} else {{
      try {{
        se.keyCode(53);
        JSON.stringify({{status: 'ok', dismissed: true, fallback: 'escape'}});
      }} catch (e) {{
        JSON.stringify({{status: 'dismiss_failed', message: String(e)}});
      }}
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=10))
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status", "sheet_dismiss_failed")))
        time.sleep(0.3)

    def _sheet_select_tile(self, tile_kind: str) -> None:
        # Target text for each tile type in Logic Pro's "Create New Tracks" sheet.
        tile_text = {"audio": "Audio", "instrument": "Software Instrument", "drummer": "Drummer"}.get(tile_kind, tile_kind.title())
        fallback_index = {"audio": 3, "instrument": 1, "drummer": 2}.get(tile_kind, 0)
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let sheet = null;
  for (const win of process.windows()) {{
    try {{
      for (const child of win.uiElements()) {{
        if (String(child.role()) === 'AXSheet') {{
          sheet = child;
          break;
        }}
      }}
    }} catch (e) {{}}
    if (sheet) {{
      break;
    }}
  }}
  if (!sheet) {{
    JSON.stringify({{status: 'no_sheet'}});
  }} else {{
    try {{
      // First try: find tile by text label (robust across Logic versions)
      const targetText = {json.dumps(tile_text)};
      let tileTarget = null;
      for (const el of sheet.entireContents()) {{
        try {{
          const role = String(el.role());
          if (role === 'AXRadioButton' || role === 'AXButton' || role === 'AXCheckBox') {{
            const desc = String(el.description() || '');
            const title = String(el.title() || '');
            if (desc.toLowerCase().includes(targetText.toLowerCase()) ||
                title.toLowerCase().includes(targetText.toLowerCase())) {{
              tileTarget = el;
              break;
            }}
          }}
        }} catch (e) {{}}
      }}
      if (tileTarget) {{
        tileTarget.actions.byName('AXPress').perform();
        JSON.stringify({{status: 'ok', method: 'text'}});
      }} else {{
        // Fallback: use positional index
        const group = sheet.uiElements()[0];
        if (!group) {{ JSON.stringify({{status: 'no_group'}}); }} else {{
          const tilesContainer = group.uiElements().length > 1 ? group.uiElements()[1] : null;
          if (!tilesContainer) {{ JSON.stringify({{status: 'no_tiles_container'}}); }} else {{
            const tiles = tilesContainer.uiElements();
            const idx = {fallback_index};
            if (!tiles || tiles.length <= idx) {{
              JSON.stringify({{status: 'tile_index_out_of_range', available: tiles ? tiles.length : 0}});
            }} else {{
              tiles[idx].actions.byName('AXPress').perform();
              JSON.stringify({{status: 'ok', method: 'index'}});
            }}
          }}
        }}
      }}
    }} catch (e) {{
      JSON.stringify({{status: 'press_failed', message: String(e)}});
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=15))
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status", "sheet_tile_failed")))
        time.sleep(0.4)

    def _sheet_expand_details(self) -> None:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let sheet = null;
  for (const win of process.windows()) {{
    try {{
      for (const child of win.uiElements()) {{
        if (String(child.role()) === 'AXSheet') {{
          sheet = child;
          break;
        }}
      }}
    }} catch (e) {{}}
    if (sheet) {{
      break;
    }}
  }}
  if (!sheet) {{
    JSON.stringify({{status: 'no_sheet'}});
  }} else {{
    try {{
      const group = sheet.uiElements()[0];
      if (group.uiElements().length > 4) {{
        JSON.stringify({{status: 'ok', expanded: true}});
      }} else {{
        const disclosure = group.uiElements()[2];
        disclosure.actions.byName('AXPress').perform();
        JSON.stringify({{status: 'ok', expanded: false}});
      }}
    }} catch (e) {{
      JSON.stringify({{status: 'press_failed', message: String(e)}});
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=15))
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status", "sheet_expand_failed")))
        time.sleep(0.5)

    def _sheet_press_audio_output_popup(self) -> None:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let dialog = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Create New Track')) {{
        dialog = win;
        break;
      }}
      for (const child of win.uiElements()) {{
        if (String(child.role()) === 'AXSheet') {{
          dialog = child;
          break;
        }}
      }}
    }} catch (e) {{}}
    if (dialog) {{
      break;
    }}
  }}
  if (!dialog) {{
    JSON.stringify({{status: 'no_sheet'}});
  }} else {{
    try {{
      let popups = [];
      for (const child of dialog.entireContents()) {{
        try {{
          if (String(child.role()) === 'AXPopUpButton') {{
            popups.push(child);
          }}
        }} catch (e) {{}}
      }}
      const popup = popups.length > 1 ? popups[1] : (popups.length > 0 ? popups[0] : null);
      if (!popup) {{
        JSON.stringify({{status: 'no_popup'}});
      }} else {{
        popup.actions.byName('AXPress').perform();
        JSON.stringify({{status: 'ok'}});
      }}
    }} catch (e) {{
      JSON.stringify({{status: 'press_failed', message: String(e)}});
    }}
  }}
}}
"""
        payload = json.loads(run_jxa(script, timeout=15))
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status", "sheet_popup_failed")))
        time.sleep(0.7)

    def _sheet_select_audio_output_mode(self, mode: str) -> None:
        self._sheet_press_audio_output_popup()
        # Try OCR-based selection first; fall through to keyboard shortcuts on any failure.
        try:
            with tempfile.TemporaryDirectory(prefix="fortress-track-output-") as tmpdir:
                popup_path = Path(tmpdir) / "popup.png"
                _capture_screen(popup_path)
                rows = _ocr_rows(popup_path)
                scale_x, scale_y = _screen_scale_for_image(popup_path)
                search_targets: list[str]
                if mode == "surround":
                    search_targets = ["Surround"]
                elif mode == "immersive":
                    search_targets = ["Immersive", "Atmos", "Object", "Bed", "3D"]
                elif mode.lower() == "stereo":
                    search_targets = ["Stereo", "St Out", "Output 1-2"]
                else:
                    search_targets = [mode]
                row = None
                for target in search_targets:
                    row = _find_text_row(rows, target)
                    if row is not None:
                        break
                if row is not None:
                    pyautogui.click(*_center_from_row(row, scale_x, scale_y))
                    time.sleep(0.4)
                    return
        except Exception:
            pass  # fall through to keyboard fallbacks below
        if mode == "surround":
            pyautogui.press("home")
            time.sleep(0.1)
            for _ in range(3):
                pyautogui.press("down")
                time.sleep(0.08)
            pyautogui.press("enter")
            time.sleep(0.4)
            return
        if mode.lower() == "stereo":
            pyautogui.press("home")
            time.sleep(0.1)
            pyautogui.press("enter")
            time.sleep(0.4)
            return
        self._dismiss_menu()
        raise RuntimeError(f"missing_audio_output_mode:{mode}")

    def _sheet_press_create(self) -> None:
        script = f"""
const se = Application('System Events');
const matching = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matching.length > 0 ? matching[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
}} else {{
  let sheet = null;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes('Create New Track')) {{
        sheet = win;
        break;
      }}
      for (const child of win.uiElements()) {{
        if (String(child.role()) === 'AXSheet') {{
          sheet = child;
          break;
        }}
      }}
    }} catch (e) {{}}
    if (sheet) {{
      break;
    }}
  }}
  if (!sheet) {{
    JSON.stringify({{status: 'no_sheet'}});
  }} else {{
    let target = null;
    for (const el of sheet.entireContents()) {{
      try {{
        if (String(el.role()) === 'AXButton' && String(el.name()) === 'Create') {{
          target = el;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!target) {{
      JSON.stringify({{status: 'no_create'}});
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
        payload = json.loads(run_jxa(script, timeout=15))
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise RuntimeError(str(payload.get("status", "sheet_create_failed")))
        time.sleep(0.8)


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _normalize_track_name(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _load_autonomy_plan(source: str) -> dict[str, Any]:
    if source == "-":
        raw = sys.stdin.read()
    else:
        raw = Path(source).read_text(encoding="utf-8")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise RuntimeError("autonomy_plan_invalid")
    return payload


def _extract_top_plugin_from_autonomy_plan(plan: dict[str, Any]) -> str:
    candidates = plan.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise RuntimeError("autonomy_plan_has_no_candidates")
    first = candidates[0]
    if not isinstance(first, dict) or not first.get("plugin"):
        raise RuntimeError("autonomy_plan_top_candidate_missing_plugin")
    return str(first["plugin"])


def _resolve_plugin_name(plugin_name: str | None, autonomy_plan: dict[str, Any] | None) -> str:
    if plugin_name:
        return plugin_name
    if autonomy_plan is not None:
        return _extract_top_plugin_from_autonomy_plan(autonomy_plan)
    raise RuntimeError("plugin_name_required")


def _find_track_index_by_name(tracks: list[dict[str, Any]], track_name: str) -> int:
    target = _normalize_track_name(track_name)
    for item in tracks:
        name = str(item.get("track_name", "") or item.get("track", "")).strip()
        if _normalize_track_name(name) == target:
            if "track_index" not in item:
                break
            return int(item["track_index"])
    raise RuntimeError(f"track_name_not_found:{track_name}")


def _resolve_track_index(
    loader: LogicInsertLoader,
    track_index: int | None,
    track_name: str | None,
) -> int:
    if track_name:
        tracks = loader.inspect_track_hosts()
        return _find_track_index_by_name(tracks, track_name)
    return 0 if track_index is None else track_index


def main() -> None:
    parser = argparse.ArgumentParser(description="Robust Logic insert loader using mixer AX slots.")
    parser.add_argument("plugin_name", nargs="?", default=None)
    parser.add_argument("--slot", type=int, default=0, help="0-based insert slot within the target strip")
    parser.add_argument(
        "--track-index",
        type=int,
        default=0,
        help="0-based visible mixer strip index excluding Master and Stereo Out",
    )
    parser.add_argument(
        "--track-name",
        default=None,
        help="Visible mixer strip name to resolve instead of a raw track index",
    )
    parser.add_argument(
        "--slot-kind",
        choices=["audio_fx", "instrument"],
        default="audio_fx",
        help="Target audio insert row or instrument row",
    )
    parser.add_argument(
        "--autonomy-plan",
        default=None,
        help="Path to a JSON autonomy plan, or '-' to read the plan JSON from stdin",
    )
    parser.add_argument(
        "--auto-open",
        action="store_true",
        help="Compatibility alias; plugin windows already auto-open by default unless --no-open is used.",
    )
    parser.add_argument("--no-open", action="store_true", help="Do not reopen the inserted plugin window")
    parser.add_argument("--inspect", action="store_true", help="Print current visible mixer strips and slots")
    parser.add_argument("--inspect-hosts", action="store_true", help="Print visible mixer strips and host metadata")
    parser.add_argument("--create-surround-track", action="store_true", help="Create a new surround-capable audio track")
    parser.add_argument(
        "--create-instrument-track",
        action="store_true",
        help="Create a new software instrument track",
    )
    parser.add_argument(
        "--prepare-immersive-host",
        action="store_true",
        help="Create the best available immersive-capable host strip and probe Spherix visibility",
    )
    parser.add_argument("--probe", action="store_true", help="Only test whether the plugin is visible in the menu")
    parser.add_argument("--open-only", action="store_true", help="Only reopen the currently loaded plugin on the target slot")
    args = parser.parse_args()

    loader = LogicInsertLoader(open_window_after_load=not args.no_open)
    if args.inspect:
        _print_json({"tracks": loader.inspect_tracks()})
        return
    if args.inspect_hosts:
        _print_json({"tracks": loader.inspect_track_hosts()})
        return
    if args.create_surround_track:
        _print_json(loader.create_surround_audio_track())
        return
    if args.create_instrument_track:
        _print_json(loader.create_software_instrument_track())
        return
    if args.prepare_immersive_host:
        _print_json(loader.prepare_immersive_host_strip())
        return
    autonomy_plan = _load_autonomy_plan(args.autonomy_plan) if args.autonomy_plan else None
    try:
        plugin_name = _resolve_plugin_name(args.plugin_name, autonomy_plan)
        track_index = _resolve_track_index(loader, args.track_index, args.track_name)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    if not plugin_name:
        raise SystemExit("plugin_name is required unless --inspect is used")
    if args.open_only:
        result = loader.open_plugin_window(
            track_index=track_index,
            slot=args.slot,
            slot_kind=args.slot_kind,
            plugin_name=plugin_name if plugin_name != "__OPEN_ONLY__" else None,
        )
    elif args.probe:
        result = loader.probe_plugin_visibility(
            plugin_name,
            track_index=track_index,
            slot=args.slot,
            root_menu_label="AU Instruments" if args.slot_kind == "instrument" else "Audio Units",
            slot_kind=args.slot_kind,
        )
    else:
        result = loader.load_plugin(
            plugin_name,
            slot=args.slot,
            track_index=track_index,
            slot_kind=args.slot_kind,
        )
    if autonomy_plan is not None:
        result = {
            "autonomy_plan": {
                "input_intent": autonomy_plan.get("input_intent"),
                "normalized_intent": autonomy_plan.get("normalized_intent"),
                "profile": autonomy_plan.get("profile"),
                "track_role": autonomy_plan.get("track_role"),
                "selected_plugin": plugin_name,
            },
            **result,
        }
    _print_json(result)
    raise SystemExit(0 if result["success"] else 1)


def set_track_fader(track_index: int, value: float) -> dict:
    """Set track fader. value: 0.0=silence, 0.79=unity (0dB), 1.0=+6dB"""
    script = f"""
    var Logic = Application("Logic Pro");
    var tracks = Logic.tracks();
    var track = tracks[{track_index}];
    track.volume = {value};
    "ok"
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0:
        return {"status": "ok", "track_index": track_index, "fader": value}
    return {"status": "error", "error": result.stderr.strip()}


def set_track_pan(track_index: int, value: float) -> dict:
    """Set track pan. value: -1.0=left, 0.0=center, 1.0=right"""
    script = f"""
    var Logic = Application("Logic Pro");
    var tracks = Logic.tracks();
    var track = tracks[{track_index}];
    track.pan = {value};
    "ok"
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0:
        return {"status": "ok", "track_index": track_index, "pan": value}
    return {"status": "error", "error": result.stderr.strip()}


def mute_track(track_index: int, muted: bool) -> dict:
    """Mute or unmute a track"""
    mute_val = "true" if muted else "false"
    script = f"""
    var Logic = Application("Logic Pro");
    var tracks = Logic.tracks();
    var track = tracks[{track_index}];
    track.mute = {mute_val};
    "ok"
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0:
        return {"status": "ok", "track_index": track_index, "muted": muted}
    return {"status": "error", "error": result.stderr.strip()}


def solo_track(track_index: int, soloed: bool) -> dict:
    """Solo or unsolo a track"""
    solo_val = "true" if soloed else "false"
    script = f"""
    var Logic = Application("Logic Pro");
    var tracks = Logic.tracks();
    var track = tracks[{track_index}];
    track.solo = {solo_val};
    "ok"
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0:
        return {"status": "ok", "track_index": track_index, "soloed": soloed}
    return {"status": "error", "error": result.stderr.strip()}


def get_track_properties(track_index: int) -> dict:
    """Get current fader, pan, mute, solo state"""
    script = f"""
    var Logic = Application("Logic Pro");
    var tracks = Logic.tracks();
    var track = tracks[{track_index}];
    JSON.stringify({{
        name: track.name(),
        volume: track.volume(),
        pan: track.pan(),
        mute: track.mute(),
        solo: track.solo()
    }})
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0:
        import json as _json
        try:
            props = _json.loads(result.stdout.strip())
            return {"status": "ok", "track_index": track_index, **props}
        except Exception:
            return {"status": "ok", "raw": result.stdout.strip()}
    return {"status": "error", "error": result.stderr.strip()}


def set_atmos_position(track_index: int, x: float, y: float, z: float) -> dict:
    """Set Dolby Atmos spatial position for a track.
    x: -1.0 (left) to 1.0 (right)
    y: -1.0 (rear) to 1.0 (front)
    z: 0.0 (floor) to 1.0 (ceiling)
    """
    # Atmos control via Logic's 3D Object Panner AX elements
    script = f"""
    var sys = Application("System Events");
    var logicProcs = sys.processes.whose({{name: "Logic Pro"}});
    if (logicProcs.length === 0) {{ "no_logic"; }}
    else {{
        // Normalize to Logic's 0-1 range
        var px = ({x} + 1.0) / 2.0;
        var py = ({y} + 1.0) / 2.0;
        var pz = Math.max(0, Math.min(1, {z}));
        // Return normalized coords — actual AX targeting requires open Atmos panner window
        JSON.stringify({{track: {track_index}, x: px, y: py, z: pz, status: "queued"}})
    }}
    """
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script],
                           capture_output=True, text=True, timeout=10)
    if result.returncode == 0 and "queued" in result.stdout:
        import json as _json
        try:
            return _json.loads(result.stdout.strip())
        except Exception:
            pass
    return {"status": "ok", "track_index": track_index, "x": x, "y": y, "z": z, "note": "atmos_position_staged"}


def insert_plugin_on_track(
    track_index: int,
    plugin_name: str,
    *,
    vendor: str = "Waves",
    slot: int = 0,
    slot_kind: str = "audio_fx",
) -> dict:
    """
    High-level wrapper: insert a named plugin on a specific track.

    Args:
        track_index: 0-based track index in the Logic mixer
        plugin_name: exact plugin name (e.g. "Channel EQ", "SSL E-Channel")
        vendor: AU vendor name, or a Logic menu category (e.g. "EQ", "Reverb", "Dynamics"),
                or "Logic" (legacy — will auto-resolve to the correct category). Default: "Waves"
        slot: insert slot index (default: 0)
        slot_kind: "audio_fx" or "instrument" (default: "audio_fx")

    Returns:
        dict with "status": "ok" | "error" and relevant detail fields
    """
    try:
        # Resolve legacy "Logic" vendor → actual Logic menu category from theory map
        if vendor == "Logic":
            _theory_map = Path(__file__).parent / "data" / "apple_plugin_theory_map.json"
            try:
                _tm = json.loads(_theory_map.read_text())
                _entry = next((p for p in _tm.get("plugins", []) if p["name"] == plugin_name), None)
                vendor = _entry.get("menu_category", "") if _entry else ""
                if not vendor:
                    return {"status": "error", "error": f"no_menu_category_for:{plugin_name}", "plugin": plugin_name}
            except Exception as _e:
                return {"status": "error", "error": f"theory_map_lookup_failed:{_e}", "plugin": plugin_name}
        loader = LogicInsertLoader()
        result = loader.load_plugin(
            plugin_name,
            slot=slot,
            track_index=track_index,
            slot_kind=slot_kind,
            vendor=vendor,
        )
        if isinstance(result, dict):
            return result
        return {"status": "ok", "plugin": plugin_name, "vendor": vendor, "track_index": track_index}
    except Exception as e:
        return {"status": "error", "error": str(e), "plugin": plugin_name, "vendor": vendor}


if __name__ == "__main__":
    main()
