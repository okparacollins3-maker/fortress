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
