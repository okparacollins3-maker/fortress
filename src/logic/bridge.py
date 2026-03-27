from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any

from .macro_fallback import MacroExecutionError, MacroRunner, MacroStore, MacroValidationError
from .midi_engine import MidiEngine, MidiValidationError, write_pattern
from .plugin_control import (
    NullPluginBackend,
    ParameterSpec,
    PluginControlLayer,
    PluginExecutionError,
    PluginProfile,
    PluginValidationError,
)
from .waves_catalog import scan_waves_plugins
from .atmos.atmos_integration import handle_atmos_intent


def _resolve_logic_app() -> tuple[str, Path]:
    candidates = [
        # On many current installs the bundle is "Logic Pro X.app", while
        # the scripting/AX process name exposed to System Events is "Logic Pro".
        ("Logic Pro", Path("/Applications/Logic Pro.app")),
        ("Logic Pro", Path("/Applications/Logic Pro X.app")),
        ("Logic Pro X", Path("/Applications/Logic Pro X.app")),
        ("Logic Pro X", Path("/Applications/Logic Pro.app")),
    ]
    for name, app_path in candidates:
        if app_path.exists():
            return name, app_path
    # Fallback keeps behavior deterministic even when app is not installed.
    return "Logic Pro X", Path("/Applications/Logic Pro X.app")


LOGIC_APP, LOGIC_APP_PATH = _resolve_logic_app()
LOGIC_BUNDLE_ID = "com.apple.logic10"
LOGIC_SDEF = LOGIC_APP_PATH / "Contents" / "Resources" / "LogicSuite.sdef"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_WAVES_PROFILE_CACHE: list[PluginProfile] | None = None


from .waves import WavesController

class ValidationError(Exception):
    """Raised when a command is missing required fields."""


class LogicBusyError(Exception):
    """Raised when Logic could not complete a command after retries."""


class LogicCrashedError(Exception):
    """Raised when Logic Pro X cannot be reached."""


class AutomationCapabilityError(Exception):
    """Raised when a requested action is unsupported in current Logic UI state."""


@dataclass(frozen=True)
class LogicCapabilities:
    native_track_api: bool
    ui_process_available: bool
    track_targeting_available: bool
    play_control_available: bool
    stop_control_available: bool
    playhead_available: bool
    tempo_control_available: bool

    def as_dict(self) -> dict[str, bool]:
        return {
            "native_track_api": self.native_track_api,
            "ui_process_available": self.ui_process_available,
            "track_targeting_available": self.track_targeting_available,
            "play_control_available": self.play_control_available,
            "stop_control_available": self.stop_control_available,
            "playhead_available": self.playhead_available,
            "tempo_control_available": self.tempo_control_available,
        }


@dataclass(frozen=True)
class TrackTarget:
    index: int
    name: str
    x: int
    y: int
    width: int
    height: int
    selected: bool

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)


class CommandExecutor(ABC):
    @abstractmethod
    def execute(self, command: dict[str, Any]) -> str:
        """Execute a parsed command."""


def _escape_js_single_quoted(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _escape_applescript_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def run_jxa(script: str, timeout: int = 8) -> str:
    """Run a JXA snippet and return stdout. Retries up to 3x on transient AX errors."""
    last_error: Exception | None = None
    for attempt in range(3):
        if attempt > 0:
            time.sleep(0.5 * attempt)
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            lowered = stderr.lower()
            if "connection invalid" in lowered or "can't get application" in lowered:
                raise LogicCrashedError(stderr or "Logic Pro X is not reachable.")
            last_error = RuntimeError(f"JXA error: {stderr}")
            # Retry on transient AX/osascript timeouts and execution errors
            if any(tok in lowered for tok in ("execution error", "timed out", "osascript", "-1712")):
                continue
            raise last_error
        return result.stdout.strip()
    raise last_error or RuntimeError("JXA failed after retries")


def run_applescript(script: str, timeout: int = 8) -> str:
    """Run an AppleScript snippet and return stdout."""
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(f"AppleScript error: {stderr}")
    return result.stdout.strip()


@lru_cache(maxsize=1)
def _supports_native_track_commands() -> bool:
    """
    Check if Logic exposes track classes in its scripting dictionary.

    Newer Logic builds often expose only a minimal dictionary.
    """
    try:
        dictionary = LOGIC_SDEF.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False
    return "audio track" in dictionary or 'class name="track"' in dictionary


def _parse_track_description(description: str) -> tuple[int, str] | None:
    """
    Parse description strings like:
    - Track 1 “Classic Electric Piano”
    - Track 1 "Classic Electric Piano"
    """
    match = re.match(r'^Track\s+(\d+)\s+[“"](.+)[”"]$', description)
    if not match:
        return None
    return int(match.group(1)), match.group(2)


def _logic_ui_snapshot() -> dict[str, Any]:
    """
    Gather runtime UI capabilities and track metadata from Accessibility.
    """
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.2);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ui_process_available:false, elements:[]}});
}} else {{
  process.frontmost = true;
  const windows = process.windows();
  if (windows.length === 0) {{
    JSON.stringify({{ui_process_available:true, elements:[]}});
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
    const elements = [];
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
        const description = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
        const item = {{
          role: role,
          title: title,
          description: description
        }};
        if (role === 'AXLayoutItem' && description.startsWith('Track ')) {{
          let position = [0, 0];
          let size = [0, 0];
          let selected = false;
          try {{ position = el.position(); }} catch (e) {{}}
          try {{ size = el.size(); }} catch (e) {{}}
          try {{ selected = Boolean(el.selected()); }} catch (e) {{}}
          item.position = position;
          item.size = size;
          item.selected = selected;
        }}
        elements.push(item);
      }} catch (e) {{}}
    }}
    JSON.stringify({{ui_process_available:true, elements:elements}});
  }}
}}
"""
    raw = run_jxa(script, timeout=15)
    payload = json.loads(raw)
    elements = payload.get("elements", [])

    snapshot: dict[str, Any] = {
        "ui_process_available": bool(payload.get("ui_process_available")),
        "play_control_available": False,
        "stop_control_available": False,
        "playhead_available": False,
        "tempo_control_available": False,
        "track_items": [],
    }

    for item in elements:
        role = str(item.get("role", ""))
        title = str(item.get("title", ""))
        description = str(item.get("description", ""))

        if role == "AXCheckBox" and title == "Play":
            snapshot["play_control_available"] = True
        if role == "AXButton" and title == "Stop":
            snapshot["stop_control_available"] = True
        if role == "AXSlider" and description == "Tempo":
            snapshot["tempo_control_available"] = True
        if role == "AXValueIndicator" and description == "Playhead thumb":
            snapshot["playhead_available"] = True
        if role == "AXLayoutItem" and description.startswith("Track "):
            snapshot["track_items"].append(
                {
                    "description": description,
                    "position": item.get("position", [0, 0]),
                    "size": item.get("size", [0, 0]),
                    "selected": bool(item.get("selected", False)),
                }
            )
    return snapshot


def _extract_track_targets(snapshot: dict[str, Any]) -> list[TrackTarget]:
    targets: list[TrackTarget] = []
    for item in snapshot.get("track_items", []):
        description = str(item.get("description", ""))
        parsed = _parse_track_description(description)
        if not parsed:
            continue
        index, name = parsed
        position = item.get("position", [0, 0])
        size = item.get("size", [0, 0])
        if len(position) < 2 or len(size) < 2:
            continue
        targets.append(
            TrackTarget(
                index=index,
                name=name,
                x=int(position[0]),
                y=int(position[1]),
                width=int(size[0]),
                height=int(size[1]),
                selected=bool(item.get("selected", False)),
            )
        )
    targets.sort(key=lambda target: target.index)
    return targets


def _press_track_navigation_key(direction: str) -> None:
    """
    Move selected track by one row using Logic's track navigation key handling.
    """
    normalized = direction.lower()
    if normalized == "down":
        key_code = 125
    elif normalized == "up":
        key_code = 126
    else:
        raise ValidationError("direction must be 'up' or 'down'")

    script = f"""
tell application "System Events"
  tell process "{LOGIC_APP}"
    set frontmost to true
    key code {key_code}
  end tell
end tell
"""
    run_applescript(script, timeout=5)


def _resolve_selected_track_index(
    tracks: list[TrackTarget], selected_name: str | None
) -> int | None:
    """
    Resolve the currently selected track index from AX metadata.

    Logic may expose multiple `selected=true` rows transiently, so we combine
    those flags with the selected-channel name field when available.
    """
    if not tracks:
        return None

    selected_rows = [track for track in tracks if track.selected]
    if len(selected_rows) == 1:
        return selected_rows[0].index

    lowered_name = selected_name.lower() if selected_name else None
    if selected_rows:
        if lowered_name is not None:
            named = [track for track in selected_rows if track.name.lower() == lowered_name]
            if len(named) == 1:
                return named[0].index
            if named:
                return min(named, key=lambda track: track.index).index
        return min(selected_rows, key=lambda track: track.index).index

    if lowered_name is not None:
        named = [track for track in tracks if track.name.lower() == lowered_name]
        if len(named) == 1:
            return named[0].index
        if named:
            return min(named, key=lambda track: track.index).index

    return None


def _selected_track_name_field() -> str | None:
    """Return the first exposed selected-track name field value."""
    script = f"""
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  '';
}} else {{
  const windows = process.windows();
  if (windows.length === 0) {{
    '';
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
  const vals = [];
  for (const el of targetWindow.entireContents()) {{
    try {{
      if (String(el.role()) === 'AXTextField' && String(el.description()) === 'name') {{
        vals.push(String(el.value()));
      }}
    }} catch (e) {{}}
  }}
  vals.length > 0 ? vals[0] : '';
  }}
}}
"""
    value = run_jxa(script, timeout=10).strip()
    return value or None


def _playhead_probe(action: str) -> dict[str, Any]:
    """
    Perform transport action and return playhead motion metrics.
    """
    action = action.lower()
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.2);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  throw new Error('Logic Pro X process not found.');
}}
process.frontmost = true;
const windows = process.windows();
if (windows.length === 0) {{
  throw new Error('Logic Pro X has no visible windows.');
}}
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
let play = null;
let stop = null;
let thumb = null;
for (const el of all) {{
  try {{
    const role = String(el.role());
    const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
    const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
    if (role === 'AXCheckBox' && title === 'Play') play = el;
    if (role === 'AXButton' && title === 'Stop') stop = el;
    if (role === 'AXValueIndicator' && desc === 'Playhead thumb') thumb = el;
  }} catch (e) {{}}
}}
if (!thumb) {{
  throw new Error('Playhead indicator not found.');
}}

const result = {{
  before: Number(thumb.value()),
  after: Number(thumb.value()),
  delta: 0,
  moving_before_stop: null,
  action: '{_escape_js_single_quoted(action)}',
}};

if ('{_escape_js_single_quoted(action)}' === 'play') {{
  if (play) {{
    play.actions.byName('AXPress').perform();
  }} else {{
    se.keyCode(49); // Space fallback
  }}
  delay(0.9);
  result.after = Number(thumb.value());
  result.delta = result.after - result.before;
}} else {{
  const probeStart = Number(thumb.value());
  delay(0.25);
  const probeEnd = Number(thumb.value());
  const moving = Math.abs(probeEnd - probeStart) > 500000000;
  result.moving_before_stop = moving;
  if (moving) {{
    if (stop) {{
      stop.actions.byName('AXPress').perform();
    }} else {{
      se.keyCode(49); // Space fallback
    }}
  }}
  delay(0.5);
  result.after = Number(thumb.value());
  result.delta = result.after - probeEnd;
}}

JSON.stringify(result);
"""
    return json.loads(run_jxa(script, timeout=15))


def _set_tempo_slider(bpm: int) -> dict[str, Any]:
    """
    Best-effort tempo control through AX tempo slider.
    """
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.2);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  throw new Error('Logic Pro X process not found.');
}}
process.frontmost = true;
const windows = process.windows();
if (windows.length === 0) {{
  throw new Error('Logic Pro X has no visible windows.');
}}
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
let tempo = null;
for (const el of all) {{
  try {{
    if (String(el.role()) === 'AXSlider' && String(el.description()) === 'Tempo') {{
      tempo = el;
      break;
    }}
  }} catch (e) {{}}
}}
if (!tempo) {{
  throw new Error('Tempo slider not found.');
}}

let before = null;
let after = null;
let iterations = 0;
try {{ before = tempo.value(); }} catch (e) {{}}
for (let i = 0; i < 80; i++) {{
  let current = null;
  try {{ current = Number(tempo.value()); }} catch (e) {{}}
  if (current !== null && !Number.isNaN(current)) {{
    if (Math.abs(current - {int(bpm)}) <= 0.5) {{
      break;
    }}
  }}
  tempo.value = {int(bpm)};
  iterations = i + 1;
  delay(0.03);
}}
delay(0.15);
try {{ after = tempo.value(); }} catch (e) {{}}
JSON.stringify({{before: before, after: after, target: {int(bpm)}, iterations: iterations}});
"""
    return json.loads(run_jxa(script, timeout=12))


def _tokenize(value: str) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", value.lower()) if token]


def _canonical_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _strip_version_suffix(name: str, version: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        return trimmed
    if version and trimmed.endswith(version):
        trimmed = trimmed[: -len(version)].strip(" -_.")
    # Fallback: drop trailing numeric patch token from names like "Plugin 16.7.33".
    return re.sub(r"\s+\d+(?:\.\d+)+$", "", trimmed).strip(" -_.")


@lru_cache(maxsize=1)
def _plugin_display_aliases() -> dict[str, list[str]]:
    alias_map: dict[str, list[str]] = {}
    sources = [
        PROJECT_ROOT / "runtime" / "waves" / "waves_all_plugins_status.json",
        PROJECT_ROOT / "runtime" / "waves" / "au_full_probe_report_final.json",
    ]
    for path in sources:
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if path.name == "waves_all_plugins_status.json":
            items = payload.get("plugins", []) if isinstance(payload, dict) else []
        else:
            items = payload.get("results", []) if isinstance(payload, dict) else []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            plugin_name = str(item.get("plugin", "")).strip()
            component = str(item.get("component", "")).strip()
            if not plugin_name or not component or component.lower() == "none":
                continue
            component_base = re.sub(r"\s*\([^)]+\)$", "", component).strip()
            if not component_base:
                continue
            key = _canonical_key(plugin_name)
            if not key:
                continue
            bucket = alias_map.setdefault(key, [])
            for candidate in (component, component_base, plugin_name):
                trimmed = candidate.strip()
                if trimmed and trimmed not in bucket:
                    bucket.append(trimmed)
    return alias_map


def _preferred_plugin_display_names(plugin_name: str) -> list[str]:
    candidates: list[str] = []
    manual_aliases = {
        "nls": ["NLS Channel", "NLS Channel (m)", "NLS Buss", "NLS Buss (m)"],
        "wavestune_lt": ["Waves Tune LT (s)", "Waves Tune LT (m)", "Waves Tune LT"],
        # "Waves Stream" appears in Logic as "Waves Stream Receive"
        "waves_stream": ["Waves Stream Receive", "Waves Stream Receive (m)", "Waves Stream Receive (s)"],
        # Group C — component scan fails but plugins are installed; try all name variants
        "clarix_lb": ["Clarix LB", "ClarixFB LB", "Clarix LB (m)", "Clarix LB (s)"],
        "dugan_speech": ["Dugan Speech", "Dugan Speech (m)", "Dugan Speech (s)"],
        "feedback_hunter": ["Feedback Hunter", "Feedback Hunter (m)", "Feedback Hunter (s)"],
        "primary_source_expander": ["Primary Source Expander", "PSE", "Primary Source Expander (m)"],
    }

    def add(value: str) -> None:
        trimmed = value.strip()
        if trimmed and trimmed not in candidates:
            candidates.append(trimmed)

    add(plugin_name)
    key = _canonical_key(plugin_name)
    for alias in manual_aliases.get(key, []):
        add(alias)
    for alias in _plugin_display_aliases().get(key, []):
        add(alias)
    return candidates


def _control_kind(class_type: str) -> str:
    lower = class_type.lower()
    if "knob" in lower:
        return "knob"
    if "slider" in lower or "scroller" in lower:
        return "slider"
    if "popup" in lower or "tab" in lower or "radio" in lower:
        return "menu"
    if "toggle" in lower or "button" in lower or "incdec" in lower:
        return "button"
    if "display" in lower or "meter" in lower or "vu" in lower:
        return "display"
    if "marker" in lower or "graph" in lower:
        return "graph"
    return "continuous"


def _make_unique_control_key(
    *,
    base: str,
    fallback: str,
    existing: dict[str, ParameterSpec],
) -> str:
    base_key = _canonical_key(base) or _canonical_key(fallback) or "control"
    if base_key not in existing:
        return base_key

    fallback_key = _canonical_key(fallback)
    if fallback_key and fallback_key not in existing:
        return fallback_key

    suffix = 2
    while True:
        candidate = f"{base_key}_{suffix}"
        if candidate not in existing:
            return candidate
        suffix += 1


def _locate_plugin_window_rect(plugin_name: str) -> tuple[int, int, int, int] | None:
    """
    Best-effort locate plugin floating window in Logic by title match.
    Returns (x, y, width, height) or None.
    """
    display_candidates = _preferred_plugin_display_names(plugin_name)
    safe = _escape_js_single_quoted(plugin_name.lower())
    meta_script = f"""
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  '';
}} else {{
  const wins = [];
  for (const win of process.windows()) {{
    try {{
      const title = String(win.name());
      const pos = win.position();
      const size = win.size();
      wins.push({{
        title: title,
        position: [Number(pos[0]), Number(pos[1])],
        size: [Number(size[0]), Number(size[1])],
      }});
    }} catch (e) {{}}
  }}
  JSON.stringify({{windows: wins}});
}}
"""
    try:
        raw = run_jxa(meta_script, timeout=6).strip()
    except Exception:
        return None
    if not raw:
        return None
    try:
        payload = json.loads(raw)
        windows = payload.get("windows", [])
        if not isinstance(windows, list):
            return None
        candidate_sets = []
        for candidate in display_candidates:
            tokens = _tokenize(candidate)
            significant = [token for token in tokens if len(token) >= 4]
            candidate_sets.append((candidate.lower().strip(), tokens, significant))
        best: tuple[int, tuple[int, int, int, int]] | None = None
        floating_windows: list[dict[str, Any]] = []

        for item in windows:
            title = str(item.get("title", ""))
            position = item.get("position", [])
            size = item.get("size", [])
            if len(position) != 2 or len(size) != 2:
                continue
            title_lower = title.lower()
            is_main = " - tracks" in title_lower or "mixer" in title_lower
            if not is_main:
                floating_windows.append(item)

            score = 0
            matched_tokens: set[str] = set()
            full_match = False

            for target_full, target_tokens, significant_tokens in candidate_sets:
                local_score = 0
                local_matched: set[str] = set()
                local_full_match = False

                if target_full and target_full in title_lower:
                    local_score += 50
                    local_full_match = True
                for token in target_tokens:
                    if token in title_lower:
                        local_score += 6
                        local_matched.add(token)

                if not local_full_match:
                    required_tokens = significant_tokens if significant_tokens else target_tokens
                    if required_tokens and any(token not in local_matched for token in required_tokens):
                        continue

                if local_score > score:
                    score = local_score
                    matched_tokens = local_matched
                    full_match = local_full_match
            if "waves" in title_lower:
                score += 1

            if score <= 0:
                continue
            rect = (
                int(position[0]),
                int(position[1]),
                int(size[0]),
                int(size[1]),
            )
            if best is None or score > best[0]:
                best = (score, rect)
        if best is not None:
            return best[1]

        # Fast fallback: if exactly one non-main floating window is open, use it
        # without deep AX traversal. This is the common live-control case.
        if len(floating_windows) == 1:
            position = floating_windows[0].get("position", [])
            size = floating_windows[0].get("size", [])
            if len(position) == 2 and len(size) == 2:
                return (
                    int(position[0]),
                    int(position[1]),
                    int(size[0]),
                    int(size[1]),
                )

        # Slow fallback: inspect floating window contents only when necessary.
        text_script = f"""
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  '';
}} else {{
  const target = '{safe}';
  const wins = [];
  for (const win of process.windows()) {{
    try {{
      const title = String(win.name());
      const lowerTitle = title.toLowerCase();
      if (lowerTitle.includes(' - tracks') || lowerTitle.includes('mixer')) {{
        continue;
      }}
      const pos = win.position();
      const size = win.size();
      const texts = [];
      try {{
        for (const el of win.entireContents()) {{
          try {{
            const role = String(el.role());
            if (role !== 'AXStaticText' && role !== 'AXTextField') {{
              continue;
            }}
            const value = String(el.value());
            if (value && !texts.includes(value)) {{
              texts.push(value);
            }}
            if (texts.length >= 24) {{
              break;
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}
      wins.push({{
        title: title,
        position: [Number(pos[0]), Number(pos[1])],
        size: [Number(size[0]), Number(size[1])],
        texts: texts,
      }});
    }} catch (e) {{}}
  }}
  JSON.stringify({{target: target, windows: wins}});
}}
"""
        try:
            raw = run_jxa(text_script, timeout=8).strip()
        except Exception:
            raw = ""
        if not raw:
            return None
        payload = json.loads(raw)
        windows = payload.get("windows", [])
        if not isinstance(windows, list):
            return None

        floating_rects: list[tuple[str, tuple[int, int, int, int]]] = []
        for item in windows:
            title = str(item.get("title", ""))
            position = item.get("position", [])
            size = item.get("size", [])
            if len(position) != 2 or len(size) != 2:
                continue
            texts = item.get("texts", [])
            if not isinstance(texts, list):
                texts = []
            text_blob = " ".join(str(text).lower() for text in texts)

            score = 0
            for target_full, target_tokens, significant_tokens in candidate_sets:
                local_score = 0
                local_matched: set[str] = set()
                local_full_match = False
                title_lower = title.lower()
                if target_full and target_full in title_lower:
                    local_score += 50
                    local_full_match = True
                if target_full and target_full in text_blob:
                    local_score += 80
                    local_full_match = True
                for token in target_tokens:
                    if token in title_lower:
                        local_score += 6
                        local_matched.add(token)
                    if token in text_blob:
                        local_score += 12
                        local_matched.add(token)
                if not local_full_match:
                    required_tokens = significant_tokens if significant_tokens else target_tokens
                    if required_tokens and any(token not in local_matched for token in required_tokens):
                        continue
                score = max(score, local_score)
            if score > 0:
                return (
                    int(position[0]),
                    int(position[1]),
                    int(size[0]),
                    int(size[1]),
                )
            floating_rects.append(
                (
                    title,
                    (
                        int(position[0]),
                        int(position[1]),
                        int(size[0]),
                        int(size[1]),
                    ),
                )
            )
        if len(floating_rects) == 1:
            return floating_rects[0][1]
        if floating_rects:
            unique_titles = {title.strip().lower() for title, _rect in floating_rects if title.strip()}
            if len(unique_titles) == 1:
                return floating_rects[0][1]
        return None
    except Exception:
        return None


@dataclass
class LogicBridge(CommandExecutor):
    """Production executor that talks to Logic through guarded automation."""

    retry_count: int = 1
    retry_delay: float = 1.0
    strict_verify: bool = True
    midi_engine: MidiEngine = field(default_factory=MidiEngine)
    midi_output_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "generated" / "midi")
    macro_store_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "macros")
    plugin_layer: PluginControlLayer = field(
        default_factory=lambda: PluginControlLayer(backend=NullPluginBackend())
    )
    macro_runner: MacroRunner = field(
        default_factory=lambda: MacroRunner(
            run_applescript_fn=run_applescript,
            default_process_name=LOGIC_APP,
        )
    )

    def __post_init__(self) -> None:
        """
        Auto-configure fallback plugin backend chain when mapping exists.
        """
        if not isinstance(self.plugin_layer.backend, NullPluginBackend):
            return
        mapping_path = self.macro_store_dir / "plugin_map.json"
        raw_mapping: dict[str, dict[str, str]] = {}
        if mapping_path.exists():
            try:
                loaded = json.loads(mapping_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw_mapping = loaded
            except Exception:
                raw_mapping = {}

        layer = PluginControlLayer.with_fallback_backends(
            macro_store=MacroStore(self.macro_store_dir),
            macro_runner=self.macro_runner,
            macro_mapping=raw_mapping,
            midi_sender=None,
            ui_runner=run_applescript,
            window_locator=_locate_plugin_window_rect,
            process_name=LOGIC_APP,
        )
        layer.registry = self.plugin_layer.registry
        for profile in self._load_waves_profiles():
            layer.registry.register(profile)
        layer.strict_verify = self.plugin_layer.strict_verify
        self.plugin_layer = layer

    def _load_waves_profiles(self) -> list[PluginProfile]:
        """
        Read Waves plugin metadata from bundle resources and convert to profiles.
        """
        global _WAVES_PROFILE_CACHE
        if _WAVES_PROFILE_CACHE is not None:
            return list(_WAVES_PROFILE_CACHE)
        profiles: list[PluginProfile] = []
        seen_profile_names: set[str] = set()
        for plugin in scan_waves_plugins():
            param_by_internal = {param.internal_name: param for param in plugin.parameters}
            parameters: dict[str, ParameterSpec] = {}
            for control in plugin.controls:
                kind = _control_kind(control.class_type)
                if kind == "display":
                    continue

                internal = control.param_names[0] if control.param_names else ""
                param_meta = param_by_internal.get(internal) if internal else None
                if param_meta is not None and param_meta.display_only:
                    if kind in {"button", "menu"}:
                        minimum = 0.0
                        maximum = 1.0
                        unit = "trigger"
                    else:
                        continue
                else:
                    minimum = param_meta.minimum if param_meta is not None else 0.0
                    maximum = param_meta.maximum if param_meta is not None else 1.0
                    unit = (param_meta.units if param_meta is not None else "") or "linear"
                if maximum <= minimum:
                    maximum = minimum + 1.0

                direction = (control.direction or "").lower().strip()
                if direction not in {"vertical", "horizontal"}:
                    direction = "horizontal" if kind in {"slider", "menu"} else "vertical"

                key = _make_unique_control_key(
                    base=control.name,
                    fallback=internal or f"{control.class_type}_{control.rect_l}_{control.rect_t}",
                    existing=parameters,
                )
                parameters[key] = ParameterSpec(
                    name=key,
                    minimum=minimum,
                    maximum=maximum,
                    unit=unit,
                    ui_rect=(
                        control.rect_l,
                        control.rect_t,
                        max(1, control.rect_w),
                        max(1, control.rect_h),
                    ),
                    ui_direction=direction,
                    ui_control_kind=kind,
                )

            if not parameters:
                continue

            preferred_name = _strip_version_suffix(
                plugin.executable_name or plugin.bundle_stem or plugin.plugin_name,
                plugin.plugin_version,
            )
            if not preferred_name:
                preferred_name = plugin.bundle_stem or plugin.plugin_name

            key = _canonical_key(preferred_name)
            if not key or key in seen_profile_names:
                continue
            profiles.append(PluginProfile(name=preferred_name, parameters=parameters))
            seen_profile_names.add(key)
        _WAVES_PROFILE_CACHE = list(profiles)
        return list(profiles)

    def capabilities(self) -> LogicCapabilities:
        snapshot = _logic_ui_snapshot()
        return LogicCapabilities(
            native_track_api=_supports_native_track_commands(),
            ui_process_available=bool(snapshot.get("ui_process_available")),
            track_targeting_available=len(_extract_track_targets(snapshot)) > 0,
            play_control_available=bool(snapshot.get("play_control_available")),
            stop_control_available=bool(snapshot.get("stop_control_available")),
            playhead_available=bool(snapshot.get("playhead_available")),
            tempo_control_available=bool(snapshot.get("tempo_control_available")),
        )

    def _create_track_native(self, instrument: str) -> str:
        safe_name = _escape_js_single_quoted(instrument)
        script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
logic.make({{
  new: 'audio track',
  withProperties: {{name: '{safe_name}'}}
}});
'Added {safe_name} track (native JXA)';
"""
        return run_jxa(script, timeout=8)

    def _create_track_ui_fallback(self) -> str:
        script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.3);
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  throw new Error('Logic Pro X process not found.');
}}
process.frontmost = true;
se.keystroke('n', {{using: ['command down', 'option down']}});
delay(0.6);
se.keyCode(36);
delay(0.4);
'Track create shortcut dispatched';
"""
        return run_jxa(script, timeout=10)

    def _import_midi_file(self, midi_path: Path) -> str:
        """
        Import a MIDI file through Logic's File > Import > MIDI File menu.
        """
        escaped_path = _escape_applescript_string(str(midi_path.resolve()))
        script = f"""
tell application "System Events"
  tell process "{LOGIC_APP}"
    set frontmost to true
    click menu item "MIDI File…" of menu 1 of menu item "Import" of menu 1 of menu bar item "File" of menu bar 1
    delay 0.45
    keystroke "g" using {{command down, shift down}}
    delay 0.2
    keystroke "{escaped_path}"
    key code 36
    delay 0.3
    key code 36
  end tell
end tell
"""
        return run_applescript(script, timeout=20)

    def _handle_add_instrument(self, instrument: str) -> str:
        before = _logic_ui_snapshot()
        before_count = len(_extract_track_targets(before))

        if _supports_native_track_commands():
            try:
                result = self._create_track_native(instrument)
            except RuntimeError as exc:
                message = str(exc).lower()
                if "message not understood" not in message and "(-1708)" not in message:
                    raise
                result = self._create_track_ui_fallback()
        else:
            result = self._create_track_ui_fallback()

        after = _logic_ui_snapshot()
        after_count = len(_extract_track_targets(after))
        verified = after_count > before_count
        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                "Track creation dispatched but could not be verified from UI metadata."
            )
        return f"{result}; verified={verified}; tracks_before={before_count}; tracks_after={after_count}"

    def _handle_create_midi_pattern(
        self,
        *,
        pattern_type: str | None,
        bpm: int | None,
        bars: int | None,
        track_index: int | None,
    ) -> str:
        requested_pattern = pattern_type.lower().strip() if pattern_type else "trap"
        resolved_bpm = bpm if bpm is not None else 140
        resolved_bars = bars if bars is not None else 2

        if track_index is not None:
            _, selected_index, _ = self._select_track_index(track_index)
            if self.strict_verify and selected_index != track_index:
                raise AutomationCapabilityError(
                    f"Could not select track {track_index} before MIDI import."
                )

        try:
            pattern = self.midi_engine.generate(
                requested_pattern,
                bars=resolved_bars,
                bpm=resolved_bpm,
            )
        except MidiValidationError as exc:
            raise ValidationError(str(exc)) from exc

        file_name = (
            f"{pattern.style}_{resolved_bpm}bpm_{resolved_bars}bar_{int(time.time() * 1000)}.mid"
        )
        midi_path = self.midi_output_dir / file_name
        write_pattern(pattern, midi_path)

        imported = False
        import_error = ""
        try:
            self._import_midi_file(midi_path)
            imported = True
        except Exception as exc:
            import_error = str(exc)
            if self.strict_verify:
                raise AutomationCapabilityError(
                    f"MIDI file generated but import failed: {exc}"
                ) from exc

        details = (
            f"Generated {pattern.style} MIDI pattern ({resolved_bpm} BPM, {resolved_bars} bars) "
            f"at {midi_path}; imported={imported}"
        )
        if import_error:
            details += f"; import_error={import_error}"
        return details

    def _handle_playback(self, action: str) -> str:
        action = action.lower()
        if action not in {"play", "stop", "pause"}:
            raise ValidationError(f"Unsupported playback action: {action}")

        probe = _playhead_probe("play" if action == "play" else "stop")
        delta = abs(float(probe["delta"]))

        if action == "play":
            verified = delta > 1_000_000_000
            if self.strict_verify and not verified:
                raise AutomationCapabilityError(
                    f"Play action ran but playhead did not move enough (delta={delta})."
                )
            return f"Playback started; verified={verified}; playhead_delta={int(delta)}"

        moving_before_stop = bool(probe.get("moving_before_stop"))
        verified = (not moving_before_stop) or (delta < 500_000_000_000)
        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                f"Stop action ran but playhead still moved (delta={delta})."
            )
        return (
            f"Playback stopped; verified={verified}; "
            f"playhead_delta={int(delta)}; moving_before_stop={moving_before_stop}"
        )

    def _handle_change_tempo(self, bpm: int) -> str:
        if bpm < 20 or bpm > 300:
            raise ValidationError("Tempo must be between 20 and 300 BPM.")

        capabilities = self.capabilities()
        if not capabilities.tempo_control_available:
            raise AutomationCapabilityError("Tempo control is not exposed in current Logic UI.")

        probe = _set_tempo_slider(bpm)
        after = probe.get("after")
        verified = isinstance(after, (int, float)) and abs(float(after) - bpm) <= 1

        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                "Tempo slider accepted input but BPM could not be verified on this Logic layout."
            )
        return f"Tempo change dispatched to {bpm} BPM; verified={verified}; raw_after={after}"

    def _select_track_index(
        self, track_index: int
    ) -> tuple[TrackTarget, int | None, str | None]:
        snapshot = _logic_ui_snapshot()
        tracks = _extract_track_targets(snapshot)
        if not tracks:
            raise AutomationCapabilityError("No selectable tracks were found in current Logic UI.")

        target = next((track for track in tracks if track.index == track_index), None)
        if target is None:
            raise ValidationError(
                f"Track {track_index} not found. Available tracks: {[t.index for t in tracks]}"
            )

        selected_name = _selected_track_name_field()
        current_index = _resolve_selected_track_index(tracks, selected_name)

        # Fallback baseline if AX selection metadata is temporarily missing.
        if current_index is None:
            current_index = tracks[0].index

        if current_index != track_index:
            step_budget = len(tracks) + 6
            for _ in range(step_budget):
                direction = "down" if track_index > current_index else "up"
                _press_track_navigation_key(direction)
                time.sleep(0.08)
                tracks = _extract_track_targets(_logic_ui_snapshot())
                selected_name = _selected_track_name_field()
                resolved = _resolve_selected_track_index(tracks, selected_name)
                if resolved is not None:
                    current_index = resolved
                if current_index == track_index:
                    break

        final_tracks = _extract_track_targets(_logic_ui_snapshot())
        final_selected_name = _selected_track_name_field()
        final_index = _resolve_selected_track_index(final_tracks, final_selected_name)
        final_target = next((track for track in final_tracks if track.index == track_index), target)
        return final_target, final_index, final_selected_name

    def _handle_select_track(self, track_index: int) -> str:
        target, selected_index, selected_name = self._select_track_index(track_index)
        verified = selected_index == track_index
        verification_mode = "arrow_navigation"

        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                "Track selection was dispatched, but selected-track verification failed."
            )
        return (
            f"Track {track_index} selected; "
            f"verified={verified}; mode={verification_mode}; "
            f"track_name={target.name}; selected_index={selected_index}; "
            f"selected_name={selected_name}"
        )

    def _handle_rename_track(self, new_name: str, track_index: int | None) -> str:
        name = new_name.strip()
        if not name:
            raise ValidationError("New track name cannot be empty.")

        snapshot = _logic_ui_snapshot()
        tracks = _extract_track_targets(snapshot)
        if not tracks:
            raise AutomationCapabilityError("No track targets available for rename.")

        if track_index is None:
            selected_name = _selected_track_name_field()
            selected_index = _resolve_selected_track_index(tracks, selected_name)
            target = next((track for track in tracks if track.index == selected_index), tracks[0])
        else:
            target = next((track for track in tracks if track.index == track_index), None)
            if target is None:
                raise ValidationError(
                    f"Track {track_index} not found. Available tracks: {[t.index for t in tracks]}"
                )

        if target.name == name:
            return (
                f"Track {target.index} already named '{name}'; "
                "verified=True; no rename needed"
            )

        _, selected_index, _ = self._select_track_index(target.index)
        if self.strict_verify and selected_index != target.index:
            raise AutomationCapabilityError(
                f"Could not select track {target.index} before rename; selected={selected_index}."
            )

        escaped_name = _escape_applescript_string(name)
        script = f"""
tell application "System Events"
  tell process "{LOGIC_APP}"
    set frontmost to true
    key code 36 using shift down
    delay 0.18
    keystroke "{escaped_name}"
    key code 36
  end tell
end tell
"""
        run_applescript(script, timeout=8)
        time.sleep(0.15)

        verified = False
        observed_name = target.name
        for _ in range(12):
            after = _logic_ui_snapshot()
            after_tracks = _extract_track_targets(after)
            after_target = next((track for track in after_tracks if track.index == target.index), None)
            if after_target is not None:
                observed_name = after_target.name
                if after_target.name == name:
                    verified = True
                    break
            time.sleep(0.2)

        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                "Rename was dispatched, but the track name did not update in UI metadata. "
                f"observed='{observed_name}', expected='{name}'."
            )
        return (
            f"Rename dispatched for track {target.index} -> '{name}'; "
            f"verified={verified}; previous_name='{target.name}'"
        )

    def _handle_set_plugin_parameter(
        self,
        *,
        track_index: int,
        plugin_name: str,
        parameter_name: str,
        value: float,
    ) -> str:
        if track_index < 1:
            raise ValidationError("track_index must be >= 1")

        _, selected_index, _ = self._select_track_index(track_index)
        if self.strict_verify and selected_index != track_index:
            raise AutomationCapabilityError(
                f"Could not select track {track_index} before plugin operation."
            )

        try:
            result = self.plugin_layer.set_parameter(
                track_index=track_index,
                plugin_name=plugin_name,
                parameter_name=parameter_name,
                value=value,
            )
        except PluginValidationError as exc:
            raise ValidationError(str(exc)) from exc
        except PluginExecutionError as exc:
            raise AutomationCapabilityError(str(exc)) from exc

        return (
            f"Plugin parameter set; track={track_index}; plugin={result.plugin_name}; "
            f"parameter={result.parameter_name}; value={result.value}; verified={result.verified}"
        )

    def _handle_trigger_plugin_control(
        self,
        *,
        track_index: int,
        plugin_name: str,
        parameter_name: str,
    ) -> str:
        if track_index < 1:
            raise ValidationError("track_index must be >= 1")

        _, selected_index, _ = self._select_track_index(track_index)
        if self.strict_verify and selected_index != track_index:
            raise AutomationCapabilityError(
                f"Could not select track {track_index} before plugin operation."
            )

        try:
            profile = self.plugin_layer.registry.require(plugin_name)
            spec = profile.resolve_parameter(parameter_name)
            target_value = spec.maximum
            result = self.plugin_layer.set_parameter(
                track_index=track_index,
                plugin_name=profile.name,
                parameter_name=spec.name,
                value=target_value,
            )
        except PluginValidationError as exc:
            raise ValidationError(str(exc)) from exc
        except PluginExecutionError as exc:
            raise AutomationCapabilityError(str(exc)) from exc

        return (
            f"Plugin control triggered; track={track_index}; plugin={result.plugin_name}; "
            f"control={result.parameter_name}; value={result.value}; verified={result.verified}"
        )

    def _handle_run_macro(self, macro_name: str) -> str:
        if not macro_name.strip():
            raise ValidationError("macro_name cannot be empty")
        store = MacroStore(self.macro_store_dir)
        try:
            macro = store.load(macro_name)
            outputs = self.macro_runner.execute(macro, process_name=LOGIC_APP)
        except MacroValidationError as exc:
            raise ValidationError(str(exc)) from exc
        except MacroExecutionError as exc:
            raise AutomationCapabilityError(str(exc)) from exc

        verified = len(outputs) == len(macro.steps)
        if self.strict_verify and not verified:
            raise AutomationCapabilityError(
                f"Macro '{macro_name}' executed with incomplete outputs."
            )
        return f"Macro '{macro_name}' executed; steps={len(macro.steps)}; verified={verified}"

    def _execute_once(self, command: dict[str, Any]) -> str:
        intent = command.get("intent")
        entities = command.get("entities", {})

        if intent == "add_instrument":
            instrument = entities.get("instrument")
            if not instrument:
                raise ValidationError("Missing instrument")
            return self._handle_add_instrument(str(instrument))

        if intent == "playback":
            action = str(entities.get("action", "play"))
            return self._handle_playback(action)

        if intent == "change_tempo":
            bpm = entities.get("bpm")
            if not isinstance(bpm, int):
                raise ValidationError("Missing bpm")
            return self._handle_change_tempo(bpm)

        if intent == "select_track":
            track_index = entities.get("track_index")
            if not isinstance(track_index, int):
                raise ValidationError("Missing track_index")
            return self._handle_select_track(track_index)

        if intent == "rename_track":
            new_name = entities.get("new_name")
            track_index = entities.get("track_index")
            if not isinstance(new_name, str):
                raise ValidationError("Missing new_name")
            if track_index is not None and not isinstance(track_index, int):
                raise ValidationError("Invalid track_index")
            return self._handle_rename_track(new_name, track_index)

        if intent == "create_midi_pattern":
            pattern_type = entities.get("pattern_type")
            track_index = entities.get("track_index")
            bpm = entities.get("bpm")
            bars = entities.get("bars")
            if pattern_type is not None and not isinstance(pattern_type, str):
                raise ValidationError("Invalid pattern_type")
            if track_index is not None and not isinstance(track_index, int):
                raise ValidationError("Invalid track_index")
            if bpm is not None and not isinstance(bpm, int):
                raise ValidationError("Invalid bpm")
            if bars is not None and not isinstance(bars, int):
                raise ValidationError("Invalid bars")
            return self._handle_create_midi_pattern(
                pattern_type=pattern_type,
                bpm=bpm,
                bars=bars,
                track_index=track_index,
            )

        if intent == "set_plugin_parameter":
            track_index = entities.get("track_index")
            plugin_name = entities.get("plugin_name")
            parameter_name = entities.get("parameter_name")
            value = entities.get("value")
            if not isinstance(track_index, int):
                raise ValidationError("Missing track_index")
            if not isinstance(plugin_name, str):
                raise ValidationError("Missing plugin_name")
            if not isinstance(parameter_name, str):
                raise ValidationError("Missing parameter_name")
            if not isinstance(value, (int, float)):
                raise ValidationError("Missing value")
            return self._handle_set_plugin_parameter(
                track_index=track_index,
                plugin_name=plugin_name,
                parameter_name=parameter_name,
                value=float(value),
            )

        if intent == "trigger_plugin_control":
            track_index = entities.get("track_index")
            plugin_name = entities.get("plugin_name")
            parameter_name = entities.get("parameter_name")
            if not isinstance(track_index, int):
                raise ValidationError("Missing track_index")
            if not isinstance(plugin_name, str):
                raise ValidationError("Missing plugin_name")
            if not isinstance(parameter_name, str):
                raise ValidationError("Missing parameter_name")
            return self._handle_trigger_plugin_control(
                track_index=track_index,
                plugin_name=plugin_name,
                parameter_name=parameter_name,
            )

        if intent == "run_macro":
            macro_name = entities.get("macro_name")
            if not isinstance(macro_name, str):
                raise ValidationError("Missing macro_name")
            return self._handle_run_macro(macro_name)

        if intent == "spatial_audio":
            raw_text = entities.get("raw_text") or command.get("raw_text", "")
            track_hint = entities.get("track_hint")
            track_name = (
                f"FRTRS_{track_hint.upper().replace(' ', '_')}"
                if track_hint
                else "FRTRS_ATMOS_OBJ"
            )
            result = handle_atmos_intent(str(raw_text), track_name=track_name)
            if not result.get("matched"):
                raise ValidationError(
                    f"Could not parse Atmos command: '{raw_text}'. "
                    "Try: 'move hi hat overhead', 'enable binaural mode', "
                    "'spread strings out wide'"
                )
            if result.get("needs_value"):
                return result["clarification"]
            inner = result.get("result", {})
            if isinstance(inner, dict) and inner.get("error"):
                raise ValidationError(f"Atmos control error: {inner['error']}")
            param = result.get("param_key", "")
            value = result.get("value")
            track = result.get("track", track_name)
            value_str = f"{value:.3f}" if isinstance(value, (int, float)) else str(value)
            return f"Atmos: set {param}={value_str} on {track}"

        raise ValidationError(f"Unsupported intent: {intent}")

    def execute(self, command: dict[str, Any]) -> str:
        """Execute with retry handling for transient failures."""
        last_error: Exception | None = None

        for attempt in range(self.retry_count + 1):
            try:
                return self._execute_once(command)
            except (ValidationError, LogicCrashedError, AutomationCapabilityError):
                raise
            except Exception as exc:  # RuntimeError / timeout / unknown
                last_error = exc
                if attempt < self.retry_count:
                    time.sleep(self.retry_delay)
                    continue
                raise LogicBusyError(str(last_error)) from exc

        raise LogicBusyError("Unknown execution failure")


class FakeLogicBridge(CommandExecutor):
    """Test executor that does not require Logic Pro X."""

    def execute(self, command: dict[str, Any]) -> str:
        intent = command.get("intent", "")
        if intent == "spatial_audio":
            entities = command.get("entities", {})
            raw_text = entities.get("raw_text") or command.get("raw_text", "")
            track_hint = entities.get("track_hint")
            track_name = (
                f"FRTRS_{track_hint.upper().replace(' ', '_')}"
                if track_hint
                else "FRTRS_ATMOS_OBJ"
            )
            parsed = handle_atmos_intent(str(raw_text), track_name=track_name)
            if not parsed.get("matched"):
                return f"Atmos: unrecognised command '{raw_text}'"
            if parsed.get("needs_value"):
                return parsed.get("clarification", "Needs a value")
            param = parsed.get("param_key", "")
            value = parsed.get("value")
            value_str = f"{value:.3f}" if isinstance(value, (int, float)) else str(value)
            return f"Atmos[dry-run]: set {param}={value_str} on {track_name}"
        return f"Would execute: {command}"
