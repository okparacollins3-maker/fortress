import json
from pathlib import Path


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def _load(rel: str):
    return json.loads((ROOT / rel).read_text())


def test_manual_dossier_exists_for_cla_76() -> None:
    dossiers = _load("data/waves_manual_validated_dossiers.json")["plugins"]
    cla = next((entry for entry in dossiers if entry["plugin"] == "CLA-76"), None)
    assert cla is not None
    assert cla["trust_level"] == "HIGH"
    assert cla["ear_verified"] is True
    assert cla["source_count"] >= 2


def test_trusted_brain_includes_manual_override_for_cla_76() -> None:
    trusted = _load("data/waves_manual_brain_trusted.json")
    cla = next((entry for entry in trusted["plugins"] if entry["plugin"] == "CLA-76"), None)
    assert cla is not None
    assert cla["source_status"] == "manual_validated_dossier"
    assert cla["review_status"]["human_line_by_line_reviewed"] is True
    assert cla["review_status"]["manual_ready_for_autonomy"] is True


def test_validation_queue_excludes_manual_override_plugins() -> None:
    queue = _load("research/waves_manual_validation_queue.json")["plugins"]
    assert not any(entry["plugin"] == "CLA-76" for entry in queue)
