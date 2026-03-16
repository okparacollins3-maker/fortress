from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

from src.logic import LogicBridge, PluginProfile, scan_waves_plugins
from src.logic.safety import assert_safe_output_path
from src.logic.bridge import LOGIC_APP, LOGIC_BUNDLE_ID, _locate_plugin_window_rect, run_jxa
from src.logic.plugin_control import MemoryPluginBackend, ParameterSpec, PluginControlLayer, PluginRegistry

AUTO_OPEN_JXA_TIMEOUT_SECONDS = 10
AUTO_OPEN_RETRIES = 2
AUTO_OPEN_RETRY_DELAY_SECONDS = 0.2


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _is_wrapper_or_non_actionable_plugin(name: str) -> bool:
    key = _canonical(name)
    if not key:
        return True
    if key.startswith("waveshell"):
        return True
    if "studiotrack_for_obs" in key or "studiorack_for_obs" in key:
        return True
    return False


def _tokenize(value: str) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", value.lower()) if token]


def _strip_version_suffix(name: str, version: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        return trimmed
    if version and trimmed.endswith(version):
        trimmed = trimmed[: -len(version)].strip(" -_.")
    return re.sub(r"\s+\d+(?:\.\d+)+$", "", trimmed).strip(" -_.")


def _waves_catalog_keys() -> set[str]:
    keys: set[str] = set()
    for plugin in scan_waves_plugins():
        preferred = _strip_version_suffix(
            plugin.executable_name or plugin.bundle_stem or plugin.plugin_name,
            plugin.plugin_version,
        )
        if preferred:
            if _is_wrapper_or_non_actionable_plugin(preferred):
                continue
            keys.add(_canonical(preferred))
    return keys


def _stress_values(spec: ParameterSpec) -> list[float]:
    kind = (spec.ui_control_kind or "").lower()
    if spec.maximum <= spec.minimum:
        return [float(spec.minimum)]
    if spec.unit == "trigger" or kind in {"button", "menu"}:
        return [float(spec.maximum)]
    midpoint = spec.minimum + ((spec.maximum - spec.minimum) / 2.0)
    return [float(spec.minimum), float(midpoint), float(spec.maximum)]


def _live_probe_values(spec: ParameterSpec) -> list[float]:
    kind = (spec.ui_control_kind or "").lower()
    if spec.maximum <= spec.minimum:
        return [float(spec.minimum)]
    if spec.unit == "trigger" or kind in {"button", "menu"}:
        return [float(spec.maximum)]
    midpoint = spec.minimum + ((spec.maximum - spec.minimum) / 2.0)
    return [float(midpoint)]


def _live_candidate_specs(profile: PluginProfile) -> list[ParameterSpec]:
    blocked_tokens = {
        "meter",
        "vu",
        "clip",
        "display",
        "label",
        "graph",
        "preset",
        "load",
        "save",
        "import",
        "export",
        "bypass",
    }
    scored: list[tuple[int, ParameterSpec]] = []
    for spec in profile.parameters.values():
        has_live_path = (
            spec.ui_rect is not None
            or spec.ui_slider is not None
            or spec.macro_id is not None
            or spec.cc_number is not None
        )
        if not has_live_path:
            continue
        if spec.ui_rect is not None and spec.ui_rect[0] == 0 and spec.ui_rect[1] == 0:
            continue
        key = _canonical(spec.name)
        score = 0
        if spec.ui_rect is not None:
            score += 80
        if spec.ui_slider is not None:
            score += 30
        kind = (spec.ui_control_kind or "").lower()
        if kind in {"knob", "slider", "continuous"}:
            score += 40
        elif kind in {"button", "toggle"}:
            score += 5
        elif kind in {"display", "graph"}:
            score -= 80
        if spec.maximum <= spec.minimum:
            score -= 200
        if any(token in key for token in blocked_tokens):
            score -= 120
        if score > 0:
            scored.append((score, spec))
    scored.sort(key=lambda item: (-item[0], item[1].name))
    return [spec for _score, spec in scored]


def _escape_js_single(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _activate_logic() -> None:
    try:
        subprocess.run(
            ["osascript", "-e", 'tell application id "com.apple.logic10" to activate'],
            capture_output=True,
            text=True,
            timeout=6,
        )
    except Exception:
        pass


def _is_gui_session_locked() -> bool:
    try:
        result = subprocess.run(
            ["ioreg", "-n", "Root", "-d1"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return False
    blob = (result.stdout or "") + (result.stderr or "")
    return "CGSSessionScreenIsLocked" in blob and "=Yes" in blob


@dataclass
class StressSummary:
    plugins: int = 0
    controls: int = 0
    value_attempts: int = 0
    value_successes: int = 0
    control_successes: int = 0
    control_failures: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugins": self.plugins,
            "controls": self.controls,
            "value_attempts": self.value_attempts,
            "value_successes": self.value_successes,
            "control_successes": self.control_successes,
            "control_failures": self.control_failures,
        }


def _list_logic_window_titles() -> list[str]:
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
    for _ in range(2):
        try:
            raw = run_jxa(script, timeout=4)
            titles = json.loads(raw)
            if isinstance(titles, list):
                return [str(item) for item in titles]
        except Exception:
            pass
        time.sleep(0.15)
    return []


def _close_non_tracks_windows() -> int:
    script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  '0';
}} else {{
  let closed = 0;
  for (const win of process.windows()) {{
    try {{
      const name = String(win.name());
      if (name.includes(' - Tracks')) {{
        continue;
      }}
      let closeButton = null;
      for (const btn of win.buttons()) {{
        try {{
          if (String(btn.description()) === 'close button') {{
            closeButton = btn;
            break;
          }}
        }} catch (e) {{}}
      }}
      if (!closeButton) {{
        const buttons = win.buttons();
        if (buttons.length > 0) {{
          closeButton = buttons[0];
        }}
      }}
      if (closeButton) {{
        try {{
          closeButton.actions.byName('AXPress').perform();
          closed += 1;
          delay(0.15);
        }} catch (e) {{}}
      }}
    }} catch (e) {{}}
  }}
  String(closed);
}}
"""
    try:
        raw = run_jxa(script, timeout=15).strip()
        return int(raw) if raw.isdigit() else 0
    except Exception:
        return 0


def _ensure_tracks_window() -> str:
    _activate_logic()
    script = f"""
try {{
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  'no_process';
}} else {{
  process.frontmost = true;
  let hasTracks = false;
  for (const win of process.windows()) {{
    try {{
      if (String(win.name()).includes(' - Tracks')) {{
        hasTracks = true;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (hasTracks) {{
    'ok';
  }} else {{
    try {{
      se.keystroke('n', {{using: ['command down']}});
      delay(0.8);
      se.keyCode(36);
      delay(0.8);
    }} catch (e) {{}}
    let created = false;
    for (const win of process.windows()) {{
      try {{
        if (String(win.name()).includes(' - Tracks')) {{
          created = true;
          break;
        }}
      }} catch (e) {{}}
    }}
    created ? 'created' : 'no_tracks_window';
  }}
}}
}} catch (e) {{
  JSON.stringify({{
    status: 'exception',
    message: String(e),
    trigger: '',
    inserted_hint: false,
    open_pressed: false,
    slot: [0, 0],
    windows: [],
  }});
}}
"""
    try:
        return run_jxa(script, timeout=20).strip()
    except Exception as exc:
        return f"error:{exc}"


def _auto_open_plugin_window(plugin_name: str) -> str:
    project_root = Path(__file__).resolve().parent
    robust_helper = project_root / "logic_insert_robust.py"
    legacy_helper = project_root / "logic_insert_plugin.py"
    helpers: list[tuple[Path, str]] = []
    if robust_helper.exists():
        helpers.append((robust_helper, "robust"))
    if legacy_helper.exists():
        helpers.append((legacy_helper, "legacy"))
    if not helpers:
        return "error:missing_logic_insert_loader"
    last_result = "unknown"
    for helper, helper_kind in helpers:
        for _attempt in range(3):
            _close_non_tracks_windows()
            _activate_logic()
            try:
                if helper_kind == "robust":
                    cmd = [
                        sys.executable,
                        str(helper),
                        plugin_name,
                        "--slot",
                        "0",
                        "--track-index",
                        "0",
                        "--slot-kind",
                        "audio_fx",
                    ]
                else:
                    cmd = [sys.executable, str(helper), plugin_name, "--slot-index", "0"]
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            except Exception as exc:
                last_result = f"error:{exc}"
                continue
            if helper_kind == "robust":
                stdout = (result.stdout or "").strip()
                try:
                    payload = json.loads(stdout) if stdout else {}
                except Exception:
                    payload = {}
                if isinstance(payload, dict):
                    if payload.get("success"):
                        return "ok:robust"
                    error = str(payload.get("error", "")).strip()
                    last_result = error or "unknown"
                else:
                    stderr = (result.stderr or "").strip()
                    last_result = f"error:{stderr}" if stderr else "unknown"
            else:
                for line in result.stdout.splitlines():
                    line = line.strip()
                    if line.startswith("insert_result="):
                        last_result = line.removeprefix("insert_result=")
                        break
                else:
                    stderr = (result.stderr or "").strip()
                    if stderr:
                        last_result = f"error:{stderr}"
                    else:
                        last_result = "unknown"
            if last_result.startswith("ok"):
                return last_result
            if last_result not in {"missing_target", "menu_not_open", "verification_failed"}:
                break
            time.sleep(1.0)
    return last_result


def _open_current_plugin_window(plugin_name: str | None = None, slot_kind: str = "audio_fx") -> str:
    project_root = Path(__file__).resolve().parent
    robust_helper = project_root / "logic_insert_robust.py"
    legacy_helper = project_root / "logic_insert_plugin.py"
    helpers: list[tuple[Path, str]] = []
    if robust_helper.exists():
        helpers.append((robust_helper, "robust"))
    if legacy_helper.exists():
        helpers.append((legacy_helper, "legacy"))
    if not helpers:
        return "error:missing_logic_insert_loader"
    last_error = "unknown"
    for helper, helper_kind in helpers:
        if helper_kind == "robust":
            cmd = [
                sys.executable,
                str(helper),
                plugin_name or "__OPEN_ONLY__",
                "--open-only",
                "--slot-kind",
                slot_kind,
                "--track-index",
                "0",
                "--slot",
                "0",
            ]
        else:
            cmd = [sys.executable, str(helper), plugin_name or "__OPEN_ONLY__", "--open-only", "--slot-kind", slot_kind]
            if slot_kind == "audio_fx":
                cmd.extend(["--slot-index", "0"])
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except Exception as exc:
            last_error = f"error:{exc}"
            continue
        if helper_kind == "robust":
            stdout = (result.stdout or "").strip()
            try:
                payload = json.loads(stdout) if stdout else {}
            except Exception:
                payload = {}
            if isinstance(payload, dict):
                if payload.get("success") and payload.get("window_opened"):
                    return "ok:robust_open"
                if payload.get("success"):
                    last_error = "window_not_detected"
                else:
                    last_error = str(payload.get("error", "")).strip() or "unknown"
            else:
                stderr = (result.stderr or "").strip()
                last_error = f"error:{stderr}" if stderr else "unknown"
        else:
            for line in result.stdout.splitlines():
                line = line.strip()
                if line.startswith("insert_result="):
                    parsed = line.removeprefix("insert_result=")
                    if parsed.startswith("ok"):
                        return parsed
                    last_error = parsed
                    break
            else:
                stderr = (result.stderr or "").strip()
                last_error = f"error:{stderr}" if stderr else "unknown"
    return last_error


def _profile_window_match(profile_name: str, title: str) -> bool:
    profile_tokens = _tokenize(profile_name)
    title_lower = title.lower()
    if not profile_tokens:
        return False
    score = 0
    for token in profile_tokens:
        if token in title_lower:
            score += 1
    if len(profile_tokens) <= 1:
        return score >= 1
    return score >= 2


def _build_waves_profiles(bridge: LogicBridge) -> list[PluginProfile]:
    waves_keys = _waves_catalog_keys()
    profiles: list[PluginProfile] = []
    seen: set[str] = set()
    for key, profile in bridge.plugin_layer.registry._profiles.items():  # noqa: SLF001
        if key not in waves_keys:
            continue
        if _is_wrapper_or_non_actionable_plugin(profile.name):
            continue
        if key in seen:
            continue
        seen.add(key)
        profiles.append(profile)
    profiles.sort(key=lambda item: _canonical(item.name))
    return profiles


def _append_progress_event(progress_path: Path | None, payload: dict[str, Any]) -> None:
    if progress_path is None:
        return
    assert_safe_output_path(progress_path)
    line = json.dumps(payload, ensure_ascii=True)
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    with progress_path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _load_completed_plugins(progress_path: Path | None) -> set[str]:
    if progress_path is None or not progress_path.exists():
        return set()
    completed: set[str] = set()
    try:
        with progress_path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except Exception:
                    continue
                if not isinstance(payload, dict):
                    continue
                if str(payload.get("status")) != "complete":
                    continue
                plugin = str(payload.get("plugin", "")).strip()
                if plugin:
                    completed.add(plugin)
    except Exception:
        return set()
    return completed


def _filter_profiles(
    profiles: list[PluginProfile],
    plugin_filter: str | None,
    exact_plugin_names: set[str] | None = None,
) -> list[PluginProfile]:
    filtered = profiles
    if exact_plugin_names:
        filtered = [profile for profile in filtered if _canonical(profile.name) in exact_plugin_names]
    if not plugin_filter:
        return filtered
    needle = _canonical(plugin_filter)
    out: list[PluginProfile] = []
    for profile in filtered:
        key = _canonical(profile.name)
        if needle in key:
            out.append(profile)
    return out


def _load_exact_plugin_names(path: Path | None) -> set[str] | None:
    if path is None:
        return None
    raw = path.read_text(encoding="utf-8")
    stripped = raw.strip()
    names: list[str]
    if not stripped:
        return set()
    if path.suffix.lower() == ".json":
        parsed = json.loads(stripped)
        if not isinstance(parsed, list):
            raise ValueError("plugin list json must be an array of names")
        names = [str(item) for item in parsed]
    else:
        names = [line.strip() for line in raw.splitlines() if line.strip()]
    return {_canonical(name) for name in names if name.strip()}


def run_static_stress(profiles: list[PluginProfile]) -> tuple[StressSummary, list[dict[str, Any]]]:
    registry = PluginRegistry()
    for profile in profiles:
        registry.register(profile)
    layer = PluginControlLayer(registry=registry, backend=MemoryPluginBackend(), strict_verify=True)

    summary = StressSummary(plugins=len(profiles))
    failures: list[dict[str, Any]] = []

    for profile in profiles:
        for spec in profile.parameters.values():
            summary.controls += 1
            values = _stress_values(spec)
            control_ok = True
            for value in values:
                summary.value_attempts += 1
                try:
                    layer.set_parameter(
                        track_index=1,
                        plugin_name=profile.name,
                        parameter_name=spec.name,
                        value=value,
                    )
                    summary.value_successes += 1
                except Exception as exc:
                    control_ok = False
                    failures.append(
                        {
                            "plugin": profile.name,
                            "control": spec.name,
                            "value": value,
                            "error": str(exc),
                        }
                    )
            if control_ok:
                summary.control_successes += 1
            else:
                summary.control_failures += 1
    return summary, failures


def run_live_stress(
    bridge: LogicBridge,
    *,
    profiles: list[PluginProfile],
    track_index: int,
    max_plugins: int | None,
    max_controls_per_plugin: int | None,
    auto_open: bool,
    max_auto_open_attempts: int | None,
    allow_window_fallback: bool,
    live_full_sweep_values: bool,
    progress_path: Path | None,
) -> tuple[StressSummary, list[dict[str, Any]], list[str], list[str], list[dict[str, Any]]]:
    summary = StressSummary()
    failures: list[dict[str, Any]] = []
    tested_plugins: list[str] = []
    skipped_plugins: list[str] = []
    open_attempts: list[dict[str, Any]] = []

    target_total = max_plugins if max_plugins is not None else len(profiles)
    for profile in profiles:
        if max_plugins is not None and summary.plugins >= max_plugins:
            break
        print(
            f"[live] plugin probe {summary.plugins + 1}/{target_total}: {profile.name}",
            flush=True,
        )
        titles = _list_logic_window_titles()
        matched = any(_profile_window_match(profile.name, title) for title in titles)
        if not matched:
            matched = _locate_plugin_window_rect(profile.name) is not None
        if (not matched) and auto_open:
            if (
                max_auto_open_attempts is not None
                and len(open_attempts) >= max_auto_open_attempts
            ):
                skipped_plugins.append(profile.name)
                break
            open_result = _auto_open_plugin_window(profile.name)
            open_ok = open_result.startswith("ok")
            open_inserted_hint = "inserted_hint=True" in open_result
            open_pressed = "open_pressed=True" in open_result
            titles = _list_logic_window_titles()
            matched = any(_profile_window_match(profile.name, title) for title in titles)
            if not matched:
                matched = _locate_plugin_window_rect(profile.name) is not None
            if not matched and open_ok and (open_inserted_hint or open_pressed):
                reopen_result = _open_current_plugin_window(profile.name, "audio_fx")
                titles = _list_logic_window_titles()
                matched = any(_profile_window_match(profile.name, title) for title in titles)
                if not matched:
                    matched = _locate_plugin_window_rect(profile.name) is not None
                open_result = f"{open_result};reopen={reopen_result}"
            matched_via_fallback = False
            if not matched:
                floating = [title for title in titles if " - tracks" not in title.lower()]
                if (
                    allow_window_fallback
                    and len(floating) == 1
                    and open_ok
                    and (open_inserted_hint or open_pressed)
                ):
                    matched = True
                    matched_via_fallback = True
            open_attempts.append(
                {
                    "plugin": profile.name,
                    "open_result": open_result,
                    "open_ok": open_ok,
                    "open_inserted_hint": open_inserted_hint,
                    "open_pressed": open_pressed,
                    "matched_after_open": matched,
                    "matched_via_fallback": matched_via_fallback,
                    "floating_window_count": len(
                        [title for title in titles if " - tracks" not in title.lower()]
                    ),
                    "window_titles_after": titles,
                }
            )

        if not matched:
            skipped_plugins.append(profile.name)
            if auto_open and open_attempts:
                last_open = open_attempts[-1]
                open_result = str(last_open.get("open_result") or "")
                if len(open_result) > 180:
                    open_result = open_result[:180] + "..."
                print(
                    f"[live] auto-open miss: plugin={profile.name}; "
                    f"result={open_result}",
                    flush=True,
                )
            print(f"[live] skipped (window not open/matched): {profile.name}", flush=True)
            _append_progress_event(
                progress_path,
                {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "status": "skip",
                    "plugin": profile.name,
                    "track_index": track_index,
                    "open_attempt": open_attempts[-1] if auto_open and open_attempts else None,
                },
            )
            continue

        if auto_open:
            reopen_result = ""
            titles: list[str] = []
            matched = False
            for _attempt in range(3):
                reopen_result = _open_current_plugin_window(profile.name, "audio_fx")
                time.sleep(1.0)
                titles = _list_logic_window_titles()
                matched = any(_profile_window_match(profile.name, title) for title in titles)
                if not matched:
                    matched = _locate_plugin_window_rect(profile.name) is not None
                if matched:
                    break
            if not matched and not reopen_result.startswith("ok"):
                skipped_plugins.append(profile.name)
                print(
                    f"[live] reopen miss before control loop: plugin={profile.name}; "
                    f"result={reopen_result}",
                    flush=True,
                )
                _append_progress_event(
                    progress_path,
                    {
                        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                        "status": "skip",
                        "plugin": profile.name,
                        "track_index": track_index,
                        "open_attempt": {
                            "plugin": profile.name,
                            "open_result": reopen_result,
                            "matched_after_reopen": matched,
                            "window_titles_after": titles,
                        },
                    },
                )
                continue
            if not matched and reopen_result.startswith("ok"):
                print(
                    f"[live] reopen not yet matched; proceeding with live control loop: "
                    f"plugin={profile.name}; result={reopen_result}",
                    flush=True,
                )

        summary.plugins += 1
        tested_plugins.append(profile.name)
        control_count = 0
        plugin_control_successes = 0
        plugin_control_failures = 0
        candidate_specs = _live_candidate_specs(profile)
        for spec in candidate_specs:
            if max_controls_per_plugin is not None and control_count >= max_controls_per_plugin:
                break
            control_count += 1
            summary.controls += 1
            values = _stress_values(spec)
            if not live_full_sweep_values:
                values = _live_probe_values(spec)
            control_ok = True

            for value in values:
                summary.value_attempts += 1
                try:
                    bridge.plugin_layer.set_parameter(
                        track_index=track_index,
                        plugin_name=profile.name,
                        parameter_name=spec.name,
                        value=value,
                    )
                    summary.value_successes += 1
                except Exception as exc:
                    control_ok = False
                    failures.append(
                        {
                            "plugin": profile.name,
                            "control": spec.name,
                            "value": value,
                            "error": str(exc),
                        }
                    )
                    break
            if control_ok:
                summary.control_successes += 1
                plugin_control_successes += 1
            else:
                summary.control_failures += 1
                plugin_control_failures += 1
        if auto_open:
            _close_non_tracks_windows()
        print(
            f"[live] complete: {profile.name}; controls={control_count}; "
            f"ok={summary.control_successes}; fail={summary.control_failures}",
            flush=True,
        )
        _append_progress_event(
            progress_path,
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "status": "complete",
                "plugin": profile.name,
                "track_index": track_index,
                "controls": control_count,
                "plugin_control_successes": plugin_control_successes,
                "plugin_control_failures": plugin_control_failures,
                "control_successes": summary.control_successes,
                "control_failures": summary.control_failures,
            },
        )

    return summary, failures, tested_plugins, skipped_plugins, open_attempts


def _print_summary(label: str, summary: StressSummary) -> None:
    print(label)
    for key, value in summary.to_dict().items():
        print(f"- {key}: {value}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stress Waves plugin control mappings and live UI automation."
    )
    parser.add_argument("--track-index", type=int, default=1)
    parser.add_argument("--plugin", type=str, default=None)
    parser.add_argument(
        "--plugin-list-file",
        type=Path,
        default=None,
        help="Exact plugin names to include, one per line or a JSON array.",
    )
    parser.add_argument("--skip-live", action="store_true")
    parser.add_argument("--skip-static", action="store_true")
    parser.add_argument("--max-plugins", type=int, default=None)
    parser.add_argument("--max-controls-per-plugin", type=int, default=None)
    parser.add_argument("--auto-open", action="store_true")
    parser.add_argument("--max-auto-open-attempts", type=int, default=25)
    parser.add_argument("--allow-window-fallback", action="store_true")
    parser.add_argument(
        "--progress-jsonl",
        type=Path,
        default=None,
        help="Append plugin-level progress events to this JSONL file.",
    )
    parser.add_argument(
        "--resume-completed-from",
        type=Path,
        default=None,
        help="Skip plugins already marked complete in a prior progress JSONL file.",
    )
    parser.add_argument(
        "--live-full-sweep-values",
        action="store_true",
        help="Use min/mid/max values per live control (slower).",
    )
    args = parser.parse_args()

    started = time.time()
    bridge = LogicBridge(strict_verify=False)
    profiles = _build_waves_profiles(bridge)
    exact_plugin_names = _load_exact_plugin_names(args.plugin_list_file)
    profiles = _filter_profiles(profiles, args.plugin, exact_plugin_names)
    completed_plugins = _load_completed_plugins(args.resume_completed_from)
    if completed_plugins:
        profiles = [profile for profile in profiles if profile.name not in completed_plugins]
        print(
            f"Resume filter from '{args.resume_completed_from}' removed={len(completed_plugins)} "
            f"remaining={len(profiles)}"
        )
    if args.plugin:
        print(f"Plugin filter='{args.plugin}' matched={len(profiles)}")
    if args.plugin_list_file is not None:
        print(f"Plugin list file='{args.plugin_list_file}' matched={len(profiles)}")

    static_summary = StressSummary(plugins=len(profiles))
    static_failures: list[dict[str, Any]] = []
    if not args.skip_static:
        static_summary, static_failures = run_static_stress(profiles)
        _print_summary("Static Waves Stress", static_summary)
        print(f"- failures: {len(static_failures)}")
    else:
        print("Static Waves Stress skipped (--skip-static).")

    live_summary = StressSummary()
    live_failures: list[dict[str, Any]] = []
    tested_plugins: list[str] = []
    skipped_plugins: list[str] = []
    open_attempts: list[dict[str, Any]] = []
    if not args.skip_live:
        if _is_gui_session_locked():
            print("Live precheck gui_session=locked")
            live_failures.append({"error": "GUI session is locked"})
        else:
            tracks_status = _ensure_tracks_window()
            print(f"Live precheck tracks_window={tracks_status}")
            (
                live_summary,
                live_failures,
                tested_plugins,
                skipped_plugins,
                open_attempts,
            ) = run_live_stress(
                bridge,
                profiles=profiles,
                track_index=args.track_index,
                max_plugins=args.max_plugins,
                max_controls_per_plugin=args.max_controls_per_plugin,
                auto_open=args.auto_open,
                max_auto_open_attempts=args.max_auto_open_attempts if args.auto_open else None,
                allow_window_fallback=args.allow_window_fallback,
                live_full_sweep_values=args.live_full_sweep_values,
                progress_path=args.progress_jsonl,
            )
            _print_summary("Live Waves Stress (Open Plugin Windows)", live_summary)
            print(f"- failures: {len(live_failures)}")
            print(f"- tested_plugins: {len(tested_plugins)}")
            print(f"- skipped_plugins_not_open: {len(skipped_plugins)}")
            if args.auto_open:
                print(f"- open_attempts: {len(open_attempts)}")
    else:
        print("Live Waves Stress skipped (--skip-live).")

    ended = time.time()
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(ended - started, 3),
        "track_index": args.track_index,
        "static_summary": static_summary.to_dict(),
        "static_failures": static_failures[:1000],
        "live_summary": live_summary.to_dict(),
        "live_failures": live_failures[:1000],
        "live_tested_plugins": tested_plugins,
        "live_skipped_plugins_not_open": skipped_plugins,
        "auto_open_enabled": bool(args.auto_open),
        "max_auto_open_attempts": args.max_auto_open_attempts,
        "allow_window_fallback": bool(args.allow_window_fallback),
        "live_open_attempts": open_attempts[:1000],
    }
    out_path = assert_safe_output_path(
        Path("runtime")
        / "waves"
        / f"stress_report_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Stress report written: {out_path.resolve()}")


if __name__ == "__main__":
    main()
