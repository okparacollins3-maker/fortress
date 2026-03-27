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

# ── Dolby Atmos spatial audio control ─────────────────────────────────────────
try:
    from src.logic.atmos.atmos_nlp_vocab import parse_atmos_command
    from src.logic.atmos.atmos_control import set_param, set_position_3d, configure_renderer
    _ATMOS_AVAILABLE = True
except ImportError:
    _ATMOS_AVAILABLE = False

_ATMOS_DEFAULT_TRACK = os.environ.get("FORTRESS_ATMOS_TRACK", "FRTRS_ATMOS_OBJ")


def handle_atmos_command(text: str) -> dict:
    """
    Parse and execute a Dolby Atmos NLP command.
    Called automatically when intent_classifier returns 'spatial_audio'.
    Returns a result dict with matched/param/value/status keys.
    """
    if not _ATMOS_AVAILABLE:
        return {"matched": False, "error": "Atmos module not available"}

    parsed = parse_atmos_command(text)
    if not parsed:
        return {"matched": False}

    if parsed.get("needs_value"):
        return {
            "matched": True,
            "param_key": parsed["param_key"],
            "needs_value": True,
            "clarification": f"What value for {parsed['param_key'].replace('_', ' ')}?",
        }

    # Resolve track: use NLP track hint or default
    track = _ATMOS_DEFAULT_TRACK
    if parsed.get("track_hint"):
        hint = parsed["track_hint"].strip().upper().replace(" ", "_")
        track = f"FRTRS_{hint}"

    result = set_param(
        param_key=parsed["param_key"],
        value=parsed["value"],
        track_name=track,
        normalized=True,
    )
    return {
        "matched": True,
        "param_key": parsed["param_key"],
        "value": parsed["value"],
        "track": track,
        "result": result,
    }
# ── end Atmos integration ──────────────────────────────────────────────────────


HELP_TEXT = (
    "Try: 'add 808', 'play', 'stop', 'set tempo to 140 bpm', "
    "'select track 2', 'rename track 2 to bassline', "
    "'create midi pattern kick on track 2 at 140 bpm for 2 bars', "
    "'set plugin channel_eq parameter high_cut_hz to 7000 on track 2', "
    "'press plugin h-delay control tap on track 1', "
    "'run macro emergency_stop', 'quit', "
    # Atmos commands
    "'move the vocal hard left', 'push drums to the ceiling', "
    "'enable binaural', 'set spread to 80 percent', "
    "'set loudness target to -18', 'head tracking on'"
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

        # ── Dolby Atmos spatial audio — handled by dedicated layer ────────────
        if command["intent"] == "spatial_audio":
            show_step(f"[ATMOS] intent=spatial_audio  text={text!r}")
            atmos_result = handle_atmos_command(text)

            if not atmos_result.get("matched"):
                show_error("Couldn't parse that Atmos command. Try: 'move X left', 'set spread to 80%', 'enable binaural'")
            elif atmos_result.get("needs_value"):
                show_tip(atmos_result["clarification"])
            else:
                param  = atmos_result["param_key"].replace("_", " ")
                val    = atmos_result["value"]
                track  = atmos_result.get("track", "")
                status = atmos_result.get("result", {})
                ok     = (status.get("ok") or status.get("success")) if isinstance(status, dict) else False
                if ok:
                    note = f"  [{status.get('note')}]" if isinstance(status, dict) and status.get("note") else ""
                    show_success(f"[ATMOS] {param} → {val:.3f}  (track: {track}){note}")
                else:
                    err  = status.get("error", "unknown error") if isinstance(status, dict) else str(status)
                    hint = status.get("hint", "") if isinstance(status, dict) else ""
                    show_error(f"[ATMOS] {param} set attempted but: {err}")
                    if hint:
                        show_tip(f"To fix: {hint}")
                    else:
                        show_tip("Is Logic Pro open with an Atmos project loaded?")
            print()
            continue
        # ── end Atmos handler ─────────────────────────────────────────────────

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
