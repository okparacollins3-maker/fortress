from __future__ import annotations

from pathlib import Path

from src.logic.midi_engine import MidiEngine, MidiNote, MidiValidationError, pattern_to_midi_bytes, write_pattern


def test_invalid_note_rejected() -> None:
    try:
        MidiNote(start_beat=-1, duration_beats=0.5, pitch=36)
        assert False, "Expected MidiValidationError"
    except MidiValidationError:
        pass


def test_trap_pattern_deterministic_shape() -> None:
    engine = MidiEngine()
    pattern = engine.build_trap_pattern(bpm=140, bars=2)
    assert pattern.bpm == 140
    assert pattern.bars == 2
    assert len(pattern.notes) == 28


def test_generate_kick_pattern() -> None:
    engine = MidiEngine()
    pattern = engine.generate("kick", bars=4, bpm=140)
    assert pattern.style == "kick"
    assert len(pattern.notes) == 8


def test_generate_unknown_pattern_rejected() -> None:
    engine = MidiEngine()
    try:
        engine.generate("xyz", bars=2, bpm=140)
        assert False, "Expected MidiValidationError"
    except MidiValidationError:
        pass


def test_midi_bytes_deterministic() -> None:
    engine = MidiEngine()
    pattern = engine.build_trap_pattern(bpm=142, bars=1)
    a = pattern_to_midi_bytes(pattern)
    b = pattern_to_midi_bytes(pattern)
    assert a == b
    assert a.startswith(b"MThd")
    assert b"MTrk" in a


def test_write_pattern(tmp_path: Path) -> None:
    engine = MidiEngine()
    pattern = engine.build_chord_progression(bpm=128, bars=2)
    output = tmp_path / "pattern.mid"
    write_pattern(pattern, output)
    data = output.read_bytes()
    assert data.startswith(b"MThd")
    assert output.exists()
