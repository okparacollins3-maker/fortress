from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OWSINSKI_LAWS_PATH = DEFAULT_ROOT / "research" / "logic_laws" / "owsinski_six_elements.json"


@dataclass(frozen=True)
class LogicLaw:
    law_id: str
    element_id: str
    title: str
    provenance: str
    source_claim: str
    operational_law: str
    applies_to_roles: tuple[str, ...]
    spatial_implication: dict[str, str]
    violation_signals: tuple[str, ...]
    preferred_primary_roles: tuple[str, ...]
    preferred_z_labels: tuple[str, ...]
    forbidden_z_labels: tuple[str, ...]
    preferred_foreground_background: tuple[str, ...]
    candidate_plugins: tuple[str, ...]
    preferred_plugin_traits: tuple[str, ...]
    forbidden_moves: tuple[str, ...]
    testable_assertions: tuple[str, ...]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "LogicLaw":
        return cls(
            law_id=payload["law_id"],
            element_id=payload["id"],
            title=payload["title"],
            provenance=payload["provenance"],
            source_claim=payload["source_claim"],
            operational_law=payload["operational_law"],
            applies_to_roles=tuple(payload.get("applies_to_roles", [])),
            spatial_implication=dict(payload.get("spatial_implication", {})),
            violation_signals=tuple(payload.get("violation_signals", [])),
            preferred_primary_roles=tuple(payload.get("preferred_primary_roles", [])),
            preferred_z_labels=tuple(payload.get("preferred_z_labels", [])),
            forbidden_z_labels=tuple(payload.get("forbidden_z_labels", [])),
            preferred_foreground_background=tuple(payload.get("preferred_foreground_background", [])),
            candidate_plugins=tuple(payload.get("candidate_plugins", [])),
            preferred_plugin_traits=tuple(payload.get("preferred_plugin_traits", [])),
            forbidden_moves=tuple(payload.get("forbidden_moves", [])),
            testable_assertions=tuple(payload.get("testable_assertions", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "law_id": self.law_id,
            "element_id": self.element_id,
            "title": self.title,
            "provenance": self.provenance,
            "source_claim": self.source_claim,
            "operational_law": self.operational_law,
            "applies_to_roles": list(self.applies_to_roles),
            "spatial_implication": dict(self.spatial_implication),
            "violation_signals": list(self.violation_signals),
            "preferred_primary_roles": list(self.preferred_primary_roles),
            "preferred_z_labels": list(self.preferred_z_labels),
            "forbidden_z_labels": list(self.forbidden_z_labels),
            "preferred_foreground_background": list(self.preferred_foreground_background),
            "candidate_plugins": list(self.candidate_plugins),
            "preferred_plugin_traits": list(self.preferred_plugin_traits),
            "forbidden_moves": list(self.forbidden_moves),
            "testable_assertions": list(self.testable_assertions),
        }

    def summary(self) -> dict[str, Any]:
        return {
            "law_id": self.law_id,
            "element_id": self.element_id,
            "title": self.title,
            "source_claim": self.source_claim,
            "operational_law": self.operational_law,
            "spatial_implication": dict(self.spatial_implication),
            "candidate_plugins": list(self.candidate_plugins[:6]),
        }


class LogicLawBook:
    def __init__(
        self,
        root: str | Path | None = None,
        owsinski_path: str | Path | None = None,
    ) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.owsinski_path = Path(owsinski_path) if owsinski_path is not None else DEFAULT_OWSINSKI_LAWS_PATH
        payload = json.loads(self.owsinski_path.read_text(encoding="utf-8"))
        self._payload = payload
        self._laws = tuple(LogicLaw.from_dict(item) for item in payload["elements"])
        self._laws_by_role: dict[str, list[LogicLaw]] = {}
        for law in self._laws:
            for role in law.applies_to_roles:
                self._laws_by_role.setdefault(role, []).append(law)

    @property
    def laws(self) -> tuple[LogicLaw, ...]:
        return self._laws

    def summary(self) -> dict[str, Any]:
        return {
            "version": self._payload["version"],
            "source": dict(self._payload["source"]),
            "elements": len(self._laws),
            "law_ids": [law.law_id for law in self._laws],
        }

    def laws_for_track_role(self, track_role: str | None) -> tuple[LogicLaw, ...]:
        if not track_role:
            return ()
        role_id = track_role.strip().lower()
        return tuple(self._laws_by_role.get(role_id, ()))

    def primary_element_for_track_role(self, track_role: str | None) -> str | None:
        laws = self.laws_for_track_role(track_role)
        if not laws:
            return None
        return laws[0].title


__all__ = [
    "DEFAULT_OWSINSKI_LAWS_PATH",
    "DEFAULT_ROOT",
    "LogicLaw",
    "LogicLawBook",
]
