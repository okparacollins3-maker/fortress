from __future__ import annotations

import os
from pathlib import Path
import subprocess

if "PYTEST_CURRENT_TEST" in os.environ and os.environ.get("FORTRESS_LIVE_LOGIC_TEST") != "1":
    import pytest

    pytest.skip("live Logic test skipped; set FORTRESS_LIVE_LOGIC_TEST=1 to enable", allow_module_level=True)


LOGIC_APP = "Logic Pro X"
LOGIC_SDEF = Path("/Applications/Logic Pro X.app/Contents/Resources/LogicSuite.sdef")


def run_jxa(script: str, timeout: int = 8) -> str:
    """Run a JXA script."""
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise Exception(f"JXA error: {stderr}")
    return result.stdout.strip()


def _supports_native_track_commands() -> bool:
    """
    Check if Logic's scripting dictionary exposes track classes/commands.

    Newer Logic builds expose only a minimal dictionary, where `make` track calls
    are unsupported. In that case we must use UI automation fallback.
    """
    try:
        dictionary = LOGIC_SDEF.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False
    return "audio track" in dictionary or 'class name="track"' in dictionary


def _create_track_native(name: str) -> str:
    """Try native JXA track creation."""
    safe_name = name.replace("\\", "\\\\").replace("'", "\\'")
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
logic.make({{
  new: 'audio track',
  withProperties: {{name: '{safe_name}'}}
}});
'Track created (native JXA)';
"""
    return run_jxa(script, timeout=8)


def _create_track_ui_fallback() -> str:
    """
    Create one track through keyboard automation.

    Requires Accessibility permissions for Terminal/osascript.
    """
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.4);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  throw new Error('Logic Pro X is not running.');
}}
process.frontmost = true;

se.keystroke('n', {{using: ['command down', 'option down']}});
delay(0.6);
se.keyCode(36);
delay(0.4);
'Track created (UI fallback)';
"""
    return run_jxa(script, timeout=12)


def create_track(name: str) -> str:
    """Create a track in Logic Pro X using native API or UI fallback."""
    if _supports_native_track_commands():
        try:
            return _create_track_native(name)
        except Exception as exc:
            message = str(exc).lower()
            if "message not understood" not in message and "(-1708)" not in message:
                raise
    return _create_track_ui_fallback()


def get_track_count() -> int | None:
    """Get number of tracks in Logic Pro X if track API exists."""
    if not _supports_native_track_commands():
        return None
    script = f"""
const logic = Application('{LOGIC_APP}');
const tracks = logic.tracks();
tracks.length.toString();
"""
    return int(run_jxa(script))


def test_logic_connection() -> bool:
    """Test if we can talk to Logic Pro X."""
    try:
        result = run_jxa(f"Application('{LOGIC_APP}').name()")
        print(f"Connected to: {result}")
        return True
    except Exception as exc:
        print(f"Can't connect to Logic: {exc}")
        return False


if __name__ == "__main__":
    print("Testing Logic connection...")
    if test_logic_connection():
        print(f"Native track API available: {_supports_native_track_commands()}")
        try:
            print("Creating track in Logic...")
            result = create_track("FORTRESS_TEST")
            print(f"Result: {result}")
            count = get_track_count()
            if count is None:
                print("Track count unavailable via JXA on this Logic build.")
            else:
                print(f"Logic has {count} tracks")
        except Exception as exc:
            print(f"Could not run track operations: {exc}")
            print("Open Logic Pro X with an empty project and run again.")
            print("If needed, allow Terminal in System Settings > Privacy & Security > Accessibility.")
