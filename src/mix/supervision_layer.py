from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .mix_state import MixState, PairMaskingAnalysis, TrackAnalysis
from .strategy_layer import StrategyLayer, StrategyPluginProfile


DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class SupervisionCandidate:
    plugin: str
    strategy_role: str
    confidence: float
    autonomy_tier: str
    reasons: tuple[str, ...]
    cautions: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin": self.plugin,
            "strategy_role": self.strategy_role,
            "confidence": round(self.confidence, 3),
            "autonomy_tier": self.autonomy_tier,
            "reasons": list(self.reasons),
            "cautions": list(self.cautions),
        }


@dataclass(frozen=True)
class SupervisionDirective:
    issue_id: str
    priority: int
    authority: str
    stage: str
    target_track: str
    target_role: str
    summary: str
    required_strategy_role: str
    desired_tags: tuple[str, ...]
    reasons: tuple[str, ...]
    guardrails: tuple[str, ...]
    blocked_roles: tuple[str, ...]
    candidates: tuple[SupervisionCandidate, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "priority": self.priority,
            "authority": self.authority,
            "stage": self.stage,
            "target_track": self.target_track,
            "target_role": self.target_role,
            "summary": self.summary,
            "required_strategy_role": self.required_strategy_role,
            "desired_tags": list(self.desired_tags),
            "reasons": list(self.reasons),
            "guardrails": list(self.guardrails),
            "blocked_roles": list(self.blocked_roles),
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }


@dataclass(frozen=True)
class SupervisionReport:
    anchor_track: str | None
    anchor_role: str | None
    workflow_order: tuple[str, ...]
    hard_guardrails: tuple[dict[str, Any], ...]
    directives: tuple[SupervisionDirective, ...]
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor_track": self.anchor_track,
            "anchor_role": self.anchor_role,
            "workflow_order": list(self.workflow_order),
            "hard_guardrails": [dict(item) for item in self.hard_guardrails],
            "directives": [directive.to_dict() for directive in self.directives],
            "notes": list(self.notes),
        }


class SupervisionLayer:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.strategy = StrategyLayer(self.root)
        self.roles = self._load_json("data/mixing_roles.json")
        self.policies = self._load_json("data/mixing_supervision_policies.json")
        self.role_priority = {
            entry["role"]: int(entry["anchor_priority"])
            for entry in self.roles["roles"]
        }

    def _load_json(self, relative_path: str) -> dict[str, Any]:
        return json.loads((self.root / relative_path).read_text(encoding="utf-8"))

    def analyze(self, mix_state: MixState) -> SupervisionReport:
        anchor = self._select_anchor(mix_state.tracks)
        directives: list[SupervisionDirective] = []
        notes: list[str] = []

        directives.extend(self._detect_phase_risk(mix_state))
        directives.extend(self._detect_low_end_masking(mix_state))
        directives.extend(self._detect_anchor_instability(mix_state, anchor))
        directives.extend(self._detect_support_crowding(mix_state, anchor))
        directives.extend(self._detect_mix_bus_guardrail(mix_state))

        if anchor is None:
            notes.append("No anchor track could be selected from the provided mix state.")
        else:
            notes.append(
                f"Anchor selected: {anchor.track} ({anchor.role}) with anchor priority {self.role_priority.get(anchor.role, 0)}."
            )

        directives.sort(key=lambda item: (item.priority, item.authority == "must"), reverse=True)
        hard_guardrails = tuple(self.policies["guardrails"])
        return SupervisionReport(
            anchor_track=None if anchor is None else anchor.track,
            anchor_role=None if anchor is None else anchor.role,
            workflow_order=self.strategy.workflow_order,
            hard_guardrails=hard_guardrails,
            directives=tuple(directives),
            notes=tuple(notes),
        )

    def _select_anchor(self, tracks: tuple[TrackAnalysis, ...]) -> TrackAnalysis | None:
        if not tracks:
            return None

        def rank(track: TrackAnalysis) -> tuple[float, float, str]:
            priority = float(self.role_priority.get(track.role, 0))
            loudness_bonus = max(-60.0, track.features.rms_db) / 12.0
            return (priority + loudness_bonus, track.features.peak_db, track.track.lower())

        return max(tracks, key=rank)

    def _detect_phase_risk(self, mix_state: MixState) -> list[SupervisionDirective]:
        threshold = float(self.policies["thresholds"]["mono_correlation_warning"])
        danger = float(self.policies["thresholds"]["mono_correlation_danger"])
        policy = self._issue_policy("phase_risk")
        directives: list[SupervisionDirective] = []

        for track in mix_state.tracks:
            correlation = track.features.mono_correlation
            if correlation >= threshold:
                continue
            severity = "danger" if correlation <= danger else "warning"
            directives.append(
                self._directive_for_track(
                    issue_id="phase_risk",
                    priority=policy["priority"] + (5 if severity == "danger" else 0),
                    authority="must",
                    stage="scope_then_surgeon",
                    target_track=track.track,
                    target_role=track.role,
                    summary=f"{track.track} has {severity}-level mono correlation and should not be widened until phase is stabilized.",
                    reasons=(
                        f"mono correlation {track.features.mono_correlation:.3f} is below warning threshold {threshold:.2f}",
                        "phase-before-width guardrail applies",
                    ),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=tuple(policy["blocked_roles"]),
                    extra_guardrails=("phase_before_width", "manual_backing_for_autonomy"),
                )
            )
        return directives

    def _detect_low_end_masking(self, mix_state: MixState) -> list[SupervisionDirective]:
        thresholds = self.policies["thresholds"]
        min_overlap = float(thresholds["masking_overlap_moderate"])
        severe_overlap = float(thresholds["masking_overlap_severe"])
        low_min = float(thresholds["low_end_conflict_hz_min"])
        low_max = float(thresholds["low_end_conflict_hz_max"])
        low_end_roles = set(self.policies["mix_zones"]["low_end_roles"])
        policy = self._issue_policy("low_end_masking")
        directives: list[SupervisionDirective] = []

        for pair in mix_state.masking_pairs:
            roles = {pair.role_a, pair.role_b}
            if not roles.issubset(low_end_roles):
                continue
            if pair.overlap_score < min_overlap:
                continue
            if pair.dominant_conflict_hz is None:
                continue
            if not (low_min <= pair.dominant_conflict_hz <= low_max):
                continue

            target_role = self._masking_target_role(pair)
            target_track = pair.track_a if pair.role_a == target_role else pair.track_b
            severity_bonus = 5 if pair.overlap_score >= severe_overlap else 0
            directives.append(
                self._directive_for_track(
                    issue_id="low_end_masking",
                    priority=policy["priority"] + severity_bonus,
                    authority="must",
                    stage="surgeon_before_character",
                    target_track=target_track,
                    target_role=target_role,
                    summary=f"{pair.track_a} and {pair.track_b} are masking around {pair.dominant_conflict_hz:.1f} Hz; carve the lower-priority lane before adding color.",
                    reasons=(
                        f"masking overlap score {pair.overlap_score:.3f}",
                        f"dominant conflict at {pair.dominant_conflict_hz:.1f} Hz",
                    ),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=tuple(policy["blocked_roles"]),
                    extra_guardrails=("surgery_before_character", "anchor_center_protection"),
                )
            )
        return directives

    def _detect_anchor_instability(
        self,
        mix_state: MixState,
        anchor: TrackAnalysis | None,
    ) -> list[SupervisionDirective]:
        if anchor is None:
            return []

        anchor_roles = set(self.policies["mix_zones"]["anchor_roles"])
        width_max = float(self.policies["thresholds"]["anchor_width_max"])
        policy = self._issue_policy("anchor_instability")
        directives: list[SupervisionDirective] = []

        if anchor.role in anchor_roles and anchor.features.stereo_width > width_max:
            directives.append(
                self._directive_for_track(
                    issue_id="anchor_instability",
                    priority=policy["priority"] + 2,
                    authority="must",
                    stage="anchor_control",
                    target_track=anchor.track,
                    target_role=anchor.role,
                    summary=f"{anchor.track} is acting as the anchor but is wider than the protected center-lane threshold.",
                    reasons=(
                        f"stereo width {anchor.features.stereo_width:.3f} exceeds max {width_max:.2f}",
                        "anchor center protection applies",
                    ),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=("space",),
                    extra_guardrails=("anchor_center_protection",),
                )
            )

        if anchor.role == "lead_vocal":
            directives.append(
                self._directive_for_track(
                    issue_id="anchor_instability",
                    priority=policy["priority"],
                    authority="should",
                    stage="anchor_control",
                    target_track=anchor.track,
                    target_role=anchor.role,
                    summary="Lead vocal is the current anchor; maintain front placement and intelligibility before adding size effects.",
                    reasons=(
                        "lead vocal anchor should retain front-of-stage authority",
                        f"current RMS {anchor.features.rms_db:.2f} dB supports anchor status",
                    ),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=(),
                    extra_guardrails=("anchor_center_protection",),
                )
            )
        return directives

    def _detect_support_crowding(
        self,
        mix_state: MixState,
        anchor: TrackAnalysis | None,
    ) -> list[SupervisionDirective]:
        if anchor is None:
            return []

        support_roles = set(self.policies["mix_zones"]["support_roles"])
        margin = float(self.policies["thresholds"]["support_forward_margin_db"])
        policy = self._issue_policy("support_crowding")
        directives: list[SupervisionDirective] = []

        for track in mix_state.tracks:
            if track.track == anchor.track or track.role not in support_roles:
                continue
            if track.features.rms_db < anchor.features.rms_db - margin:
                continue
            directives.append(
                self._directive_for_track(
                    issue_id="support_crowding",
                    priority=policy["priority"],
                    authority="should",
                    stage="space_design",
                    target_track=track.track,
                    target_role=track.role,
                    summary=f"{track.track} is crowding the anchor lane and should be pushed deeper or wider instead of louder.",
                    reasons=(
                        f"support RMS {track.features.rms_db:.2f} dB is within {margin:.1f} dB of anchor RMS {anchor.features.rms_db:.2f} dB",
                        "support layers should not compete with the anchor at the same depth",
                    ),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=(),
                    extra_guardrails=("anchor_center_protection",),
                )
            )
        return directives

    def _detect_mix_bus_guardrail(self, mix_state: MixState) -> list[SupervisionDirective]:
        bus_roles = set(self.policies["mix_zones"]["bus_roles"])
        crest_min = float(self.policies["thresholds"]["mix_bus_crest_min_db"])
        peak_guard = float(self.policies["thresholds"]["mix_bus_peak_guardrail_db"])
        policy = self._issue_policy("mix_bus_guardrail")
        directives: list[SupervisionDirective] = []

        for track in mix_state.tracks:
            if track.role not in bus_roles:
                continue
            if track.features.crest_db >= crest_min and track.features.peak_db <= peak_guard:
                continue
            reasons = []
            if track.features.crest_db < crest_min:
                reasons.append(
                    f"crest factor {track.features.crest_db:.2f} dB is below minimum {crest_min:.1f} dB"
                )
            if track.features.peak_db > peak_guard:
                reasons.append(
                    f"peak level {track.features.peak_db:.2f} dB exceeds guardrail {peak_guard:.1f} dB"
                )
            directives.append(
                self._directive_for_track(
                    issue_id="mix_bus_guardrail",
                    priority=policy["priority"],
                    authority="must",
                    stage="scope_first",
                    target_track=track.track,
                    target_role=track.role,
                    summary=f"{track.track} is outside mix-bus guardrails and needs metering review before any louder finish.",
                    reasons=tuple(reasons),
                    desired_tags=tuple(policy["desired_tags"]),
                    required_strategy_role=policy["strategy_role"],
                    blocked_roles=("character",),
                    extra_guardrails=("limiter_last", "manual_backing_for_autonomy"),
                )
            )
        return directives

    def _directive_for_track(
        self,
        *,
        issue_id: str,
        priority: int,
        authority: str,
        stage: str,
        target_track: str,
        target_role: str,
        summary: str,
        reasons: tuple[str, ...],
        desired_tags: tuple[str, ...],
        required_strategy_role: str,
        blocked_roles: tuple[str, ...],
        extra_guardrails: tuple[str, ...],
    ) -> SupervisionDirective:
        candidates = self._build_candidates(
            required_strategy_role,
            track_role=target_role,
            desired_tags=desired_tags,
        )
        return SupervisionDirective(
            issue_id=issue_id,
            priority=priority,
            authority=authority,
            stage=stage,
            target_track=target_track,
            target_role=target_role,
            summary=summary,
            required_strategy_role=required_strategy_role,
            desired_tags=desired_tags,
            reasons=reasons,
            guardrails=extra_guardrails,
            blocked_roles=blocked_roles,
            candidates=tuple(candidates),
        )

    def _build_candidates(
        self,
        strategy_role: str,
        *,
        track_role: str,
        desired_tags: tuple[str, ...],
        limit: int = 4,
    ) -> list[SupervisionCandidate]:
        profiles = self.strategy.recommend_for_goal(
            strategy_role,
            track_role=track_role,
            desired_tags=desired_tags,
            limit=limit,
        )
        return [
            SupervisionCandidate(
                plugin=profile.plugin,
                strategy_role=strategy_role,
                confidence=self._candidate_confidence(profile, strategy_role, track_role, desired_tags),
                autonomy_tier=self._autonomy_tier(profile),
                reasons=tuple(self._candidate_reasons(profile, strategy_role, track_role, desired_tags)),
                cautions=tuple(profile.avoid_cues[:2]),
            )
            for profile in profiles
        ]

    def _candidate_confidence(
        self,
        profile: StrategyPluginProfile,
        strategy_role: str,
        track_role: str,
        desired_tags: tuple[str, ...],
    ) -> float:
        score = 0.35
        score += min(profile.score_for_role(strategy_role), 12) * 0.03
        if profile.primary_strategy_role == strategy_role:
            score += 0.12
        if track_role in profile.track_role_bias:
            score += 0.10
        if profile.manual_text_available:
            score += 0.12
        if profile.validation_status == "curated_seed":
            score += 0.12
        elif profile.validation_status == "generated_candidate":
            score += 0.05
        if profile.research_confidence == "high":
            score += 0.08
        elif profile.research_confidence == "medium":
            score += 0.04
        tag_hits = sum(1 for tag in desired_tags if tag in {value.lower() for value in profile.decision_tags})
        score += min(tag_hits, 2) * 0.04
        return max(0.05, min(score, 0.99))

    def _autonomy_tier(self, profile: StrategyPluginProfile) -> str:
        if profile.manual_text_available and profile.validation_status == "curated_seed":
            return "trusted_auto"
        if profile.manual_text_available:
            return "review_first"
        return "manual_only"

    def _candidate_reasons(
        self,
        profile: StrategyPluginProfile,
        strategy_role: str,
        track_role: str,
        desired_tags: tuple[str, ...],
    ) -> list[str]:
        reasons = [f"primary role is {profile.primary_strategy_role}"]
        if profile.primary_strategy_role != strategy_role:
            reasons.append(f"supports requested role {strategy_role}")
        if track_role in profile.track_role_bias:
            reasons.append(f"biased toward {track_role}")
        if profile.manual_text_available:
            reasons.append("local manual text available")
        if profile.validation_status == "curated_seed":
            reasons.append("curated seed entry")
        matching_tags = [tag for tag in desired_tags if tag in {value.lower() for value in profile.decision_tags}]
        if matching_tags:
            reasons.append(f"matches tags: {', '.join(matching_tags[:3])}")
        return reasons[:5]

    def _masking_target_role(self, pair: PairMaskingAnalysis) -> str:
        role_priority = self.role_priority
        pair_roles = [(pair.role_a, role_priority.get(pair.role_a, 0)), (pair.role_b, role_priority.get(pair.role_b, 0))]
        pair_roles.sort(key=lambda item: item[1])
        lower_priority_role = pair_roles[0][0]
        if {pair.role_a, pair.role_b} == {"kick", "bass"}:
            return "bass"
        if {pair.role_a, pair.role_b} == {"kick", "808"}:
            return "808"
        return lower_priority_role

    def _issue_policy(self, issue_id: str) -> dict[str, Any]:
        for policy in self.policies["issue_policies"]:
            if policy["id"] == issue_id:
                return policy
        raise KeyError(issue_id)
