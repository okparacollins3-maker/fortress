"""
au_enum.py — Dolby Atmos AU Parameter Enumerator
Auto-discovers the correct AudioUnit component codes via auval, then dumps
every parameter on the Dolby Atmos 3D Object Panner.
Output saved to data/atmos_au_params.json.

Usage:
    python au_enum.py                  # auto-discover + dump all params
    python au_enum.py --verify         # full param report
    python au_enum.py --probe          # just show installed Dolby AUs
"""

import subprocess
import json
import re
import sys
import argparse
from pathlib import Path

REPO_ROOT   = Path(__file__).resolve().parents[3]
OUTPUT_PATH = REPO_ROOT / "data" / "atmos_au_params.json"

ATMOS_CANDIDATES = [
    # Apple's built-in panners (Logic's Atmos 3D Object Panner is AUSoundFieldPanner)
    ("aupn",  "ambi",   "appl", "Apple: AUSoundFieldPanner (3D Object Panner)"),
    ("aupn",  "hrtf",   "appl", "Apple: HRTFPanner (Binaural)"),
    ("aupn",  "sphr",   "appl", "Apple: AUSphericalHeadPanner"),
    ("aupn",  "vbas",   "appl", "Apple: AUVectorPanner"),
    # Legacy Dolby-signed candidates (only present if standalone Dolby renderer installed)
    ("aupn",  "3obj",   "Dlby", "Dolby Atmos 3D Object Panner"),
    ("aupn",  "atmp",   "Dlby", "Dolby Atmos Music Panner"),
    ("aupn",  "3dob",   "Dlby", "Dolby 3D Object"),
    ("aupn",  "dap ",   "Dlby", "Dolby Audio Plugin Panner"),
    ("aupn",  "atms",   "Dlby", "Atmos Panner"),
    ("aufx",  "DoAt",   "Dlby", "Dolby Atmos (effect)"),
    ("aupn",  "dat3",   "Dlby", "Dolby Atmos 3D"),
]


def probe_installed_dolby_aus() -> list[dict]:
    result = subprocess.run(["auval", "-a"], capture_output=True, text=True)
    pattern = re.compile(r"^\s*(\S{4})\s+(\S{4})\s+(\S{4})\s+-\s+(.+)$")
    found = []
    for line in result.stdout.splitlines():
        m = pattern.match(line)
        if m:
            t, s, mfr, name = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            # Match Apple's built-in Atmos/spatial panners AND any Dolby-signed AUs
            is_apple_spatial = mfr.lower() == "appl" and t == "aupn" and s in ("ambi", "hrtf", "sphr", "vbas")
            is_dolby = mfr.lower() in ("dlby",) or "atmos" in name.lower() or "dolby" in name.lower()
            if is_apple_spatial or is_dolby:
                found.append({"type": t, "subtype": s, "mfr": mfr, "name": name})
    return found


def _probe_swift_candidates() -> tuple:
    candidates_str = ",\n    ".join(
        f'("{t}", "{s}", "{m}")' for t, s, m, _ in ATMOS_CANDIDATES
    )
    swift = f"""
import Foundation
import AudioToolbox

func fourCC(_ s: String) -> OSType {{
    let b = Array(s.utf8.prefix(4))
    return b.reduce(0) {{ ($0 << 8) | OSType($1) }}
}}

let candidates: [(String, String, String)] = [
    {candidates_str}
]

for (t, s, m) in candidates {{
    var desc = AudioComponentDescription(
        componentType: fourCC(t), componentSubType: fourCC(s),
        componentManufacturer: fourCC(m), componentFlags: 0, componentFlagsMask: 0)
    if AudioComponentFindNext(nil, &desc) != nil {{
        print("\\(t)|\\(s)|\\(m)")
        exit(0)
    }}
}}
print("NOTFOUND")
"""
    Path("/tmp/atmos_probe.swift").write_text(swift)
    cr = subprocess.run(["swiftc", "/tmp/atmos_probe.swift", "-o", "/tmp/atmos_probe"],
                        capture_output=True, text=True)
    if cr.returncode != 0:
        raise RuntimeError(f"Swift probe compile failed:\n{cr.stderr}")
    r = subprocess.run(["/tmp/atmos_probe"], capture_output=True, text=True)
    out = r.stdout.strip()
    if out == "NOTFOUND" or not out:
        raise RuntimeError(
            "No Atmos AU found.\n"
            "Logic Pro's 3D Object Panner (aupn ambi appl) requires Logic to be running.\n"
            "Open Logic Pro with an Atmos project, then re-run with --jxa flag."
        )
    return tuple(out.split("|"))


def auto_discover_component() -> tuple:
    print("Probing installed Dolby AudioUnits...")
    installed = probe_installed_dolby_aus()

    if installed:
        print(f"  Found {len(installed)}:")
        for au in installed:
            print(f"    [{au['type']}  {au['subtype']}  {au['mfr']}]  {au['name']}")
        for kw in ["atmos", "3d object", "object panner", "music panner", "panner"]:
            for au in installed:
                if kw in au["name"].lower():
                    print(f"  Using: [{au['type']}  {au['subtype']}  {au['mfr']}]  {au['name']}")
                    return au["type"], au["subtype"], au["mfr"]
        au = installed[0]
        return au["type"], au["subtype"], au["mfr"]

    print("  auval found nothing — trying direct component probe...")
    return _probe_swift_candidates()


SWIFT_ENUM_TEMPLATE = r"""
import Foundation
import AudioToolbox

func fourCC(_ s: String) -> OSType {
    let b = Array(s.utf8.prefix(4))
    return b.reduce(0) { ($0 << 8) | OSType($1) }
}

var compDesc = AudioComponentDescription(
    componentType:         fourCC("__TYPE__"),
    componentSubType:      fourCC("__SUBTYPE__"),
    componentManufacturer: fourCC("__MFR__"),
    componentFlags: 0, componentFlagsMask: 0)

guard let comp = AudioComponentFindNext(nil, &compDesc) else {
    print("{\"error\": \"component not found\"}")
    exit(1)
}

var auRef: AudioComponentInstance?
AudioComponentInstanceNew(comp, &auRef)
guard let au = auRef else {
    print("{\"error\": \"instantiation failed\"}")
    exit(1)
}
AudioUnitInitialize(au)

var paramCount: UInt32 = 0
var sz = UInt32(MemoryLayout<UInt32>.size)
AudioUnitGetProperty(au, kAudioUnitProperty_ParameterList,
                     kAudioUnitScope_Global, 0, &paramCount, &sz)

let n = Int(paramCount)
if n == 0 {
    print("{\"error\": \"no params — component only exposes params inside Logic's audio engine\"}")
    exit(0)
}

let paramList = UnsafeMutablePointer<AudioUnitParameterID>.allocate(capacity: n)
var byteCount = UInt32(n * MemoryLayout<AudioUnitParameterID>.size)
AudioUnitGetProperty(au, kAudioUnitProperty_ParameterList,
                     kAudioUnitScope_Global, 0, paramList, &byteCount)

var results: [[String: Any]] = []

for i in 0..<n {
    let paramID = paramList[i]
    var info = AudioUnitParameterInfo()
    var infoSize = UInt32(MemoryLayout<AudioUnitParameterInfo>.size)
    guard AudioUnitGetProperty(au, kAudioUnitProperty_ParameterInfo,
                               kAudioUnitScope_Global, paramID,
                               &info, &infoSize) == noErr else { continue }

    var cur: AudioUnitParameterValue = 0
    AudioUnitGetParameter(au, paramID, kAudioUnitScope_Global, 0, &cur)

    // flag bit 29 = HasCFNameString, bit 1 = IsWritable
    let rawFlags = info.flags.rawValue
    let hasCFName = (rawFlags & (1 << 29)) != 0
    let writable  = (rawFlags & (1 << 1))  != 0

    let name: String
    if hasCFName, let cf = info.cfNameString {
        name = cf.takeRetainedValue() as String
    } else {
        name = withUnsafeBytes(of: info.name) {
            String(bytes: $0.prefix(while: { $0 != 0 }), encoding: .utf8) ?? "param_\(paramID)"
        }
    }

    let unitRaw = info.unit.rawValue
    let unit: String
    switch unitRaw {
    case 4:  unit = "linear_gain"
    case 7:  unit = "dB"
    case 8:  unit = "percent"
    case 5:  unit = "degrees"
    case 3:  unit = "Hz"
    case 2:  unit = "seconds"
    case 12: unit = "boolean"
    case 10: unit = "indexed"
    case 11: unit = "pan"
    default: unit = "generic(\(unitRaw))"
    }

    results.append([
        "id": paramID, "name": name, "unit": unit,
        "min": info.minValue, "max": info.maxValue,
        "default": info.defaultValue, "current": cur,
        "automatable": writable,
        "clump_id": info.clumpID,
    ] as [String: Any])
}

paramList.deallocate()
AudioComponentInstanceDispose(au)

if let json = try? JSONSerialization.data(withJSONObject: results, options: .prettyPrinted),
   let str = String(data: json, encoding: .utf8) { print(str) }
"""


# JXA script that enumerates 3D Object Panner params while Logic is running
# Requires Logic to be open with a track that has the 3D Object Panner active
JXA_ENUM_LOGIC_PARAMS = """
var se = Application("System Events");
var logicProcs = se.processes.whose({name: {_equals: "Logic Pro X"}});
if (!logicProcs.length) {
    logicProcs = se.processes.whose({name: {_equals: "Logic Pro"}});
}
if (!logicProcs.length) {
    JSON.stringify({error: "Logic Pro is not running"});
} else {
    // Search for INS_119_3dObjectControl elements across all windows
    var logic = logicProcs[0];
    var results = [];
    function walk(el, path, depth) {
        if (depth > 12) return;
        try {
            var ident = "";
            var role = "";
            var title = "";
            var value = "";
            try { ident = el.AXIdentifier() || ""; } catch(e) {}
            try { role  = el.AXRole() || ""; }       catch(e) {}
            try { title = el.AXTitle() || ""; }       catch(e) {}
            try { value = String(el.AXValue() || ""); } catch(e) {}

            var hit = ident.indexOf("INS_119") >= 0 ||
                      ident.indexOf("INS_098") >= 0 ||
                      ident.indexOf("GMM_036") >= 0 ||
                      title.toLowerCase().indexOf("3d object") >= 0 ||
                      title.toLowerCase().indexOf("atmos") >= 0 ||
                      title.toLowerCase().indexOf("binaural") >= 0;
            if (hit) {
                results.push({path: path, role: role, ident: ident, title: title, value: value});
            }

            var kids = [];
            try { kids = el.AXChildren() || []; } catch(e) {}
            for (var i = 0; i < kids.length; i++) {
                walk(kids[i], path + " > child[" + i + "]", depth + 1);
            }
        } catch(e) {}
    }
    var wins = [];
    try { wins = logic.windows(); } catch(e) {}
    for (var w = 0; w < wins.length; w++) {
        walk(wins[w], "window[" + w + "]", 0);
    }
    JSON.stringify({process: "Logic Pro X", atmos_elements: results, window_count: wins.length});
}
"""


def enumerate_via_jxa() -> list[dict]:
    """Enumerate 3D Object Panner AX elements while Logic Pro is running."""
    print("Scanning Logic Pro AX tree for Atmos/3D Object Panner elements...")
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", JXA_ENUM_LOGIC_PARAMS],
        capture_output=True, text=True, timeout=20
    )
    raw = result.stdout.strip()
    if not raw:
        raise RuntimeError(f"JXA returned nothing.\nstderr: {result.stderr}")
    data = json.loads(raw)
    if "error" in data:
        raise RuntimeError(data["error"])
    elements = data.get("atmos_elements", [])
    print(f"  Found {len(elements)} Atmos-related AX elements in {data.get('window_count', 0)} windows")
    return elements


def run_enumeration(t: str, s: str, m: str) -> list[dict]:
    source = (SWIFT_ENUM_TEMPLATE
              .replace("__TYPE__",    t)
              .replace("__SUBTYPE__", s)
              .replace("__MFR__",     m))
    Path("/tmp/atmos_au_enum.swift").write_text(source)

    print("Compiling enumerator...")
    cr = subprocess.run(["swiftc", "/tmp/atmos_au_enum.swift", "-o", "/tmp/atmos_au_enum"],
                        capture_output=True, text=True)
    if cr.returncode != 0:
        raise RuntimeError(f"Compile failed:\n{cr.stderr}")

    print(f"Enumerating [{t}  {s}  {m}]...")
    rr = subprocess.run(["/tmp/atmos_au_enum"], capture_output=True, text=True)
    if rr.returncode != 0:
        raise RuntimeError(f"Enumeration failed:\n{rr.stderr}")
    return json.loads(rr.stdout)


def save_params(params: list[dict], comp_info: dict):
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump({"component": comp_info, "params": params}, f, indent=2)
    print(f"Saved {len(params)} params → {OUTPUT_PATH}")


def print_report(params: list[dict]):
    print(f"\n{'ID':>4}  {'Name':<30} {'Unit':<14} {'Min':>8} {'Max':>8} {'Default':>8}  W?")
    print("-" * 78)
    for p in sorted(params, key=lambda x: x["id"]):
        w = "W" if p["automatable"] else " "
        print(f"  {p['id']:>3}  {p['name']:<30} {p['unit']:<14} "
              f"{p['min']:>8.3f} {p['max']:>8.3f} {p['default']:>8.3f}  {w}")

    print(f"\n# Paste into atmos_control.py AU_PARAM dict:")
    for p in sorted(params, key=lambda x: x["id"]):
        key = re.sub(r"[^a-z0-9]+", "_", p["name"].lower()).strip("_")
        print(f'    "{key}": {p["id"]},  # {p["unit"]}  [{p["min"]} – {p["max"]}]')


def main():
    parser = argparse.ArgumentParser(
        description="Dolby Atmos AU Parameter Enumerator",
        epilog=(
            "Logic's 3D Object Panner (aupn ambi appl) only exposes parameters\n"
            "inside Logic's audio engine. Use --jxa when Logic is open with\n"
            "an Atmos project to discover AX element paths instead."
        )
    )
    parser.add_argument("--probe",  action="store_true",
                        help="List installed Atmos/spatial AUs (auval scan)")
    parser.add_argument("--load",   action="store_true",
                        help="Load and print from cached data/atmos_au_params.json")
    parser.add_argument("--jxa",    action="store_true",
                        help="Scan Logic Pro AX tree for 3D Object Panner elements (Logic must be open)")
    args = parser.parse_args()

    if args.probe:
        aus = probe_installed_dolby_aus()
        if aus:
            for au in aus:
                print(f"  [{au['type']}  {au['subtype']}  {au['mfr']}]  {au['name']}")
        else:
            print("None found via auval. Logic's panner is aupn/ambi/appl — internal to Logic's engine.")
        return

    if args.jxa:
        try:
            elements = enumerate_via_jxa()
        except RuntimeError as e:
            print(f"Error: {e}")
            print("\nTo use --jxa: open Logic Pro with an Atmos project,")
            print("open a track's 3D Object Panner, then re-run this command.")
            return
        if elements:
            print(f"\nAtmos AX elements found — paste into ax_mapper.py / atmos_control.py AX_PATHS:\n")
            for el in elements:
                print(f"  [{el['role']:<20}] ident={el['ident']:<30} title={el['title']}")
                print(f"    path: {el['path']}")
        else:
            print("No Atmos elements found. Open Logic with an Atmos project and open the 3D Object Panner.")
        return

    if args.load and OUTPUT_PATH.exists():
        with open(OUTPUT_PATH) as f:
            data = json.load(f)
        params = data.get("params", data)
    else:
        t, s, m = auto_discover_component()
        params = run_enumeration(t, s, m)
        save_params(params, {"type": t, "subtype": s, "mfr": m})

    print_report(params)


if __name__ == "__main__":
    main()
