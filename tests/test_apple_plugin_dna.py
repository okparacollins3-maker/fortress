import json, pathlib, pytest

REPO = pathlib.Path(__file__).parent.parent
THEORY_MAP = REPO / "data" / "apple_plugin_theory_map.json"
DNA = REPO / "data" / "apple_plugin_dna.json"

def test_theory_map_exists():
    assert THEORY_MAP.exists()

def test_theory_map_plugin_count():
    data = json.loads(THEORY_MAP.read_text())
    assert len(data["plugins"]) >= 70

def test_theory_map_required_fields():
    data = json.loads(THEORY_MAP.read_text())
    required = {"name", "vendor", "mixing_role", "sonic_character", "typical_use", "parameters"}
    for plugin in data["plugins"]:
        missing = required - set(plugin.keys())
        assert not missing, f"{plugin.get('name')} missing: {missing}"

def test_all_vendors_are_apple():
    data = json.loads(THEORY_MAP.read_text())
    for p in data["plugins"]:
        assert p["vendor"] == "Apple", f"{p['name']} has vendor={p['vendor']}"

def test_dna_exists():
    assert DNA.exists()

def test_dna_plugin_count():
    data = json.loads(DNA.read_text())
    assert len(data["plugins"]) >= 70

def test_channel_eq_present():
    data = json.loads(THEORY_MAP.read_text())
    names = [p["name"] for p in data["plugins"]]
    assert "Channel EQ" in names

def test_space_designer_present():
    data = json.loads(THEORY_MAP.read_text())
    names = [p["name"] for p in data["plugins"]]
    assert "Space Designer" in names
