from __future__ import annotations

from typing import Match

from .intent_classifier import Intent


def _clean(value: str) -> str:
    return value.strip().lower()


def extract_entities(intent: Intent, match: Match[str] | None) -> dict[str, object]:
    """Extract entities from regex match groups."""
    if match is None:
        return {}

    if intent == Intent.ADD_INSTRUMENT:
        instrument = _clean(match.group(1))
        instrument = instrument.replace("hi-hats", "hihat").replace("hi hat", "hihat")
        return {"instrument": instrument}

    if intent == Intent.MODIFY_SOUND:
        return {
            "target": _clean(match.group(1)),
            "modification": _clean(match.group(2)),
        }

    if intent == Intent.CREATE_BEAT:
        entities: dict[str, object] = {"style": _clean(match.group(1))}
        if match.lastindex and match.lastindex >= 2 and match.group(2):
            entities["bpm"] = int(match.group(2))
        return entities

    if intent == Intent.ADD_EFFECT:
        return {"effect": _clean(match.group(1))}

    if intent == Intent.CHANGE_TEMPO:
        return {"bpm": int(match.group(1))}

    if intent == Intent.PLAYBACK:
        action = _clean(match.group(1))
        if action == "resume":
            action = "play"
        return {"action": action}

    if intent == Intent.SELECT_TRACK:
        return {"track_index": int(match.group(1))}

    if intent == Intent.RENAME_TRACK:
        if match.lastindex and match.lastindex >= 2:
            return {
                "track_index": int(match.group(1)),
                "new_name": _clean(match.group(2)).strip("\"'"),
            }
        return {"new_name": _clean(match.group(1)).strip("\"'")}

    if intent == Intent.CREATE_MIDI_PATTERN:
        pattern_type = _clean(match.group(1)) if match.group(1) else "trap"
        entities: dict[str, object] = {"pattern_type": pattern_type}
        if pattern_type in {"trap", "chords"}:
            entities["style"] = pattern_type
        if match.group(2):
            entities["track_index"] = int(match.group(2))
        if match.group(3):
            entities["bpm"] = int(match.group(3))
        if match.group(4):
            entities["bars"] = int(match.group(4))
        return entities

    if intent == Intent.SET_PLUGIN_PARAMETER:
        pattern = match.re.pattern
        if pattern.startswith(r"\bset\s+plugin"):
            plugin_name = _clean(match.group(1))
            parameter_name = _clean(match.group(2))
            value = float(match.group(3))
            track_index = int(match.group(4))
        else:
            parameter_name = _clean(match.group(1))
            value = float(match.group(2))
            plugin_name = _clean(match.group(3))
            track_index = int(match.group(4))
        return {
            "plugin_name": plugin_name,
            "parameter_name": parameter_name,
            "value": value,
            "track_index": track_index,
        }

    if intent == Intent.TRIGGER_PLUGIN_CONTROL:
        return {
            "plugin_name": _clean(match.group(1)),
            "parameter_name": _clean(match.group(2)),
            "track_index": int(match.group(3)),
        }

    if intent == Intent.RUN_MACRO:
        return {"macro_name": _clean(match.group(1)).strip("\"'")}

    if intent == Intent.SPATIAL_AUDIO:
        # For SPATIAL_AUDIO we keep the full raw text — the Atmos NLP vocab
        # parser does the detailed entity extraction via parse_atmos_command().
        try:
            track_hint = _clean(match.group(1)) if match.lastindex and match.lastindex >= 1 else None
        except IndexError:
            track_hint = None
        return {
            "raw_text":   match.string if hasattr(match, "string") else "",
            "track_hint": track_hint,
        }

    return {}
