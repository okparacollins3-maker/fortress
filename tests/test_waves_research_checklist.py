from __future__ import annotations

import json
from pathlib import Path

from tools.build_waves_research_checklist import build_rows, build_summary


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def test_research_checklist_covers_all_plugins() -> None:
    rows = build_rows()
    summary = build_summary(rows)
    assert len(rows) == 252
    assert summary["total_plugins"] == 252


def test_research_checklist_dossier_override_marks_cla_76_complete() -> None:
    rows = build_rows()
    cla = next(row for row in rows if row["plugin"] == "CLA-76")
    assert cla["source"] == "manual_dossier"
    assert cla["manual_reviewed"] is True
    assert cla["gibson_3d_reviewed"] is True
    assert cla["owsinski_cross_checked"] is True
    assert cla["minimum_sources_met"] is True
    assert cla["ear_verified"] is True
    assert cla["complete"] is True


def test_research_checklist_api_2500_partial_state_is_visible() -> None:
    rows = build_rows()
    api = next(row for row in rows if row["plugin"] == "API-2500")
    assert api["manual_reviewed"] is True
    assert api["gibson_3d_reviewed"] is True
    assert api["owsinski_cross_checked"] is True
    assert api["minimum_sources_met"] is True
    assert api["ear_verified"] is False
    assert api["complete"] is False
