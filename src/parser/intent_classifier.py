from __future__ import annotations

from enum import Enum
import re
from typing import Match


class Intent(Enum):
    """All command intents."""

    CREATE_BEAT = "create_beat"
    ADD_INSTRUMENT = "add_instrument"
    MODIFY_SOUND = "modify_sound"
    ADD_EFFECT = "add_effect"
    CHANGE_TEMPO = "change_tempo"
    PLAYBACK = "playback"
    SELECT_TRACK = "select_track"
    RENAME_TRACK = "rename_track"
    CREATE_MIDI_PATTERN = "create_midi_pattern"
    SET_PLUGIN_PARAMETER = "set_plugin_parameter"
    TRIGGER_PLUGIN_CONTROL = "trigger_plugin_control"
    RUN_MACRO = "run_macro"
    SPATIAL_AUDIO = "spatial_audio"  # Dolby Atmos 3D panner + renderer control
    UNKNOWN = "unknown"


PATTERNS = {
    Intent.ADD_INSTRUMENT: [
        r"\badd\s+(?:an?\s+)?(808|kick|snare|hihat|hi-hat|hi hats?|clap)\b",
        r"\bcreate\s+(.+?)\s+track\b$",
        r"\bput\s+in\s+(?:an?\s+)?(.+)\b",
        r"\badd\s+(.+)\b",
    ],
    Intent.MODIFY_SOUND: [
        r"\bmake\s+(?:the\s+)?(.+?)\s+(darker|brighter|louder)\b",
    ],
    Intent.CREATE_BEAT: [
        r"\b(?:make|create)\s+(?:a\s+)?(.+?)\s+beat(?:\s+at\s+(\d{2,3})\s*bpm)?\b",
    ],
    Intent.ADD_EFFECT: [
        r"\badd\s+(reverb|delay|distortion|chorus)\b",
    ],
    Intent.CHANGE_TEMPO: [
        r"\b(?:set|change)\s+(?:the\s+)?tempo\s+(?:to\s+)?(\d{2,3})\s*bpm\b",
        r"\bset\s+bpm\s+(?:to\s+)?(\d{2,3})\b",
    ],
    Intent.PLAYBACK: [
        r"\b(play|stop|pause|resume)\b",
    ],
    Intent.SELECT_TRACK: [
        r"\b(?:select|focus|go\s+to)\s+track\s+(\d+)\b",
    ],
    Intent.RENAME_TRACK: [
        r"\brename\s+track\s+(\d+)\s+to\s+(.+)\b",
        r"\brename\s+track\s+to\s+(.+)\b",
    ],
    Intent.CREATE_MIDI_PATTERN: [
        (
            r"\b(?:create|add|program|generate)\s+(?:a\s+)?midi\s+pattern\s+([a-z_]+)"
            r"(?:\s+on\s+track\s+(\d+))?"
            r"(?:\s+at\s+(\d{2,3})\s*bpm)?"
            r"(?:\s+for\s+(\d+)\s*bars?)?\b"
        ),
        (
            r"\b(?:create|add|program|generate)\s+(trap|chords)\s+midi\s+pattern"
            r"(?:\s+on\s+track\s+(\d+))?"
            r"(?:\s+at\s+(\d{2,3})\s*bpm)?"
            r"(?:\s+for\s+(\d+)\s*bars?)?\b"
        ),
    ],
    Intent.SET_PLUGIN_PARAMETER: [
        (
            r"\bset\s+plugin\s+(.+?)\s+parameter\s+(.+?)\s+to\s+(-?\d+(?:\.\d+)?)"
            r"\s+on\s+track\s+(\d+)\b"
        ),
        (
            r"\bset\s+(.+?)\s+to\s+(-?\d+(?:\.\d+)?)\s+on\s+plugin\s+(.+?)"
            r"\s+track\s+(\d+)\b"
        ),
    ],
    Intent.TRIGGER_PLUGIN_CONTROL: [
        (
            r"\b(?:press|trigger|click)\s+plugin\s+(.+?)\s+control\s+(.+?)"
            r"\s+on\s+track\s+(\d+)\b"
        ),
    ],
    Intent.RUN_MACRO: [
        r"\b(?:run|execute)\s+macro\s+(.+)\b",
    ],
    Intent.SPATIAL_AUDIO: [
        # Position / movement
        r"\b(?:move|push|pull|place|put|pan|send|shift)\s+(?:the\s+)?(.+?)\s+"
        r"(?:to\s+)?(?:the\s+)?(?:left|right|up|up\s*high|overhead|above|front|back|"
        r"center|centre|wide|far|close|near)\b",
        r"\b(?:move|push|place)\s+(?:the\s+)?(.+?)\s+(?:slightly|way|hard|all\s+the\s+way)?\s*"
        r"(?:left|right|up|down|forward|back)\b",
        r"\b(?:position|locate)\s+(?:the\s+)?(.+?)\s+at\b",
        # 3D co-ordinates
        r"\b(?:set|adjust)\s+(?:the\s+)?(.+?)\s+(?:x|y|z)[-_\s]?(?:position|pos|axis)\b",
        r"\b(?:x|y|z)[-_\s]?(?:position|axis)\s+(?:to\s+)?(-?\d+(?:\.\d+)?)\b",
        # Spread / size
        r"\bspread\s+(?:the\s+)?(.+?)\s+(?:out|wide|wider)\b",
        r"\b(?:set|make)\s+(?:the\s+)?(.+?)\s+(?:spread|size|width)\b",
        # Renderer / binaural
        r"\b(?:enable|disable|turn\s+on|turn\s+off)\s+binaural\b",
        r"\bbinaural\s+(?:mode|render|monitoring)\b",
        r"\b(?:set|change)\s+(?:monitor\s+)?(?:format|renderer)\b",
        r"\b(?:set|change)\s+(?:the\s+)?(?:loudness|lufs)\s+(?:target|level)\b",
        # LFE
        r"\b(?:enable|disable|add|remove|turn\s+on|turn\s+off)\s+(?:the\s+)?lfe\b",
        r"\blfe\s+(?:on|off|enable|disable)\b",
        r"\b(?:sub|bass)\s+(?:enable|channel)\b",
        # Head tracking
        r"\bhead\s+track(?:ing)?\s+(?:on|off|enable|disable)\b",
        r"\b(?:enable|disable|turn\s+on|turn\s+off)\s+head\s+track(?:ing)?\b",
        # Spread / size — bare "set spread to X"
        r"\b(?:set|adjust)\s+(?:the\s+)?spread\b",
        r"\b(?:set|adjust)\s+(?:the\s+)?size\b",
        # Push/move with directional words not caught above
        r"\b(?:push|pull|move|send|place|put)\s+(?:the\s+)?(.+?)\s+"
        r"(?:to\s+)?(?:the\s+)?(?:ceiling|floor|behind|ahead|above|below|overhead)\b",
        # Numeric co-ordinate commands: "set x to 45", "set x position to -30"
        r"\b(?:set|move)\s+(?:the\s+)?(?:x|y|z)(?:\s*[-_]?\s*(?:position|pos|axis))?\s+"
        r"(?:to\s+)?(?:-?\d+(?:\.\d+)?)\b",
        # Loudness with value: "set loudness to -18" / "set loudness to minus 18"
        r"\b(?:set|change)\s+(?:the\s+)?(?:loudness|lufs|target)\s+(?:to\s+)?(?:minus\s+|negative\s+)?-?\d+\b",
        # "move left 45 degrees" — directional + number
        r"\b(?:move|push|pan|shift)\s+(?:the\s+)?(?:\w+\s+)?(?:left|right|up|down|forward|back)\s+\d+\b",
        # Generic Atmos keywords — catch-all for NLP fallback
        r"\batmos\b",
        r"\b3d\s+(?:pan|panner|position|object)\b",
        r"\bdolby\b",
        r"\bsurround\b",
    ],
}


def normalize_text(command: str) -> str:
    """Normalize input for matching."""
    normalized = command.lower().strip()
    normalized = re.sub(r"[!?.,]+", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def detect_intent(command: str) -> tuple[Intent, Match[str] | None]:
    """Return the first matching intent and regex match object."""
    normalized = normalize_text(command)

    for intent, patterns in PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, normalized, re.IGNORECASE)
            if match:
                return intent, match

    return Intent.UNKNOWN, None
