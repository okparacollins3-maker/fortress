#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from logic_insert_robust import LogicInsertLoader
from src.mix.daily_validation_routine import DailyValidationRoutine


def _prompt_choice(prompt: str, options: tuple[str, ...], default: str | None) -> str:
    option_display = "/".join(options)
    while True:
        suffix = f" [{option_display}]"
        if default is not None:
            suffix += f" (default: {default})"
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default is not None:
            return default
        for option in options:
            if raw.lower() == option.lower():
                return option
        print(f"Invalid choice. Use one of: {option_display}")


def _prompt_text(prompt: str, default: str | None = None) -> str:
    suffix = f" (default: {default})" if default else ""
    raw = input(f"{prompt}{suffix}: ").strip()
    if not raw and default is not None:
        return default
    return raw


def _load_plugin(loader: LogicInsertLoader, plugin_entry: dict[str, Any], audio_track_index: int) -> dict[str, Any]:
    plugin_name = plugin_entry["plugin"]
    host_kind = plugin_entry["host_kind"]
    if host_kind == "standard_fx":
        return loader.load_plugin(plugin_name, track_index=audio_track_index, slot=0, slot_kind="audio_fx")
    if host_kind == "instrument":
        host = loader.create_software_instrument_track()
        track_index = int(host["track"]["track_index"])
        result = loader.load_plugin(plugin_name, track_index=track_index, slot_kind="instrument")
        result["host_creation"] = host
        return result
    if host_kind == "surround_or_multichannel":
        host = loader.create_surround_audio_track()
        track_index = int(host["track"]["track_index"])
        result = loader.load_plugin(plugin_name, track_index=track_index, slot=0, slot_kind="audio_fx")
        result["host_creation"] = host
        return result
    if host_kind == "immersive":
        host = loader.prepare_immersive_host_strip(probe_plugin=plugin_name)
        if not host.get("success"):
            return {
                "success": False,
                "plugin": plugin_name,
                "host_kind": host_kind,
                "error": host.get("error", "immersive_host_not_available"),
                "host_creation": host,
            }
        track_index = int(host["track"]["track_index"])
        result = loader.load_plugin(plugin_name, track_index=track_index, slot=0, slot_kind="audio_fx")
        result["host_creation"] = host
        return result
    return {"success": False, "plugin": plugin_name, "error": f"unsupported_host_kind:{host_kind}"}


def _find_plan_entry(plan: dict[str, Any], plugin_name: str) -> dict[str, Any]:
    for entry in plan["plugins"]:
        if entry["plugin"] == plugin_name:
            return entry
    raise KeyError(plugin_name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the fixed 8-question daily Waves plugin validation routine.")
    parser.add_argument("--plugin", help="Specific plugin to run. Default: next pending plugin.")
    parser.add_argument("--status", action="store_true", help="Show progress and next plugin, then exit.")
    parser.add_argument("--skip-load", action="store_true", help="Do not auto-load the plugin in Logic.")
    parser.add_argument("--audio-track-index", type=int, default=0, help="Visible mixer strip index for standard FX validation.")
    parser.add_argument("--revisit", action="store_true", help="Allow revisiting a plugin that is already completed.")
    args = parser.parse_args()

    routine = DailyValidationRoutine(ROOT)
    plan = routine.write_plan()
    summary = plan["summary"]

    if args.status:
        print(routine.render_tracker(plan))
        print("")
        print(json.dumps(summary, indent=2))
        return

    plugin_name = args.plugin or routine.next_plugin()
    if not plugin_name:
        print("All 252 plugins already have a completed daily validation session or dossier.")
        return

    plan_entry = _find_plan_entry(plan, plugin_name)
    if not args.revisit and plan_entry["status"] in {"validated_dossier", "session_complete"} and args.plugin:
        raise SystemExit(f"plugin_already_completed:{plugin_name}. Use --revisit to run it again.")

    print(routine.render_tracker(plan))
    print("")
    print(f"Next plugin: {plugin_name}")
    print(f"Priority: {plan_entry['priority_tier']} | Host kind: {plan_entry['host_kind']} | Role default: {plan_entry['strategy_primary_role']}")
    plugin_ctx = routine.plugin_context(plugin_name)
    print(f"Plugin DNA: {plugin_ctx['dna_summary']}")
    print(f"Manual claim to verify by ear: {plugin_ctx['dna_manual_claim']}")
    print(f"Expected front/back behavior: {plugin_ctx['dna_foreground_background']}")
    print("")
    print("Daily routine:")
    print("1. Plugin loads in Logic automatically")
    print("2. Listen to vocal, drum, and bass test sounds")
    print("3. Answer the same 8 questions")
    print("4. Session saves automatically")
    print("5. Progress updates automatically")
    print("")

    load_result: dict[str, Any] | None = None
    if not args.skip_load:
        loader = LogicInsertLoader(open_window_after_load=True)
        load_result = _load_plugin(loader, plan_entry, args.audio_track_index)
        if not load_result.get("success"):
            session = routine.create_session_record(
                plugin_name,
                session_status="load_failed",
                answers={},
                load_result=load_result,
            )
            routine.save_session(session)
            print(json.dumps(load_result, indent=2))
            raise SystemExit(f"load_failed:{plugin_name}")
        print("Plugin loaded. Move through vocal, drum, and bass tests, then continue.")
    else:
        print("Skipping Logic load. Use the already-open plugin window for this session.")

    input("Press Enter after you finish listening to the vocal, drum, and bass tests...")

    answers: dict[str, str] = {}
    questions = routine.questions_for_plugin(plugin_name)
    for index, question in enumerate(questions, start=1):
        print(f"[{index}/8]")
        if question.kind in {"choice", "scale"}:
            answers[question.id] = _prompt_choice(question.prompt, question.options, question.default)
        else:
            answers[question.id] = _prompt_text(question.prompt, question.default)

    session = routine.create_session_record(
        plugin_name,
        session_status="complete",
        answers=answers,
        load_result=load_result,
    )
    routine.save_session(session)

    updated_plan = routine.build_plan()
    updated_summary = updated_plan["summary"]
    tracker_text = routine.render_tracker(updated_plan)
    print("")
    print("Saved.")
    print(tracker_text)
    print(f"Completed today: {plugin_name}")
    print(f"Next plugin: {updated_summary['next_plugin']}")
    print(f"Session file: {ROOT / 'research' / 'daily_plugin_validation_sessions' / (''.join(ch.lower() if ch.isalnum() else '_' for ch in plugin_name).strip('_') + '.json')}")


if __name__ == "__main__":
    main()
