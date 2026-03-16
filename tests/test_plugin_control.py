from __future__ import annotations

from pathlib import Path

from src.logic.macro_fallback import Macro, MacroRunner, MacroStep, MacroStore
from src.logic.plugin_control import (
    FallbackPluginBackend,
    MIDIPluginBackend,
    MacroMappedPluginBackend,
    MemoryPluginBackend,
    ParameterSpec,
    PluginControlLayer,
    PluginExecutionError,
    PluginParameterRequest,
    PluginValidationError,
    UIAutomationPluginBackend,
)


def test_memory_backend_applies_parameter() -> None:
    layer = PluginControlLayer(backend=MemoryPluginBackend())
    result = layer.set_parameter(
        track_index=2,
        plugin_name="channel_eq",
        parameter_name="high_cut_hz",
        value=9000,
    )
    assert result.verified is True
    assert result.value == 9000.0
    state = layer.backend_state()
    assert state[2]["channel_eq"]["high_cut_hz"] == 9000.0


def test_parameter_range_validation() -> None:
    layer = PluginControlLayer(backend=MemoryPluginBackend())
    try:
        layer.set_parameter(
            track_index=1,
            plugin_name="compressor",
            parameter_name="ratio",
            value=100,
        )
        assert False, "Expected PluginValidationError"
    except PluginValidationError:
        pass


def test_macro_mapped_backend(tmp_path: Path) -> None:
    events: list[str] = []

    def fake_runner(script: str, timeout: int) -> str:
        events.append(script)
        return "ok"

    store = MacroStore(tmp_path / "macros")
    store.save(
        Macro(
            name="set_high_cut",
            steps=(
                MacroStep(action="keystroke", payload={"text": "{{value}}"}),
                MacroStep(action="key_code", payload={"code": 36}),
            ),
        )
    )
    backend = MacroMappedPluginBackend(
        macro_store=store,
        macro_runner=MacroRunner(fake_runner),
        mapping={"channel_eq": {"high_cut_hz": "set_high_cut"}},
    )
    layer = PluginControlLayer(backend=backend)
    result = layer.set_parameter(
        track_index=1,
        plugin_name="channel_eq",
        parameter_name="high_cut_hz",
        value=7200,
    )
    assert result.verified is True
    assert "7200.0" in "".join(events)


def test_macro_mapping_missing_raises(tmp_path: Path) -> None:
    store = MacroStore(tmp_path / "macros")
    backend = MacroMappedPluginBackend(
        macro_store=store,
        macro_runner=MacroRunner(lambda script, timeout: "ok"),
        mapping={},
    )
    layer = PluginControlLayer(backend=backend)
    try:
        layer.set_parameter(
            track_index=1,
            plugin_name="channel_eq",
            parameter_name="high_cut_hz",
            value=7000,
        )
        assert False, "Expected PluginExecutionError"
    except PluginExecutionError:
        pass


def test_midi_backend_scales_to_cc_value() -> None:
    sent: list[tuple[int, int]] = []

    def sender(cc_number: int, value: int) -> None:
        sent.append((cc_number, value))

    layer = PluginControlLayer(
        backend=MIDIPluginBackend(sender=sender),
        strict_verify=True,
    )
    result = layer.set_parameter(
        track_index=1,
        plugin_name="overdrive",
        parameter_name="tone",
        value=50,
    )
    assert result.verified is True
    assert sent
    assert sent[0][0] == 21
    assert 60 <= sent[0][1] <= 67


def test_ui_backend_click_mapping() -> None:
    calls: list[str] = []

    def runner(script: str, timeout: int) -> str:
        calls.append(script)
        return "ok"

    backend = UIAutomationPluginBackend(runner=runner)
    request = PluginParameterRequest(
        track_index=1,
        plugin_name="channel_eq",
        parameter_name="high_cut_hz",
        value=10_000,
        parameter_spec=ParameterSpec(
            name="high_cut_hz",
            minimum=20.0,
            maximum=20_000.0,
            unit="hz",
            ui_slider=(100, 200, 300),
        ),
    )
    result = backend.apply(request)
    assert result.verified is True
    assert calls
    assert "click at" in calls[0]


def test_fallback_backend_tries_multiple() -> None:
    sent: list[tuple[int, int]] = []

    def sender(cc_number: int, value: int) -> None:
        sent.append((cc_number, value))

    backend = FallbackPluginBackend(
        backends=[
            MacroMappedPluginBackend(
                macro_store=MacroStore(Path("/tmp/does-not-exist")),
                macro_runner=MacroRunner(lambda script, timeout: "ok"),
                mapping={},
            ),
            MIDIPluginBackend(sender=sender),
        ]
    )
    layer = PluginControlLayer(backend=backend)
    result = layer.set_parameter(
        track_index=1,
        plugin_name="overdrive",
        parameter_name="tone",
        value=25,
    )
    assert result.verified is True
    assert sent


def test_registry_and_parameter_fuzzy_matching() -> None:
    layer = PluginControlLayer(backend=MemoryPluginBackend())
    result = layer.set_parameter(
        track_index=1,
        plugin_name="channel",
        parameter_name="high cut",
        value=6000,
    )
    assert result.verified is True
