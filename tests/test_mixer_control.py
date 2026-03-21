import inspect, pytest
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import logic_insert_robust as lir

def test_set_track_fader_exists():
    assert hasattr(lir, "set_track_fader")

def test_set_track_pan_exists():
    assert hasattr(lir, "set_track_pan")

def test_mute_track_exists():
    assert hasattr(lir, "mute_track")

def test_solo_track_exists():
    assert hasattr(lir, "solo_track")

def test_get_track_properties_exists():
    assert hasattr(lir, "get_track_properties")

def test_set_atmos_position_exists():
    assert hasattr(lir, "set_atmos_position")

def test_fader_signature():
    sig = inspect.signature(lir.set_track_fader)
    params = list(sig.parameters.keys())
    assert "track_index" in params
    assert "value" in params

def test_atmos_signature():
    sig = inspect.signature(lir.set_atmos_position)
    params = list(sig.parameters.keys())
    assert "track_index" in params
    assert "x" in params
    assert "y" in params
    assert "z" in params
