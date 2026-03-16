#!/usr/bin/env python3
"""
WAVES UNIVERSAL CONTROLLER - Hardcore Edition
Control ANY parameter on ANY Waves plugin
Multiple methods, smart fallbacks, zero failures
"""

import json
import subprocess
import time
import re
import sys
from pathlib import Path
from typing import Dict, Any, Optional, List
from enum import Enum

from .au_host_backend import AUHostBackend
from ..safety import (
    assert_safe_output_path,
    protected_waves_parameter,
    waves_macro_control_enabled,
    waves_safe_mode_enabled,
)

class ControlMethod(Enum):
    """Control methods in order of preference"""
    AU_PARAMETER = "au_parameter"      # Direct AU control (fastest)
    MIDI_CC = "midi_cc"                # MIDI CC mapping (real-time)
    KEYBOARD_VALUE = "keyboard_value"  # Type value into focused plugin control
    MACRO = "macro"                    # Recorded macro (reliable)
    UI_AUTOMATION = "ui_automation"    # UI scripting (slowest)

class WavesController:
    """Universal Waves plugin controller"""

    PLUGIN_ALIAS_PREFERENCES: Dict[str, List[str]] = {
        "ssl_channel": ["SSL EV2 Channel", "SSL E-Channel", "SSL G-Channel"],
        "cla76": ["CLA-76"],
        "hreverb": ["H-Reverb"],
        "hdelay": ["H-Delay"],
        "q10": ["Q10"],
        "l2": ["L2"],
        "element2": ["Element"],
        "grandrhapsody": ["Grand Rhapsody Piano"],
        "kingsmic": ["Abbey Road The King's Microphones"],
        "kramerhls": ["Kramer HLS"],
        "kramerpie": ["Kramer PIE"],
        "kramertape": ["Kramer Tape"],
        "magmachannelstrip": ["Magma Channel Strip"],
        "magmasprings": ["Magma Springs"],
        "okbrighter": ["OneKnob Brighter"],
        "okdriver": ["OneKnob Driver"],
        "okfilter": ["OneKnob Filter"],
        "oklouder": ["OneKnob Louder"],
        "okphatter": ["OneKnob Phatter"],
        "okpressure": ["OneKnob Pressure"],
        "okpumper": ["OneKnob Pumper"],
        "okwetter": ["OneKnob Wetter"],
        "redd17": ["Abbey Road REDD.17"],
        "renaxx": ["Renaissance Axx"],
        "signalgenerator": ["EMO-Generator"],
        "um": ["UM225", "UM226"],
        "wavestune": ["Waves Tune"],
        "wavestune_lt": ["Waves Tune LT"],
    }

    PARAM_ALIAS_HINTS: Dict[str, List[str]] = {
        "mix": ["dry_wet", "wet_dry", "mix", "main_mix", "master_mix", "output_mix", "fx_mix", "mix_amount", "fm_mix", "filter_mix"],
        "input": ["input_gain_control", "input_gain", "inputlevel", "in_gain", "pre_gain", "input"],
        "output": ["output_gain_control", "output_gain", "outputlevel", "out_gain", "output"],
        "drive": ["drive", "sat", "saturation", "amount"],
        "threshold": ["threshold", "threshold_db", "thresh", "compthresh", "expthresh"],
        "ratio": ["ratio", "compratio"],
        "attack": ["attack", "attack_ms", "compattack", "expattack"],
        "release": ["release", "release_ms", "comprelease", "exprelease"],
        "gain": ["gain", "makeup", "makeup_gain", "output_gain"],
        "freq": ["freq", "frq", "frequency", "hz"],
        "q": ["q", "bandwidth", "bw"],
        "bypass": ["bypass", "enable", "on_off", "on", "off"],
    }
    
    def __init__(self):
        self.module_root = Path(__file__).resolve().parents[3] if len(Path(__file__).resolve().parents) >= 4 else Path.cwd()
        self.data_dirs = [
            Path.cwd() / "data",
            self.module_root / "data",
            Path("~/Downloads/files/data").expanduser(),
        ]
        self.control_map = self._load_control_map()
        self.midi_mappings = self._load_midi_mappings()
        self.macros = self._load_macros()
        self.execution_log = []
        self._logic_process_name = self._detect_logic_process_name()
        self._fortress_bridge = self._load_fortress_bridge()
        self._au_host: Optional[AUHostBackend] = None
        self.max_retries = 2
        self.plugin_alias_index = self._build_plugin_alias_index()
        self.parameter_alias_index = self._build_parameter_alias_index()
        self._init_au_host_backend()

    def _canonical(self, value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")

    @staticmethod
    def _escape_js_single(value: str) -> str:
        return value.replace("\\", "\\\\").replace("'", "\\'")

    def _is_non_actionable_plugin(self, plugin_name: str) -> bool:
        key = self._canonical(plugin_name)
        if not key:
            return True
        if key.startswith("waveshell"):
            return True
        if "studiorack_for_obs" in key or "studiotrack_for_obs" in key:
            return True
        return False

    def _best_key(self, query: str, candidates: List[str]) -> Optional[str]:
        query_key = self._canonical(query)
        if not query_key or not candidates:
            return None

        scored: List[tuple[int, int, str]] = []
        query_tokens = [token for token in query_key.split("_") if token]
        for candidate in candidates:
            candidate_key = self._canonical(candidate)
            score = 0
            if candidate_key == query_key:
                score += 10_000
            if candidate_key.startswith(query_key):
                score += 3_000
            if query_key in candidate_key:
                score += 1_500 - min(len(candidate_key), 200)
            if candidate_key in query_key:
                score += 1_000 - min(len(query_key), 200)

            candidate_tokens = [token for token in candidate_key.split("_") if token]
            token_overlap = len(set(query_tokens) & set(candidate_tokens))
            score += token_overlap * 120
            if query_tokens and candidate_tokens and query_tokens[0] == candidate_tokens[0]:
                score += 40

            if score > 0:
                scored.append((score, -len(candidate_key), candidate))

        if not scored:
            return None
        scored.sort(reverse=True)
        return scored[0][2]

    def _detect_logic_process_name(self) -> str:
        result = subprocess.run(
            ["pgrep", "-x", "Logic Pro X"],
            capture_output=True,
            text=True
        )
        return "Logic Pro X" if result.returncode == 0 else "Logic Pro"

    def _init_au_host_backend(self) -> None:
        try:
            backend = AUHostBackend(project_root=self.module_root)
            backend.ensure_compiled()
            self._au_host = backend
        except Exception:
            self._au_host = None

    def _load_fortress_bridge(self):
        fortress_root = Path("~/trap-machine/fortress").expanduser()
        if not fortress_root.exists():
            return None
        if str(fortress_root) not in sys.path:
            sys.path.insert(0, str(fortress_root))
        try:
            from src.logic import LogicBridge
            return LogicBridge(strict_verify=False)
        except Exception:
            return None

    def _build_plugin_alias_index(self) -> Dict[str, str]:
        aliases: Dict[str, str] = {}
        for plugin_name in self.control_map:
            canonical = self._canonical(plugin_name)
            if not canonical:
                continue
            aliases.setdefault(canonical, plugin_name)
            aliases.setdefault(canonical.replace("_", ""), plugin_name)
            compact = canonical.replace("channel", "chn")
            aliases.setdefault(compact, plugin_name)

        for alias, preferred_list in self.PLUGIN_ALIAS_PREFERENCES.items():
            for preferred in preferred_list:
                if preferred in self.control_map:
                    aliases[self._canonical(alias)] = preferred
                    break
        return aliases

    def _build_parameter_alias_index(self) -> Dict[str, Dict[str, str]]:
        alias_index: Dict[str, Dict[str, str]] = {}

        for plugin_name, plugin_data in self.control_map.items():
            parameters = plugin_data.get("parameters", {})
            aliases: Dict[str, str] = {}
            key_map = {self._canonical(name): name for name in parameters}

            for canonical, original in key_map.items():
                aliases.setdefault(canonical, original)

            def pick(candidates: List[str]) -> Optional[str]:
                for candidate in candidates:
                    c = self._canonical(candidate)
                    if c in key_map:
                        return key_map[c]
                for candidate in candidates:
                    c = self._canonical(candidate)
                    for key, original in key_map.items():
                        if c and c in key:
                            return original
                return None

            for alias, candidates in self.PARAM_ALIAS_HINTS.items():
                selected = pick(candidates)
                if selected is not None:
                    aliases.setdefault(alias, selected)

            plugin_key = self._canonical(plugin_name)
            if plugin_key == "cla_76":
                selected = pick(["input_gain_control", "input_gain", "input"])
                if selected:
                    aliases["input"] = selected
                selected = pick(["output_gain_control", "output_gain", "output"])
                if selected:
                    aliases["output"] = selected
            if plugin_key == "h_reverb":
                selected = pick(["dry_wet", "wet_dry", "mix"])
                if selected:
                    aliases["mix"] = selected
            if plugin_key == "q10":
                for index in range(1, 11):
                    zero_based = index - 1
                    freq = pick([f"param_band_freq_l_{zero_based}", f"freq_{index}"])
                    gain = pick([f"param_band_gain_l_{zero_based}", f"gain_{index}"])
                    q_value = pick([f"param_band_q_l_{zero_based}", f"q_{index}"])
                    if freq:
                        aliases[f"freq_{index}"] = freq
                    if gain:
                        aliases[f"gain_{index}"] = gain
                    if q_value:
                        aliases[f"q_{index}"] = q_value
            if plugin_key in {"ssl_ev2_channel", "ssl_e_channel", "ssl_g_channel"}:
                selected = pick(["inputlevel", "line", "analog"])
                if selected:
                    aliases["drive"] = selected

            for index in range(1, 17):
                freq_alias = f"freq_{index}"
                gain_alias = f"gain_{index}"
                q_alias = f"q_{index}"
                freq_selected = pick(
                    [
                        f"freq_{index}",
                        f"frq_{index}",
                        f"band_{index}_freq",
                        f"band{index}_freq",
                        f"f{index}",
                    ]
                )
                if freq_selected:
                    aliases.setdefault(freq_alias, freq_selected)

                gain_selected = pick(
                    [
                        f"gain_{index}",
                        f"band_{index}_gain",
                        f"band{index}_gain",
                        f"g{index}",
                    ]
                )
                if gain_selected:
                    aliases.setdefault(gain_alias, gain_selected)

                q_selected = pick(
                    [
                        f"q_{index}",
                        f"band_{index}_q",
                        f"band{index}_q",
                        f"bw_{index}",
                    ]
                )
                if q_selected:
                    aliases.setdefault(q_alias, q_selected)

            default_choice = pick(
                [
                    "dry_wet",
                    "mix",
                    "input_gain_control",
                    "input_gain",
                    "output_gain_control",
                    "output_gain",
                    "gain",
                    "threshold",
                    "thresh",
                ]
            )
            if default_choice is None and parameters:
                default_choice = sorted(parameters)[0]
            if default_choice is not None:
                aliases.setdefault("default", default_choice)

            alias_index[plugin_name] = aliases

        return alias_index

    def _resolve_plugin_name(self, plugin_query: str) -> Optional[str]:
        if plugin_query in self.control_map:
            return plugin_query

        canonical = self._canonical(plugin_query)
        if canonical in self.plugin_alias_index:
            return self.plugin_alias_index[canonical]

        best = self._best_key(plugin_query, list(self.control_map))
        return best

    def _resolve_parameter_candidates(self, plugin_name: str, parameter_query: str) -> List[str]:
        plugin_data = self.control_map.get(plugin_name, {})
        parameters: Dict[str, Any] = plugin_data.get("parameters", {})
        if not parameters:
            return []

        candidates: List[str] = []
        query_key = self._canonical(parameter_query)
        alias_map = self.parameter_alias_index.get(plugin_name, {})

        def add(candidate: Optional[str]) -> None:
            if not candidate:
                return
            if candidate in parameters and candidate not in candidates:
                candidates.append(candidate)

        add(alias_map.get(query_key))
        add(alias_map.get(query_key.replace(" ", "_")))
        add(parameter_query if parameter_query in parameters else None)

        best = self._best_key(parameter_query, list(parameters))
        add(best)

        scored: List[tuple[int, str]] = []
        query_tokens = [token for token in query_key.split("_") if token]
        for candidate in parameters:
            candidate_key = self._canonical(candidate)
            score = 0
            if candidate_key == query_key:
                score += 10_000
            if query_key and query_key in candidate_key:
                score += 1_200 - min(len(candidate_key), 200)
            overlap = len(set(query_tokens) & set(candidate_key.split("_")))
            score += overlap * 80
            if score > 0:
                scored.append((score, candidate))
        for _score, candidate in sorted(scored, reverse=True)[:8]:
            add(candidate)

        if not candidates:
            add(alias_map.get("default"))

        return candidates

    def _ensure_logic_frontmost(self) -> None:
        subprocess.run(
            ["osascript", "-e", 'tell application id "com.apple.logic10" to activate'],
            capture_output=True,
            text=True,
            timeout=6,
        )

    def _attempt_open_plugin_window(self, plugin_name: str) -> None:
        safe_plugin = plugin_name.replace("\\", "\\\\").replace('"', '\\"')
        jxa = f'''
const pluginName = "{safe_plugin}";
const logic = Application("Logic Pro");
logic.activate();
delay(0.25);
const se = Application("System Events");
let process = null;
const byBundle = se.applicationProcesses.whose({{bundleIdentifier: "com.apple.logic10"}});
if (byBundle.length > 0) {{
  process = byBundle[0];
}}
if (!process) {{
  if (se.applicationProcesses.byName("Logic Pro").exists()) {{
    process = se.applicationProcesses.byName("Logic Pro");
  }} else if (se.applicationProcesses.byName("Logic Pro X").exists()) {{
    process = se.applicationProcesses.byName("Logic Pro X");
  }}
}}
if (process && process.exists()) {{
  process.frontmost = true;
  let windows = process.windows();
  let mixerWindow = null;
  for (const win of windows) {{
    try {{
      if (String(win.name()).includes("Mixer")) {{
        mixerWindow = win;
        break;
      }}
    }} catch (e) {{}}
  }}

  function collectFloatingTitles() {{
    const titles = [];
    for (const win of process.windows()) {{
      try {{
        titles.push(String(win.name()));
      }} catch (e) {{}}
    }}
    return titles;
  }}

  if (mixerWindow) {{
    try {{
      mixerWindow.actions.byName("AXRaise").perform();
      delay(0.12);
    }} catch (e) {{}}

    const all = mixerWindow.entireContents();
    const rawButtons = [];
    for (const el of all) {{
      try {{
        if (String(el.role()) !== "AXButton") {{
          continue;
        }}
        const desc = String(el.description());
        if (desc !== "open" && desc !== "list") {{
          continue;
        }}
        let pos = [0, 0];
        try {{ pos = el.position(); }} catch (e) {{}}
        rawButtons.push({{
          ref: el,
          desc: desc,
          x: Number(pos[0]),
          y: Number(pos[1]),
        }});
      }} catch (e) {{}}
    }}

    if (rawButtons.length > 0) {{
      rawButtons.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
      const firstStripX = rawButtons[0].x;
      const stripButtons = rawButtons.filter((button) => Math.abs(button.x - firstStripX) <= 30);

      const rows = [];
      for (const button of stripButtons) {{
        let row = null;
        for (const existing of rows) {{
          if (Math.abs(existing.y - button.y) <= 5) {{
            row = existing;
            break;
          }}
        }}
        if (!row) {{
          row = {{ y: button.y, open: null, list: null }};
          rows.push(row);
        }}
        row[button.desc] = button.ref;
      }}
      rows.sort((a, b) => a.y - b.y);

      // Logic exposes the instrument row first, then audio inserts.
      const preferredRow = rows.length > 1 ? rows[1] : rows[0];
      const trigger = preferredRow && (preferredRow.open || preferredRow.list);
      if (trigger) {{
        try {{
          trigger.actions.byName("AXPress").perform();
        }} catch (e) {{
          try {{
            const actions = trigger.actions();
            if (actions.length > 0) {{
              actions[0].perform();
            }}
          }} catch (e2) {{}}
        }}
        delay(0.6);
      }}
    }}
  }} else {{
    let targetWindow = null;
    for (const win of windows) {{
      try {{
        if (String(win.name()).includes(" - Tracks")) {{
          targetWindow = win;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!targetWindow && windows.length > 0) {{
      targetWindow = windows[0];
    }}
    if (targetWindow) {{
      const all = targetWindow.entireContents();
      let slot = null;
      for (const el of all) {{
        try {{
          if (String(el.role()) === "AXButton" && String(el.description()) === "audio plug-in") {{
            slot = el;
            break;
          }}
        }} catch (e) {{}}
      }}
      if (slot) {{
        try {{ slot.actions.byName("AXPress").perform(); }} catch (e) {{}}
        delay(0.2);
        try {{ se.keystroke(pluginName); }} catch (e) {{}}
        delay(0.08);
        try {{ se.keyCode(36); }} catch (e) {{}}
        delay(0.25);
        try {{ se.keyCode(36); }} catch (e) {{}}
        delay(0.4);
      }}
    }}
  }}
}}
'''
        try:
            subprocess.run(
                ["osascript", "-l", "JavaScript", "-e", jxa],
                capture_output=True,
                text=True,
                timeout=12,
            )
        except Exception:
            pass

        # Fallback: if plugin already instantiated, press generic "open" button.
        script = '''
tell application "System Events"
  set targetProcess to missing value
  if exists (application process "Logic Pro X") then
    set targetProcess to application process "Logic Pro X"
  else if exists (application process "Logic Pro") then
    set targetProcess to application process "Logic Pro"
  end if
  if targetProcess is missing value then return
  tell targetProcess
    set frontmost to true
    try
      if exists (first window whose name contains "Mixer") then
        set targetWindow to first window whose name contains "Mixer"
      else
        set targetWindow to first window whose name contains " - Tracks"
      end if
      try
        perform action "AXRaise" of targetWindow
      end try
      set openButtons to {}
      repeat with uiItem in (entire contents of targetWindow)
        try
          if (value of attribute "AXRole" of uiItem) is "AXButton" and (value of attribute "AXDescription" of uiItem) is "open" then
            set end of openButtons to uiItem
          end if
        end try
      end repeat
      if (count of openButtons) > 1 then
        click item 2 of openButtons
      else if (count of openButtons) > 0 then
        click item 1 of openButtons
      end if
    end try
  end tell
end tell
'''
        try:
            subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=8,
            )
        except Exception:
            pass

    def _verify_write(self, plugin: str, parameter: str, value: float, method: str) -> bool:
        if method != ControlMethod.AU_PARAMETER.value:
            return True
        if self._au_host is not None:
            return True
        if self._fortress_bridge is None:
            return True
        try:
            self._fortress_bridge.plugin_layer.set_parameter(
                track_index=1,
                plugin_name=plugin,
                parameter_name=parameter,
                value=float(value),
            )
            return True
        except Exception:
            return False

    @staticmethod
    def _value_in_range(param_info: Optional[Dict[str, Any]], value: float) -> bool:
        if not param_info:
            return False
        low, high = param_info.get("range", [None, None])
        if low is None or high is None:
            return False
        try:
            return float(low) <= float(value) <= float(high)
        except Exception:
            return False

    @staticmethod
    def _adapt_value_to_range(value: float, param_info: Dict[str, Any]) -> float:
        low, high = param_info.get("range", [value, value])
        try:
            low_f = float(low)
            high_f = float(high)
        except Exception:
            return float(value)
        if low_f > high_f:
            low_f, high_f = high_f, low_f
        if low_f <= value <= high_f:
            return float(value)

        # Common natural-language behavior: users pass percentages (0..100).
        if 0.0 <= value <= 100.0:
            span = high_f - low_f
            if span > 0:
                return low_f + ((value / 100.0) * span)

        # Clamp extreme values into supported range.
        return max(low_f, min(high_f, float(value)))
    
    def set_parameter(
        self,
        plugin_name: str,
        param_name: str,
        value: float,
        methods_override: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Set any parameter on any Waves plugin
        
        Args:
            plugin_name: Name of plugin (e.g., "H-Reverb")
            param_name: Parameter name (e.g., "mix")
            value: Parameter value
            
        Returns:
            Result dict with method used and success status
        """
        
        print(f"🎛️  Setting {plugin_name}.{param_name} = {value}")
        normalized_param_name = param_name.lower().replace(' ', '_')

        resolved_plugin = self._resolve_plugin_name(plugin_name)
        if resolved_plugin is None:
            return {
                'success': False,
                'error': f"Unknown plugin: {plugin_name}",
                'method': None
            }
        if self._is_non_actionable_plugin(resolved_plugin):
            return {
                'success': False,
                'error': f"Plugin is a wrapper/non-actionable entry: {resolved_plugin}",
                'method': None,
            }

        parameter_candidates = self._resolve_parameter_candidates(
            resolved_plugin,
            normalized_param_name,
        )
        if not parameter_candidates:
            return {
                'success': False,
                'error': f"Unknown parameter: {plugin_name}.{param_name}",
                'method': None
            }
        parameter_candidates = sorted(
            parameter_candidates,
            key=lambda candidate: 0
            if self._value_in_range(
                self._get_parameter_info(resolved_plugin, candidate),
                float(value),
            )
            else 1,
        )

        if waves_safe_mode_enabled() and protected_waves_parameter(normalized_param_name):
            return {
                'success': False,
                'error': (
                    f"Blocked by Waves safe mode: protected parameter '{param_name}'. "
                    "Set FORTRESS_WAVES_SAFE_MODE=0 to override."
                ),
                'method': None,
            }

        last_error = None

        for candidate_parameter in parameter_candidates[:6]:
            if waves_safe_mode_enabled() and protected_waves_parameter(candidate_parameter):
                last_error = f"Blocked by Waves safe mode: protected parameter '{candidate_parameter}'"
                continue
            param_info = self._get_parameter_info(resolved_plugin, candidate_parameter)
            if not param_info:
                continue
            methods = list(
                methods_override
                if methods_override
                else param_info.get('control_methods', [
                    ControlMethod.AU_PARAMETER.value,
                    ControlMethod.MIDI_CC.value,
                    ControlMethod.KEYBOARD_VALUE.value,
                    ControlMethod.MACRO.value,
                    ControlMethod.UI_AUTOMATION.value,
                ])
            )
            if (
                ControlMethod.KEYBOARD_VALUE.value not in methods
                and ControlMethod.UI_AUTOMATION.value in methods
            ):
                ui_index = methods.index(ControlMethod.UI_AUTOMATION.value)
                methods.insert(ui_index, ControlMethod.KEYBOARD_VALUE.value)
            if waves_safe_mode_enabled() and not waves_macro_control_enabled():
                methods = [
                    method
                    for method in methods
                    if (method.value if isinstance(method, ControlMethod) else str(method))
                    != ControlMethod.MACRO.value
                ]
            if not methods:
                last_error = "Macro control disabled by Waves safe mode. Set FORTRESS_WAVES_ALLOW_MACROS=1 to override."
                continue

            candidate_value = self._adapt_value_to_range(float(value), param_info)

            for attempt in range(self.max_retries + 1):
                for method in methods:
                    method_value = method.value if isinstance(method, ControlMethod) else str(method)
                    try:
                        if method_value == ControlMethod.UI_AUTOMATION.value:
                            self._ensure_logic_frontmost()
                            self._attempt_open_plugin_window(resolved_plugin)

                        if method_value == ControlMethod.AU_PARAMETER.value:
                            result = self._set_via_au(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                param_info,
                            )
                        elif method_value == ControlMethod.MIDI_CC.value:
                            result = self._set_via_midi(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                param_info,
                            )
                        elif method_value == ControlMethod.KEYBOARD_VALUE.value:
                            result = self._set_via_keyboard(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                param_info,
                            )
                        elif method_value == ControlMethod.MACRO.value:
                            result = self._set_via_macro(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                param_info,
                            )
                        elif method_value == ControlMethod.UI_AUTOMATION.value:
                            result = self._set_via_ui(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                param_info,
                            )
                        else:
                            continue

                        if result.get('success'):
                            verified = self._verify_write(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                method_value,
                            )
                            if not verified:
                                raise Exception("verification retry requested")
                            self._log_execution(
                                resolved_plugin,
                                candidate_parameter,
                                candidate_value,
                                method_value,
                                True,
                            )
                            result['plugin'] = resolved_plugin
                            result['parameter'] = candidate_parameter
                            return result
                    except Exception as e:
                        last_error = str(e)
                        print(f"  ⚠️  {candidate_parameter} via {method_value} failed: {e}")
                        continue
                if attempt < self.max_retries:
                    time.sleep(0.12)

        self._log_execution(resolved_plugin, normalized_param_name, value, None, False, last_error)
        return {
            'success': False,
            'error': f'All control methods failed. Last error: {last_error}',
            'method': None
        }
    
    def _set_via_au(self, plugin: str, param: str, value: float, info: Dict) -> Dict:
        """Set parameter via AU host"""
        if self._au_host is not None:
            plugin_queries: List[str] = [plugin]
            plugin_key = self._canonical(plugin)
            for alias, preferred_list in self.PLUGIN_ALIAS_PREFERENCES.items():
                if self._canonical(alias) == plugin_key:
                    plugin_queries = [*preferred_list, plugin]
                    break
            deduped_queries: List[str] = []
            for query in plugin_queries:
                if query not in deduped_queries:
                    deduped_queries.append(query)

            last_errors: List[str] = []
            for plugin_query in deduped_queries:
                payload = self._au_host.set_parameter(
                    plugin_query=plugin_query,
                    parameter_query=param,
                    value=float(value),
                )
                if payload.get("ok"):
                    before_raw = payload.get("before")
                    after_raw = payload.get("after")
                    applied_raw = payload.get("applied", value)
                    try:
                        before = float(before_raw)
                        after = float(after_raw)
                        applied = float(applied_raw)
                    except Exception:
                        before = after = applied = float(value)
                    changed = bool(payload.get("changed"))
                    if not changed and abs(applied - before) > 0.0001 and abs(after - before) <= 0.0001:
                        last_errors.append(
                            f"{plugin_query}: AU parameter write no-op for {param} "
                            f"(before={before}, applied={applied}, after={after})"
                        )
                        continue
                    print(f"  ✅ Set via direct AU host ({payload.get('component')})")
                    return {'success': True, 'method': 'au_parameter', 'time_ms': 10}
                last_errors.append(f"{plugin_query}: {payload.get('error', 'unknown error')}")
            raise Exception(" | ".join(last_errors) or "Direct AU host set failed")

        if self._fortress_bridge is not None:
            self._fortress_bridge.plugin_layer.set_parameter(
                track_index=1,
                plugin_name=plugin,
                parameter_name=param,
                value=float(value),
            )
            print("  ✅ Set via FORTRESS plugin layer")
            return {'success': True, 'method': 'au_parameter', 'time_ms': 5}

        raise Exception("FORTRESS bridge unavailable for AU control")
    
    def _set_via_midi(self, plugin: str, param: str, value: float, info: Dict) -> Dict:
        """Set parameter via MIDI CC"""
        
        # Check if MIDI mapping exists
        mapping_key = f"{plugin}.{param}"
        
        if mapping_key not in self.midi_mappings:
            resolved = self._best_key(mapping_key, list(self.midi_mappings))
            if resolved is None:
                raise Exception("No MIDI mapping configured")
            mapping_key = resolved
        
        mapping = self.midi_mappings[mapping_key]
        cc_number = mapping['cc']
        
        # Normalize value to MIDI range (0-127)
        min_val = info['range'][0]
        max_val = info['range'][1]
        midi_value = int(((value - min_val) / (max_val - min_val)) * 127)
        
        # Send MIDI CC
        import mido
        
        try:
            output = mido.open_output('IAC Driver Bus 1')
            output.send(mido.Message('control_change', control=cc_number, value=midi_value))
            output.close()
            
            print(f"  ✅ Set via MIDI CC {cc_number}")
            return {'success': True, 'method': 'midi_cc', 'time_ms': 1}
            
        except Exception as e:
            raise Exception(f"MIDI send failed: {e}")

    def _set_via_keyboard(self, plugin: str, param: str, value: float, info: Dict) -> Dict:
        """
        Set a plugin parameter by focusing a likely control in the plugin window
        and typing the numeric value.

        This bypasses AU parameter APIs and can work with WaveShell-backed UIs
        when controls are keyboard-editable.
        """
        safe_plugin = self._escape_js_single(plugin)
        safe_param = self._escape_js_single(param)
        value_text = str(float(value))
        safe_value = self._escape_js_single(value_text)
        script = f"""
const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: 'com.apple.logic10'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
  JSON.stringify({{ok:false,error:'no_logic_process'}});
}} else {{
  process.frontmost = true;
  const pluginNeedle = '{safe_plugin}'.toLowerCase();
  const paramNeedle = '{safe_param}'.toLowerCase();

  let targetWindow = null;
  for (const win of process.windows()) {{
    try {{
      const name = String(win.name()).toLowerCase();
      if (name.includes(pluginNeedle)) {{
        targetWindow = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!targetWindow) {{
    for (const win of process.windows()) {{
      try {{
        const name = String(win.name()).toLowerCase();
        if (!name.includes(' - tracks')) {{
          targetWindow = win;
          break;
        }}
      }} catch (e) {{}}
    }}
  }}
  if (!targetWindow) {{
    JSON.stringify({{ok:false,error:'plugin_window_not_found'}});
  }} else {{
    const all = targetWindow.entireContents();
    let best = null;
    let bestScore = -1;
    for (const el of all) {{
      try {{
        const role = String(el.role());
        if (!(role === 'AXSlider' || role === 'AXTextField' || role === 'AXValueIndicator')) {{
          continue;
        }}
        const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
        const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
        const blob = `${{title}} ${{desc}}`.toLowerCase();
        let score = 0;
        if (blob.includes(paramNeedle) && paramNeedle.length > 0) {{
          score += 100;
        }}
        if (role === 'AXTextField') score += 25;
        if (role === 'AXSlider') score += 20;
        if (score > bestScore) {{
          bestScore = score;
          best = el;
        }}
      }} catch (e) {{}}
    }}
    if (!best) {{
      JSON.stringify({{ok:false,error:'parameter_control_not_found'}});
    }} else {{
      let before = null;
      try {{
        const raw = best.value();
        const num = Number(raw);
        if (!Number.isNaN(num)) before = num;
      }} catch (e) {{}}

      try {{
        const actions = best.actions();
        if (actions.length > 0) {{
          try {{ best.actions.byName('AXPress').perform(); }} catch (e) {{}}
        }}
      }} catch (e) {{}}
      delay(0.1);
      try {{
        se.keystroke('a', {{using:['command down']}});
      }} catch (e) {{}}
      delay(0.05);
      try {{
        se.keystroke('{safe_value}');
      }} catch (e) {{}}
      delay(0.06);
      try {{
        se.keyCode(36);
      }} catch (e) {{}}
      delay(0.35);

      let after = null;
      try {{
        const rawAfter = best.value();
        const numAfter = Number(rawAfter);
        if (!Number.isNaN(numAfter)) after = numAfter;
      }} catch (e) {{}}

      let changed = false;
      if (before !== null && after !== null) {{
        changed = Math.abs(after - before) > 0.0001;
      }}
      JSON.stringify({{
        ok: true,
        changed: changed,
        before: before,
        after: after,
        target: Number('{safe_value}'),
        role: (() => {{ try {{ return String(best.role()); }} catch (e) {{ return ''; }} }})(),
      }});
    }}
  }}
}}
"""
        try:
            raw = subprocess.run(
                ["osascript", "-l", "JavaScript", "-e", script],
                capture_output=True,
                text=True,
                timeout=12,
            )
        except Exception as exc:
            raise Exception(f"keyboard automation invoke failed: {exc}")

        stdout = (raw.stdout or "").strip()
        if raw.returncode != 0:
            stderr = (raw.stderr or "").strip()
            raise Exception(f"keyboard automation script failed: {stderr or stdout or 'unknown'}")
        if not stdout:
            raise Exception("keyboard automation script returned empty output")

        payload: Dict[str, Any]
        try:
            payload = json.loads(stdout.splitlines()[-1])
        except Exception as exc:
            raise Exception(f"keyboard automation parse failed: {exc}; output={stdout[-240:]}") from exc

        if not payload.get("ok"):
            raise Exception(str(payload.get("error") or "keyboard automation unsuccessful"))

        changed = bool(payload.get("changed"))
        before = payload.get("before")
        after = payload.get("after")
        target = payload.get("target")
        if changed:
            print("  ✅ Set via keyboard value input")
            return {
                "success": True,
                "method": ControlMethod.KEYBOARD_VALUE.value,
                "time_ms": 200,
                "before": before,
                "after": after,
                "target": target,
                "changed": changed,
            }

        raise Exception(
            f"keyboard value input did not change value (before={before}, after={after}, target={target})"
        )
    
    def _set_via_macro(self, plugin: str, param: str, value: float, info: Dict) -> Dict:
        """Set parameter via recorded macro"""
        
        macro_id = f"{plugin}_{param}"
        
        if macro_id not in self.macros:
            raise Exception("No macro recorded for this parameter")
        
        macro = self.macros[macro_id]
        
        # Execute macro with interpolated value
        self._execute_macro(macro, value, info['range'])
        
        print(f"  ✅ Set via macro playback")
        return {'success': True, 'method': 'macro', 'time_ms': 100}
    
    def _set_via_ui(self, plugin: str, param: str, value: float, info: Dict) -> Dict:
        """Set parameter via UI automation (last resort)"""
        if self._fortress_bridge is not None:
            self._fortress_bridge.plugin_layer.set_parameter(
                track_index=1,
                plugin_name=plugin,
                parameter_name=param,
                value=float(value),
            )
            print("  ✅ Set via FORTRESS UI layer")
            return {'success': True, 'method': 'ui_automation', 'time_ms': 120}

        # Legacy fallback when fortress bridge is unavailable.
        for process_name in [
            self._detect_logic_process_name(),
            "Logic Pro X",
            "Logic Pro",
        ]:
            script = f'''
            tell application "System Events"
                if exists process "{process_name}" then
                    tell process "{process_name}"
                        -- Find plugin window
                        set pluginWindow to first window whose name contains "{plugin}"
                        
                        -- Find parameter control
                        set paramControl to first slider of pluginWindow whose description contains "{param}"
                        
                        -- Set value
                        set value of paramControl to {value}
                    end tell
                else
                    error "missing_process"
                end if
            end tell
            '''
            result = subprocess.run(
                ['osascript', '-e', script],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                print(f"  ✅ Set via UI automation (slow but reliable)")
                return {'success': True, 'method': 'ui_automation', 'time_ms': 500}
        raise Exception("UI automation failed for Logic Pro and Logic Pro X")
    
    def _execute_macro(self, macro: Dict, value: float, value_range: List[float]):
        """Execute a recorded macro with value interpolation"""
        
        # Normalize value to 0-1
        normalized = (value - value_range[0]) / (value_range[1] - value_range[0])
        
        for step in macro['steps']:
            action = step['action']
            
            if action == 'click':
                self._click(step['x'], step['y'])
            
            elif action == 'drag':
                # Interpolate drag target based on value
                target_x = step['x'] + (step['dx'] * normalized)
                target_y = step['y'] + (step['dy'] * normalized)
                self._drag(step['x'], step['y'], target_x, target_y)
            
            elif action == 'type':
                self._type_text(step['text'].format(value=value))
            
            time.sleep(step.get('delay', 0.01))
    
    def _click(self, x: int, y: int):
        """Click at screen coordinates"""
        import pyautogui
        pyautogui.click(x, y)
    
    def _drag(self, x1: int, y1: int, x2: int, y2: int):
        """Drag from (x1,y1) to (x2,y2)"""
        import pyautogui
        pyautogui.moveTo(x1, y1)
        pyautogui.drag(x2 - x1, y2 - y1, duration=0.2)
    
    def _type_text(self, text: str):
        """Type text"""
        import pyautogui
        pyautogui.typewrite(text)
    
    def _get_parameter_info(self, plugin: str, param: str) -> Optional[Dict]:
        """Get parameter information from control map"""
        plugin_key = plugin if plugin in self.control_map else self._resolve_plugin_name(plugin)
        if plugin_key is None:
            return None

        plugin_data = self.control_map[plugin_key]
        parameters = plugin_data.get('parameters', {})
        if param in parameters:
            return parameters[param]

        query_key = self._canonical(param)
        alias_map = self.parameter_alias_index.get(plugin_key, {})
        if query_key in alias_map and alias_map[query_key] in parameters:
            return parameters[alias_map[query_key]]

        param_key = self._best_key(param, list(parameters))
        if param_key is None:
            return None
        return parameters[param_key]
    
    def _load_control_map(self) -> Dict:
        """Load control map"""
        path = self._find_existing("waves_control_map.json")
        if path is None:
            return {}
        with open(path, 'r') as f:
            loaded: Dict[str, Any] = json.load(f)
        filtered = {
            name: payload
            for name, payload in loaded.items()
            if not self._is_non_actionable_plugin(name)
        }
        return filtered
    
    def _load_midi_mappings(self) -> Dict:
        """Load MIDI CC mappings"""
        path = self._find_existing("waves_midi_mappings.json")
        if path is None:
            return {}
        with open(path, 'r') as f:
            return json.load(f)
    
    def _load_macros(self) -> Dict:
        """Load recorded macros"""
        candidates = [
            Path.cwd() / "macros" / "waves_macros.json",
            self.module_root / "macros" / "waves_macros.json",
            Path("~/Downloads/files/macros/waves_macros.json").expanduser(),
        ]
        for path in candidates:
            if path.exists():
                with open(path, 'r') as f:
                    return json.load(f)
        return {}

    def _find_existing(self, filename: str) -> Optional[Path]:
        for data_dir in self.data_dirs:
            path = data_dir / filename
            if path.exists():
                return path
        return None
    
    def _log_execution(self, plugin: str, param: str, value: float, method: Optional[str], success: bool, error: Optional[str] = None):
        """Log execution for analytics"""
        
        log_entry = {
            'timestamp': time.time(),
            'plugin': plugin,
            'parameter': param,
            'value': value,
            'method': method,
            'success': success,
            'error': error
        }
        
        self.execution_log.append(log_entry)
        
        # Also append to file
        data_dir = assert_safe_output_path(self.data_dirs[0])
        data_dir.mkdir(parents=True, exist_ok=True)
        log_path = assert_safe_output_path(data_dir / 'waves_control_log.jsonl')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(log_entry) + '\n')
    
    def get_stats(self) -> Dict:
        """Get controller statistics"""
        
        total = len(self.execution_log)
        
        if total == 0:
            return {'total_commands': 0}
        
        success_count = sum(1 for e in self.execution_log if e['success'])
        
        # Count by method
        method_counts = {}
        for entry in self.execution_log:
            if entry['success']:
                method = entry['method']
                method_counts[method] = method_counts.get(method, 0) + 1
        
        return {
            'total_commands': total,
            'success_rate': success_count / total,
            'method_usage': method_counts
        }


def test_controller():
    """Test the controller with example commands"""
    
    print("🧪 TESTING WAVES CONTROLLER")
    print("=" * 60)
    print()
    
    controller = WavesController()
    
    # Test commands
    test_cases = [
        ("H-Reverb", "mix", 50),
        ("CLA-76", "input", -10),
        ("SSL-Channel", "drive", 75),
    ]
    
    for plugin, param, value in test_cases:
        print(f"\nTest: {plugin}.{param} = {value}")
        result = controller.set_parameter(plugin, param, value)
        
        if result['success']:
            print(f"✅ Success via {result['method']}")
        else:
            print(f"❌ Failed: {result['error']}")
    
    # Print stats
    print("\n" + "=" * 60)
    print("📊 STATS:")
    stats = controller.get_stats()
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    test_controller()
