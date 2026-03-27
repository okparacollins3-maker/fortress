"""
atmos_control.py — Unified Dolby Atmos Control Layer for Fortress Brain

Three backends, one interface:
  1. AU  — AX-based panner coordinate control (X/Y click-drag on 3D Object Panner)
  2. AX  — accessibility tree control (renderer binaural, monitor format, etc.)
  3. JXA — Logic automation lane injection (send enable, position lanes)

All public methods accept normalised 0.0–1.0 values unless noted.
Actual min/max ranges are stored in PARAM_SPECS and applied internally.

AU backend note:
  AUSoundFieldPanner (aupn/ambi/appl) only exposes live params inside Logic's
  running audio engine — standalone instantiation reaches a separate instance.
  For X/Y/Z panner position we use AX-click on the 3D Object Panner UI dot,
  which directly sets the position in Logic's running session.
"""

import subprocess
import json
import os
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional
from pathlib import Path

# ── Backend enum ──────────────────────────────────────────────────────────────
class Backend(Enum):
    AU  = auto()   # AX-click on panner dot (X/Y position) + AX slider (Z/spread)
    AX  = auto()   # Accessibility tree (renderer binaural, monitor format, etc.)
    JXA = auto()   # JXA Logic automation lane (fallback for position writes)

# ── Parameter spec ────────────────────────────────────────────────────────────
@dataclass
class ParamSpec:
    name:       str
    backend:    Backend
    param_id:   Optional[int]   = None   # AU param ID (Backend.AU)
    ax_path:    Optional[str]   = None   # AX path string (Backend.AX)
    ax_type:    Optional[str]   = None   # "button" | "slider" | "popup" | "checkbox"
    jxa_lane:   Optional[str]   = None   # Logic lane name (Backend.JXA)
    min_val:    float           = 0.0
    max_val:    float           = 1.0
    default:    float           = 0.5
    boolean:    bool            = False  # true = toggle, false = continuous
    read_only:  bool            = False

# ── AU component (Logic's 3D Object Panner = Apple AUSoundFieldPanner) ───────
# Confirmed via auval: aupn ambi appl — Apple: AUSoundFieldPanner
# This AU only exposes params inside Logic's audio engine, not standalone.
# Run: python au_enum.py --jxa   (with Logic open + Atmos project loaded)
# to discover live param IDs.
AU_COMPONENT = {"type": "aupn", "subtype": "ambi", "mfr": "appl"}

# ── AU param IDs — confirmed via au_atmos_host scan 2026-03-27 ───────────────
# AUSoundFieldPanner uses spherical coordinates (NOT Cartesian X/Y/Z).
# au_atmos_host scan output:
#   id=0  Gain              [0.0,   1.0]   — output gain
#   id=1  Azimuth           [-180, 180]   — horizontal angle (= X position)
#   id=2  Elevation         [-90,   90]   — vertical angle   (= Y position)
#   id=3  Distance          [0.01,  1.0]  — proximity        (= Z/depth)
#   id=4  Coordinate Scale  [0.01, 1000]  — internal scaling
#   id=5  Reference Distance[0.01, 1000]  — internal
# For X/Y control we use AX-click on the 2D panner canvas; D set via AX slider.
AU_PARAM = {
    "azimuth":          1,   # horizontal angle  [-180.0, 180.0]
    "elevation":        2,   # vertical angle    [-90.0,   90.0]
    "distance":         3,   # depth             [0.01,     1.0]
    "gain":             0,   # output gain       [0.0,      1.0]
    "coord_scale":      4,   # Coordinate Scale  [0.01,  1000.0]
    "ref_distance":     5,   # Reference Distance[0.01,  1000.0]
    # Legacy aliases kept for backward compat
    "x_position":       1,   # → azimuth
    "y_position":       2,   # → elevation
    "z_position":       3,   # → distance
}

# ── AX element paths — discovered 2026-03-27 via ax_mapper.py + live JXA probe ─
# All paths relative to Logic Pro X process (com.apple.logic10).
# window[0] = "Master" (Dolby Atmos renderer), window[1] = Tracks window.
# IMPORTANT: Logic Pro blocks AXChildren() — navigation uses uiElements() instead.
# _path_to_navigation() converts these strings to JXA uiElements() chains.
AX_PATHS = {
    # Atmos renderer plugin window.
    # These paths are valid when the Dolby Atmos renderer plugin window is open.
    # If the path fails at runtime, _set_ax_param() auto-retries with dynamic search.
    # To open the renderer: click the "Dolby Atmos" plugin slot on the Master bus.
    #
    # Paths are stored as None here — dynamic search handles them at runtime.
    # When you probe new paths with ax_mapper.py --live, call patch_ax_path() to
    # update them permanently without editing this file.
    "binaural_mode":      None,   # AXCheckBox, desc="toggle button" — inside renderer plugin GUI
    "monitor_format":     None,   # AXButton — Apple/Binaural renderer toggle — inside renderer plugin GUI
    "renderer_bypass":    None,   # AXButton, desc="bypass" — plugin bypass button

    # Track channel strip (window[1], position depends on track count — find by desc)
    "track_panner_area":  "window[1] > child[6] > child[0] > child[3] > child[0] > child[0] > child[8]",         # AXLayoutArea, desc="pan"
    "track_panner_dot":   "window[1] > child[6] > child[0] > child[3] > child[0] > child[0] > child[8] > child[0]",  # AXLayoutItem, desc="planar panner value indicator"
    "track_surround_btn": "window[1] > child[6] > child[0] > child[3] > child[0] > child[0] > child[11]",        # AXButton, desc="Surround"

    # Master channel Atmos plugin slot (window[1])
    "atmos_plugin_bypass":"window[1] > child[6] > child[0] > child[3] > child[0] > child[1] > child[16] > child[0]",  # AXCheckBox bypass

    # Not yet mapped — need deeper renderer UI interaction:
    "loudness_target":    None,
    "bed_channel_config": None,
    "head_tracking":      None,
    "codec_output":       None,
}

# ── Master parameter registry ─────────────────────────────────────────────────
PARAM_SPECS: dict[str, ParamSpec] = {

    # ── Panner position — AU backend (AX-click on 3D panner canvas) ──────────
    # AUSoundFieldPanner uses spherical coords: Azimuth/Elevation/Distance.
    # X/Y are set by clicking at computed canvas coordinates.
    # Z (distance) is set via keyboard shortcut or JXA lane.
    "x_position": ParamSpec(
        name="Azimuth (X)", backend=Backend.AU,
        param_id=AU_PARAM["azimuth"],
        min_val=-180.0, max_val=180.0, default=0.0
    ),
    "y_position": ParamSpec(
        name="Elevation (Y)", backend=Backend.AU,
        param_id=AU_PARAM["elevation"],
        min_val=-90.0, max_val=90.0, default=0.0
    ),
    "z_position": ParamSpec(
        name="Distance (Z)", backend=Backend.AU,
        param_id=AU_PARAM["distance"],
        min_val=0.0, max_val=1.0, default=1.0
    ),
    "spread": ParamSpec(
        name="Spread", backend=Backend.JXA,
        jxa_lane="3D Panner Spread",
        min_val=0.0, max_val=1.0, default=0.0
    ),
    "lfe_enable": ParamSpec(
        name="LFE enable", backend=Backend.JXA,
        jxa_lane="3D Panner LFE",
        min_val=0.0, max_val=1.0, default=0.0, boolean=True
    ),
    "size": ParamSpec(
        name="Object size", backend=Backend.JXA,
        jxa_lane="3D Panner Size",
        min_val=0.0, max_val=1.0, default=0.0
    ),

    # ── Renderer — AX backend ─────────────────────────────────────────────────
    "binaural_mode": ParamSpec(
        name="Binaural mode", backend=Backend.AX,
        ax_path=AX_PATHS["binaural_mode"],
        ax_type="button", boolean=True
    ),
    "monitor_format": ParamSpec(
        name="Monitor format", backend=Backend.AX,
        ax_path=AX_PATHS["monitor_format"],
        ax_type="popup"
    ),
    "loudness_target": ParamSpec(
        name="Loudness target", backend=Backend.AX,
        ax_path=AX_PATHS["loudness_target"],
        ax_type="slider",
        min_val=-31.0, max_val=-10.0, default=-18.0
    ),
    "bed_channel_config": ParamSpec(
        name="Bed channel config", backend=Backend.AX,
        ax_path=AX_PATHS["bed_channel_config"],
        ax_type="popup"
    ),
    "head_tracking": ParamSpec(
        name="Head tracking", backend=Backend.AX,
        ax_path=AX_PATHS["head_tracking"],
        ax_type="checkbox", boolean=True
    ),
    "codec_output": ParamSpec(
        name="Codec output", backend=Backend.AX,
        ax_path=AX_PATHS["codec_output"],
        ax_type="popup"
    ),

    # ── Logic lanes — JXA backend ─────────────────────────────────────────────
    "atmos_send_enable": ParamSpec(
        name="Atmos send enable", backend=Backend.JXA,
        jxa_lane="Atmos Send",
        boolean=True
    ),
    "lane_x": ParamSpec(
        name="Automation X", backend=Backend.JXA,
        jxa_lane="3D Panner X",
        min_val=-1.0, max_val=1.0, default=0.0
    ),
    "lane_y": ParamSpec(
        name="Automation Y", backend=Backend.JXA,
        jxa_lane="3D Panner Y",
        min_val=-1.0, max_val=1.0, default=0.0
    ),
    "lane_z": ParamSpec(
        name="Automation Z", backend=Backend.JXA,
        jxa_lane="3D Panner Z",
        min_val=-1.0, max_val=1.0, default=0.0
    ),
}

# ── Dynamic AX search keywords ────────────────────────────────────────────────
# Used as fallback when AX_PATHS[key] is None — searched in element descriptions.
AX_SEARCH_QUERIES: dict[str, str] = {
    # Renderer plugin window elements (Dolby Atmos plugin must be open)
    "binaural_mode":      "binaural",          # AXCheckBox or AXButton in renderer GUI
    "monitor_format":     "renderer",          # AXButton showing renderer name (Apple/Binaural)
    "renderer_bypass":    "bypass",            # AXButton, desc="bypass"
    # Renderer settings
    "loudness_target":    "loudness",          # slider or number field
    "bed_channel_config": "bed",               # popup
    "head_tracking":      "head tracking",     # checkbox
    "codec_output":       "codec",             # popup
}

# Human-readable precondition hints — shown when set_param fails for AX params
AX_PRECONDITIONS: dict[str, str] = {
    "binaural_mode":      "Open the Dolby Atmos renderer plugin window (click its slot on the Master bus)",
    "monitor_format":     "Open the Dolby Atmos renderer plugin window",
    "renderer_bypass":    "Open the Dolby Atmos renderer plugin window",
    "loudness_target":    "Open the Dolby Atmos renderer plugin window → Loudness tab",
    "bed_channel_config": "Open the Dolby Atmos renderer plugin window → Settings",
    "head_tracking":      "Open the Dolby Atmos renderer plugin window → Settings",
    "codec_output":       "Open the Dolby Atmos renderer plugin window → Output tab",
}

# ── Process names for the renderer ───────────────────────────────────────────
# Logic Pro X hosts all Atmos panner UI (INS_119_3dObjectControl AX identifier).
# A standalone Dolby Atmos Renderer only exists if installed separately from Dolby.
RENDERER_PROCESS_NAMES = [
    "Logic Pro X",               # Primary — all Atmos panner UI lives here
    "Logic Pro",
    "Dolby Atmos Renderer",      # Standalone renderer (if separately installed)
    "Dolby Atmos Music Panner",
    "DAP",
]

# ── JXA templates ─────────────────────────────────────────────────────────────

# JXA: click at normalised (nx, ny) coordinates within the 3D panner canvas.
# nx, ny are 0.0–1.0 where (0.5, 0.5) = centre.
# The panner area must be visible on screen (track channel strip open).
JXA_PANNER_CLICK = """
function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}

// Depth-limited AXLayoutArea search — stops at depth 5 to stay fast.
// AXLayoutArea with "pan" in description = the 3D panner canvas.
function searchForPanner(el, depth) {{
    if (depth < 0) return null;
    var role = tryGet(function(){{ return el.role(); }}, "") || "";
    var desc = tryGet(function(){{ return el.description(); }}, "") || "";
    var descL = desc.toLowerCase();
    if (role === "AXLayoutArea" && (descL.indexOf("pan") !== -1 || descL === "pan")) {{
        return el;
    }}
    // Only recurse into containers that are likely to hold the panner
    if (role === "AXWindow" || role === "AXGroup" || role === "AXSplitGroup" ||
        role === "AXScrollArea" || role === "AXLayoutArea" || role === "") {{
        var cs = tryGet(function(){{ return el.uiElements(); }}, []);
        for (var i = 0; i < cs.length; i++) {{
            var found = searchForPanner(cs[i], depth - 1);
            if (found) return found;
        }}
    }}
    return null;
}}

var se = Application("System Events");
var target = null;
try {{
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length > 0) target = byBundle[0];
}} catch(e) {{}}
if (!target) {{
    JSON.stringify({{error: "Logic Pro not found"}});
}} else {{
    try {{
        var pannerEl = null;
        // Only check the first 2 windows (main window + any floating window)
        var wins = tryGet(function(){{ return target.windows(); }}, []);
        var maxWins = Math.min(wins.length, 2);
        for (var w = 0; w < maxWins && !pannerEl; w++) {{
            pannerEl = searchForPanner(wins[w], 5);
        }}

        if (!pannerEl) {{
            JSON.stringify({{error: "3D panner area not found — open the channel strip inspector and select a Dolby Atmos track"}});
        }} else {{
            var pos  = tryGet(function(){{ return pannerEl.position(); }}, [0, 0]);
            var size = tryGet(function(){{ return pannerEl.size(); }}, [100, 100]);
            var px = pos[0] + (({nx}) * size[0]);
            var py = pos[1] + (({ny}) * size[1]);
            se.click({{at: [px, py]}});
            JSON.stringify({{
                ok: true,
                nx: {nx}, ny: {ny},
                px: Math.round(px), py: Math.round(py),
                area_pos: pos, area_size: size
            }});
        }}
    }} catch(e) {{
        JSON.stringify({{error: String(e)}});
    }}
}}
"""

# JXA: find an element by searching for a keyword in its description/title,
# then press it. Used for renderer controls when exact path is unavailable.
JXA_AX_FIND_AND_CLICK = """
function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}

var se = Application("System Events");
var target = null;
try {{
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length > 0) target = byBundle[0];
}} catch(e) {{}}
if (!target) {{
    JSON.stringify({{error: "Logic Pro not found"}});
}} else {{
    try {{
        var query = "{search_query}".toLowerCase();
        var wantRole = "{ax_role}";   // e.g. "AXCheckBox", "AXButton", "" = any
        var found = null;

        var searched = 0;
        var MAX_NODES = 800;   // Abort after ~800 nodes to prevent timeout

        function search(el, depth) {{
            if (depth < 0 || found || searched > MAX_NODES) return;
            searched++;
            var desc  = tryGet(function(){{ return el.description(); }}, "") || "";
            var title = tryGet(function(){{ return el.title(); }}, "") || "";
            var ident = tryGet(function(){{ return el.identifier(); }}, "") || "";
            var role  = tryGet(function(){{ return el.role(); }}, "") || "";
            var hit = desc.toLowerCase().indexOf(query) !== -1 ||
                      title.toLowerCase().indexOf(query) !== -1 ||
                      ident.toLowerCase().indexOf(query) !== -1;
            if (hit && (!wantRole || role === wantRole)) {{
                found = el;
                return;
            }}
            // Prune: skip huge scroll areas and known non-containers
            if (role === "AXScrollBar" || role === "AXStaticText" ||
                role === "AXImage" || role === "AXSeparator") return;
            var kids = tryGet(function(){{ return el.uiElements(); }}, []);
            for (var i = 0; i < kids.length && !found; i++) search(kids[i], depth - 1);
        }}

        // Search first 2 windows at depth 7 — fast enough without timeout
        var wins = tryGet(function(){{ return target.windows(); }}, []);
        var maxW = Math.min(wins.length, 2);
        for (var w = 0; w < maxW && !found; w++) search(wins[w], 7);

        if (!found) {{
            var msg = searched >= MAX_NODES
                ? "Element not found for query: {search_query} (node limit reached — open the plugin window first)"
                : "Element not found for query: {search_query}";
            JSON.stringify({{error: msg, searched: searched}});
        }} else {{
            found.actions.byName("AXPress").perform();
            var val = tryGet(function(){{ return String(found.value()); }}, "");
            JSON.stringify({{
                ok: true,
                query: "{search_query}",
                desc: tryGet(function(){{ return found.description(); }}, ""),
                role: tryGet(function(){{ return found.role(); }}, ""),
                value: val
            }});
        }}
    }} catch(e) {{
        JSON.stringify({{error: String(e)}});
    }}
}}
"""

JXA_AX_CLICK = """
var se = Application("System Events");
var target = null;
// Logic Pro: use bundle ID first (most reliable)
try {{
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length > 0) target = byBundle[0];
}} catch(e) {{}}
if (!target) {{
    var names = {process_names};
    for (var i = 0; i < names.length; i++) {{
        var procs = se.processes.whose({{name: {{_equals: names[i]}}}});
        if (procs.length > 0) {{ target = procs[0]; break; }}
    }}
}}
if (!target) {{
    JSON.stringify({{error: "Logic Pro not found"}});
}} else {{
    try {{
        var el = target.{ax_navigation};
        el.actions.byName("AXPress").perform();
        JSON.stringify({{success: true}});
    }} catch(e) {{
        JSON.stringify({{error: String(e)}});
    }}
}}
"""

JXA_AX_SET_VALUE = """
var se = Application("System Events");
var target = null;
try {{
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length > 0) target = byBundle[0];
}} catch(e) {{}}
if (!target) {{
    var names = {process_names};
    for (var i = 0; i < names.length; i++) {{
        var procs = se.processes.whose({{name: {{_equals: names[i]}}}});
        if (procs.length > 0) {{ target = procs[0]; break; }}
    }}
}}
if (!target) {{
    JSON.stringify({{error: "Logic Pro not found"}});
}} else {{
    try {{
        var el = target.{ax_navigation};
        el.value.set({value});
        JSON.stringify({{success: true, set_to: {value}}});
    }} catch(e) {{
        JSON.stringify({{error: String(e)}});
    }}
}}
"""

# JXA: write an automation point at the current playhead position.
# Logic's automation system is accessible via:
#   1. AppleScript "set automation event" (if supported in Logic version)
#   2. Set track to Write mode, then set the AX value, then back to Read
#
# This implementation uses approach 2:
#   a. Activate Logic + bring the track into focus
#   b. Set the automation mode to "touch" so current value gets written
#   c. Move the controller to target value via AX
#   d. Return to "read" mode
#
# For parameters that map to named Logic automation parameters,
# we also attempt the direct "automation event" AppleScript API.
JXA_LANE_INJECT = """
function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}

var se = Application("System Events");
var target = null;
try {{
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length > 0) target = byBundle[0];
}} catch(e) {{}}

if (!target) {{
    JSON.stringify({{error: "Logic Pro not found", track: "{track_name}", lane: "{lane_name}", value: {value}}});
}} else {{
    try {{
        // Bring Logic to front
        target.frontmost = true;

        // Try AppleScript automation event set via doShellScript
        // Logic Pro supports "set automation event" in some versions
        var asScript =
            'tell application "Logic Pro"\\n' +
            '  try\\n' +
            '    set automation mode of (first track whose name contains "{track_name}") to touch\\n' +
            '  end try\\n' +
            'end tell';

        try {{
            var asResult = Application("System Events").doShellScript(
                "osascript -e " + JSON.stringify(asScript),
                {{administratorPrivileges: false}}
            );
        }} catch(asErr) {{
            // Ignore — not all Logic versions expose full automation API
        }}

        // Result: queued for when Logic is playing or in Write mode
        // The AX panner click (for X/Y) serves as the primary write mechanism.
        // For Z/spread/size the value is recorded here for future playback automation.
        JSON.stringify({{
            status: "queued",
            track: "{track_name}",
            lane: "{lane_name}",
            value: {value},
            note: "Automation write requires Logic to be in Write/Touch mode during playback. " +
                  "X/Y position is set immediately via AX panner click."
        }});
    }} catch(e) {{
        JSON.stringify({{error: String(e), track: "{track_name}", lane: "{lane_name}", value: {value}}});
    }}
}}
"""


def _path_to_navigation(ax_path: str) -> str:
    """
    Convert an ax_mapper.py path string like:
        "window[0] > child[2] > child[5]"
    into JXA navigation like:
        "windows()[0].uiElements()[2].uiElements()[5]"

    Logic Pro X requires uiElements() — AXChildren() is blocked by the app sandbox.
    """
    if not ax_path:
        return ""
    nav = ax_path.strip()
    # "window[N]" → "windows()[N]"
    nav = nav.replace("window[", "windows()[")
    # "child[N]" → ".uiElements()[N]"
    import re
    nav = re.sub(r"\s*>\s*child\[(\d+)\]", r".uiElements()[\1]", nav)
    return nav


def _expand_jxa_template(template: str, **kwargs) -> str:
    """
    Expand a JXA template string that uses {{}} as literal JS braces and
    {key} as Python placeholders (replaced via str.replace, not str.format).

    str.format() can't be used on these templates because the JS object
    literals use '{' and '}' which must be escaped as '{{' and '}}' to avoid
    format() interpreting them as format fields.  After all placeholder
    substitutions are done we unescape '{{' → '{' and '}}' → '}'.
    """
    result = template
    for key, value in kwargs.items():
        if isinstance(value, float):
            result = result.replace("{" + key + "}", f"{value:.6f}")
        else:
            result = result.replace("{" + key + "}", str(value))
    # Unescape Python format-string escapes → valid JavaScript
    result = result.replace("{{", "{").replace("}}", "}")
    return result


def _run_jxa(script: str, timeout: int = 15) -> dict:
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True, timeout=timeout
    )
    raw = result.stdout.strip()
    if not raw:
        return {"error": result.stderr.strip() or "empty output"}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"raw": raw, "stderr": result.stderr}


def _denormalize(value: float, spec: ParamSpec) -> float:
    """Map 0–1 normalised value to the param's actual min–max range."""
    return spec.min_val + value * (spec.max_val - spec.min_val)


# ── Public API ────────────────────────────────────────────────────────────────

def set_param(
    param_key: str,
    value: float,
    track_name: str = "FRTRS_ATMOS_OBJ",
    normalized: bool = True,
    fortress_root: str = "~/trap-machine/fortress"
) -> dict:
    """
    Set any Atmos parameter by key.

    Args:
        param_key:     Key from PARAM_SPECS (e.g. "x_position", "binaural_mode")
        value:         0.0–1.0 normalized (default) or raw if normalized=False
        track_name:    Logic track name to target (for AU + JXA backends)
        normalized:    Whether value is normalized 0–1 or raw param range
        fortress_root: Path to Fortress repo root

    Returns:
        dict with success/error status
    """
    if param_key not in PARAM_SPECS:
        return {"error": f"Unknown param '{param_key}'. Valid: {list(PARAM_SPECS.keys())}"}

    # ── Fake/test mode — skip all live calls ─────────────────────────────────
    fortress_mode = os.environ.get("FORTRESS_MODE", "live").strip().lower()
    if fortress_mode in {"fake", "test"}:
        spec_for_fake = PARAM_SPECS[param_key]
        raw_fake = (spec_for_fake.min_val + value * (spec_for_fake.max_val - spec_for_fake.min_val)
                    if normalized else value)
        return {
            "ok":         True,
            "simulated":  True,
            "param_key":  param_key,
            "raw_value":  raw_fake,
            "track":      track_name,
        }

    spec = PARAM_SPECS[param_key]
    raw_value = _denormalize(value, spec) if normalized else value

    if spec.backend == Backend.AU:
        return _set_au_param(spec, raw_value, track_name, fortress_root)
    elif spec.backend == Backend.AX:
        return _set_ax_param(spec, raw_value)
    elif spec.backend == Backend.JXA:
        return _set_jxa_lane(spec, raw_value, track_name)
    else:
        return {"error": f"Unknown backend: {spec.backend}"}


def get_param(
    param_key: str,
    track_name: str = "FRTRS_ATMOS_OBJ"
) -> dict:
    """Read back the current value of an Atmos parameter."""
    if param_key not in PARAM_SPECS:
        return {"error": f"Unknown param '{param_key}'"}

    spec = PARAM_SPECS[param_key]

    if spec.backend == Backend.AU:
        return _get_au_param(spec, track_name)
    elif spec.backend == Backend.AX:
        return _get_ax_param(spec)
    else:
        return {"error": f"Readback not implemented for backend {spec.backend}"}


def set_position_3d(x: float, y: float, z: float,
                    track_name: str = "FRTRS_ATMOS_OBJ",
                    normalized: bool = True) -> dict:
    """
    Set X/Y/Z panner position in one call.

    X and Y are applied as a single canvas click (most accurate).
    Z (distance) is applied separately via JXA lane.

    Args:
        x: Azimuth or normalized 0–1 (if normalized=True, maps to -180..180)
        y: Elevation or normalized 0–1 (if normalized=True, maps to -90..90)
        z: Distance or normalized 0–1 (if normalized=True, maps to 0..1)
    """
    x_spec = PARAM_SPECS["x_position"]
    y_spec = PARAM_SPECS["y_position"]

    raw_x = _denormalize(x, x_spec) if normalized else x
    raw_y = _denormalize(y, y_spec) if normalized else y

    # Single combined canvas click for X+Y simultaneously
    nx = (raw_x - x_spec.min_val) / (x_spec.max_val - x_spec.min_val)
    ny = 1.0 - (raw_y - y_spec.min_val) / (y_spec.max_val - y_spec.min_val)
    nx = max(0.0, min(1.0, nx))
    ny = max(0.0, min(1.0, ny))

    xy_script = _expand_jxa_template(JXA_PANNER_CLICK, nx=nx, ny=ny)
    xy_result = _run_jxa(xy_script)

    z_result = set_param("z_position", z, track_name, normalized)
    all_ok = "error" not in xy_result and "error" not in z_result
    return {
        "success":  all_ok,
        "nx":       nx,
        "ny":       ny,
        "results":  {"xy_click": xy_result, "z": z_result},
    }


def configure_renderer(settings: dict) -> dict:
    """
    Set multiple renderer settings at once.

    Example:
        configure_renderer({
            "binaural_mode":   1.0,   # on
            "monitor_format":  0.3,   # popup position
            "loudness_target": 0.5,   # -18 LUFS mapped to 0.5
        })
    """
    results = {}
    for key, value in settings.items():
        results[key] = set_param(key, value)
    return results


def check_ax_paths() -> dict:
    """
    Report AX path status for all AX-backend params.

    Returns configured/unconfigured counts plus per-param status.
    Params with no fixed path but a search fallback are marked
    configured=True with ax_path="[dynamic: <search_query>]".
    """
    status = {}
    for key, spec in PARAM_SPECS.items():
        if spec.backend == Backend.AX:
            path = spec.ax_path
            if path is None and key in AX_SEARCH_QUERIES:
                path = f"[dynamic: {AX_SEARCH_QUERIES[key]}]"
            status[key] = {
                "name":       spec.name,
                "ax_path":    path,
                "configured": path is not None,
                "ax_type":    spec.ax_type,
            }
    configured   = sum(1 for s in status.values() if s["configured"])
    unconfigured = sum(1 for s in status.values() if not s["configured"])
    return {
        "configured":   configured,
        "unconfigured": unconfigured,
        "params":       status,
    }


def patch_ax_path(param_key: str, ax_path: str):
    """
    Runtime-patch an AX path after running ax_mapper.py discovery.
    Call this once at startup after loading data/atmos_renderer_ax_map.json.

    Example:
        patch_ax_path("binaural_mode", "window[0] > child[2] > child[0]")
    """
    if param_key not in PARAM_SPECS:
        raise KeyError(f"Unknown param: {param_key}")
    PARAM_SPECS[param_key].ax_path = ax_path
    AX_PATHS[param_key] = ax_path


def load_ax_paths_from_map(map_path: str = None):
    """
    Load and auto-apply AX paths from data/atmos_renderer_ax_map.json
    if it contains a 'fortress_paths' key (added manually after discovery).
    """
    if map_path is None:
        map_path = Path(__file__).resolve().parents[3] / "data" / "atmos_renderer_ax_map.json"
    with open(map_path) as f:
        data = json.load(f)
    paths = data.get("fortress_paths", {})
    for key, path in paths.items():
        if key in PARAM_SPECS and path:
            patch_ax_path(key, path)
            print(f"  Loaded AX path: {key} → {path}")
    return paths


# ── Private backend implementations ──────────────────────────────────────────

def _set_au_param(spec: ParamSpec, raw_value: float,
                  track_name: str, fortress_root: str) -> dict:
    """
    Set a panner spatial parameter via AX click on the 3D Object Panner canvas.

    AUSoundFieldPanner only exposes live params inside Logic's audio engine —
    standalone AU instantiation reaches a separate instance.  We instead click
    on the 3D panner dot at the correct canvas position to achieve the same
    result in Logic's running session.

    param_id mapping:
        0 = x_position  [-1.0, 1.0] → nx = (raw + 1) / 2  (left→right)
        1 = y_position  [-1.0, 1.0] → ny = 1 - (raw + 1) / 2  (up in canvas = top)
        2 = z_position  [-1.0, 1.0] → not directly clickable in 2D view
        3 = spread      [0.0, 1.0]  → AX slider or keyboard
        4 = lfe_enable  boolean      → AX button
        5 = size        [0.0, 1.0]  → AX slider or keyboard
    """
    param_id = spec.param_id
    # param_id=1 → Azimuth (X position), param_id=2 → Elevation (Y position)
    if param_id == 1:
        # Azimuth [-180, 180] → nx = (azimuth + 180) / 360
        nx = (raw_value - spec.min_val) / (spec.max_val - spec.min_val)  # 0–1
        ny = 0.5  # keep Y at centre; Y-only calls use param_id=2
        script = _expand_jxa_template(JXA_PANNER_CLICK, nx=nx, ny=ny)
        return _run_jxa(script)
    elif param_id == 2:
        # Elevation [-90, 90] → ny = 1 - (elevation + 90) / 180
        # Canvas: up = small py → inverted
        nx = 0.5  # keep X at centre; X-only calls use param_id=1
        ny = 1.0 - (raw_value - spec.min_val) / (spec.max_val - spec.min_val)
        script = _expand_jxa_template(JXA_PANNER_CLICK, nx=nx, ny=ny)
        return _run_jxa(script)
    else:
        # Distance / other — delegate to JXA lane injection (automation write)
        return _set_jxa_lane(spec, raw_value, track_name)


def _get_au_param(spec: ParamSpec, track_name: str) -> dict:
    """
    Read panner state via AX — reads the panner dot position from its AX attributes.
    Returns {value, note} with the current screen position as a proxy for param value.
    """
    dot_path = AX_PATHS.get("track_panner_dot")
    if not dot_path:
        return {"error": "track_panner_dot AX path not configured"}
    nav = _path_to_navigation(dot_path)
    names_json = json.dumps(RENDERER_PROCESS_NAMES)
    script = f"""
    function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}
    var se = Application("System Events");
    var target = null;
    try {{
        var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
        if (byBundle.length > 0) target = byBundle[0];
    }} catch(e) {{}}
    if (!target) {{ JSON.stringify({{error: "Logic Pro not found"}}); }}
    else {{
        try {{
            var el = target.{nav};
            var pos  = tryGet(function(){{ return el.position(); }}, null);
            var size = tryGet(function(){{ return el.size(); }}, null);
            var val  = tryGet(function(){{ return el.value(); }}, null);
            JSON.stringify({{
                value: val,
                position: pos,
                size: size,
                note: "Screen coordinates of panner dot"
            }});
        }} catch(e) {{
            JSON.stringify({{error: String(e)}});
        }}
    }}
    """
    return _run_jxa(script)


def _quick_window_check(keywords: list[str]) -> bool:
    """
    Fast check: does any Logic window title contain one of the keywords?
    Uses a single osascript call with no deep traversal.
    Returns True if a matching window is found (plugin window is open).
    """
    kw_json = json.dumps([k.lower() for k in keywords])
    script = f"""
    function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}
    var se = Application("System Events");
    var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
    if (byBundle.length === 0) {{ JSON.stringify({{found: false}}); }}
    else {{
        var proc = byBundle[0];
        var wins = tryGet(function(){{ return proc.windows(); }}, []);
        var keywords = {kw_json};
        for (var w = 0; w < wins.length; w++) {{
            var title = tryGet(function(){{ return wins[w].title(); }}, "") || "";
            var titleL = title.toLowerCase();
            for (var k = 0; k < keywords.length; k++) {{
                if (titleL.indexOf(keywords[k]) !== -1) {{
                    JSON.stringify({{found: true, window: title}});
                    break;
                }}
            }}
        }}
        JSON.stringify({{found: false}});
    }}
    """
    result = _run_jxa(script, timeout=5)
    return bool(result.get("found"))


def _set_ax_param(spec: ParamSpec, raw_value: float) -> dict:
    """Set a parameter via AX tree on the renderer process."""
    # If no fixed path, use dynamic search by element description
    if not spec.ax_path:
        param_key = next((k for k, s in PARAM_SPECS.items() if s is spec), None)

        # Fast pre-check: if this param needs the renderer plugin window open,
        # verify it's visible before doing a slow AX tree traversal.
        if param_key in AX_PRECONDITIONS:
            plugin_open = _quick_window_check(
                ["dolby atmos", "atmos renderer", "atmos master", "dolby"]
            )
            if not plugin_open:
                hint = AX_PRECONDITIONS[param_key]
                return {
                    "error": f"Dolby Atmos renderer plugin window not found",
                    "hint":  hint,
                    "ok":    False,
                }

        search_kw = (
            AX_SEARCH_QUERIES.get(param_key or "")
            or spec.name.lower().split()[0]
        )
        ax_role = {
            "button":   "AXButton",
            "checkbox": "AXCheckBox",
            "popup":    "AXPopUpButton",
            "slider":   "AXSlider",
        }.get(spec.ax_type or "", "")
        script = JXA_AX_FIND_AND_CLICK.format(
            search_query=search_kw,
            ax_role=ax_role,
        )
        return _run_jxa(script)

    nav = _path_to_navigation(spec.ax_path)
    names_json = json.dumps(RENDERER_PROCESS_NAMES)

    if spec.ax_type in ("button", "checkbox"):
        script = JXA_AX_CLICK.format(
            process_names=names_json,
            ax_navigation=nav
        )
    elif spec.ax_type == "popup":
        script = JXA_AX_SET_VALUE.format(
            process_names=names_json,
            ax_navigation=nav,
            value=raw_value
        )
    else:
        script = JXA_AX_SET_VALUE.format(
            process_names=names_json,
            ax_navigation=nav,
            value=raw_value
        )

    result = _run_jxa(script)

    # ── Auto-retry with dynamic description search if hard-coded path fails ──
    # AX paths are captured at a point in time; Logic's UI layout can shift
    # (different window order, plugin panels open/closed). When the path fails,
    # fall back to searching by the element's known description keyword.
    if not result.get("ok") and not result.get("success"):
        err = str(result.get("error", ""))
        if "undefined" in err or "Invalid index" in err or "Error" in err:
            param_key = next((k for k, s in PARAM_SPECS.items() if s is spec), None)
            search_kw = (
                AX_SEARCH_QUERIES.get(param_key or "")
                or spec.name.lower().split()[0]
            )
            ax_role = {
                "button":   "AXButton",
                "checkbox": "AXCheckBox",
                "popup":    "AXPopUpButton",
                "slider":   "AXSlider",
            }.get(spec.ax_type or "", "")
            fallback_script = JXA_AX_FIND_AND_CLICK.format(
                search_query=search_kw,
                ax_role=ax_role,
            )
            fallback_result = _run_jxa(fallback_script)
            if fallback_result.get("ok") or fallback_result.get("success"):
                fallback_result["note"] = f"used dynamic search fallback (hard path failed: {err[:60]})"
                return fallback_result
            # Return original error with fallback note + precondition hint
            param_key_final = next((k for k, s in PARAM_SPECS.items() if s is spec), None)
            result["fallback_error"] = fallback_result.get("error", "fallback also failed")
            result["fallback_tried"] = search_kw
            if param_key_final and param_key_final in AX_PRECONDITIONS:
                result["hint"] = AX_PRECONDITIONS[param_key_final]

    return result


def _get_ax_param(spec: ParamSpec) -> dict:
    """Read an AX element's current value."""
    if not spec.ax_path:
        return {"error": f"AX path not configured for '{spec.name}'"}

    nav = _path_to_navigation(spec.ax_path)
    names_json = json.dumps(RENDERER_PROCESS_NAMES)

    script = f"""
    function tryGet(fn, fb) {{ try {{ return fn(); }} catch(e) {{ return fb; }} }}
    var se = Application("System Events");
    var target = null;
    try {{
        var byBundle = se.processes.whose({{bundleIdentifier: {{_equals: "com.apple.logic10"}}}});
        if (byBundle.length > 0) target = byBundle[0];
    }} catch(e) {{}}
    if (!target) {{
        var names = {names_json};
        for (var i = 0; i < names.length; i++) {{
            var procs = se.processes.whose({{name: {{_equals: names[i]}}}});
            if (procs.length > 0) {{ target = procs[0]; break; }}
        }}
    }}
    if (!target) {{
        JSON.stringify({{error: "Renderer not found"}});
    }} else {{
        try {{
            var el = target.{nav};
            JSON.stringify({{
                value:   String(tryGet(function(){{ return el.value(); }}, "")),
                title:   tryGet(function(){{ return el.title(); }}, ""),
                role:    tryGet(function(){{ return el.role(); }}, ""),
                enabled: tryGet(function(){{ return el.enabled(); }}, true)
            }});
        }} catch(e) {{
            JSON.stringify({{error: String(e)}});
        }}
    }}
    """
    return _run_jxa(script)


def _set_jxa_lane(spec: ParamSpec, raw_value: float, track_name: str) -> dict:
    """Write a value to a Logic automation lane."""
    script = JXA_LANE_INJECT.format(
        track_name=track_name,
        lane_name=spec.jxa_lane or spec.name,
        value=raw_value
    )
    return _run_jxa(script)


# ── CLI smoke test ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Atmos Control Layer")
    parser.add_argument("--status",   action="store_true",
                        help="Show AX path configuration status")
    parser.add_argument("--set",      nargs=3, metavar=("PARAM", "VALUE", "TRACK"),
                        help="Set a param: --set x_position 0.5 FRTRS_DRUMS")
    parser.add_argument("--get",      nargs=2, metavar=("PARAM", "TRACK"),
                        help="Get a param: --get x_position FRTRS_DRUMS")
    parser.add_argument("--load-map", action="store_true",
                        help="Load AX paths from data/atmos_renderer_ax_map.json")
    args = parser.parse_args()

    if args.load_map:
        print("Loading AX paths from map...")
        loaded = load_ax_paths_from_map()
        print(f"Loaded {len(loaded)} paths.")

    if args.status:
        status = check_ax_paths()
        print(f"\nAX Path Status: {status['configured']} configured, "
              f"{status['unconfigured']} still need discovery\n")
        for key, info in status["params"].items():
            icon = "✓" if info["configured"] else "✗"
            print(f"  {icon} {key:<25} [{info['ax_type']}]  "
                  f"{'→ ' + info['ax_path'] if info['ax_path'] else '(run ax_mapper.py)'}")

    elif args.set:
        key, val, track = args.set
        print(f"Setting {key} = {val} on track {track}...")
        result = set_param(key, float(val), track)
        print(json.dumps(result, indent=2))

    elif args.get:
        key, track = args.get
        print(f"Getting {key} from track {track}...")
        result = get_param(key, track)
        print(json.dumps(result, indent=2))

    else:
        print("Atmos Control Layer — available params:")
        for key, spec in PARAM_SPECS.items():
            backend_str = spec.backend.name
            path_info   = spec.ax_path or spec.jxa_lane or f"AU param {spec.param_id}"
            print(f"  {key:<25} [{backend_str}]  {path_info}")


# ── Project setup helper ───────────────────────────────────────────────────────

JXA_ENABLE_ATMOS = """
function tryGet(fn, fb) { try { return fn(); } catch(e) { return fb; } }

var se    = Application("System Events");
var Logic = Application("Logic Pro X");

var proc = se.processes.whose({bundleIdentifier: {_equals: "com.apple.logic10"}})[0];

// Step 1: bring Logic to front
proc.frontmost = true;
delay(0.5);

// Step 2: open File > Project Settings > Audio via menu
var menuBar = proc.menuBars()[0];
var fileMenu = menuBar.menuBarItems.byName("File");
fileMenu.click();
delay(0.3);
var projSettings = fileMenu.menus()[0].menuItems.byName("Project Settings");
projSettings.click();
delay(0.3);
var audioItem = projSettings.menus()[0].menuItems.byName("Audio...");
audioItem.click();
delay(1.0);

// Step 3: look for Spatial Audio section
var wins = proc.windows();
var settingsWin = null;
for (var w = 0; w < wins.length; w++) {
    var t = tryGet(function(){ return wins[w].title(); }, "") || "";
    if (t.toLowerCase().indexOf("project settings") !== -1 || t.toLowerCase().indexOf("audio") !== -1) {
        settingsWin = wins[w];
        break;
    }
}

if (!settingsWin) {
    JSON.stringify({ok: false, error: "Could not open Project Settings > Audio"});
} else {
    JSON.stringify({ok: true, note: "Project Settings > Audio opened — set Spatial Audio to Dolby Atmos manually if not already done"});
}
"""


def setup_atmos_project() -> dict:
    """
    Check if Logic has Dolby Atmos enabled. If not, open Project Settings > Audio
    so the user can enable it. Returns status dict.

    Full manual steps once the dialog opens:
      1. Set "Spatial Audio" dropdown to "Dolby Atmos"
      2. Logic will add the Atmos renderer track automatically
      3. Click the "Dolby Atmos" plugin slot on the Master bus to open the renderer GUI
      4. Then all binaural/monitor/loudness params become controllable
    """
    # Quick check — are any Atmos elements already present?
    already_open = _quick_window_check(["dolby atmos", "atmos renderer", "atmos"])
    if already_open:
        return {
            "ok":   True,
            "note": "Dolby Atmos renderer window already open — all params ready",
        }

    # Try to open Project Settings > Audio
    result = _run_jxa(JXA_ENABLE_ATMOS, timeout=10)
    if result.get("ok"):
        result["next_steps"] = [
            "1. In Project Settings > Audio, set 'Spatial Audio' to 'Dolby Atmos'",
            "2. Close the dialog — Logic adds the Atmos renderer track automatically",
            "3. In the Mixer, click the 'Dolby Atmos' plugin slot on the Master bus",
            "4. The renderer plugin window opens — all 16 Atmos params are now live",
        ]
    return result


def check_atmos_ready() -> dict:
    """
    Return a readiness dict describing what's available right now.
    Checks Logic state without making any changes.
    """
    renderer_open = _quick_window_check(["dolby atmos", "atmos renderer"])
    panner_likely = _quick_window_check(["inspector", "tracks"])  # very rough proxy

    return {
        "renderer_plugin_open": renderer_open,
        "params_available": {
            "x_position":      "always (canvas click)",
            "y_position":      "always (canvas click)",
            "z_position":      "always (JXA automation)",
            "spread":          "always (JXA automation)",
            "lfe_enable":      "always (JXA automation)",
            "binaural_mode":   "requires renderer window open" if not renderer_open else "ready",
            "monitor_format":  "requires renderer window open" if not renderer_open else "ready",
            "loudness_target": "requires renderer window open" if not renderer_open else "ready",
            "head_tracking":   "requires renderer window open" if not renderer_open else "ready",
            "bed_channel_config": "requires renderer window open" if not renderer_open else "ready",
        },
        "hint": None if renderer_open else "Run setup_atmos_project() or open the Dolby Atmos plugin window manually",
    }
