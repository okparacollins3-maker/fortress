from __future__ import annotations

from src.brain.logic_laws import LogicLawBook
from src.brain.command_center import AutonomousCommandCenter


def test_owsinski_lawbook_loads_all_six_elements() -> None:
    book = LogicLawBook()

    assert book.summary()["elements"] == 5
    assert {
        law.element_id for law in book.laws
    } == {"foundation", "rhythm", "lead", "pad", "fill"}


def test_owsinski_lawbook_maps_track_roles_to_expected_elements() -> None:
    book = LogicLawBook()

    foundation = book.laws_for_track_role("bass")
    lead = book.laws_for_track_role("lead_vocal")
    pad = book.laws_for_track_role("pads")
    fill = book.laws_for_track_role("fx_long")

    assert foundation[0].law_id == "owsinski_foundation_stability"
    assert lead[0].law_id == "owsinski_lead_presence"
    assert pad[0].law_id == "owsinski_pad_support"
    assert fill[0].law_id == "owsinski_fill_interest"


def test_autonomy_plan_exposes_governing_laws_for_foundation_track() -> None:
    center = AutonomousCommandCenter()
    plan = center.plan_intent("lock z axis", track_role="bass", limit=5)

    assert plan.arrangement_element == "Foundation"
    assert plan.governing_laws
    assert plan.governing_laws[0]["law_id"] == "owsinski_foundation_stability"
    assert plan.governing_laws[0]["spatial_implication"]["z_axis"] == "stable_front_mid"
    assert plan.candidates[0].law_alignment_score > 0
    assert any("Foundation" in reason for reason in plan.candidates[0].law_alignment_reasons)


def test_autonomy_plan_exposes_governing_laws_for_lead_track() -> None:
    center = AutonomousCommandCenter()
    plan = center.plan_intent("go underground", track_role="lead_vocal", limit=5)

    assert plan.arrangement_element == "Lead"
    assert plan.governing_laws[0]["law_id"] == "owsinski_lead_presence"
    assert plan.candidates[0].plugin in {"Abbey Road RS124", "CLA-76"}
    assert plan.candidates[0].law_alignment_score > 0
    assert any("Lead" in reason for reason in plan.candidates[0].law_alignment_reasons)
