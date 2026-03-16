import pytest
from src.logic.waves import WavesController

class TestWavesController:
    """Test Waves plugin control"""
    
    def test_controller_init(self):
        """Test controller initialization"""
        controller = WavesController()
        assert controller is not None
    
    def test_set_parameter(self, monkeypatch):
        """Test setting a parameter without entering live fallback control paths."""
        controller = WavesController()

        monkeypatch.setattr(controller, "_resolve_plugin_name", lambda plugin: "H-Reverb")
        monkeypatch.setattr(controller, "_resolve_parameter_candidates", lambda plugin, param: ["mix"])
        monkeypatch.setattr(
            controller,
            "_get_parameter_info",
            lambda plugin, param: {"range": [0.0, 100.0], "control_methods": ["au_parameter"]},
        )
        monkeypatch.setattr(
            controller,
            "_set_via_au",
            lambda plugin, param, value, info: {"success": True, "method": "au_parameter", "time_ms": 1},
        )
        monkeypatch.setattr(controller, "_verify_write", lambda plugin, param, value, method: True)

        result = controller.set_parameter("H-Reverb", "mix", 50)

        assert result["success"] is True
        assert result["plugin"] == "H-Reverb"
        assert result["parameter"] == "mix"
        assert result["method"] == "au_parameter"

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
