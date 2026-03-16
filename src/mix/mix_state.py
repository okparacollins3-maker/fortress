from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Iterable


@dataclass(frozen=True)
class TrackFeatures:
    peak_db: float
    rms_db: float
    lufs_estimate: float
    crest_db: float
    spectral_centroid_hz: float
    dominant_bands: tuple[float, ...]
    low_end_energy_bands: dict[str, float]
    transient_density: float
    stereo_width: float
    mono_correlation: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "peak_db": round(self.peak_db, 3),
            "rms_db": round(self.rms_db, 3),
            "lufs_estimate": round(self.lufs_estimate, 3),
            "crest_db": round(self.crest_db, 3),
            "spectral_centroid_hz": round(self.spectral_centroid_hz, 3),
            "dominant_bands": [round(value, 3) for value in self.dominant_bands],
            "low_end_energy_bands": {
                key: round(value, 3) for key, value in self.low_end_energy_bands.items()
            },
            "transient_density": round(self.transient_density, 3),
            "stereo_width": round(self.stereo_width, 3),
            "mono_correlation": round(self.mono_correlation, 3),
        }


@dataclass(frozen=True)
class TrackAnalysis:
    track: str
    role: str
    sample_rate: int
    duration_seconds: float
    channel_count: int
    features: TrackFeatures
    _spectrum_profile: tuple[float, ...] = field(
        default_factory=tuple,
        repr=False,
        compare=False,
    )
    _spectrum_bin_hz: float = field(default=0.0, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "role": self.role,
            "sample_rate": self.sample_rate,
            "duration_seconds": round(self.duration_seconds, 3),
            "channel_count": self.channel_count,
            "features": self.features.to_dict(),
        }


@dataclass(frozen=True)
class PairMaskingAnalysis:
    track_a: str
    track_b: str
    role_a: str
    role_b: str
    overlap_score: float
    overlap_db: float
    dominant_conflict_hz: float | None
    shared_peak_hz: tuple[float, ...]
    severity: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "track_a": self.track_a,
            "track_b": self.track_b,
            "role_a": self.role_a,
            "role_b": self.role_b,
            "overlap_score": round(self.overlap_score, 3),
            "overlap_db": round(self.overlap_db, 3),
            "dominant_conflict_hz": (
                None
                if self.dominant_conflict_hz is None
                else round(self.dominant_conflict_hz, 3)
            ),
            "shared_peak_hz": [round(value, 3) for value in self.shared_peak_hz],
            "severity": self.severity,
        }


@dataclass(frozen=True)
class MixState:
    tracks: tuple[TrackAnalysis, ...]
    masking_pairs: tuple[PairMaskingAnalysis, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tracks": [track.to_dict() for track in self.tracks],
            "masking_pairs": [pair.to_dict() for pair in self.masking_pairs],
            "notes": list(self.notes),
        }

    def get_track(self, name: str) -> TrackAnalysis:
        lowered = name.strip().lower()
        for track in self.tracks:
            if track.track.lower() == lowered:
                return track
        raise KeyError(name)

    @classmethod
    def from_analyses(
        cls,
        analyses: Iterable[TrackAnalysis],
        masking_pairs: Iterable[PairMaskingAnalysis] | None = None,
        notes: Iterable[str] = (),
    ) -> "MixState":
        tracks = tuple(analyses)
        pairs = tuple(masking_pairs or ())
        return cls(tracks=tracks, masking_pairs=pairs, notes=tuple(notes))

    @classmethod
    def with_pairwise_masking(
        cls,
        analyses: Iterable[TrackAnalysis],
        masking_resolver: Any,
        notes: Iterable[str] = (),
    ) -> "MixState":
        tracks = tuple(analyses)
        pairs = tuple(
            masking_resolver(track_a, track_b)
            for track_a, track_b in combinations(tracks, 2)
        )
        return cls(tracks=tracks, masking_pairs=pairs, notes=tuple(notes))
