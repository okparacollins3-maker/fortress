from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = DEFAULT_ROOT / "config" / "autonomous_config.json"


def _normalize_intent(value: str) -> str:
    lowered = value.strip().lower()
    compact = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")

    alias_map = {
        "go_underground": {
            "go_underground",
            "go underground",
            "underground",
            "underground_aggression",
            "apollo_red",
            "che_style",
        },
        "lock_z_axis": {
            "lock_z_axis",
            "lock the z axis",
            "lock z axis",
            "front_of_stage",
            "push_front",
        },
        "clean_the_mud": {
            "clean_the_mud",
            "clean the mud",
            "mud",
            "remove_mud",
            "fix_masking",
        },
        "vocal_forward": {
            "vocal_forward",
            "vocal front",
            "vocal_forwardness",
            "push_vocal_front",
        },
        "808_vs_vocal": {
            "808_vs_vocal",
            "808 vocal",
            "808_vs_vocal_lane",
            "sub_vs_vocal",
        },
    }
    for canonical, aliases in alias_map.items():
        if lowered in aliases or compact in aliases:
            return canonical
    return compact


@dataclass(frozen=True)
class IntentBias:
    intent_id: str
    description: str
    required_strategy_role: str
    desired_tags: tuple[str, ...]
    default_track_role: str | None
    preferred_plugins: tuple[str, ...]
    notes: tuple[str, ...]
    buffer_override: int | None
    clipping_override: bool | None

    @classmethod
    def from_dict(cls, intent_id: str, payload: dict[str, Any]) -> "IntentBias":
        return cls(
            intent_id=intent_id,
            description=payload["description"],
            required_strategy_role=payload["required_strategy_role"],
            desired_tags=tuple(payload.get("desired_tags", [])),
            default_track_role=payload.get("default_track_role"),
            preferred_plugins=tuple(payload.get("preferred_plugins", [])),
            notes=tuple(payload.get("notes", [])),
            buffer_override=payload.get("buffer_override"),
            clipping_override=payload.get("clipping_override"),
        )


@dataclass(frozen=True)
class AutonomousProfile:
    name: str
    description: str
    analysis_mode: str
    voice_style: str
    target_z_depth: int
    saturation_tolerance: str
    clipping_allowed: bool
    buffer_size_active: int
    key_plugins: tuple[str, ...]
    guardrails: tuple[str, ...]
    intent_biases: dict[str, IntentBias]

    @classmethod
    def from_dict(cls, name: str, payload: dict[str, Any]) -> "AutonomousProfile":
        intent_biases = {
            _normalize_intent(intent_id): IntentBias.from_dict(_normalize_intent(intent_id), item)
            for intent_id, item in payload.get("intent_biases", {}).items()
        }
        return cls(
            name=name,
            description=payload["description"],
            analysis_mode=payload["analysis_mode"],
            voice_style=payload["voice_style"],
            target_z_depth=int(payload["target_z_depth"]),
            saturation_tolerance=payload["saturation_tolerance"],
            clipping_allowed=bool(payload["clipping_allowed"]),
            buffer_size_active=int(payload["buffer_size_active"]),
            key_plugins=tuple(payload.get("key_plugins", [])),
            guardrails=tuple(payload.get("guardrails", [])),
            intent_biases=intent_biases,
        )

    def resolve_intent(self, intent: str) -> IntentBias:
        normalized = _normalize_intent(intent)
        if normalized in self.intent_biases:
            return self.intent_biases[normalized]
        raise KeyError(intent)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "analysis_mode": self.analysis_mode,
            "voice_style": self.voice_style,
            "target_z_depth": self.target_z_depth,
            "saturation_tolerance": self.saturation_tolerance,
            "clipping_allowed": self.clipping_allowed,
            "buffer_size_active": self.buffer_size_active,
            "key_plugins": list(self.key_plugins),
            "guardrails": list(self.guardrails),
            "intent_biases": {
                intent_id: {
                    "description": bias.description,
                    "required_strategy_role": bias.required_strategy_role,
                    "desired_tags": list(bias.desired_tags),
                    "default_track_role": bias.default_track_role,
                    "preferred_plugins": list(bias.preferred_plugins),
                    "notes": list(bias.notes),
                    "buffer_override": bias.buffer_override,
                    "clipping_override": bias.clipping_override,
                }
                for intent_id, bias in self.intent_biases.items()
            },
        }


class AutonomousConfig:
    def __init__(
        self,
        root: str | Path | None = None,
        config_path: str | Path | None = None,
    ) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.config_path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
        self._payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        self._profiles = {
            name: AutonomousProfile.from_dict(name, payload)
            for name, payload in self._payload["profiles"].items()
        }

    @property
    def active_profile_name(self) -> str:
        return self._payload["active_profile"]

    @property
    def profiles(self) -> dict[str, AutonomousProfile]:
        return dict(self._profiles)

    def list_profiles(self) -> tuple[str, ...]:
        return tuple(self._profiles)

    def get_profile(self, name: str | None = None) -> AutonomousProfile:
        target = name or self.active_profile_name
        if target not in self._profiles:
            raise KeyError(target)
        return self._profiles[target]

    def activate(self, name: str) -> AutonomousProfile:
        if name not in self._profiles:
            raise KeyError(name)
        self._payload["active_profile"] = name
        self.config_path.write_text(json.dumps(self._payload, indent=2) + "\n", encoding="utf-8")
        return self.get_profile(name)


__all__ = [
    "AutonomousConfig",
    "AutonomousProfile",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_ROOT",
    "IntentBias",
]
