"""
atmos_integration.py — Fortress Atmos Module Installer, Wiring Guide + Intent Handler

Wires the Atmos control layer into the existing Fortress NLP pipeline.
Run this once to integrate; run with --check to verify wiring status.

Usage:
    python atmos_integration.py          # install and print status
    python atmos_integration.py --check  # verify integration only
    python atmos_integration.py --test   # run live NLP→control smoke test
"""

import sys
import json
import subprocess
from pathlib import Path
from typing import Optional

# Resolve from this file's location — works in main repo and in git worktrees
FORTRESS_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT      = FORTRESS_ROOT / "src" / "logic"
ATMOS_DIR     = SRC_ROOT / "atmos"
DATA_DIR      = FORTRESS_ROOT / "data"

# Files this module provides
MODULE_FILES = [
    "au_enum.py",
    "ax_mapper.py",
    "atmos_control.py",
    "atmos_nlp_vocab.py",
    "atmos_integration.py",
    "__init__.py",
]


# ── Step 1: Verify directory structure ───────────────────────────────────────

def check_directories() -> dict:
    checks = {
        "fortress_root":  FORTRESS_ROOT.exists(),
        "src_logic":      SRC_ROOT.exists(),
        "atmos_dir":      ATMOS_DIR.exists(),
        "data_dir":       DATA_DIR.exists(),
        "waves_dir":      (SRC_ROOT / "waves").exists(),
    }
    return checks


# ── Step 2: Verify module files present ──────────────────────────────────────

def check_files() -> dict:
    return {f: (ATMOS_DIR / f).exists() for f in MODULE_FILES}


# ── Step 3: Verify AU enum data exists ───────────────────────────────────────

def check_au_data() -> dict:
    au_path = DATA_DIR / "atmos_au_params.json"
    ax_path = DATA_DIR / "atmos_renderer_ax_map.json"
    return {
        "au_params_json":     au_path.exists(),
        "ax_map_json":        ax_path.exists(),
        "au_param_count":     len(json.load(open(au_path))) if au_path.exists() else 0,
        "ax_map_has_paths":   (ax_path.exists() and
                               "fortress_paths" in json.load(open(ax_path))),
    }


# ── Step 4: Verify NLP pipeline integration ──────────────────────────────────

def check_nlp_integration() -> dict:
    """Check that bridge.py (primary) or fortress_waves_parser.py imports the atmos handler."""
    bridge = SRC_ROOT / "bridge.py"
    waves_parser = SRC_ROOT / "waves" / "fortress_waves_parser.py"

    # Primary integration point: bridge.py
    if bridge.exists():
        content = bridge.read_text()
        if "handle_atmos_intent" in content or "spatial_audio" in content:
            return {
                "bridge_has_atmos":          True,
                "imports_atmos_integration": "atmos_integration" in content,
                "handles_spatial_audio":     "spatial_audio" in content,
            }

    # Fallback: waves parser
    if waves_parser.exists():
        content = waves_parser.read_text()
        return {
            "waves_parser_exists":       True,
            "imports_atmos_vocab":       "atmos_nlp_vocab" in content,
            "imports_atmos_control":     "atmos_control" in content,
            "has_atmos_intent_handler":  "atmos" in content.lower(),
        }

    return {"bridge_has_atmos": False, "waves_parser_exists": False}


# ── handle_atmos_intent — importable NLP → execute pipeline ──────────────────

def handle_atmos_intent(text: str, track_name: str = "FRTRS_ATMOS_OBJ") -> dict:
    """
    Parse and execute an Atmos NLP command.

    Args:
        text:       Natural-language command, e.g. "move hi hat overhead"
        track_name: Default Logic track name if no track hint in the command

    Returns:
        {matched, param_key, value, track, result}  — or {matched: False}
    """
    from .atmos_nlp_vocab import parse_atmos_command
    from .atmos_control   import set_param

    parsed = parse_atmos_command(text)
    if not parsed:
        return {"matched": False}

    if parsed.get("needs_value"):
        return {
            "matched":       True,
            "param_key":     parsed["param_key"],
            "needs_value":   True,
            "clarification": f"What value for {parsed['param_key']}?",
        }

    track = track_name
    if parsed.get("track_hint"):
        track = f"FRTRS_{parsed['track_hint'].upper().replace(' ', '_')}"

    result = set_param(
        param_key  = parsed["param_key"],
        value      = parsed["value"],
        track_name = track,
        normalized = True,
    )
    return {
        "matched":   True,
        "param_key": parsed["param_key"],
        "value":     parsed["value"],
        "track":     track,
        "result":    result,
    }


# ── Step 5: Integration snippet for fortress_waves_parser.py ─────────────────

PARSER_INTEGRATION_SNIPPET = '''
# ── Atmos integration — added by atmos_integration.py ────────────────────────
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from atmos.atmos_nlp_vocab import parse_atmos_command
from atmos.atmos_control   import set_param, set_position_3d, configure_renderer

def handle_atmos_intent(text: str, track_name: str = "FRTRS_ATMOS_OBJ") -> dict:
    """
    Try to parse and execute an Atmos NLP command.
    Returns dict with success/error — drops straight into Fortress intent pipeline.
    """
    parsed = parse_atmos_command(text)
    if not parsed:
        return {"matched": False}

    if parsed.get("needs_value"):
        return {
            "matched":        True,
            "param_key":      parsed["param_key"],
            "needs_value":    True,
            "clarification":  f"What value for {parsed['param_key']}?"
        }

    # Resolve track from hint or default
    track = track_name
    if parsed.get("track_hint"):
        track = f"FRTRS_{parsed['track_hint'].upper().replace(' ', '_')}"

    result = set_param(
        param_key  = parsed["param_key"],
        value      = parsed["value"],
        track_name = track,
        normalized = True,
    )
    return {
        "matched":    True,
        "param_key":  parsed["param_key"],
        "value":      parsed["value"],
        "track":      track,
        "result":     result,
    }
# ── end Atmos integration ─────────────────────────────────────────────────────
'''


def inject_parser_integration():
    """Add the Atmos handler to fortress_waves_parser.py if not already present."""
    waves_parser = SRC_ROOT / "waves" / "fortress_waves_parser.py"
    if not waves_parser.exists():
        print(f"  SKIP: {waves_parser} not found")
        return False

    content = waves_parser.read_text()
    if "handle_atmos_intent" in content:
        print("  SKIP: atmos integration already present in fortress_waves_parser.py")
        return True

    with open(waves_parser, "a") as f:
        f.write("\n\n" + PARSER_INTEGRATION_SNIPPET)
    print(f"  Injected Atmos handler into {waves_parser}")
    return True


# ── __init__.py for the atmos package ────────────────────────────────────────

INIT_CONTENT = '''"""
src/logic/atmos — Dolby Atmos control layer for Fortress Brain

Exports:
    set_param(param_key, value, track_name)  — set any Atmos param
    set_position_3d(x, y, z, track_name)     — set XYZ in one call
    configure_renderer(settings)             — set renderer settings dict
    parse_atmos_command(text)                — NLP → param_key + value
    handle_atmos_intent(text, track_name)    — full NLP → execute pipeline
"""
from .atmos_control   import set_param, set_position_3d, configure_renderer, get_param
from .atmos_nlp_vocab import parse_atmos_command, resolve_param_key, resolve_value
'''


def write_init():
    init_path = ATMOS_DIR / "__init__.py"
    if not init_path.exists():
        init_path.write_text(INIT_CONTENT)
        print(f"  Wrote {init_path}")
    else:
        print(f"  SKIP: __init__.py already exists")


# ── Master status report ──────────────────────────────────────────────────────

def print_status():
    print("\n═══ Fortress Atmos Integration Status ═══\n")

    print("1. Directory structure")
    dirs = check_directories()
    for k, v in dirs.items():
        print(f"   {'✓' if v else '✗'} {k}")

    print("\n2. Module files in src/logic/atmos/")
    files = check_files()
    for f, exists in files.items():
        print(f"   {'✓' if exists else '✗'} {f}")

    print("\n3. Discovery data in data/")
    try:
        data = check_au_data()
        print(f"   {'✓' if data['au_params_json'] else '✗'} atmos_au_params.json"
              f"  ({data['au_param_count']} params)")
        print(f"   {'✓' if data['ax_map_json'] else '✗'} atmos_renderer_ax_map.json"
              f"  ({'paths configured' if data['ax_map_has_paths'] else 'needs fortress_paths key'})")
    except Exception as e:
        print(f"   (data check error: {e})")

    print("\n4. NLP pipeline integration")
    try:
        nlp = check_nlp_integration()
        for k, v in nlp.items():
            print(f"   {'✓' if v else '✗'} {k}")
    except Exception as e:
        print(f"   (NLP check error: {e})")

    print("\n═══ Next Steps ═══\n")

    dirs_ok  = all(dirs.values())
    files_ok = all(files.values())

    if not dirs_ok or not files_ok:
        print("  1. Copy atmos/ module files to ~/trap-machine/fortress/src/logic/atmos/")

    try:
        au_ok = check_au_data()["au_params_json"]
    except:
        au_ok = False

    if not au_ok:
        print("  2. Run AU enumeration (Logic does NOT need to be open):")
        print("     cd ~/trap-machine/fortress && source venv311fixed/bin/activate")
        print("     python src/logic/atmos/au_enum.py --verify")
        print()
        print("  3. Run AX tree discovery (Logic + Atmos session MUST be open):")
        print("     python src/logic/atmos/ax_mapper.py")
        print("     python src/logic/atmos/ax_mapper.py --elements")
        print("     python src/logic/atmos/ax_mapper.py --find binaural")
        print()
        print("  4. Add discovered paths to data/atmos_renderer_ax_map.json:")
        print('     Add a "fortress_paths" key like:')
        print('     {')
        print('       "fortress_paths": {')
        print('         "binaural_mode":  "window[0] > child[2] > child[0]",')
        print('         "monitor_format": "window[0] > child[2] > child[1]"')
        print('       }')
        print('     }')
        print()
        print("  5. Run integration installer:")
        print("     python src/logic/atmos/atmos_integration.py")
    else:
        print("  All good — run --test to smoke test the full pipeline.")


def run_smoke_test():
    """Send a few test commands through the full NLP → control pipeline."""
    print("\n═══ Smoke Test ═══\n")

    # Import here so we can test even if not installed
    sys.path.insert(0, str(FORTRESS_ROOT / "src"))
    try:
        from logic.atmos.atmos_nlp_vocab import parse_atmos_command
        print("✓ Import successful\n")
    except ImportError as e:
        print(f"✗ Import failed: {e}")
        print("  Make sure files are in src/logic/atmos/ and __init__.py exists")
        return

    test_commands = [
        ("move hi hat overhead",          "FRTRS_HIHAT",  "z_position", 1.0),
        ("push the synth slightly right",  "FRTRS_SYNTH",  "x_position", 0.65),
        ("enable binaural mode",           None,           "binaural_mode", 1.0),
        ("spread strings out wide",        "FRTRS_STRINGS","spread", 0.75),
        ("set loudness target to apple music", None,       "loudness_target", 0.77),
    ]

    all_pass = True
    for text, track, expected_key, expected_val in test_commands:
        result = parse_atmos_command(text)
        if result and result["param_key"] == expected_key:
            val_ok = abs((result["value"] or 0) - expected_val) < 0.05
            status = "PASS" if val_ok else "WARN (value mismatch)"
            if not val_ok:
                all_pass = False
            print(f"  {status}: '{text}'")
            print(f"    → {result['param_key']} = {result['value']} (expected {expected_val})")
        else:
            print(f"  FAIL: '{text}'")
            print(f"    Expected {expected_key}, got: {result}")
            all_pass = False
        print()

    print(f"{'All tests passed.' if all_pass else 'Some tests failed — check vocab.'}")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Fortress Atmos Integration")
    parser.add_argument("--check", action="store_true", help="Status check only")
    parser.add_argument("--test",  action="store_true", help="NLP smoke test")
    parser.add_argument("--write-init", action="store_true",
                        help="Write __init__.py for atmos package")
    parser.add_argument("--inject-parser", action="store_true",
                        help="Inject Atmos handler into fortress_waves_parser.py")
    args = parser.parse_args()

    if args.write_init:
        write_init()
    elif args.inject_parser:
        inject_parser_integration()
    elif args.test:
        run_smoke_test()
    else:
        print_status()
        if not args.check:
            print("\nRunning auto-install steps...")
            if ATMOS_DIR.exists():
                write_init()
                inject_parser_integration()
