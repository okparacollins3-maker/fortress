from src.mix.manual_semantic_review import ManualSemanticReviewer


def test_cla_76_semantic_review_extracts_compression_controls() -> None:
    reviewer = ManualSemanticReviewer()
    review = reviewer.build_review("CLA-76")

    assert review["source_status"] == "manual_text"
    assert "compression" in review["manual_semantics"]["core_capabilities"]
    assert any("Attack" in control or "Release" in control for control in review["manual_semantics"]["control_domains"])
    assert review["manual_semantics"]["overview"]


def test_h_reverb_semantic_review_extracts_reverb_features() -> None:
    reviewer = ManualSemanticReviewer()
    review = reviewer.build_review("H-Reverb")

    capabilities = review["manual_semantics"]["core_capabilities"]
    assert review["source_status"] == "manual_text"
    assert "reverb" in capabilities
    assert "modulation" in capabilities
    assert "de-essing" in capabilities


def test_lil_tube_uses_recovered_text_fallback() -> None:
    reviewer = ManualSemanticReviewer()
    review = reviewer.build_review("Lil Tube")

    assert review["source_status"] == "manual_text_recovered_partial"
    assert review["review_status"]["confidence"] in {"medium", "low"}
    assert any("recovered" in gap.lower() for gap in review["gaps"])


def test_emo_iem_uses_bundle_metadata_fallback() -> None:
    reviewer = ManualSemanticReviewer()
    review = reviewer.build_review("EMO-IEM")

    assert review["source_status"] == "bundle_metadata_fallback"
    assert "spatial monitoring" in review["manual_semantics"]["core_capabilities"]
    assert review["gaps"]
