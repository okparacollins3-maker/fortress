from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.mix import PluginDNALayer, StrategyLayer

from .autonomous_profile import AutonomousConfig, AutonomousProfile, IntentBias
from .logic_laws import LogicLaw, LogicLawBook


DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class PlannedPlugin:
    plugin: str
    strategy_role: str
    primary_role: str
    z_label: str
    foreground_background: str
    autonomy_tier: str
    manual_ready_for_autonomy: bool
    verified_by_ear: bool
    law_alignment_score: int
    law_alignment_reasons: tuple[str, ...]
    reason_summary: tuple[str, ...]
    safe_starting_moves: tuple[dict[str, str], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin": self.plugin,
            "strategy_role": self.strategy_role,
            "primary_role": self.primary_role,
            "z_label": self.z_label,
            "foreground_background": self.foreground_background,
            "autonomy_tier": self.autonomy_tier,
            "manual_ready_for_autonomy": self.manual_ready_for_autonomy,
            "verified_by_ear": self.verified_by_ear,
            "law_alignment_score": self.law_alignment_score,
            "law_alignment_reasons": list(self.law_alignment_reasons),
            "reason_summary": list(self.reason_summary),
            "safe_starting_moves": [dict(item) for item in self.safe_starting_moves],
        }


@dataclass(frozen=True)
class IntentPlan:
    input_intent: str
    normalized_intent: str
    profile: str
    track_role: str | None
    description: str
    required_strategy_role: str
    desired_tags: tuple[str, ...]
    buffer_size: int
    clipping_allowed: bool
    target_z_depth: int
    arrangement_element: str | None
    governing_laws: tuple[dict[str, Any], ...]
    notes: tuple[str, ...]
    candidates: tuple[PlannedPlugin, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_intent": self.input_intent,
            "normalized_intent": self.normalized_intent,
            "profile": self.profile,
            "track_role": self.track_role,
            "description": self.description,
            "required_strategy_role": self.required_strategy_role,
            "desired_tags": list(self.desired_tags),
            "buffer_size": self.buffer_size,
            "clipping_allowed": self.clipping_allowed,
            "target_z_depth": self.target_z_depth,
            "arrangement_element": self.arrangement_element,
            "governing_laws": [dict(law) for law in self.governing_laws],
            "notes": list(self.notes),
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }


class AutonomousCommandCenter:
    def __init__(
        self,
        root: str | Path | None = None,
        config_path: str | Path | None = None,
    ) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.config = AutonomousConfig(self.root, config_path=config_path)
        self.strategy = StrategyLayer(self.root)
        self.dna = PluginDNALayer(self.root)
        self.logic_laws = LogicLawBook(self.root)
        self._trusted_plugins = self._load_trusted_plugins()
        self._checklist_summary = self._load_json("reports/WAVES_DEEP_RESEARCH_CHECKLIST.json")["summary"]

    def _load_json(self, relative_path: str) -> dict[str, Any]:
        return json.loads((self.root / relative_path).read_text(encoding="utf-8"))

    def _load_trusted_plugins(self) -> set[str]:
        payload = self._load_json("data/waves_manual_brain_trusted.json")
        return {entry["plugin"] for entry in payload["plugins"]}

    def status(self) -> dict[str, Any]:
        profile = self.config.get_profile()
        trusted_summary = self._load_json("data/waves_manual_brain_trusted.json")["summary"]
        dna_summary = self.dna.summary()
        checklist_totals = self._checklist_summary["check_totals"]
        return {
            "active_profile": profile.name,
            "supported_profiles": list(self.config.list_profiles()),
            "profile": profile.to_dict(),
            "research": {
                "trusted_plugins": trusted_summary["trusted_plugins"],
                "excluded_plugins": trusted_summary["excluded_plugins"],
                "semantic_review_high_confidence": trusted_summary["semantic_review_high_confidence"],
                "manual_validated_overrides": trusted_summary["manual_validated_overrides"],
                "ear_verified": checklist_totals["ear_verified"],
                "complete": checklist_totals["complete"],
            },
            "dna": {
                "plugins": dna_summary["plugins"],
                "manual_ready_for_autonomy": dna_summary["manual_ready_for_autonomy"],
                "foreground_tools": dna_summary["foreground_tools"],
                "background_tools": dna_summary["background_tools"],
                "neutral_tools": dna_summary["neutral_tools"],
            },
            "logic_laws": self.logic_laws.summary(),
        }

    def activate_profile(self, profile_name: str) -> dict[str, Any]:
        profile = self.config.activate(profile_name)
        return {
            "active_profile": profile.name,
            "buffer_size_active": profile.buffer_size_active,
            "clipping_allowed": profile.clipping_allowed,
            "target_z_depth": profile.target_z_depth,
        }

    def show_profile(self, profile_name: str | None = None) -> dict[str, Any]:
        return self.config.get_profile(profile_name).to_dict()

    def plan_intent(
        self,
        intent: str,
        *,
        track_role: str | None = None,
        profile_name: str | None = None,
        limit: int = 5,
    ) -> IntentPlan:
        profile = self.config.get_profile(profile_name)
        bias = profile.resolve_intent(intent)
        resolved_track_role = track_role or bias.default_track_role
        applicable_laws = self.logic_laws.laws_for_track_role(resolved_track_role)
        arrangement_element = self.logic_laws.primary_element_for_track_role(resolved_track_role)
        candidates = self.strategy.recommend_for_goal(
            bias.required_strategy_role,
            track_role=resolved_track_role,
            desired_tags=bias.desired_tags,
            limit=max(limit * 4, limit),
        )
        ranked = sorted(
            candidates,
            key=lambda candidate: self._rank_candidate(candidate.plugin, bias, profile, applicable_laws),
            reverse=True,
        )[:limit]

        planned = tuple(
            self._candidate_to_plan(item.plugin, bias.required_strategy_role, applicable_laws)
            for item in ranked
        )
        buffer_size = bias.buffer_override or profile.buffer_size_active
        clipping_allowed = profile.clipping_allowed if bias.clipping_override is None else bias.clipping_override

        return IntentPlan(
            input_intent=intent,
            normalized_intent=bias.intent_id,
            profile=profile.name,
            track_role=resolved_track_role,
            description=bias.description,
            required_strategy_role=bias.required_strategy_role,
            desired_tags=bias.desired_tags,
            buffer_size=buffer_size,
            clipping_allowed=clipping_allowed,
            target_z_depth=profile.target_z_depth,
            arrangement_element=arrangement_element,
            governing_laws=tuple(law.summary() for law in applicable_laws),
            notes=bias.notes,
            candidates=planned,
        )

    def _rank_candidate(
        self,
        plugin_name: str,
        bias: IntentBias,
        profile: AutonomousProfile,
        applicable_laws: tuple[LogicLaw, ...],
    ) -> tuple[int, int, int, int, int, str]:
        strategy_profile = self.strategy.get_plugin(plugin_name)
        dna_profile = self.dna.get_plugin(plugin_name)
        bias_bonus = 0
        if plugin_name in bias.preferred_plugins:
            bias_bonus = 100 - bias.preferred_plugins.index(plugin_name)
        profile_bonus = 0
        if plugin_name in profile.key_plugins:
            profile_bonus = 40 - profile.key_plugins.index(plugin_name)
        trusted_bonus = 10 if plugin_name in self._trusted_plugins else 0
        ear_bonus = 5 if dna_profile.verified_by_ear else 0
        law_bonus, _ = self._law_alignment(plugin_name, applicable_laws)
        return (
            bias_bonus + profile_bonus + trusted_bonus + ear_bonus + law_bonus + strategy_profile.score_for_role(bias.required_strategy_role),
            bias_bonus,
            profile_bonus,
            law_bonus,
            trusted_bonus + ear_bonus,
            plugin_name.lower(),
        )

    def _candidate_to_plan(
        self,
        plugin_name: str,
        strategy_role: str,
        applicable_laws: tuple[LogicLaw, ...],
    ) -> PlannedPlugin:
        dna_profile = self.dna.get_plugin(plugin_name)
        strategy_profile = self.strategy.get_plugin(plugin_name)
        hints = dna_profile.payload["supervision_hints"]
        autonomy_tier = "trusted_auto" if plugin_name in self._trusted_plugins else "review_first"
        law_alignment_score, law_alignment_reasons = self._law_alignment(plugin_name, applicable_laws)
        reason_lines = [dna_profile.sonic_summary, hints["use_when"]]
        if law_alignment_reasons:
            reason_lines.append(f"law fit: {', '.join(law_alignment_reasons[:2])}")
        else:
            reason_lines.append(f"selection cues: {', '.join(strategy_profile.selection_cues[:3])}")
        reason_summary = (
            tuple(reason_lines)
        )
        safe_moves = tuple(
            {
                "parameter": move["parameter"],
                "target_hint": move["target_hint"],
            }
            for move in hints.get("safe_starting_moves", [])[:3]
        )
        return PlannedPlugin(
            plugin=plugin_name,
            strategy_role=strategy_role,
            primary_role=dna_profile.primary_role,
            z_label=dna_profile.z_label,
            foreground_background=dna_profile.foreground_background,
            autonomy_tier=autonomy_tier,
            manual_ready_for_autonomy=dna_profile.manual_ready_for_autonomy,
            verified_by_ear=dna_profile.verified_by_ear,
            law_alignment_score=law_alignment_score,
            law_alignment_reasons=law_alignment_reasons,
            reason_summary=reason_summary,
            safe_starting_moves=safe_moves,
        )

    def _law_alignment(
        self,
        plugin_name: str,
        applicable_laws: tuple[LogicLaw, ...],
    ) -> tuple[int, tuple[str, ...]]:
        if not applicable_laws:
            return 0, ()

        strategy_profile = self.strategy.get_plugin(plugin_name)
        dna_profile = self.dna.get_plugin(plugin_name)
        bonus = 0
        reasons: list[str] = []

        for law in applicable_laws:
            if plugin_name in law.candidate_plugins:
                bonus += 14
                reasons.append(f"{law.title}: named candidate")
            if dna_profile.primary_role in law.preferred_primary_roles:
                bonus += 8
                reasons.append(f"{law.title}: role={dna_profile.primary_role}")
            if dna_profile.z_label in law.preferred_z_labels:
                bonus += 7
                reasons.append(f"{law.title}: z={dna_profile.z_label}")
            if dna_profile.foreground_background in law.preferred_foreground_background:
                bonus += 5
                reasons.append(f"{law.title}: plane={dna_profile.foreground_background}")
            if dna_profile.z_label in law.forbidden_z_labels:
                bonus -= 10
                reasons.append(f"{law.title}: avoids z={dna_profile.z_label}")
            if any(role in strategy_profile.track_role_bias for role in law.applies_to_roles):
                bonus += 4
                reasons.append(f"{law.title}: track bias match")

        deduped: list[str] = []
        seen = set()
        for reason in reasons:
            if reason in seen:
                continue
            seen.add(reason)
            deduped.append(reason)
        return bonus, tuple(deduped[:4])


__all__ = [
    "AutonomousCommandCenter",
    "IntentPlan",
    "PlannedPlugin",
]
