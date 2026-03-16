from __future__ import annotations

import math

from src.mix.feature_extractor import FeatureExtractor


def _sine_wave(frequency_hz: float, sample_rate: int, duration_seconds: float, amplitude: float = 1.0) -> list[float]:
    frame_count = int(sample_rate * duration_seconds)
    return [
        amplitude * math.sin((2.0 * math.pi * frequency_hz * index) / sample_rate)
        for index in range(frame_count)
    ]


def test_feature_extractor_detects_low_end_dominant_bands() -> None:
    sample_rate = 4096
    extractor = FeatureExtractor(fft_size=4096)
    bass = [
        (0.8 * sample) + (0.4 * harmonic) + (0.2 * upper)
        for sample, harmonic, upper in zip(
            _sine_wave(55, sample_rate, 1.0),
            _sine_wave(110, sample_rate, 1.0),
            _sine_wave(220, sample_rate, 1.0),
        )
    ]
    analysis = extractor.analyze_samples(bass, sample_rate=sample_rate, track="bass", role="bass")

    assert analysis.track == "bass"
    assert analysis.role == "bass"
    assert any(abs(value - 55.0) <= 2.0 for value in analysis.features.dominant_bands)
    assert any(abs(value - 110.0) <= 2.0 for value in analysis.features.dominant_bands)
    assert analysis.features.crest_db > 0.0
    assert analysis.features.spectral_centroid_hz < 200.0


def test_feature_extractor_reports_stereo_width_and_correlation() -> None:
    sample_rate = 4096
    extractor = FeatureExtractor(fft_size=4096)
    source = _sine_wave(440, sample_rate, 1.0, amplitude=0.8)

    monoish = extractor.analyze_samples([source, source], sample_rate, track="keys", role="keys")
    wide = extractor.analyze_samples(
        [source, [-sample for sample in source]],
        sample_rate,
        track="fx",
        role="fx_short",
    )

    assert monoish.features.stereo_width < 0.05
    assert monoish.features.mono_correlation > 0.99
    assert wide.features.stereo_width > 0.45
    assert wide.features.mono_correlation < -0.95


def test_feature_extractor_finds_pair_masking_and_builds_mix_state() -> None:
    sample_rate = 4096
    extractor = FeatureExtractor(fft_size=4096)

    kick = extractor.analyze_samples(
        _sine_wave(55, sample_rate, 1.0, amplitude=0.9),
        sample_rate,
        track="kick",
        role="kick",
    )
    bass = extractor.analyze_samples(
        [
            low + harmonic
            for low, harmonic in zip(
                _sine_wave(55, sample_rate, 1.0, amplitude=0.8),
                _sine_wave(110, sample_rate, 1.0, amplitude=0.3),
            )
        ],
        sample_rate,
        track="bass",
        role="bass",
    )

    masking = extractor.analyze_pair_masking(kick, bass)
    state = extractor.build_mix_state([kick, bass])

    assert masking.overlap_score > 0.3
    assert masking.severity in {"medium", "high"}
    assert masking.dominant_conflict_hz is not None
    assert abs(masking.dominant_conflict_hz - 55.0) <= 3.0
    assert len(state.masking_pairs) == 1
    assert state.masking_pairs[0].track_a == "kick"
