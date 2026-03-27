"""
ax_mapper.py — Dolby Atmos Renderer AX Tree Discovery
Targets the standalone "Dolby Atmos Renderer" process (separate from Logic)
and walks its full accessibility tree, outputting a JSON map of every
addressable element with its AX role, identifier, value, and path.

Run ONCE to generate data/atmos_renderer_ax_map.json, then reference that
map when building atmos_control.py element paths.

Usage:
    python ax_mapper.py                         # full tree dump
    python ax_mapper.py --find "binaural"       # search for elements by label
    python ax_mapper.py --click "binaural"      # discover + click (test mode)
    python ax_mapper.py --watch                 # live-watch tree changes
"""

import subprocess
import json
import sys
import argparse
import time
from pathlib import Path

REPO_ROOT   = Path(__file__).resolve().parents[3]
OUTPUT_PATH = REPO_ROOT / "data" / "atmos_renderer_ax_map.json"

# ── Renderer process names — auto-extended at runtime ─────────────────────────
# Logic Pro hosts the 3D Object Panner UI internally (INS_119_3dObjectControl).
# A standalone Dolby Atmos Renderer only exists if installed separately from Dolby.
RENDERER_PROCESS_NAMES = [
    "Logic Pro X",               # Primary — all Atmos panner UI lives here
    "Logic Pro",
    "Dolby Atmos Renderer",      # Standalone renderer (if separately installed)
    "Dolby Atmos Music Panner",
    "DAP",
    "Dolby Audio",
]


def discover_renderer_process() -> list:
    """Scan running processes for Logic Pro and any Dolby/Atmos-related process."""
    import subprocess as _sp
    result = _sp.run(["ps", "axo", "comm"], capture_output=True, text=True)
    for line in result.stdout.splitlines():
        name = line.strip().split("/")[-1]
        if any(kw in name.lower() for kw in ["dolby", "atmos", "logic"]):
            if name not in RENDERER_PROCESS_NAMES and name:
                RENDERER_PROCESS_NAMES.append(name)
    return RENDERER_PROCESS_NAMES


# ── JXA: walk full AX tree of the renderer process ───────────────────────────
JXA_FULL_TREE = r"""
ObjC.import('ApplicationServices');

// Logic Pro X requires uiElements() — AXChildren() is blocked by the app sandbox
function tryGet(fn, fallback) { try { return fn(); } catch(e) { return fallback; } }

function fourPath(el, depth) {
    try {
        var role    = tryGet(function(){ return el.role(); }, "");
        var title   = tryGet(function(){ return el.title(); }, "");
        var ident   = tryGet(function(){ return el.identifier(); }, "");
        var value   = tryGet(function(){ return String(el.value()); }, "");
        var desc    = tryGet(function(){ return el.description(); }, "");
        var enabled = tryGet(function(){ return el.enabled(); }, true);
        var children = [];

        var kids = tryGet(function(){ return el.uiElements(); }, []);

        if (depth > 0) {
            for (var i = 0; i < kids.length; i++) {
                try {
                    children.push(fourPath(kids[i], depth - 1));
                } catch(e) {
                    children.push({"error": String(e), "index": i});
                }
            }
        }

        return {
            role:     role,
            title:    title,
            ident:    ident,
            value:    value,
            desc:     desc,
            enabled:  enabled,
            children: children
        };
    } catch(e) {
        return {"error": String(e)};
    }
}

// Find renderer process
var se = Application("System Events");
var target = null;
var processNames = {process_names};

// Try Logic Pro by bundle ID first (most reliable), then by name
var logicProc = null;
try {
    var byBundle = se.processes.whose({bundleIdentifier: {_equals: "com.apple.logic10"}});
    if (byBundle.length > 0) logicProc = byBundle[0];
} catch(e) {}

if (logicProc) {
    target = logicProc;
} else {
    for (var i = 0; i < processNames.length; i++) {
        try {
            var procs = se.processes.whose({name: {_equals: processNames[i]}});
            if (procs.length > 0) { target = procs[0]; break; }
        } catch(e) {}
    }
}

if (!target) {
    JSON.stringify({
        error: "Renderer process not found. Make sure Logic Pro is open with a Dolby Atmos project.",
        searched: processNames
    });
} else {
    var windows = [];
    try {
        var wins = target.windows();
        for (var w = 0; w < wins.length; w++) {
            windows.push({
                window_index: w,
                title: tryGet(function(){ return wins[w].name(); }, ""),
                tree: fourPath(wins[w], 8)
            });
        }
    } catch(e) {
        windows = [{error: String(e)}];
    }

    JSON.stringify({
        process: tryGet(function(){ return target.name(); }, "Logic Pro X"),
        pid:     tryGet(function(){ return target.unixId(); }, 0),
        windows: windows
    });
}
"""

# ── JXA: search elements by substring match ──────────────────────────────────
JXA_FIND_ELEMENTS = r"""
function flatten(el, path, results, query) {
    try {
        function tryGet(fn, fb) { try { return fn(); } catch(e) { return fb; } }
        var role  = tryGet(function(){ return el.role(); }, "");
        var title = tryGet(function(){ return el.title(); }, "");
        var ident = tryGet(function(){ return el.identifier(); }, "");
        var value = tryGet(function(){ return String(el.value()); }, "");
        var desc  = tryGet(function(){ return el.description(); }, "");

        var q = query.toLowerCase();
        var hit = title.toLowerCase().includes(q) ||
                  ident.toLowerCase().includes(q) ||
                  value.toLowerCase().includes(q) ||
                  desc.toLowerCase().includes(q);

        if (hit) {
            var pos  = tryGet(function(){ return String(el.position()); }, "");
            var size = tryGet(function(){ return String(el.size()); }, "");
            results.push({path: path, role: role, title: title, ident: ident, value: value, desc: desc, pos: pos, size: size});
        }

        // Logic Pro X: use uiElements() not AXChildren()
        var kids = tryGet(function(){ return el.uiElements(); }, []);
        for (var i = 0; i < kids.length; i++) {
            flatten(kids[i], path + " > child[" + i + "]", results, query);
        }
    } catch(e) {}
}

var se = Application("System Events");
var target = null;
var processNames = {process_names};

try {
    var byBundle = se.processes.whose({bundleIdentifier: {_equals: "com.apple.logic10"}});
    if (byBundle.length > 0) target = byBundle[0];
} catch(e) {}
if (!target) {
    for (var i = 0; i < processNames.length; i++) {
        try {
            var procs = se.processes.whose({name: {_equals: processNames[i]}});
            if (procs.length > 0) { target = procs[0]; break; }
        } catch(e) {}
    }
}

if (!target) {
    JSON.stringify({error: "Renderer process not found", searched: processNames});
} else {
    var results = [];
    var wins = [];
    try { wins = target.windows(); } catch(e) {}
    for (var w = 0; w < wins.length; w++) {
        flatten(wins[w], "window[" + w + "]", results, "{query}");
    }
    JSON.stringify({process: target.name(), matches: results});
}
"""

# ── JXA: click element at a known AX path ────────────────────────────────────
JXA_CLICK_PATH = r"""
var se = Application("System Events");
var processNames = {process_names};
var target = null;
for (var i = 0; i < processNames.length; i++) {
    try {
        var procs = se.processes.whose({name: {_equals: processNames[i]}});
        if (procs.length > 0) { target = procs[0]; break; }
    } catch(e) {}
}
if (!target) {
    JSON.stringify({error: "Renderer not found"});
} else {
    try {
        // Navigate path: {path_steps}
        var el = target.windows[{window_index}];
        {navigation}
        el.AXPress();
        JSON.stringify({success: true, element: el.AXTitle()});
    } catch(e) {
        JSON.stringify({error: String(e)});
    }
}
"""


def run_jxa(script: str) -> dict:
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True
    )
    output = result.stdout.strip()
    if not output:
        return {"error": result.stderr.strip() or "empty output"}
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return {"raw": output, "stderr": result.stderr}


def dump_full_tree() -> dict:
    print("Targeting Dolby Atmos Renderer process...")
    print("(Logic Pro must be open with an Atmos project loaded)")
    script = JXA_FULL_TREE.replace(
        "{process_names}",
        json.dumps(RENDERER_PROCESS_NAMES)
    )
    return run_jxa(script)


def find_elements(query: str) -> dict:
    script = (JXA_FIND_ELEMENTS
              .replace("{process_names}", json.dumps(RENDERER_PROCESS_NAMES))
              .replace("{query}", query))
    return run_jxa(script)


def save_map(data: dict):
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(data, f, indent=2)
    print(f"Saved AX map → {OUTPUT_PATH}")


def pretty_print_tree(node: dict, indent: int = 0, max_depth: int = 6):
    if indent > max_depth * 2:
        return
    pad = "  " * indent
    role  = node.get("role", "")
    title = node.get("title", "")
    ident = node.get("ident", "")
    value = node.get("value", "")
    err   = node.get("error", "")

    if err:
        print(f"{pad}[ERR] {err}")
        return

    label = title or ident or value or "(unnamed)"
    print(f"{pad}{role:<25} {label[:50]}")

    for child in node.get("children", []):
        pretty_print_tree(child, indent + 1, max_depth)


def extract_important_elements(data: dict) -> list[dict]:
    """Walk the map and pull out buttons, checkboxes, popups, sliders."""
    important_roles = {
        "AXButton", "AXCheckBox", "AXPopUpButton",
        "AXComboBox", "AXSlider", "AXRadioButton",
        "AXSegmentedControl", "AXMenuButton"
    }
    found = []

    def walk(node, path):
        role = node.get("role", "")
        if role in important_roles:
            found.append({
                "path":    path,
                "role":    role,
                "title":   node.get("title", ""),
                "ident":   node.get("ident", ""),
                "value":   node.get("value", ""),
                "enabled": node.get("enabled", True)
            })
        for i, child in enumerate(node.get("children", [])):
            walk(child, path + f" > child[{i}]")

    for w_idx, win in enumerate(data.get("windows", [])):
        walk(win.get("tree", {}), f"window[{w_idx}]")

    return found


def watch_mode(interval: float = 2.0):
    """Continuously re-dump and diff the tree — useful for watching UI changes."""
    print(f"Watch mode (interval={interval}s). Press Ctrl+C to stop.\n")
    prev_elements = []
    while True:
        try:
            data = dump_full_tree()
            if "error" not in data:
                elements = extract_important_elements(data)
                if elements != prev_elements:
                    print(f"\n[{time.strftime('%H:%M:%S')}] Tree changed — {len(elements)} interactive elements:")
                    for el in elements:
                        print(f"  {el['role']:<25} {el['title'] or el['ident']:<35} = {el['value']}")
                    prev_elements = elements
                else:
                    print(f"[{time.strftime('%H:%M:%S')}] No change", end="\r")
            else:
                print(f"[{time.strftime('%H:%M:%S')}] {data['error']}", end="\r")
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\nWatch mode stopped.")
            break


def main():
    parser = argparse.ArgumentParser(description="Atmos Renderer AX Tree Mapper")
    parser.add_argument("--find",  metavar="QUERY",
                        help="Search for elements matching query string")
    parser.add_argument("--watch", action="store_true",
                        help="Continuously monitor tree for changes")
    parser.add_argument("--load",  action="store_true",
                        help="Load from existing JSON map")
    parser.add_argument("--elements", action="store_true",
                        help="Print only interactive elements (buttons, sliders, etc)")
    args = parser.parse_args()

    if args.watch:
        watch_mode()
        return

    if args.find:
        print(f"Searching for '{args.find}'...")
        result = find_elements(args.find)
        if "error" in result:
            print(f"Error: {result['error']}")
        else:
            matches = result.get("matches", [])
            print(f"Found {len(matches)} matches in process '{result.get('process', '?')}':")
            for m in matches:
                print(f"  [{m['role']:<20}] {m['title'] or m['ident']:<35} = {m['value']}")
                print(f"    path: {m['path']}")
        return

    # Full dump
    if args.load and OUTPUT_PATH.exists():
        print(f"Loading from {OUTPUT_PATH}")
        with open(OUTPUT_PATH) as f:
            data = json.load(f)
    else:
        data = dump_full_tree()
        if "error" in data:
            print(f"Error: {data['error']}")
            print("\nTroubleshooting:")
            print("  1. Logic Pro must be open")
            print("  2. An Atmos session must be loaded (Atmos renderer will be running)")
            print("  3. Accessibility must be enabled for Terminal in System Preferences")
            print(f"  4. Searched for processes: {RENDERER_PROCESS_NAMES}")
            print("\n  To find the real process name:")
            print("  ps aux | grep -i atmos | grep -v grep")
            sys.exit(1)
        save_map(data)

    if args.elements:
        elements = extract_important_elements(data)
        print(f"\n{len(elements)} interactive elements found:\n")
        for el in elements:
            status = "" if el["enabled"] else " [disabled]"
            print(f"  {el['role']:<25} {(el['title'] or el['ident']):<40} = {el['value']}{status}")
            print(f"    {el['path']}")
    else:
        print(f"\nProcess: {data.get('process', '?')} (PID {data.get('pid', '?')})")
        print(f"Windows: {len(data.get('windows', []))}\n")
        for win in data.get("windows", []):
            print(f"Window: {win.get('title', '(untitled)')}")
            pretty_print_tree(win.get("tree", {}), max_depth=5)


if __name__ == "__main__":
    main()
