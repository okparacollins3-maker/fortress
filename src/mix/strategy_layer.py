from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class StrategyPluginProfile:
    plugin: str
    primary_strategy_role: str
    secondary_strategy_roles: tuple[str, ...]
    support_strategy_roles: tuple[str, ...]
    track_role_bias: tuple[str, ...]
    decision_tags: tuple[str, ...]
    selection_cues: tuple[str, ...]
    avoid_cues: tuple[str, ...]
    strategy_scores: dict[str, int]
    manual_text_available: bool
    validation_status: str
    research_confidence: str
    payload: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "StrategyPluginProfile":
        return cls(
            plugin=payload["plugin"],
            primary_strategy_role=payload["primary_strategy_role"],
            secondary_strategy_roles=tuple(payload.get("secondary_strategy_roles", [])),
            support_strategy_roles=tuple(payload.get("support_strategy_roles", [])),
            track_role_bias=tuple(payload.get("track_role_bias", [])),
            decision_tags=tuple(payload.get("decision_tags", [])),
            selection_cues=tuple(payload.get("selection_cues", [])),
            avoid_cues=tuple(payload.get("avoid_cues", [])),
            strategy_scores=dict(payload.get("strategy_scores", {})),
            manual_text_available=bool(payload.get("manual_text_available")),
            validation_status=payload.get("validation_status", "unknown"),
            research_confidence=payload.get("research_confidence", "unknown"),
            payload=payload,
        )

    def score_for_role(self, role: str) -> int:
        return int(self.strategy_scores.get(role, 0))

    def matches_role(self, role: str) -> bool:
        return (
            self.primary_strategy_role == role
            or role in self.secondary_strategy_roles
            or role in self.support_strategy_roles
        )


class StrategyLayer:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self._role_catalog = self._load_json("data/mixing_strategy_roles.json")
        self._strategy_map = self._load_json("data/waves_strategy_map.json")
        self._plugins = {
            profile.plugin.lower(): profile
            for profile in (
                StrategyPluginProfile.from_dict(payload)
                for payload in self._strategy_map["plugins"]
            )
        }

    def _load_json(self, relative_path: str) -> dict[str, Any]:
        return json.loads((self.root / relative_path).read_text(encoding="utf-8"))

    @property
    def workflow_order(self) -> tuple[str, ...]:
        return tuple(self._role_catalog["workflow_order"])

    def role_definition(self, role: str) -> dict[str, Any]:
        role_id = role.strip().lower()
        for group in ("core_roles", "support_roles"):
            for entry in self._role_catalog[group]:
                if entry["id"] == role_id:
                    return entry
        raise KeyError(role)

    def get_plugin(self, plugin: str) -> StrategyPluginProfile:
        lowered = plugin.strip().lower()
        if lowered in self._plugins:
            return self._plugins[lowered]
        for profile in self._plugins.values():
            aliases = [alias.lower() for alias in profile.payload.get("aliases", [])]
            if lowered in aliases:
                return profile
        raise KeyError(plugin)

    def plugins_for_role(
        self,
        role: str,
        track_role: str | None = None,
        limit: int = 10,
        require_manual_text: bool = False,
    ) -> list[StrategyPluginProfile]:
        target_role = role.strip().lower()
        candidates = [profile for profile in self._plugins.values() if profile.matches_role(target_role)]
        if require_manual_text:
            candidates = [profile for profile in candidates if profile.manual_text_available]

        def rank(profile: StrategyPluginProfile) -> tuple[int, int, int, int, str]:
            score = profile.score_for_role(target_role)
            primary_bonus = 3 if profile.primary_strategy_role == target_role else 0
            track_bonus = 2 if track_role and track_role in profile.track_role_bias else 0
            manual_bonus = 1 if profile.manual_text_available else 0
            curated_bonus = 1 if profile.validation_status == "curated_seed" else 0
            return (
                score + primary_bonus + track_bonus + manual_bonus + curated_bonus,
                score,
                primary_bonus,
                track_bonus,
                profile.plugin.lower(),
            )

        ranked = sorted(candidates, key=rank, reverse=True)
        return ranked[:limit]

    def recommend_for_goal(
        self,
        role: str,
        track_role: str | None = None,
        desired_tags: tuple[str, ...] = (),
        limit: int = 5,
    ) -> list[StrategyPluginProfile]:
        desired = {tag.strip().lower() for tag in desired_tags if tag.strip()}
        candidates = self.plugins_for_role(role, track_role=track_role, limit=max(limit * 4, limit))
        if not desired:
            return candidates[:limit]

        scored: list[tuple[int, StrategyPluginProfile]] = []
        for profile in candidates:
            tag_hits = sum(1 for tag in desired if tag in {item.lower() for item in profile.decision_tags})
            cue_hits = sum(
                1
                for tag in desired
                if any(tag in cue.lower() for cue in profile.selection_cues)
            )
            total = profile.score_for_role(role) + (tag_hits * 2) + cue_hits
            scored.append((total, profile))
        scored.sort(key=lambda item: (item[0], item[1].plugin.lower()), reverse=True)
        return [profile for _, profile in scored[:limit]]

    def summary(self) -> dict[str, Any]:
        return dict(self._strategy_map["summary"])
