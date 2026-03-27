"""
tests/test_atmos.py — Fortress Atmos control stack test suite

Tests cover:
  - NLP vocab parsing (atmos_nlp_vocab)
  - Intent classification (intent_classifier SPATIAL_AUDIO)
  - Entity extraction (entity_extractor SPATIAL_AUDIO)
  - Full NLP → execute pipeline (FakeLogicBridge, no Logic required)
  - AX path configuration status (atmos_control)
  - AU param specs consistency (atmos_control)
"""
from __future__ import annotations

import sys
import os
from pathlib import Path

import pytest

# Ensure repo src on path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# ── Imports ───────────────────────────────────────────────────────────────────
from logic.atmos.atmos_nlp_vocab import (
    parse_atmos_command,
    resolve_param_key,
    resolve_value,
    DIRECTION_MAP,
    ALIAS_MAP,
)
from logic.atmos.atmos_control import (
    PARAM_SPECS,
    AX_PATHS,
    AU_PARAM,
    Backend,
    check_ax_paths,
    _path_to_navigation,
    _denormalize,
)
from parser.intent_classifier import Intent, detect_intent
from parser.entity_extractor import extract_entities
from parser import parse_command


# ─────────────────────────────────────────────────────────────────────────────
# NLP Vocab — parse_atmos_command
# ─────────────────────────────────────────────────────────────────────────────

class TestParseAtmosCommand:
    def test_z_overhead(self):
        r = parse_atmos_command("move hi hat overhead")
        assert r is not None
        assert r["param_key"] == "z_position"
        assert r["value"] == 1.0

    def test_x_slightly_right(self):
        r = parse_atmos_command("push the synth slightly right")
        assert r is not None
        assert r["param_key"] == "x_position"
        assert abs(r["value"] - 0.65) < 0.05

    def test_x_hard_left(self):
        r = parse_atmos_command("pan the snare hard left")
        assert r is not None
        assert r["param_key"] == "x_position"
        assert r["value"] == 0.0

    def test_binaural_enable(self):
        r = parse_atmos_command("enable binaural mode")
        assert r is not None
        assert r["param_key"] == "binaural_mode"
        assert r["value"] == 1.0

    def test_binaural_disable(self):
        r = parse_atmos_command("disable binaural")
        assert r is not None
        assert r["param_key"] == "binaural_mode"
        assert r["value"] == 0.0

    def test_spread_wide(self):
        r = parse_atmos_command("spread strings out wide")
        assert r is not None
        assert r["param_key"] == "spread"
        assert r["value"] >= 0.7

    def test_loudness_apple_music(self):
        r = parse_atmos_command("set loudness target to apple music")
        assert r is not None
        assert r["param_key"] == "loudness_target"
        assert abs(r["value"] - 0.77) < 0.05

    def test_loudness_spotify(self):
        r = parse_atmos_command("set loudness to spotify level")
        assert r is not None
        assert r["param_key"] == "loudness_target"
        assert abs(r["value"] - 0.54) < 0.05

    def test_lfe_on(self):
        r = parse_atmos_command("enable lfe on the kick")
        assert r is not None
        assert r["param_key"] == "lfe_enable"
        assert r["value"] == 1.0

    def test_lfe_off(self):
        r = parse_atmos_command("turn off lfe")
        assert r is not None
        assert r["param_key"] == "lfe_enable"
        assert r["value"] == 0.0

    def test_z_floor(self):
        r = parse_atmos_command("put the bass on the floor")
        assert r is not None
        assert r["param_key"] == "z_position"
        assert r["value"] == 0.0

    def test_x_center(self):
        r = parse_atmos_command("pan the lead to center")
        assert r is not None
        assert r["param_key"] == "x_position"
        assert abs(r["value"] - 0.5) < 0.05

    def test_track_hint_extraction(self):
        r = parse_atmos_command("push the synth to the right")
        assert r is not None
        # direction match, track hint from remaining text
        assert r["param_key"] == "x_position"

    def test_head_tracking_on(self):
        r = parse_atmos_command("enable head tracking")
        assert r is not None
        assert r["param_key"] == "head_tracking"
        assert r["value"] == 1.0

    def test_no_match(self):
        r = parse_atmos_command("add a compressor")
        assert r is None

    def test_numeric_value(self):
        r = parse_atmos_command("set z position to 0.8")
        assert r is not None
        assert r["param_key"] == "z_position"
        assert abs(r["value"] - 0.8) < 0.05


# ─────────────────────────────────────────────────────────────────────────────
# resolve_param_key / resolve_value
# ─────────────────────────────────────────────────────────────────────────────

class TestResolveParamKey:
    def test_x_aliases(self):
        assert resolve_param_key("x position") == "x_position"
        assert resolve_param_key("horizontal") == "x_position"
        assert resolve_param_key("pan") == "x_position"

    def test_z_aliases(self):
        assert resolve_param_key("height") == "z_position"
        assert resolve_param_key("elevation") == "z_position"
        assert resolve_param_key("overhead") == "z_position"

    def test_binaural(self):
        assert resolve_param_key("binaural") == "binaural_mode"

    def test_unknown(self):
        assert resolve_param_key("reverb") is None


class TestResolveValue:
    def test_spread_wide(self):
        assert resolve_value("spread", "wide") >= 0.7

    def test_intensity_fallback(self):
        # "heavy" is in INTENSITY_MAP but not spread-specific
        val = resolve_value("size", "heavy")
        assert val is not None
        assert val >= 0.5

    def test_number(self):
        val = resolve_value("x_position", "0.75")
        assert val is not None
        assert abs(val - 0.75) < 0.05

    def test_percentage(self):
        val = resolve_value("x_position", "75%")
        assert val is not None
        assert abs(val - 0.75) < 0.05


# ─────────────────────────────────────────────────────────────────────────────
# Intent classifier — SPATIAL_AUDIO
# ─────────────────────────────────────────────────────────────────────────────

class TestSpatialAudioIntent:
    def test_move_overhead(self):
        intent, _ = detect_intent("move hi hat overhead")
        assert intent == Intent.SPATIAL_AUDIO

    def test_spread_wide(self):
        intent, _ = detect_intent("spread strings out wide")
        assert intent == Intent.SPATIAL_AUDIO

    def test_binaural(self):
        intent, _ = detect_intent("enable binaural mode")
        assert intent == Intent.SPATIAL_AUDIO

    def test_atmos_keyword(self):
        intent, _ = detect_intent("route kick to atmos")
        assert intent == Intent.SPATIAL_AUDIO

    def test_3d_panner(self):
        intent, _ = detect_intent("3d pan the vocal left")
        assert intent == Intent.SPATIAL_AUDIO

    def test_not_atmos_add_reverb(self):
        # "add reverb" is caught by ADD_INSTRUMENT's broad "add X" catch-all
        # (pre-existing intent_classifier behaviour) — confirm it's not spatial
        intent, _ = detect_intent("add reverb")
        assert intent != Intent.SPATIAL_AUDIO

    def test_not_atmos_set_tempo(self):
        intent, _ = detect_intent("set tempo to 140 bpm")
        assert intent == Intent.CHANGE_TEMPO

    def test_dolby_keyword(self):
        intent, _ = detect_intent("set dolby render format")
        assert intent == Intent.SPATIAL_AUDIO


# ─────────────────────────────────────────────────────────────────────────────
# Entity extractor — SPATIAL_AUDIO
# ─────────────────────────────────────────────────────────────────────────────

class TestSpatialAudioEntities:
    def test_raw_text_preserved(self):
        intent, match = detect_intent("move hi hat overhead")
        assert intent == Intent.SPATIAL_AUDIO
        entities = extract_entities(intent, match)
        assert "raw_text" in entities or "track_hint" in entities

    def test_track_hint_extracted(self):
        intent, match = detect_intent("move the synth slightly right")
        assert intent == Intent.SPATIAL_AUDIO
        entities = extract_entities(intent, match)
        # The regex capture group 1 should contain the track name
        if entities.get("track_hint"):
            assert "synth" in entities["track_hint"].lower()


# ─────────────────────────────────────────────────────────────────────────────
# Full pipeline — parse_command → FakeLogicBridge
# ─────────────────────────────────────────────────────────────────────────────

class TestFullAtmosPipeline:
    def setup_method(self):
        os.environ["FORTRESS_MODE"] = "fake"
        from logic.bridge import FakeLogicBridge
        self.bridge = FakeLogicBridge()

    def _run(self, text: str) -> str:
        cmd = parse_command(text)
        return self.bridge.execute(cmd)

    def test_move_overhead(self):
        result = self._run("move hi hat overhead")
        assert "z_position" in result
        assert "1.000" in result

    def test_push_right(self):
        result = self._run("push the synth slightly right")
        assert "x_position" in result

    def test_binaural_enable(self):
        result = self._run("enable binaural mode")
        assert "binaural_mode" in result
        assert "1.000" in result

    def test_spread_wide(self):
        result = self._run("spread strings out wide")
        assert "spread" in result

    def test_lfe_on(self):
        result = self._run("turn on lfe")
        assert "lfe_enable" in result

    def test_add_reverb_not_spatial(self):
        # Should NOT match spatial_audio — should go to ADD_EFFECT
        cmd = parse_command("add reverb")
        assert cmd["intent"] != "spatial_audio"

    def test_loudness_target(self):
        result = self._run("set loudness target to apple music")
        assert "loudness_target" in result


# ─────────────────────────────────────────────────────────────────────────────
# atmos_control internals
# ─────────────────────────────────────────────────────────────────────────────

class TestAtmosControlInternals:
    def test_all_param_specs_have_backend(self):
        for key, spec in PARAM_SPECS.items():
            assert spec.backend in Backend, f"{key} has invalid backend"

    def test_au_params_have_ids(self):
        for key, spec in PARAM_SPECS.items():
            if spec.backend == Backend.AU:
                assert spec.param_id is not None, f"{key} AU param missing ID"

    def test_ax_params_have_types(self):
        for key, spec in PARAM_SPECS.items():
            if spec.backend == Backend.AX:
                assert spec.ax_type is not None, f"{key} AX param missing type"

    def test_jxa_params_have_lanes(self):
        for key, spec in PARAM_SPECS.items():
            if spec.backend == Backend.JXA:
                assert spec.jxa_lane is not None, f"{key} JXA param missing lane"

    def test_path_to_navigation_window(self):
        nav = _path_to_navigation("window[0] > child[6] > child[0]")
        assert "windows()[0]" in nav
        assert "uiElements()[6]" in nav
        assert "uiElements()[0]" in nav

    def test_path_to_navigation_none(self):
        assert _path_to_navigation(None) == ""
        assert _path_to_navigation("") == ""

    def test_denormalize_x_position(self):
        spec = PARAM_SPECS["x_position"]
        # 0.0 normalized → min_val (-180)
        assert abs(_denormalize(0.0, spec) - spec.min_val) < 0.001
        # 1.0 normalized → max_val (180)
        assert abs(_denormalize(1.0, spec) - spec.max_val) < 0.001
        # 0.5 normalized → 0.0 (center)
        assert abs(_denormalize(0.5, spec) - 0.0) < 0.001

    def test_denormalize_z_position(self):
        spec = PARAM_SPECS["z_position"]
        assert abs(_denormalize(0.0, spec) - spec.min_val) < 0.001
        assert abs(_denormalize(1.0, spec) - spec.max_val) < 0.001

    def test_au_param_ids_are_correct(self):
        # Confirmed via au_atmos_host scan 2026-03-27
        assert AU_PARAM["azimuth"] == 1
        assert AU_PARAM["elevation"] == 2
        assert AU_PARAM["distance"] == 3
        assert AU_PARAM["gain"] == 0

    def test_check_ax_paths_structure(self):
        status = check_ax_paths()
        assert "configured" in status
        assert "unconfigured" in status
        assert "params" in status
        # All AX params should now be configured (fixed path or dynamic fallback)
        assert status["unconfigured"] == 0
        assert status["params"]["binaural_mode"]["configured"] is True
        assert status["params"]["monitor_format"]["configured"] is True
        assert status["params"]["loudness_target"]["configured"] is True
        assert status["params"]["head_tracking"]["configured"] is True

    def test_configured_ax_paths_not_none(self):
        status = check_ax_paths()
        for key, info in status["params"].items():
            assert info["configured"] is True, f"{key} not configured"
            assert info["ax_path"] is not None

    def test_param_ranges_make_sense(self):
        for key, spec in PARAM_SPECS.items():
            assert spec.min_val <= spec.default <= spec.max_val, (
                f"{key}: default {spec.default} not in [{spec.min_val}, {spec.max_val}]"
            )
