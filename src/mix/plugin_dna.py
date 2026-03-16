from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class PluginDNAProfile:
    plugin: str
    priority_tier: str
    host_kind: str
    primary_role: str
    sonic_summary: str
    manual_claim: str
    foreground_background: str
    x_label: str
    x_score: float
    y_label: str
    y_score: float
    z_label: str
    z_score: float
    verified_by_ear: bool
    manual_ready_for_autonomy: bool
    payload: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "PluginDNAProfile":
        coordinate = payload["gibson_coordinate"]
        ear_validation = payload["ear_validation"]
        grounding = payload["manual_grounding"]
        return cls(
            plugin=payload["plugin"],
            priority_tier=payload["priority_tier"],
            host_kind=payload["host_kind"],
            primary_role=payload["supervision_hints"]["primary_role"],
            sonic_summary=payload["sonic_identity"]["summary"],
            manual_claim=payload["sonic_identity"]["manual_claim"],
            foreground_background=coordinate["foreground_background"],
            x_label=coordinate["x_axis"]["label"],
            x_score=float(coordinate["x_axis"]["score"]),
            y_label=coordinate["y_axis"]["label"],
            y_score=float(coordinate["y_axis"]["score"]),
            z_label=coordinate["z_axis"]["label"],
            z_score=float(coordinate["z_axis"]["score"]),
            verified_by_ear=bool(ear_validation["verified"]),
            manual_ready_for_autonomy=bool(grounding["manual_ready_for_autonomy"]),
            payload=payload,
        )


class PluginDNALayer:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        payload = json.loads((self.root / "data/waves_plugin_dna.json").read_text())
        self._summary = payload["summary"]
        self._plugins = {
            item["plugin"].lower(): PluginDNAProfile.from_dict(item)
            for item in payload["plugins"]
        }

    def get_plugin(self, plugin_name: str) -> PluginDNAProfile:
        lowered = plugin_name.strip().lower()
        if lowered in self._plugins:
            return self._plugins[lowered]
        for profile in self._plugins.values():
            aliases = [alias.lower() for alias in profile.payload.get("aliases", [])]
            if lowered in aliases:
                return profile
        raise KeyError(plugin_name)

    def summary(self) -> dict[str, Any]:
        return dict(self._summary)

    def tier_plugins(self, tier: str) -> list[PluginDNAProfile]:
        return [profile for profile in self._plugins.values() if profile.priority_tier == tier]
