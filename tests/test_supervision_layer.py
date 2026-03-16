from __future__ import annotations

from src.mix.mix_state import MixState, PairMaskingAnalysis, TrackAnalysis, TrackFeatures
from src.mix.supervision_layer import SupervisionLayer


def _track(
    name: str,
    role: str,
    *,
    peak_db: float,
    rms_db: float,
    crest_db: float,
    spectral_centroid_hz: float,
    transient_density: float,
    stereo_width: float,
    mono_correlation: float,
) -> TrackAnalysis:
    return TrackAnalysis(
        track=name,
        role=role,
        sample_rate=48000,
        duration_seconds=12.0,
        channel_count=2,
        features=TrackFeatures(
            peak_db=peak_db,
            rms_db=rms_db,
            lufs_estimate=rms_db - 1.5,
            crest_db=crest_db,
            spectral_centroid_hz=spectral_centroid_hz,
            dominant_bands=(55.0, 110.0, 220.0),
            low_end_energy_bands={"sub": -15.0, "weight": -10.0, "punch": -8.0, "low_mid": -12.0},
            transient_density=transient_density,
            stereo_width=stereo_width,
            mono_correlation=mono_correlation,
        ),
    )


def test_supervision_layer_builds_ranked_directives_for_real_mix_risks() -> None:
    layer = SupervisionLayer()
    lead = _track(
        "Lead Vox",
        "lead_vocal",
        peak_db=-3.0,
        rms_db=-14.0,
        crest_db=11.0,
        spectral_centroid_hz=2300.0,
        transient_density=1.5,
        stereo_width=0.24,
        mono_correlation=0.08,
    )
    kick = _track(
        "Kick",
        "kick",
        peak_db=-4.0,
        rms_db=-15.0,
        crest_db=10.0,
        spectral_centroid_hz=900.0,
        transient_density=5.0,
        stereo_width=0.02,
        mono_correlation=0.98,
    )
    bass = _track(
        "Bass",
        "bass",
        peak_db=-5.0,
        rms_db=-15.5,
        crest_db=9.0,
        spectral_centroid_hz=450.0,
        transient_density=1.2,
        stereo_width=0.01,
        mono_correlation=0.99,
    )
    pads = _track(
        "Pads",
        "pads",
        peak_db=-8.0,
        rms_db=-16.2,
        crest_db=7.0,
        spectral_centroid_hz=1800.0,
        transient_density=0.4,
        stereo_width=0.42,
        mono_correlation=0.52,
    )
    mix_bus = _track(
        "Mix Bus",
        "mix_bus",
        peak_db=-0.3,
        rms_db=-8.5,
        crest_db=6.0,
        spectral_centroid_hz=1600.0,
        transient_density=0.8,
        stereo_width=0.19,
        mono_correlation=0.65,
    )
    masking = PairMaskingAnalysis(
        track_a="Kick",
        track_b="Bass",
        role_a="kick",
        role_b="bass",
        overlap_score=0.41,
        overlap_db=-10.0,
        dominant_conflict_hz=55.0,
        shared_peak_hz=(55.0, 110.0),
        severity="high",
    )
    state = MixState.from_analyses(
        [lead, kick, bass, pads, mix_bus],
        masking_pairs=[masking],
    )

    report = layer.analyze(state)
    directives = {directive.issue_id: directive for directive in report.directives}

    assert report.anchor_track == "Lead Vox"
    assert report.anchor_role == "lead_vocal"
    assert "phase_risk" in directives
    assert "low_end_masking" in directives
    assert "anchor_instability" in directives
    assert "support_crowding" in directives
    assert "mix_bus_guardrail" in directives

    phase = directives["phase_risk"]
    assert phase.required_strategy_role == "surgeon"
    assert phase.authority == "must"
    assert "space" in phase.blocked_roles
    assert phase.candidates[0].plugin == "InPhase"

    low_end = directives["low_end_masking"]
    assert low_end.target_track == "Bass"
    assert low_end.candidates[0].plugin == "F6"

    bus = directives["mix_bus_guardrail"]
    assert bus.required_strategy_role == "scope"
    assert {candidate.plugin for candidate in bus.candidates} & {"WLM", "WLM Plus"}


def test_supervision_candidates_expose_autonomy_tiers() -> None:
    layer = SupervisionLayer()
    lead = _track(
        "Lead Vox",
        "lead_vocal",
        peak_db=-3.0,
        rms_db=-14.0,
        crest_db=11.0,
        spectral_centroid_hz=2300.0,
        transient_density=1.5,
        stereo_width=0.24,
        mono_correlation=0.08,
    )
    state = MixState.from_analyses([lead])
    report = layer.analyze(state)

    phase_directive = next(d for d in report.directives if d.issue_id == "phase_risk")
    tiers = {candidate.plugin: candidate.autonomy_tier for candidate in phase_directive.candidates}
    assert tiers["InPhase"] in {"trusted_auto", "review_first"}
