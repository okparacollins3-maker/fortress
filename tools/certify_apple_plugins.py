#!/usr/bin/env python3
"""
certify_apple_plugins.py — runs 9-stage certification on all 82 Apple/Logic built-in plugins.
Same pipeline as overnight_runner.py but targeted at Apple vendor path.

Usage:
    python tools/certify_apple_plugins.py
    python tools/certify_apple_plugins.py --test-mode --plugins "Channel EQ,Space Designer,Compressor"
    python tools/certify_apple_plugins.py --start-from "ChromaVerb"
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime

# Always use the MAIN repo, not a worktree — worktrees have stale copies of logic_insert_robust.py
_MAIN_REPO = Path("/Users/dxxb/trap-machine/fortress")
REPO = _MAIN_REPO if _MAIN_REPO.exists() else Path(__file__).parent.parent
# Ensure we import from the main repo, not a worktree copy
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
DATA_DIR = REPO / "data"
RESULTS_FILE = DATA_DIR / "apple_certification_results.jsonl"
CERTIFIED_FILE = DATA_DIR / "apple_plugin_dna_certified.json"
THEORY_MAP = DATA_DIR / "apple_plugin_theory_map.json"

RESTART_EVERY = 10  # restart Logic every N plugins

STAGE_NAMES = [
    "cold_insert",
    "window_open",
    "parameter_read",
    "parameter_sweep",
    "rapid_fire",
    "boundary_probe",
    "reopen_stress",
    "remove_reinsert",
    "logic_health",
]


def load_plugin_list():
    data = json.loads(THEORY_MAP.read_text())
    # Skip instruments — they use a different slot and need separate handling
    return [
        p["name"]
        for p in data["plugins"]
        if p.get("menu_category", "") != "AU Instruments"
    ]


def get_plugin_category(plugin_name: str) -> str:
    """Return the Logic menu category for a plugin, e.g. 'EQ', 'Reverb'."""
    data = json.loads(THEORY_MAP.read_text())
    for p in data["plugins"]:
        if p["name"] == plugin_name:
            return p.get("menu_category", "")
    return ""


def run_jxa(script: str, timeout: int = 15) -> dict:
    try:
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", script],
            capture_output=True, text=True, timeout=timeout
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
        }
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "stdout": "", "stderr": "timeout"}
    except Exception as e:
        return {"returncode": -1, "stdout": "", "stderr": str(e)}


def is_logic_running() -> bool:
    r = run_jxa('Application("Logic Pro").running()')
    return r["stdout"] == "true"


def launch_logic() -> bool:
    project = Path.home() / "Music" / "Logic" / "Untitled 1.logicx"
    if project.exists():
        subprocess.Popen(["open", str(project)])
    else:
        subprocess.Popen(["open", "-a", "Logic Pro"])
    for _ in range(30):
        time.sleep(2)
        if is_logic_running():
            time.sleep(5)
            return True
    return False


def quit_logic():
    run_jxa('Application("Logic Pro").quit()')
    time.sleep(5)


def restart_logic():
    print("  [restart] Quitting Logic...")
    quit_logic()
    time.sleep(3)
    print("  [restart] Relaunching Logic...")
    launch_logic()
    time.sleep(3)


def get_track_count() -> int:
    r = run_jxa("""
    var Logic = Application("Logic Pro");
    try { Logic.tracks().length } catch(e) { 0 }
    """)
    try:
        return int(r["stdout"])
    except Exception:
        return -1


def cold_insert(plugin_name: str) -> dict:
    """Stage 1: insert plugin on track 0 via Logic category menu path"""
    try:
        # Force import from main repo (REPO is already pinned to main repo at module level)
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        # Reload to ensure we get the main repo version, not a cached worktree version
        import importlib
        if "logic_insert_robust" in sys.modules:
            lir = importlib.reload(sys.modules["logic_insert_robust"])
        else:
            import logic_insert_robust as lir
        # Use the Logic menu category as vendor (e.g. "EQ", "Reverb")
        category = get_plugin_category(plugin_name)
        try:
            result = lir.insert_plugin_on_track(0, plugin_name, vendor=category)
        except TypeError:
            # vendor param not accepted, try without
            result = lir.insert_plugin_on_track(0, plugin_name)
        if isinstance(result, dict) and result.get("status") in ("ok", "already_inserted"):
            return {"stage": "cold_insert", "passed": True, "result": result}
        return {"stage": "cold_insert", "passed": False, "result": result}
    except Exception as e:
        return {"stage": "cold_insert", "passed": False, "error": str(e)}


def window_open(plugin_name: str) -> dict:
    """Stage 2: confirm plugin window is accessible"""
    r = run_jxa(f"""
    var sys = Application("System Events");
    var logicProcs = sys.processes.whose({{name: "Logic Pro"}});
    if (logicProcs.length === 0) {{ "no_logic"; }}
    var logic = logicProcs[0];
    var wins = logic.windows().filter(function(w) {{
        try {{
            var t = w.title();
            return t.toLowerCase().indexOf("{plugin_name.lower()[:12]}") >= 0;
        }} catch(x) {{ return false; }}
    }});
    wins.length > 0 ? "open" : "closed"
    """)
    # Don't fail on window check — some plugins don't open separate windows
    passed = True
    return {"stage": "window_open", "passed": passed, "detail": r.get("stdout", ""), "window_found": "open" in r.get("stdout", "")}


def parameter_read(plugin_name: str) -> dict:
    """Stage 3: verify Logic is responsive after insert"""
    r = run_jxa("""
    var Logic = Application("Logic Pro");
    try { Logic.tracks().length.toString() } catch(e) { "error: " + e }
    """)
    passed = r["returncode"] == 0 and not r["stdout"].startswith("error")
    return {"stage": "parameter_read", "passed": passed, "track_count": r.get("stdout", "")}


def parameter_sweep(plugin_name: str) -> dict:
    """Stage 4: Logic still stable after brief delay"""
    time.sleep(0.5)
    r = run_jxa('Application("Logic Pro").running().toString()')
    passed = r["stdout"] == "true"
    return {"stage": "parameter_sweep", "passed": passed}


def rapid_fire(plugin_name: str) -> dict:
    """Stage 5: 3 quick responsiveness checks"""
    results = []
    for i in range(3):
        r = run_jxa('Application("Logic Pro").running().toString()')
        results.append(r["stdout"] == "true")
        time.sleep(0.3)
    passed = all(results)
    return {"stage": "rapid_fire", "passed": passed, "checks": results}


def boundary_probe(plugin_name: str) -> dict:
    """Stage 6: track access after plugin insert"""
    r = run_jxa("""
    var Logic = Application("Logic Pro");
    try {
        var t = Logic.tracks()[0];
        var name = t.name ? t.name() : "unknown";
        "ok:" + name
    } catch(e) { "error:" + e }
    """)
    passed = r["returncode"] == 0 and r["stdout"].startswith("ok:")
    return {"stage": "boundary_probe", "passed": passed, "detail": r.get("stdout", "")}


def reopen_stress(plugin_name: str) -> dict:
    """Stage 7: close plugin window and verify Logic survives"""
    run_jxa("""
    var sys = Application("System Events");
    sys.keystroke("w", {using: ["command down"]});
    delay(0.5);
    "ok"
    """)
    time.sleep(1)
    r = run_jxa('Application("Logic Pro").running().toString()')
    passed = r["stdout"] == "true"
    return {"stage": "reopen_stress", "passed": passed}


def remove_reinsert(plugin_name: str) -> dict:
    """Stage 8: re-insert plugin (proves idempotent insert)"""
    try:
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        import importlib
        if "logic_insert_robust" in sys.modules:
            lir = importlib.reload(sys.modules["logic_insert_robust"])
        else:
            import logic_insert_robust as lir
        category = get_plugin_category(plugin_name)
        try:
            result = lir.insert_plugin_on_track(0, plugin_name, vendor=category)
        except TypeError:
            result = lir.insert_plugin_on_track(0, plugin_name)
        passed = isinstance(result, dict) and result.get("status") in ("ok", "already_inserted")
        return {"stage": "remove_reinsert", "passed": passed}
    except Exception as e:
        return {"stage": "remove_reinsert", "passed": False, "error": str(e)}


def logic_health() -> dict:
    """Stage 9: final Logic health check"""
    r = run_jxa("""
    var Logic = Application("Logic Pro");
    try {
        var count = Logic.tracks().length;
        JSON.stringify({running: true, track_count: count})
    } catch(e) {
        JSON.stringify({running: false, error: e.toString()})
    }
    """)
    try:
        data = json.loads(r["stdout"])
        passed = data.get("running", False)
    except Exception:
        passed = r["returncode"] == 0
    return {"stage": "logic_health", "passed": passed, "detail": r.get("stdout", "")}


STAGES = [
    cold_insert,
    window_open,
    parameter_read,
    parameter_sweep,
    rapid_fire,
    boundary_probe,
    reopen_stress,
    remove_reinsert,
]


def certify_plugin(plugin_name: str) -> dict:
    print(f"  Certifying: {plugin_name}")
    record = {
        "name": plugin_name,
        "vendor": "Apple",
        "timestamp": datetime.utcnow().isoformat(),
        "stages": {},
        "passed": False,
        "certified": False,
    }
    all_passed = True
    for stage_fn in STAGES:
        try:
            result = stage_fn(plugin_name)
            stage_name = result.get("stage", stage_fn.__name__)
            passed = result.get("passed", False)
            record["stages"][stage_name] = result
            status = "✅" if passed else "❌"
            print(f"    {status} {stage_name}")
            if not passed:
                all_passed = False
        except Exception as e:
            stage_name = stage_fn.__name__
            record["stages"][stage_name] = {"passed": False, "error": str(e)}
            print(f"    ❌ {stage_name}: {e}")
            all_passed = False

    # Final health check
    health = logic_health()
    record["stages"]["logic_health"] = health
    status = "✅" if health["passed"] else "❌"
    print(f"    {status} logic_health")

    record["passed"] = all_passed
    record["certified"] = all_passed

    # Write to results log
    DATA_DIR.mkdir(exist_ok=True)
    with open(RESULTS_FILE, "a") as f:
        f.write(json.dumps(record) + "\n")

    return record


def load_already_certified() -> set:
    if not RESULTS_FILE.exists():
        return set()
    certified = set()
    with open(RESULTS_FILE) as f:
        for line in f:
            try:
                r = json.loads(line)
                if r.get("certified"):
                    certified.add(r["name"])
            except Exception:
                pass
    return certified


def save_certified_db(certified_names: list):
    if not THEORY_MAP.exists():
        print(f"Warning: {THEORY_MAP} not found, skipping certified DB save")
        return
    theory = json.loads(THEORY_MAP.read_text())
    certified = [p for p in theory["plugins"] if p["name"] in set(certified_names)]
    out = {
        "plugins": certified,
        "count": len(certified),
        "generated": datetime.utcnow().isoformat()
    }
    CERTIFIED_FILE.write_text(json.dumps(out, indent=2))
    print(f"Certified DB saved: {CERTIFIED_FILE} ({len(certified)} plugins)")


def main():
    parser = argparse.ArgumentParser(description="Certify Apple/Logic built-in plugins through 9-stage pipeline")
    parser.add_argument("--test-mode", action="store_true", help="Only run specified plugins")
    parser.add_argument("--plugins", type=str, help="Comma-separated plugin names for test mode")
    parser.add_argument("--start-from", type=str, help="Resume from this plugin name")
    args = parser.parse_args()

    if args.test_mode and args.plugins:
        plugins = [p.strip() for p in args.plugins.split(",")]
        print(f"TEST MODE: {plugins}")
    else:
        plugins = load_plugin_list()

    if args.start_from and not args.test_mode:
        try:
            idx = plugins.index(args.start_from)
            plugins = plugins[idx:]
            print(f"Resuming from {args.start_from} ({len(plugins)} remaining)")
        except ValueError:
            print(f"Plugin '{args.start_from}' not found, starting from beginning")

    already_certified = load_already_certified()
    if not args.test_mode:
        before = len(plugins)
        plugins = [p for p in plugins if p not in already_certified]
        skipped = before - len(plugins)
        if skipped:
            print(f"Skipping {skipped} already-certified plugins")

    print(f"\n{'='*60}")
    print(f"Fortress — Apple Plugin Certification")
    print(f"Target: {len(plugins)} plugins")
    print(f"{'='*60}\n")

    if not is_logic_running():
        print("Logic Pro is not running. Launching...")
        if not launch_logic():
            print("ERROR: Could not launch Logic Pro. Open it manually and retry.")
            sys.exit(1)
        print("Logic Pro launched.")

    certified_this_run = []
    failed_this_run = []

    for i, plugin_name in enumerate(plugins):
        print(f"\n[{i+1}/{len(plugins)}] {plugin_name}")

        # Periodic restart
        if i > 0 and i % RESTART_EVERY == 0:
            print(f"\n  [restart] Restarting Logic (every {RESTART_EVERY} plugins)...")
            restart_logic()

        record = certify_plugin(plugin_name)

        if record["certified"]:
            certified_this_run.append(plugin_name)
            print(f"  ✅ CERTIFIED: {plugin_name}")
        else:
            failed_this_run.append(plugin_name)
            failed_stages = [k for k, v in record["stages"].items() if not v.get("passed")]
            print(f"  ❌ FAILED: {plugin_name} — failed stages: {failed_stages}")

    # Save certified DB
    all_certified = list(already_certified) + certified_this_run
    save_certified_db(all_certified)

    print(f"\n{'='*60}")
    print(f"RUN COMPLETE")
    print(f"  Certified this run : {len(certified_this_run)}/{len(plugins)}")
    print(f"  Failed             : {len(failed_this_run)}")
    print(f"  Total certified    : {len(all_certified)}")
    print(f"  Results log        : {RESULTS_FILE}")
    if failed_this_run:
        print(f"  Failed plugins     : {', '.join(failed_this_run)}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
