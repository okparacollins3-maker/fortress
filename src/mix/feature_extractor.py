from __future__ import annotations

import cmath
import math
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from .mix_state import MixState, PairMaskingAnalysis, TrackAnalysis, TrackFeatures

EPSILON = 1e-12


@dataclass(frozen=True)
class AudioBuffer:
    sample_rate: int
    channels: tuple[tuple[float, ...], ...]

    @property
    def channel_count(self) -> int:
        return len(self.channels)

    @property
    def frame_count(self) -> int:
        return len(self.channels[0]) if self.channels else 0

    @property
    def duration_seconds(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return self.frame_count / self.sample_rate

    def mono_mix(self) -> tuple[float, ...]:
        if not self.channels:
            return ()
        if len(self.channels) == 1:
            return self.channels[0]
        mixed: list[float] = []
        for samples in zip(*self.channels):
            mixed.append(sum(samples) / len(samples))
        return tuple(mixed)


class FeatureExtractor:
    def __init__(
        self,
        fft_size: int = 4096,
        transient_frame_size: int = 256,
        transient_hop_size: int = 128,
    ) -> None:
        if fft_size <= 0 or fft_size & (fft_size - 1):
            raise ValueError("fft_size must be a positive power of two")
        self.fft_size = fft_size
        self.transient_frame_size = transient_frame_size
        self.transient_hop_size = transient_hop_size
        self.low_end_bands = (
            ("sub", 20.0, 40.0),
            ("weight", 40.0, 80.0),
            ("punch", 80.0, 120.0),
            ("low_mid", 120.0, 250.0),
        )

    def analyze_wav(self, path: str | Path, track: str, role: str) -> TrackAnalysis:
        return self.analyze_buffer(self.load_wav(path), track=track, role=role)

    def analyze_buffer(
        self,
        buffer: AudioBuffer,
        track: str,
        role: str,
    ) -> TrackAnalysis:
        mono = buffer.mono_mix()
        if not mono:
            raise ValueError("audio buffer is empty")

        peak_db = _amplitude_to_db(max(abs(sample) for channel in buffer.channels for sample in channel))
        rms = _rms(mono)
        rms_db = _amplitude_to_db(rms)
        lufs_estimate = _power_to_lufs(sum(sample * sample for sample in mono) / len(mono))
        crest_db = peak_db - rms_db

        spectrum, bin_hz = self._average_power_spectrum(mono, buffer.sample_rate)
        spectral_centroid_hz = self._spectral_centroid(spectrum, bin_hz)
        dominant_bands = self._dominant_bands(spectrum, bin_hz)
        low_end_energy_bands = self._low_end_band_energies(spectrum, bin_hz)
        transient_density = self._transient_density(mono, buffer.sample_rate)
        stereo_width = self._stereo_width(buffer.channels)
        mono_correlation = self._mono_correlation(buffer.channels)

        features = TrackFeatures(
            peak_db=peak_db,
            rms_db=rms_db,
            lufs_estimate=lufs_estimate,
            crest_db=crest_db,
            spectral_centroid_hz=spectral_centroid_hz,
            dominant_bands=dominant_bands,
            low_end_energy_bands=low_end_energy_bands,
            transient_density=transient_density,
            stereo_width=stereo_width,
            mono_correlation=mono_correlation,
        )
        return TrackAnalysis(
            track=track,
            role=role,
            sample_rate=buffer.sample_rate,
            duration_seconds=buffer.duration_seconds,
            channel_count=buffer.channel_count,
            features=features,
            _spectrum_profile=spectrum,
            _spectrum_bin_hz=bin_hz,
        )

    def analyze_samples(
        self,
        samples: Sequence[float] | Sequence[Sequence[float]],
        sample_rate: int,
        track: str,
        role: str,
    ) -> TrackAnalysis:
        return self.analyze_buffer(
            AudioBuffer(sample_rate=sample_rate, channels=_normalize_channels(samples)),
            track=track,
            role=role,
        )

    def analyze_pair_masking(
        self,
        track_a: TrackAnalysis,
        track_b: TrackAnalysis,
        max_frequency_hz: float = 5000.0,
    ) -> PairMaskingAnalysis:
        if not track_a._spectrum_profile or not track_b._spectrum_profile:
            raise ValueError("track analyses must include spectrum profiles")
        bin_hz = min(track_a._spectrum_bin_hz, track_b._spectrum_bin_hz)
        if bin_hz <= 0:
            raise ValueError("invalid spectrum bin size")

        usable_bins = min(len(track_a._spectrum_profile), len(track_b._spectrum_profile))
        limit_bin = min(usable_bins, max(2, int(max_frequency_hz / bin_hz)))
        spectrum_a = track_a._spectrum_profile[:limit_bin]
        spectrum_b = track_b._spectrum_profile[:limit_bin]

        overlap_bins = [min(a, b) for a, b in zip(spectrum_a, spectrum_b)]
        total_bins = [max(a, b) for a, b in zip(spectrum_a, spectrum_b)]
        overlap_power = sum(overlap_bins)
        total_power = sum(total_bins) or EPSILON
        overlap_score = overlap_power / total_power
        overlap_db = _power_to_db(overlap_power / max(1, len(overlap_bins)))

        ranked_conflicts = sorted(
            (
                (index * bin_hz, value)
                for index, value in enumerate(overlap_bins[1:], start=1)
                if value > EPSILON
            ),
            key=lambda item: item[1],
            reverse=True,
        )
        shared_peak_hz = tuple(
            _dedupe_frequency_peaks([frequency for frequency, _ in ranked_conflicts], limit=3)
        )
        dominant_conflict_hz = shared_peak_hz[0] if shared_peak_hz else None
        severity = _masking_severity(overlap_score)

        return PairMaskingAnalysis(
            track_a=track_a.track,
            track_b=track_b.track,
            role_a=track_a.role,
            role_b=track_b.role,
            overlap_score=overlap_score,
            overlap_db=overlap_db,
            dominant_conflict_hz=dominant_conflict_hz,
            shared_peak_hz=shared_peak_hz,
            severity=severity,
        )

    def build_mix_state(self, analyses: Iterable[TrackAnalysis]) -> MixState:
        return MixState.with_pairwise_masking(
            analyses=analyses,
            masking_resolver=self.analyze_pair_masking,
        )

    def load_wav(self, path: str | Path) -> AudioBuffer:
        with wave.open(str(path), "rb") as handle:
            sample_rate = handle.getframerate()
            channel_count = handle.getnchannels()
            sample_width = handle.getsampwidth()
            frame_count = handle.getnframes()
            raw = handle.readframes(frame_count)

        if channel_count <= 0:
            raise ValueError("wave file has no channels")

        values = _decode_pcm_bytes(raw, sample_width)
        channels = [[] for _ in range(channel_count)]
        for index, value in enumerate(values):
            channels[index % channel_count].append(value)
        return AudioBuffer(
            sample_rate=sample_rate,
            channels=tuple(tuple(channel) for channel in channels),
        )

    def _average_power_spectrum(
        self,
        mono: Sequence[float],
        sample_rate: int,
    ) -> tuple[tuple[float, ...], float]:
        frames = _select_analysis_frames(mono, self.fft_size)
        window = _hann_window(self.fft_size)
        accumulated = [0.0] * (self.fft_size // 2 + 1)
        for frame in frames:
            padded = list(frame[: self.fft_size]) + [0.0] * max(0, self.fft_size - len(frame))
            windowed = [sample * window[index] for index, sample in enumerate(padded)]
            spectrum = _fft([complex(value, 0.0) for value in windowed])
            for index, value in enumerate(spectrum[: self.fft_size // 2 + 1]):
                accumulated[index] += value.real * value.real + value.imag * value.imag
        averaged = tuple(value / len(frames) for value in accumulated)
        return averaged, sample_rate / self.fft_size

    def _spectral_centroid(
        self,
        spectrum: Sequence[float],
        bin_hz: float,
    ) -> float:
        numerator = 0.0
        denominator = 0.0
        for index, power in enumerate(spectrum[1:], start=1):
            frequency = index * bin_hz
            numerator += frequency * power
            denominator += power
        if denominator <= EPSILON:
            return 0.0
        return numerator / denominator

    def _dominant_bands(
        self,
        spectrum: Sequence[float],
        bin_hz: float,
    ) -> tuple[float, ...]:
        low_ranked = sorted(
            (
                (index * bin_hz, power)
                for index, power in enumerate(spectrum[1:], start=1)
                if 20.0 <= index * bin_hz <= 250.0
            ),
            key=lambda item: item[1],
            reverse=True,
        )
        if len(low_ranked) < 3:
            low_ranked = sorted(
                (
                    (index * bin_hz, power)
                    for index, power in enumerate(spectrum[1:], start=1)
                    if 20.0 <= index * bin_hz <= 5000.0
                ),
                key=lambda item: item[1],
                reverse=True,
            )
        peaks = _dedupe_frequency_peaks([frequency for frequency, _ in low_ranked], limit=3)
        return tuple(peaks)

    def _low_end_band_energies(
        self,
        spectrum: Sequence[float],
        bin_hz: float,
    ) -> dict[str, float]:
        values: dict[str, float] = {}
        for label, low_hz, high_hz in self.low_end_bands:
            start = max(1, int(low_hz / bin_hz))
            end = min(len(spectrum), int(high_hz / bin_hz) + 1)
            if end <= start:
                values[label] = _power_to_db(EPSILON)
                continue
            average_power = sum(spectrum[start:end]) / (end - start)
            values[label] = _power_to_db(average_power)
        return values

    def _transient_density(
        self,
        mono: Sequence[float],
        sample_rate: int,
    ) -> float:
        if len(mono) < self.transient_frame_size:
            return 0.0
        frame_rms: list[float] = []
        for start in range(0, len(mono) - self.transient_frame_size + 1, self.transient_hop_size):
            frame = mono[start : start + self.transient_frame_size]
            frame_rms.append(_rms(frame))
        if not frame_rms:
            return 0.0

        baseline = sorted(frame_rms)[len(frame_rms) // 2]
        threshold = max(baseline * 1.8, EPSILON * 10)
        transient_events = 0
        for index in range(1, len(frame_rms) - 1):
            current = frame_rms[index]
            if current <= threshold:
                continue
            if current > frame_rms[index - 1] * 1.35 and current >= frame_rms[index + 1]:
                transient_events += 1
        duration_seconds = len(mono) / sample_rate if sample_rate > 0 else 0.0
        return transient_events / duration_seconds if duration_seconds else 0.0

    def _stereo_width(self, channels: Sequence[Sequence[float]]) -> float:
        if len(channels) < 2:
            return 0.0
        left = channels[0]
        right = channels[1]
        mid = [(l + r) * 0.5 for l, r in zip(left, right)]
        side = [(l - r) * 0.5 for l, r in zip(left, right)]
        mid_rms = _rms(mid)
        side_rms = _rms(side)
        return side_rms / (mid_rms + side_rms + EPSILON)

    def _mono_correlation(self, channels: Sequence[Sequence[float]]) -> float:
        if len(channels) < 2:
            return 1.0
        left = channels[0]
        right = channels[1]
        mean_left = sum(left) / len(left)
        mean_right = sum(right) / len(right)
        numerator = sum((l - mean_left) * (r - mean_right) for l, r in zip(left, right))
        variance_left = sum((l - mean_left) ** 2 for l in left)
        variance_right = sum((r - mean_right) ** 2 for r in right)
        denominator = math.sqrt(variance_left * variance_right)
        if denominator <= EPSILON:
            return 1.0
        return max(-1.0, min(1.0, numerator / denominator))


def _normalize_channels(
    samples: Sequence[float] | Sequence[Sequence[float]],
) -> tuple[tuple[float, ...], ...]:
    if not samples:
        raise ValueError("samples are empty")
    first = samples[0]
    if isinstance(first, (int, float)):
        return (tuple(float(value) for value in samples),)

    channels = tuple(tuple(float(value) for value in channel) for channel in samples)
    if not channels:
        raise ValueError("samples are empty")
    frame_count = len(channels[0])
    if frame_count == 0:
        raise ValueError("samples are empty")
    if any(len(channel) != frame_count for channel in channels):
        raise ValueError("all channels must have the same frame count")
    return channels


def _decode_pcm_bytes(raw: bytes, sample_width: int) -> list[float]:
    if sample_width not in (1, 2, 3, 4):
        raise ValueError(f"unsupported PCM sample width: {sample_width}")
    values: list[float] = []
    if sample_width == 1:
        for byte in raw:
            values.append((byte - 128) / 128.0)
        return values

    if sample_width == 2:
        for index in range(0, len(raw), 2):
            integer = int.from_bytes(raw[index : index + 2], "little", signed=True)
            values.append(integer / 32768.0)
        return values

    if sample_width == 3:
        scale = float(1 << 23)
        for index in range(0, len(raw), 3):
            chunk = raw[index : index + 3]
            sign_byte = b"\xff" if chunk[2] & 0x80 else b"\x00"
            integer = int.from_bytes(chunk + sign_byte, "little", signed=True)
            values.append(integer / scale)
        return values

    scale = float(1 << 31)
    for index in range(0, len(raw), 4):
        integer = int.from_bytes(raw[index : index + 4], "little", signed=True)
        values.append(integer / scale)
    return values


def _select_analysis_frames(samples: Sequence[float], frame_size: int) -> list[tuple[float, ...]]:
    if len(samples) <= frame_size:
        return [tuple(samples)]

    starts = [0]
    middle = max(0, (len(samples) - frame_size) // 2)
    end = max(0, len(samples) - frame_size)
    for candidate in (middle, end):
        if candidate not in starts:
            starts.append(candidate)
    return [tuple(samples[start : start + frame_size]) for start in starts]


def _hann_window(size: int) -> tuple[float, ...]:
    if size == 1:
        return (1.0,)
    return tuple(0.5 - 0.5 * math.cos((2.0 * math.pi * index) / (size - 1)) for index in range(size))


def _fft(values: Sequence[complex]) -> list[complex]:
    size = len(values)
    if size == 1:
        return [values[0]]
    even = _fft(values[0::2])
    odd = _fft(values[1::2])
    combined = [0j] * size
    for index in range(size // 2):
        twiddle = cmath.exp((-2j * math.pi * index) / size) * odd[index]
        combined[index] = even[index] + twiddle
        combined[index + size // 2] = even[index] - twiddle
    return combined


def _rms(samples: Sequence[float]) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


def _amplitude_to_db(value: float) -> float:
    return 20.0 * math.log10(max(value, EPSILON))


def _power_to_db(value: float) -> float:
    return 10.0 * math.log10(max(value, EPSILON))


def _power_to_lufs(value: float) -> float:
    return -0.691 + _power_to_db(value)


def _dedupe_frequency_peaks(
    frequencies: Iterable[float],
    limit: int,
    minimum_spacing_hz: float = 8.0,
) -> list[float]:
    unique: list[float] = []
    for frequency in frequencies:
        rounded = round(frequency)
        if any(abs(rounded - existing) < minimum_spacing_hz for existing in unique):
            continue
        unique.append(float(rounded))
        if len(unique) >= limit:
            break
    return unique


def _masking_severity(overlap_score: float) -> str:
    if overlap_score >= 0.6:
        return "high"
    if overlap_score >= 0.35:
        return "medium"
    if overlap_score >= 0.18:
        return "low"
    return "minimal"
