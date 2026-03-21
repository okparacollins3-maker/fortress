from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from typing import Sequence

from src.brain.command_center import AutonomousCommandCenter


def _load_extended_plugin_pool(root: Path) -> dict:
    """Load Waves + Apple plugin theory maps and return merged pool info."""
    waves_path = root / "data" / "waves_explicit_theory_map.json"
    apple_path = root / "data" / "apple_plugin_theory_map.json"

    waves_plugins: list = []
    apple_plugins: list = []

    if waves_path.exists():
        waves_data = json.loads(waves_path.read_text(encoding="utf-8"))
        waves_plugins = waves_data.get("plugins", [])

    if apple_path.exists():
        apple_data = json.loads(apple_path.read_text(encoding="utf-8"))
        apple_plugins = apple_data.get("plugins", [])

    merged = waves_plugins + apple_plugins
    return {
        "waves_count": len(waves_plugins),
        "apple_count": len(apple_plugins),
        "total_count": len(merged),
        "plugins": merged,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fortress autonomous command center")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent),
        help="Project root used to resolve data artifacts.",
    )
    parser.add_argument(
        "--config-path",
        default=None,
        help="Optional autonomous profile config override.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="Show current autonomous status and active profile")
    subparsers.add_parser("profiles", help="List available autonomous profiles")
    subparsers.add_parser("pool", help="Show combined Waves + Apple plugin pool size")

    show_profile = subparsers.add_parser("show-profile", help="Show a profile")
    show_profile.add_argument("name", nargs="?", default=None)

    activate = subparsers.add_parser("activate", help="Activate a profile")
    activate.add_argument("name")

    plan = subparsers.add_parser("plan", help="Build an intent plan using the active profile")
    plan.add_argument("intent", help="Intent phrase, for example 'go underground'")
    plan.add_argument("--track-role", default=None, help="Optional target track role")
    plan.add_argument("--profile", default=None, help="Optional profile override")
    plan.add_argument("--limit", type=int, default=5, help="Maximum candidate plugins to return")

    execute = subparsers.add_parser("execute", help="Build an intent plan and send the top candidate to Logic")
    execute.add_argument("intent", help="Intent phrase, for example 'go underground'")
    execute.add_argument("--track-role", default=None, help="Optional target track role")
    execute.add_argument("--profile", default=None, help="Optional profile override")
    execute.add_argument("--limit", type=int, default=5, help="Maximum candidates to include in the plan")
    execute.add_argument("--track-index", type=int, default=None, help="0-based visible Logic mixer strip index")
    execute.add_argument("--track-name", default=None, help="Visible Logic mixer strip name")
    execute.add_argument("--slot", type=int, default=0, help="0-based insert slot index")
    execute.add_argument(
        "--slot-kind",
        choices=["audio_fx", "instrument"],
        default="audio_fx",
        help="Target audio insert row or instrument row",
    )
    execute.add_argument("--probe", action="store_true", help="Only probe visibility instead of loading")
    execute.add_argument("--no-open", action="store_true", help="Do not request the plugin window after load")

    return parser


def run(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    center = AutonomousCommandCenter(root=args.root, config_path=args.config_path)

    if args.command == "status":
        print(json.dumps(center.status(), indent=2))
        return 0

    if args.command == "pool":
        pool = _load_extended_plugin_pool(Path(args.root))
        summary = {
            "waves_count": pool["waves_count"],
            "apple_count": pool["apple_count"],
            "total_count": pool["total_count"],
        }
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "profiles":
        print(json.dumps({"profiles": list(center.config.list_profiles())}, indent=2))
        return 0

    if args.command == "show-profile":
        print(json.dumps(center.show_profile(args.name), indent=2))
        return 0

    if args.command == "activate":
        print(json.dumps(center.activate_profile(args.name), indent=2))
        return 0

    if args.command == "plan":
        plan = center.plan_intent(
            args.intent,
            track_role=args.track_role,
            profile_name=args.profile,
            limit=args.limit,
        )
        print(json.dumps(plan.to_dict(), indent=2))
        return 0

    if args.command == "execute":
        plan = center.plan_intent(
            args.intent,
            track_role=args.track_role,
            profile_name=args.profile,
            limit=args.limit,
        )
        command = [
            "python3.11",
            "logic_insert_robust.py",
            "--autonomy-plan",
            "-",
            "--slot",
            str(args.slot),
            "--slot-kind",
            args.slot_kind,
        ]
        if args.track_index is not None:
            command.extend(["--track-index", str(args.track_index)])
        if args.track_name:
            command.extend(["--track-name", args.track_name])
        if args.probe:
            command.append("--probe")
        if args.no_open:
            command.append("--no-open")

        completed = subprocess.run(
            command,
            cwd=args.root,
            input=json.dumps(plan.to_dict()),
            text=True,
            capture_output=True,
        )

        execution: dict[str, object]
        if completed.stdout.strip():
            try:
                execution = json.loads(completed.stdout)
            except json.JSONDecodeError:
                execution = {
                    "success": completed.returncode == 0,
                    "stdout": completed.stdout,
                    "stderr": completed.stderr,
                }
        else:
            execution = {
                "success": completed.returncode == 0,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }

        payload = {
            "plan": plan.to_dict(),
            "loader_command": command,
            "execution": execution,
        }
        print(json.dumps(payload, indent=2))
        return 0 if completed.returncode == 0 else 1

    parser.print_help()
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
