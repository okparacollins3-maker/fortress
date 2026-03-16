from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TrackManager:
    """In-memory track list helper."""

    tracks: list[str] = field(default_factory=list)

    def add_track(self, name: str) -> None:
        self.tracks.append(name)

    def remove_track(self, name: str) -> None:
        self.tracks = [track for track in self.tracks if track != name]

    def count(self) -> int:
        return len(self.tracks)
