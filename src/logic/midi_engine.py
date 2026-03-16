from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


class MidiValidationError(ValueError):
    """Raised when MIDI note data is invalid."""


@dataclass(frozen=True, order=True)
class MidiNote:
    """A MIDI note event in beat time."""

    start_beat: float
    duration_beats: float
    pitch: int
    velocity: int = 100
    channel: int = 0

    def __post_init__(self) -> None:
        if self.start_beat < 0:
            raise MidiValidationError("start_beat must be >= 0")
        if self.duration_beats <= 0:
            raise MidiValidationError("duration_beats must be > 0")
        if not 0 <= self.pitch <= 127:
            raise MidiValidationError("pitch must be between 0 and 127")
        if not 1 <= self.velocity <= 127:
            raise MidiValidationError("velocity must be between 1 and 127")
        if not 0 <= self.channel <= 15:
            raise MidiValidationError("channel must be between 0 and 15")

    @property
    def end_beat(self) -> float:
        return self.start_beat + self.duration_beats


@dataclass(frozen=True)
class MidiPattern:
    """A MIDI pattern specification."""

    bpm: int
    bars: int
    notes: tuple[MidiNote, ...]
    ppq: int = 480
    style: str = "trap"

    def __post_init__(self) -> None:
        if not 20 <= self.bpm <= 300:
            raise MidiValidationError("bpm must be between 20 and 300")
        if self.bars < 1:
            raise MidiValidationError("bars must be >= 1")
        if self.ppq < 24:
            raise MidiValidationError("ppq must be >= 24")


def _var_len(value: int) -> bytes:
    """Encode integer as MIDI variable-length quantity."""
    if value < 0:
        raise MidiValidationError("delta time cannot be negative")
    buffer = value & 0x7F
    chunks = []
    while True:
        chunks.append(buffer)
        value >>= 7
        if value == 0:
            break
        buffer = (value & 0x7F) | 0x80
    return bytes(reversed(chunks))


def _tempo_meta_event(bpm: int) -> bytes:
    mpqn = int(round(60_000_000 / bpm))
    return bytes(
        [
            0xFF,
            0x51,
            0x03,
            (mpqn >> 16) & 0xFF,
            (mpqn >> 8) & 0xFF,
            mpqn & 0xFF,
        ]
    )


def _timesig_meta_event() -> bytes:
    # 4/4, 24 MIDI clocks per metronome click, 8 notated 32nds per quarter.
    return bytes([0xFF, 0x58, 0x04, 0x04, 0x02, 0x18, 0x08])


def _note_events(notes: Iterable[MidiNote], ppq: int) -> list[tuple[int, bytes]]:
    events: list[tuple[int, bytes]] = []
    for note in notes:
        on_tick = int(round(note.start_beat * ppq))
        off_tick = int(round(note.end_beat * ppq))
        on_event = bytes([0x90 | note.channel, note.pitch, note.velocity])
        off_event = bytes([0x80 | note.channel, note.pitch, 0x00])
        events.append((on_tick, on_event))
        events.append((off_tick, off_event))

    # Deterministic ordering:
    # 1) earlier tick first
    # 2) NOTE OFF (0x8x) before NOTE ON (0x9x) on same tick
    # 3) lower pitch first for tie-breaks
    events.sort(key=lambda item: (item[0], item[1][0] >> 4, item[1][1], item[1][2]))
    return events


def pattern_to_midi_bytes(pattern: MidiPattern) -> bytes:
    """Build a standard MIDI file (format 0) for a pattern."""
    ppq = pattern.ppq
    track_events: list[tuple[int, bytes]] = [
        (0, _tempo_meta_event(pattern.bpm)),
        (0, _timesig_meta_event()),
    ]
    track_events.extend(_note_events(pattern.notes, ppq))

    end_tick = int(round(pattern.bars * 4 * ppq))
    track_events.append((end_tick, bytes([0xFF, 0x2F, 0x00])))

    track_events.sort(key=lambda item: (item[0], item[1][0] >> 4, item[1][1:]))

    payload = bytearray()
    last_tick = 0
    for tick, data in track_events:
        delta = tick - last_tick
        payload.extend(_var_len(delta))
        payload.extend(data)
        last_tick = tick

    track_chunk = b"MTrk" + len(payload).to_bytes(4, byteorder="big") + bytes(payload)
    header = b"MThd" + (6).to_bytes(4, byteorder="big")
    header += (0).to_bytes(2, byteorder="big")  # format 0
    header += (1).to_bytes(2, byteorder="big")  # one track
    header += ppq.to_bytes(2, byteorder="big")
    return header + track_chunk


def write_pattern(pattern: MidiPattern, output_path: Path) -> Path:
    """Write pattern as .mid file."""
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pattern_to_midi_bytes(pattern))
    return output_path


class MidiEngine:
    """Deterministic MIDI pattern generator."""

    PATTERN_TYPES = ("kick", "snare", "hihat", "bass", "trap", "chords")

    def generate(self, pattern_type: str, *, bars: int = 4, bpm: int = 140) -> MidiPattern:
        """
        Generate a MIDI pattern by type.

        Supported:
        - kick
        - snare
        - hihat
        - bass
        - trap
        - chords
        """
        normalized = pattern_type.strip().lower()
        if normalized not in self.PATTERN_TYPES:
            raise MidiValidationError(
                f"Unknown pattern type '{pattern_type}'. "
                f"Valid types: {', '.join(self.PATTERN_TYPES)}"
            )
        if normalized == "kick":
            return self.build_kick_pattern(bpm=bpm, bars=bars)
        if normalized == "snare":
            return self.build_snare_pattern(bpm=bpm, bars=bars)
        if normalized == "hihat":
            return self.build_hihat_pattern(bpm=bpm, bars=bars)
        if normalized == "bass":
            return self.build_bass_pattern(bpm=bpm, bars=bars)
        if normalized == "chords":
            return self.build_chord_progression(bpm=bpm, bars=bars)
        return self.build_trap_pattern(bpm=bpm, bars=bars)

    def build_kick_pattern(
        self,
        *,
        bpm: int = 140,
        bars: int = 4,
        note: int = 36,
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        notes: list[MidiNote] = []
        for bar in range(bars):
            bar_offset = bar * 4.0
            for beat, velocity in ((0.0, 100), (2.0, 92)):
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + beat,
                        duration_beats=0.45,
                        pitch=note,
                        velocity=velocity,
                        channel=9,
                    )
                )
        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="kick")

    def build_snare_pattern(
        self,
        *,
        bpm: int = 140,
        bars: int = 4,
        note: int = 38,
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        notes: list[MidiNote] = []
        for bar in range(bars):
            bar_offset = bar * 4.0
            for beat in (1.0, 3.0):
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + beat,
                        duration_beats=0.35,
                        pitch=note,
                        velocity=100,
                        channel=9,
                    )
                )
        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="snare")

    def build_hihat_pattern(
        self,
        *,
        bpm: int = 140,
        bars: int = 4,
        note: int = 42,
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        notes: list[MidiNote] = []
        for bar in range(bars):
            bar_offset = bar * 4.0
            for sixteenth in range(16):
                beat = sixteenth / 4.0
                velocity = 96 if sixteenth % 4 == 0 else 76
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + beat,
                        duration_beats=0.12,
                        pitch=note,
                        velocity=velocity,
                        channel=9,
                    )
                )
        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="hihat")

    def build_bass_pattern(
        self,
        *,
        bpm: int = 140,
        bars: int = 4,
        scale_notes: tuple[int, ...] = (48, 50, 51, 53, 55, 56, 58, 60),
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        if len(scale_notes) < 7:
            raise MidiValidationError("scale_notes must contain at least 7 notes")
        notes: list[MidiNote] = []
        pattern = (0, 4, 0, 6)
        for bar in range(bars):
            bar_offset = bar * 4.0
            for beat, index in enumerate(pattern):
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + float(beat),
                        duration_beats=0.85,
                        pitch=scale_notes[index],
                        velocity=100,
                        channel=0,
                    )
                )
        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="bass")

    def build_trap_pattern(
        self,
        *,
        bpm: int = 140,
        bars: int = 2,
        root_note: int = 36,
        hat_note: int = 42,
        clap_note: int = 39,
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        notes: list[MidiNote] = []

        # 808 pattern
        bass_steps = (0, 6, 8, 14)
        for bar in range(bars):
            bar_offset = bar * 4.0
            for step in bass_steps:
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + step / 4.0,
                        duration_beats=0.45,
                        pitch=root_note,
                        velocity=108 if step in (0, 8) else 96,
                        channel=0,
                    )
                )

        # Hats: straight 1/8ths with deterministic accents
        for bar in range(bars):
            bar_offset = bar * 4.0
            for step in range(8):
                velocity = 88 if step % 2 == 0 else 74
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + step * 0.5,
                        duration_beats=0.18,
                        pitch=hat_note,
                        velocity=velocity,
                        channel=9,
                    )
                )

        # Clap on beats 2 and 4
        for bar in range(bars):
            bar_offset = bar * 4.0
            for beat in (1.0, 3.0):
                notes.append(
                    MidiNote(
                        start_beat=bar_offset + beat,
                        duration_beats=0.24,
                        pitch=clap_note,
                        velocity=96,
                        channel=9,
                    )
                )

        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="trap")

    def build_chord_progression(
        self,
        *,
        bpm: int = 140,
        bars: int = 4,
        root_notes: tuple[int, ...] = (48, 46, 43, 41),  # C, Bb, G, F
        chord_intervals: tuple[int, ...] = (0, 3, 7),  # minor triad
        channel: int = 0,
    ) -> MidiPattern:
        if bars < 1:
            raise MidiValidationError("bars must be >= 1")
        if not root_notes:
            raise MidiValidationError("root_notes cannot be empty")
        notes: list[MidiNote] = []

        for bar in range(bars):
            root = root_notes[bar % len(root_notes)]
            start = bar * 4.0
            for interval in chord_intervals:
                notes.append(
                    MidiNote(
                        start_beat=start,
                        duration_beats=3.8,
                        pitch=root + interval,
                        velocity=88,
                        channel=channel,
                    )
                )

        return MidiPattern(bpm=bpm, bars=bars, notes=tuple(notes), style="chords")
