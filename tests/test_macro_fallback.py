from __future__ import annotations

from pathlib import Path

from src.logic.macro_fallback import Macro, MacroRunner, MacroStep, MacroStore, MacroValidationError


def test_macro_store_roundtrip(tmp_path: Path) -> None:
    store = MacroStore(tmp_path / "macros")
    macro = Macro(
        name="transport_stop",
        steps=(
            MacroStep(action="key_code", payload={"code": 49}),
            MacroStep(action="delay", payload={"seconds": 0.1}),
        ),
        metadata={"scope": "transport"},
    )
    path = store.save(macro)
    assert path.exists()
    loaded = store.load("transport_stop")
    assert loaded.name == macro.name
    assert len(loaded.steps) == 2


def test_macro_runner_executes_all_steps() -> None:
    seen: list[str] = []

    def fake_runner(script: str, timeout: int) -> str:
        seen.append(script)
        return "ok"

    runner = MacroRunner(fake_runner)
    macro = Macro(
        name="simple",
        steps=(
            MacroStep(action="keystroke", payload={"text": "abc"}),
            MacroStep(action="key_code", payload={"code": 36}),
            MacroStep(action="delay", payload={"seconds": 0.01}),
        ),
    )
    outputs = runner.execute(macro)
    assert len(outputs) == 3
    assert len(seen) == 3


def test_invalid_modifier_rejected() -> None:
    try:
        Macro(
            name="bad",
            steps=(
                MacroStep(
                    action="keystroke",
                    payload={"text": "x", "modifiers": ["super down"]},
                ),
            ),
        )
        runner = MacroRunner(lambda script, timeout: "ok")
        runner.execute(
            Macro(
                name="bad",
                steps=(
                    MacroStep(
                        action="keystroke",
                        payload={"text": "x", "modifiers": ["super down"]},
                    ),
                ),
            )
        )
        assert False, "Expected MacroValidationError"
    except MacroValidationError:
        pass
