from __future__ import annotations

import json
from pathlib import Path

from src.mix.plugin_dna import PluginDNALayer


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def test_plugin_dna_file_covers_runtime_inventory() -> None:
    payload = json.loads((ROOT / "data/waves_plugin_dna.json").read_text())
    assert payload["summary"]["plugins"] == 252
    assert len(payload["plugins"]) == 252


def test_plugin_dna_layer_resolves_manual_validated_entry() -> None:
    layer = PluginDNALayer(ROOT)
    cla = layer.get_plugin("CLA-76")
    assert cla.verified_by_ear is True
    assert cla.manual_ready_for_autonomy is True
    assert cla.foreground_background == "foreground"


def test_plugin_dna_layer_resolves_space_tool() -> None:
    layer = PluginDNALayer(ROOT)
    chambers = layer.get_plugin("Abbey Road Chambers")
    assert chambers.primary_role == "space"
    assert chambers.foreground_background == "background"
    assert chambers.manual_claim
