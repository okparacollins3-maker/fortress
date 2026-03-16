from __future__ import annotations

from .entity_extractor import extract_entities
from .intent_classifier import Intent, detect_intent, normalize_text


def parse_command(text: str) -> dict[str, object]:
    """Parse raw text into structured command data."""
    intent, match = detect_intent(text)
    return {
        "raw_text": text,
        "normalized_text": normalize_text(text),
        "intent": intent.value,
        "entities": extract_entities(intent, match),
    }


__all__ = ["Intent", "parse_command", "detect_intent", "normalize_text"]
