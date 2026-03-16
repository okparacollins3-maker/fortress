from __future__ import annotations

from tools.validation_session import SessionCandidate, build_sessions, select_next_candidate


def _candidate(
    plugin: str,
    *,
    priority_tier: str = "tier_1_critical",
    host_kind: str = "standard_fx",
    category: str = "Compressor",
    manufacturer_family: str = "Family",
    strategy_primary_role: str = "anchor",
    status: str = "pending",
    research_confidence: str = "low",
) -> SessionCandidate:
    return SessionCandidate(
        plugin=plugin,
        priority_tier=priority_tier,
        host_kind=host_kind,
        category=category,
        manufacturer_family=manufacturer_family,
        strategy_primary_role=strategy_primary_role,
        status=status,
        research_confidence=research_confidence,
        verified_by_ear=False,
        book_grounding_count=1,
        manual_source_status="manual_text",
        dna_summary="summary",
        dna_manual_claim="claim",
        current_mixing_role="Lead",
        current_depth="forward",
        book_grounding=(),
    )


def test_select_next_candidate_prefers_diversity_within_session() -> None:
    selected = [
        _candidate("A", category="Compressor", manufacturer_family="Waves", strategy_primary_role="anchor")
    ]
    candidates = [
        _candidate("B", category="Compressor", manufacturer_family="Waves", strategy_primary_role="anchor"),
        _candidate("C", category="EQ", manufacturer_family="API", strategy_primary_role="surgeon"),
    ]

    picked = select_next_candidate(candidates, selected, remaining_points=3, max_complex_hosts=1)

    assert picked is not None
    assert picked.plugin == "C"


def test_build_sessions_limits_complex_hosts_per_session() -> None:
    candidates = [
        _candidate("Immersive 1", host_kind="immersive", category="Immersive"),
        _candidate("Immersive 2", host_kind="immersive", category="Immersive"),
        _candidate("Standard 1", host_kind="standard_fx", category="EQ", manufacturer_family="A"),
        _candidate("Standard 2", host_kind="standard_fx", category="Delay", manufacturer_family="B"),
    ]

    sessions = build_sessions(candidates, batch_budget=4, max_plugins=3, max_complex_hosts=1)

    assert len(sessions) >= 2
    for session in sessions:
        assert sum(1 for plugin in session["plugins"] if plugin["host_kind"] == "immersive") <= 1


def test_build_sessions_respects_plugin_cap_and_budget() -> None:
    candidates = [
        _candidate("One", host_kind="standard_fx", category="EQ", manufacturer_family="A"),
        _candidate("Two", host_kind="standard_fx", category="Delay", manufacturer_family="B"),
        _candidate("Three", host_kind="instrument", category="Instrument", manufacturer_family="C"),
        _candidate("Four", host_kind="standard_fx", category="Reverb", manufacturer_family="D"),
    ]

    sessions = build_sessions(candidates, batch_budget=4, max_plugins=3, max_complex_hosts=1)

    assert sessions
    for session in sessions:
        assert session["plugin_count"] <= 3
        assert session["total_points"] <= 4
