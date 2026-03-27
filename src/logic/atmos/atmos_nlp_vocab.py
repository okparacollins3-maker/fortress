"""
atmos_nlp_vocab.py — NLP Vocabulary for Dolby Atmos Control
Extends the Fortress Waves NLP pattern to cover all spatial audio parameters.

Maps natural language phrases → (param_key, normalized_value) pairs.
Integrates with fortress_waves_parser.py intent classification pipeline.
"""

from dataclasses import dataclass, field
from typing import Optional
import re

# ── Value descriptor maps ─────────────────────────────────────────────────────
# Shared with waves_nlp_vocabulary.py pattern

INTENSITY_MAP = {
    # Extreme hi
    "all the way":    1.0,
    "max":            1.0,
    "maximum":        1.0,
    "full":           1.0,
    "100":            1.0,
    "completely":     1.0,
    "totally":        1.0,
    # High
    "a lot":          0.8,
    "heavy":          0.8,
    "hard":           0.8,
    "way up":         0.85,
    "high":           0.75,
    "high up":        0.8,
    "up high":        0.8,
    # Mid-high
    "pretty":         0.65,
    "quite":          0.65,
    "fairly":         0.65,
    "more":           0.65,
    "boost":          0.65,
    # Mid
    "halfway":        0.5,
    "middle":         0.5,
    "center":         0.5,
    "centre":         0.5,
    "default":        0.5,
    "neutral":        0.5,
    "normal":         0.5,
    # Mid-low
    "less":           0.35,
    "a little":       0.3,
    "slightly":       0.25,
    "bit":            0.25,
    "a bit":          0.25,
    "subtle":         0.2,
    "gentle":         0.2,
    "soft":           0.2,
    # Low
    "low":            0.15,
    "barely":         0.1,
    "just a touch":   0.1,
    "touch":          0.1,
    "minimal":        0.05,
    "almost off":     0.05,
    # Zero
    "off":            0.0,
    "none":           0.0,
    "zero":           0.0,
    "nothing":        0.0,
    "minimum":        0.0,
    "min":            0.0,
}

# ── Directional shortcuts ─────────────────────────────────────────────────────
# Map spatial direction words to (axis, normalized_value) tuples
# normalized 0=min(-1.0 raw), 0.5=center(0.0 raw), 1.0=max(+1.0 raw)

DIRECTION_MAP = {
    # X axis (left/right)
    "left":         ("x_position", 0.0),    # raw -1.0
    "hard left":    ("x_position", 0.0),
    "far left":     ("x_position", 0.0),
    "slightly left":("x_position", 0.35),
    "a bit left":   ("x_position", 0.35),
    "center":       ("x_position", 0.5),    # raw 0.0
    "centre":       ("x_position", 0.5),
    "dead center":  ("x_position", 0.5),
    "middle":       ("x_position", 0.5),
    "slightly right":("x_position", 0.65),
    "a bit right":  ("x_position", 0.65),
    "right":        ("x_position", 1.0),    # raw +1.0
    "hard right":   ("x_position", 1.0),
    "far right":    ("x_position", 1.0),

    # Y axis (front/back)
    "front":        ("y_position", 0.0),
    "up front":     ("y_position", 0.0),
    "forward":      ("y_position", 0.0),
    "slightly forward": ("y_position", 0.35),
    "slightly back":("y_position", 0.65),
    "back":         ("y_position", 1.0),
    "behind":       ("y_position", 1.0),
    "far back":     ("y_position", 1.0),
    "rear":         ("y_position", 1.0),

    # Z axis (up/down / height)
    "down":         ("z_position", 0.0),
    "floor":        ("z_position", 0.0),
    "ground":       ("z_position", 0.0),
    "low":          ("z_position", 0.1),
    "ear level":    ("z_position", 0.5),
    "mid height":   ("z_position", 0.5),
    "up":           ("z_position", 1.0),
    "overhead":     ("z_position", 1.0),
    "ceiling":      ("z_position", 1.0),
    "above":        ("z_position", 0.85),
    "sky":          ("z_position", 1.0),
    "in the air":   ("z_position", 0.8),
    "floating":     ("z_position", 0.75),
    "elevated":     ("z_position", 0.7),
}

# ── Per-parameter synonym bank ────────────────────────────────────────────────
@dataclass
class AtmosParamVocab:
    param_key:    str
    aliases:      list[str]        # names that refer to this param
    value_phrases: dict[str, float] = field(default_factory=dict)  # phrase → 0–1

ATMOS_VOCAB: list[AtmosParamVocab] = [

    # ── Panner X ──────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="x_position",
        aliases=[
            "x", "x position", "x pos", "pan", "left right", "stereo pan",
            "horizontal", "width position", "side", "panning",
        ],
        value_phrases={
            "hard left":    0.0,
            "full left":    0.0,
            "all the way left": 0.0,
            "far left":     0.0,
            "left":         0.1,
            "slightly left": 0.35,
            "center":       0.5,
            "centre":       0.5,
            "slightly right": 0.65,
            "right":        0.9,
            "full right":   1.0,
            "hard right":   1.0,
        }
    ),

    # ── Panner Y ──────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="y_position",
        aliases=[
            "y", "y position", "y pos", "depth", "front back", "front to back",
            "front rear", "depth position", "distance", "forward backward",
        ],
        value_phrases={
            "all the way front": 0.0,
            "front":        0.0,
            "up front":     0.0,
            "forward":      0.1,
            "slightly forward": 0.3,
            "center":       0.5,
            "slightly back": 0.65,
            "back":         0.9,
            "all the way back": 1.0,
            "rear":         1.0,
            "far back":     1.0,
        }
    ),

    # ── Panner Z ──────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="z_position",
        aliases=[
            "z", "z position", "z pos", "height", "elevation", "vertical",
            "height position", "up down", "vertical position",
            "overhead", "sky", "air", "altitude",
        ],
        value_phrases={
            "on the floor":  0.0,
            "floor":         0.0,
            "ground":        0.0,
            "low":           0.1,
            "ear level":     0.5,
            "head height":   0.5,
            "mid height":    0.5,
            "elevated":      0.7,
            "above":         0.75,
            "high up":       0.85,
            "overhead":      1.0,
            "ceiling":       1.0,
            "all the way up": 1.0,
            "sky":           1.0,
        }
    ),

    # ── Spread ────────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="spread",
        aliases=[
            "spread", "object spread", "size spread", "width", "diffuse",
            "diffusion", "scatter", "broadness", "wide", "narrow",
        ],
        value_phrases={
            "point source": 0.0,
            "tight":        0.0,
            "no spread":    0.0,
            "narrow":       0.1,
            "small":        0.2,
            "a little spread": 0.25,
            "some spread":  0.4,
            "moderate":     0.5,
            "medium":       0.5,
            "spread out":   0.7,
            "wide":         0.75,
            "very wide":    0.9,
            "max spread":   1.0,
            "full spread":  1.0,
            "everywhere":   1.0,
        }
    ),

    # ── Size ──────────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="size",
        aliases=[
            "size", "object size", "source size", "radius", "zone",
        ],
        value_phrases={**INTENSITY_MAP}  # reuse generic intensity map
    ),

    # ── LFE ───────────────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="lfe_enable",
        aliases=[
            "lfe", "low frequency effects", "subwoofer", "sub channel",
            "bass channel", "lfe channel", ".1",
        ],
        value_phrases={
            "on":  1.0, "enable": 1.0, "yes": 1.0, "add": 1.0, "include": 1.0,
            "off": 0.0, "disable": 0.0, "no": 0.0, "remove": 0.0,
        }
    ),

    # ── Binaural mode ─────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="binaural_mode",
        aliases=[
            "binaural", "binaural mode", "headphone mode", "headphones",
            "hrtf", "3d headphones", "spatial headphones",
        ],
        value_phrases={
            "on": 1.0, "enable": 1.0, "headphones": 1.0, "activate": 1.0,
            "off": 0.0, "disable": 0.0, "speakers": 0.0,
        }
    ),

    # ── Monitor format ────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="monitor_format",
        aliases=[
            "monitor format", "monitoring", "speaker config", "speaker format",
            "playback format", "render format", "output format",
        ],
        value_phrases={
            "binaural":   0.0,
            "stereo":     0.2,
            "5.1":        0.4,
            "7.1":        0.6,
            "7.1.4":      0.8,
            "7.1.2":      0.7,
            "9.1.6":      1.0,
        }
    ),

    # ── Loudness target ───────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="loudness_target",
        aliases=[
            "loudness", "loudness target", "integrated loudness", "lufs",
            "target loudness", "streaming loudness", "loudness level",
        ],
        value_phrases={
            # Streaming platforms
            "apple music":   0.77,   # -16 LUFS
            "spotify":       0.54,   # -14 LUFS  (louder target)
            "tidal":         0.77,   # -16 LUFS
            "amazon music":  0.54,   # -14 LUFS
            "netflix":       0.92,   # -27 LUFS
            "broadcast":     0.92,   # -27 LUFS
            "theatrical":    0.46,   # -18 LUFS (Dolby default)
            "default":       0.46,   # -18 LUFS
        }
    ),

    # ── Head tracking ─────────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="head_tracking",
        aliases=[
            "head tracking", "dynamic head tracking", "head movement",
            "gyroscope", "motion tracking", "airpods tracking",
        ],
        value_phrases={
            "on": 1.0, "enable": 1.0, "track": 1.0,
            "off": 0.0, "disable": 0.0, "lock": 0.0, "static": 0.0,
        }
    ),

    # ── Atmos send enable ─────────────────────────────────────────────────────
    AtmosParamVocab(
        param_key="atmos_send_enable",
        aliases=[
            "atmos send", "atmos routing", "send to atmos", "to atmos",
            "atmos output", "spatial routing", "3d routing", "atmos bus",
            "route to atmos", "into atmos",
        ],
        value_phrases={
            "on": 1.0, "enable": 1.0, "route": 1.0, "send": 1.0,
            "off": 0.0, "disable": 0.0, "bypass": 0.0, "mute": 0.0,
        }
    ),

    # ── Automation lane X/Y/Z (readback/write via lane) ──────────────────────
    AtmosParamVocab(
        param_key="lane_x",
        aliases=["lane x", "x automation", "pan automation", "x lane"],
        value_phrases={}
    ),
    AtmosParamVocab(
        param_key="lane_y",
        aliases=["lane y", "y automation", "depth automation", "y lane"],
        value_phrases={}
    ),
    AtmosParamVocab(
        param_key="lane_z",
        aliases=["lane z", "z automation", "height automation", "z lane"],
        value_phrases={}
    ),
]


# ── Build lookup tables ───────────────────────────────────────────────────────
def _build_alias_map() -> dict[str, str]:
    """phrase → param_key"""
    m = {}
    for vocab in ATMOS_VOCAB:
        for alias in vocab.aliases:
            m[alias.lower()] = vocab.param_key
    return m

def _build_value_map() -> dict[str, dict[str, float]]:
    """param_key → {phrase: float}"""
    return {v.param_key: v.value_phrases for v in ATMOS_VOCAB}

ALIAS_MAP   = _build_alias_map()
VALUE_MAP   = _build_value_map()


# ── Core parsing functions ────────────────────────────────────────────────────

def resolve_param_key(phrase: str) -> Optional[str]:
    """
    Given a natural language phrase, return the param_key or None.
    Examples:
        "x position"       → "x_position"
        "height"           → "z_position"
        "binaural"         → "binaural_mode"
        "spread"           → "spread"
    """
    normalized = phrase.lower().strip()
    # Direct match
    if normalized in ALIAS_MAP:
        return ALIAS_MAP[normalized]
    # Substring match
    for alias, key in ALIAS_MAP.items():
        if alias in normalized or normalized in alias:
            return key
    return None


def resolve_value(param_key: str, phrase: str) -> Optional[float]:
    """
    Given a param_key and a value phrase, return normalized 0–1 value or None.
    Examples:
        ("x_position", "hard left")   → 0.0
        ("z_position", "overhead")    → 1.0
        ("spread", "wide")            → 0.75
        ("lfe_enable", "on")          → 1.0
    """
    normalized = phrase.lower().strip()

    # ── Priority: explicit numeric value ──────────────────────────────────────
    # Check "minus N" / "negative N" FIRST — before phrase maps, because
    # "min" in INTENSITY_MAP would otherwise swallow "minus 18".
    minus_early = re.search(r"\b(?:minus|negative)\s+(\d+(?:\.\d+)?)", normalized)
    if minus_early:
        try:
            raw = -float(minus_early.group(1))
            result = _scale_raw(param_key, raw, normalized)
            if result is not None:
                return result
        except ValueError:
            pass

    # Check param-specific phrase map
    if param_key in VALUE_MAP:
        if normalized in VALUE_MAP[param_key]:
            return VALUE_MAP[param_key][normalized]
        # Substring match — sort by length desc so "off" wins over "on",
        # "disable" wins over "track", etc.
        for p, v in sorted(VALUE_MAP[param_key].items(), key=lambda x: len(x[0]), reverse=True):
            if p in normalized:
                return v

    # Fall back to generic intensity map
    if normalized in INTENSITY_MAP:
        return INTENSITY_MAP[normalized]
    for phrase_key, val in sorted(INTENSITY_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        if phrase_key in normalized:
            return val

    # Handle "minus N" / "negative N" written as words before looking for digits
    minus_match = re.search(r"\b(?:minus|negative)\s+(\d+(?:\.\d+)?)", normalized)
    if minus_match:
        try:
            raw = -float(minus_match.group(1))
            return _scale_raw(param_key, raw, normalized)
        except ValueError:
            pass

    # Try bare number (handles "45", "-18", "45 degrees", "80%", "0.8")
    num_match = re.search(r"(-?\d+(?:\.\d+)?)", normalized)
    if num_match:
        try:
            raw = float(num_match.group(1))
            return _scale_raw(param_key, raw, normalized)
        except ValueError:
            pass

    return None


# Per-param raw→normalized scaling rules
_PARAM_RAW_RANGES: dict[str, tuple[float, float]] = {
    "x_position":     (-180.0, 180.0),
    "y_position":     (-90.0,   90.0),
    "z_position":     (  0.0,    1.0),
    "spread":         (  0.0,    1.0),
    "size":           (  0.0,    1.0),
    "lfe_enable":     (  0.0,    1.0),
    "loudness_target":(-31.0,  -10.0),
    "bed_channel_config":(0.0,   1.0),
    "binaural_mode":  (  0.0,    1.0),
    "monitor_format": (  0.0,    1.0),
    "head_tracking":  (  0.0,    1.0),
    "codec_output":   (  0.0,    1.0),
}


def _scale_raw(param_key: str, raw: float, normalized_phrase: str) -> Optional[float]:
    """Convert a raw number to a 0–1 normalized value for a given param."""
    # Percent string → divide by 100 first
    if "%" in normalized_phrase or "percent" in normalized_phrase:
        raw = raw / 100.0

    lo, hi = _PARAM_RAW_RANGES.get(param_key, (0.0, 1.0))

    # Already in 0–1 range and param uses 0–1 → keep as-is
    if lo == 0.0 and hi == 1.0:
        if 0.0 <= raw <= 1.0:
            return raw
        # Treat >1 values as percentage (e.g. "80" → 0.8)
        if 1.0 < raw <= 100.0:
            return raw / 100.0
        return max(0.0, min(1.0, raw))

    # Degree-scaled params (x: -180–180, y: -90–90, loudness: -31– -10)
    # If the raw value is already in 0–1 AND no explicit "degrees"/"°" hint,
    # treat it as already-normalized (e.g. resolve_value("x_position","0.75") → 0.75)
    if 0.0 <= raw <= 1.0 and "degree" not in normalized_phrase and "°" not in normalized_phrase:
        return raw

    # Value is in the raw range → normalize to 0–1
    if lo <= raw <= hi:
        return (raw - lo) / (hi - lo)

    # Value could be a percentage of the range (e.g. "80" meaning 80% of full range)
    if 0.0 <= raw <= 100.0 and (hi - lo) > 1.0:
        return raw / 100.0

    # Clamp to valid range
    return max(0.0, min(1.0, (raw - lo) / (hi - lo)))


def parse_atmos_command(text: str) -> Optional[dict]:
    """
    Parse a full natural language Atmos command.
    Returns a dict with param_key + value (normalized 0–1), or None if no match.

    Examples:
        "move the hi hat overhead"
        → {"param_key": "z_position", "value": 1.0, "track_hint": "hi hat"}

        "push the synth slightly to the right"
        → {"param_key": "x_position", "value": 0.65, "track_hint": "synth"}

        "enable binaural mode"
        → {"param_key": "binaural_mode", "value": 1.0}

        "set x to hard left on the lead"
        → {"param_key": "x_position", "value": 0.0, "track_hint": "lead"}
    """
    text_lower = text.lower()

    # ── Step 1: check direction shortcuts ─────────────────────────────────────
    # Normalize filler words so "slightly to the right" matches "slightly right"
    normalized_text = (text_lower
                       .replace(" to the ", " ")
                       .replace(" to ", " ")
                       .replace(" the ", " "))
    # Sort by key length desc so "slightly right" beats "right"
    for direction, (param_key, value) in sorted(DIRECTION_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        if direction in normalized_text or direction in text_lower:
            # Try to extract track hint
            track_hint = _extract_track_hint(text_lower, direction)
            return {
                "param_key":   param_key,
                "value":       value,
                "track_hint":  track_hint,
                "matched_by":  f"direction:{direction}",
            }

    # ── Step 2: look for param alias + value phrase ───────────────────────────
    param_key = None
    matched_alias = None
    for alias in sorted(ALIAS_MAP.keys(), key=len, reverse=True):
        if alias in text_lower:
            param_key     = ALIAS_MAP[alias]
            matched_alias = alias
            break

    if param_key:
        value = resolve_value(param_key, text_lower)
        if value is not None:
            track_hint = _extract_track_hint(text_lower, matched_alias)
            return {
                "param_key":   param_key,
                "value":       value,
                "track_hint":  track_hint,
                "matched_by":  f"alias:{matched_alias}",
            }
        # Param found but no value — return partial for clarification
        return {
            "param_key":   param_key,
            "value":       None,
            "track_hint":  _extract_track_hint(text_lower, matched_alias),
            "matched_by":  f"alias:{matched_alias}",
            "needs_value": True,
        }

    return None


def _extract_track_hint(text: str, remove_phrase: str) -> Optional[str]:
    """
    Attempt to pull a track name from the command.
    Looks for patterns like "on the X", "for X", "the X track".
    """
    patterns = [
        r"on the (.+?)(?:\s+track)?(?:\s+to|\s+at|\s+by|\s+with|$)",
        r"for the (.+?)(?:\s+track)?(?:\s+to|\s+at|$)",
        r"the (.+?) track",
        r"track[:\s]+(.+?)(?:\s+to|\s+at|$)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            hint = m.group(1).strip()
            if hint and hint not in ("it", "this", "that", "a", "the"):
                return hint
    return None


# ── Quick test ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_commands = [
        "move the hi hat overhead",
        "push the synth slightly to the right",
        "set x position to hard left",
        "enable binaural mode",
        "turn off lfe on the bass",
        "put the reverb tail behind and up high",
        "spread the strings out wide",
        "set loudness target to apple music",
        "send the kick to atmos",
        "height all the way up on the vocal",
        "z position to 0.8",
        "put the snare at ear level",
        "disable head tracking",
    ]

    print("Atmos NLP Parser — test run\n")
    for cmd in test_commands:
        result = parse_atmos_command(cmd)
        if result:
            status = f"{result['param_key']} = {result['value']}"
            track  = f"  track: {result['track_hint']}" if result.get("track_hint") else ""
            needs  = " [needs value]" if result.get("needs_value") else ""
            print(f"  '{cmd}'")
            print(f"    → {status}{needs}{track}")
        else:
            print(f"  '{cmd}' → NO MATCH")
        print()
