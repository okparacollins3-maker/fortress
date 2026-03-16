from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SystemState:
    tracks: list[str] = field(default_factory=list)
    tempo: int | None = None
    last_command: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)


class StateManager:
    """Tracks current state across components."""

    def __init__(self) -> None:
        self._state = SystemState()

    def add_track(self, track_name: str) -> None:
        self._state.tracks.append(track_name)

    def set_tempo(self, bpm: int) -> None:
        self._state.tempo = bpm

    def set_last_command(self, command: dict[str, Any]) -> None:
        self._state.last_command = command

    def add_error(self, message: str) -> None:
        self._state.errors.append(message)

    def snapshot(self) -> SystemState:
        return self._state
