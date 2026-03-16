from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import src.logic.bridge as bridge_module
from src.logic.bridge import LogicBridge
from src.logic.waves_catalog import WavesControl, WavesParameter, WavesPluginCatalog


def _sample_plugin_catalog() -> WavesPluginCatalog:
    return WavesPluginCatalog(
        plugin_name="H-Delay 16.7.33",
        plugin_version="16.7.33",
        bundle_path="/Applications/Waves/Plug-Ins V16/H-Delay.bundle",
        bundle_stem="H-Delay",
        executable_name="H-Delay",
        parameters=(
            WavesParameter(
                internal_name="P_GAIN_A",
                label="Gain A",
                minimum=-24.0,
                maximum=24.0,
                units="dB",
                scale_type="Linear",
                display_only=False,
            ),
            WavesParameter(
                internal_name="P_GAIN_B",
                label="Gain B",
                minimum=-24.0,
                maximum=24.0,
                units="dB",
                scale_type="Linear",
                display_only=False,
            ),
        ),
        controls=(
            WavesControl(
                name="Gain",
                class_type="Slider",
                direction="horizontal",
                rect_l=10,
                rect_t=12,
                rect_w=120,
                rect_h=20,
                param_names=("P_GAIN_A",),
            ),
            WavesControl(
                name="Gain",
                class_type="Slider",
                direction="horizontal",
                rect_l=10,
                rect_t=42,
                rect_w=120,
                rect_h=20,
                param_names=("P_GAIN_B",),
            ),
            WavesControl(
                name="Bypass",
                class_type="Toggle",
                direction=None,
                rect_l=8,
                rect_t=80,
                rect_w=24,
                rect_h=24,
                param_names=(),
            ),
        ),
    )


def test_bridge_loads_waves_profiles_with_aliases_and_unique_control_keys(tmp_path: Path) -> None:
    bridge_module._WAVES_PROFILE_CACHE = None
    sample = _sample_plugin_catalog()
    try:
        with patch("src.logic.bridge.scan_waves_plugins", return_value=[sample]):
            bridge = LogicBridge(
                strict_verify=False,
                macro_store_dir=tmp_path / "macros",
            )

        profile = bridge.plugin_layer.registry.require("h delay")
        assert profile.name == "H-Delay"
        # Duplicate control names should be preserved with deterministic unique keys.
        keys = sorted(profile.parameters)
        assert "gain" in keys
        assert any(key != "gain" for key in keys if "gain" in key)
        # Non-parameter toggle controls are exposed for UI clicking.
        assert "bypass" in profile.parameters
        assert profile.parameters["bypass"].ui_control_kind == "button"
    finally:
        bridge_module._WAVES_PROFILE_CACHE = None
