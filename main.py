import sys
from pathlib import Path
import os
from typing import Sequence

from src.feedback import show_error, show_step, show_success, show_tip
from src.logic import (
    CommandExecutor,
    FakeLogicBridge,
    JsonStateStore,
    LogicBridge,
    ReliableExecutor,
    RetryPolicy,
)
from src.parser import parse_command
from autonomy import run as run_autonomy_cli
from lessons import run as run_lessons_cli
from side_brain import run as run_side_brain_cli

HELP_TEXT = (
    "Try: 'add 808', 'play', 'stop', 'set tempo to 140 bpm', "
    "'select track 2', 'rename track 2 to bassline', "
    "'create midi pattern kick on track 2 at 140 bpm for 2 bars', "
    "'set plugin channel_eq parameter high_cut_hz to 7000 on track 2', "
    "'press plugin h-delay control tap on track 1', "
    "'run macro emergency_stop', 'quit'"
)

MAIN_HELP_TEXT = """FORTRESS

Usage:
  python main.py
  python main.py brain ...
  python main.py lessons ...
  python main.py autonomy ...

Top-level commands:
  brain      Side-brain ingest/query/context tools
  lessons    Team lessons memory tools
  autonomy   Autonomous planning and execution tools

Run `python main.py <command> --help` for command-specific help.
"""


def build_executor() -> CommandExecutor:
    mode = os.environ.get("FORTRESS_MODE", "live").strip().lower()
    if mode in {"fake", "test"}:
        return FakeLogicBridge()

    bridge = LogicBridge()
    state_store = JsonStateStore(
        Path("runtime") / "state" / "reliability.json"
    )
    return ReliableExecutor(
        executor=bridge,
        state_store=state_store,
        retry_policy=RetryPolicy(
            transient_retries=2,
            critical_retries=1,
            retry_delay_seconds=0.6,
        ),
    )


def run_interactive() -> int:
    print("FORTRESS CLI")
    print("Type 'help' for commands")
    print()

    executor = build_executor()

    while True:
        text = input("You: ").strip()
        if not text:
            continue

        if text.lower() in {"quit", "exit"}:
            print("Goodbye!")
            break

        if text.lower() == "help":
            print(HELP_TEXT)
            continue

        command = parse_command(text)
        if command["intent"] == "unknown":
            show_error("I don't understand that command.")
            show_tip("Try 'help' to see supported commands.")
            continue

        show_step(
            f"Parsed intent={command['intent']} entities={command['entities']}"
        )

        try:
            result = executor.execute(command)
        except Exception as exc:
            show_error(str(exc))
            continue

        show_success(result)
        show_tip("Try 'make the 808 darker' next.")
        print()

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in {"-h", "--help", "help"}:
        print(MAIN_HELP_TEXT)
        return 0
    if args and args[0] == "brain":
        return run_side_brain_cli(args[1:])
    if args and args[0] == "lessons":
        return run_lessons_cli(args[1:])
    if args and args[0] == "autonomy":
        return run_autonomy_cli(args[1:])
    return run_interactive()


if __name__ == "__main__":
    raise SystemExit(main())
