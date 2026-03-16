from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Callable

from .safety import assert_safe_output_path


class MacroValidationError(ValueError):
    """Raised when macro structure is invalid."""


class MacroExecutionError(RuntimeError):
    """Raised when macro execution fails."""


VALID_ACTIONS = {"keystroke", "key_code", "delay", "applescript"}
VALID_MODIFIERS = {"command down", "shift down", "option down", "control down"}


@dataclass(frozen=True)
class MacroStep:
    action: str
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.action not in VALID_ACTIONS:
            raise MacroValidationError(
                f"Unknown action '{self.action}'. Expected one of {sorted(VALID_ACTIONS)}"
            )


@dataclass(frozen=True)
class Macro:
    name: str
    steps: tuple[MacroStep, ...]
    version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "metadata": self.metadata,
            "steps": [{"action": step.action, "payload": step.payload} for step in self.steps],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Macro":
        steps = tuple(
            MacroStep(action=str(item["action"]), payload=dict(item.get("payload", {})))
            for item in payload.get("steps", [])
        )
        return cls(
            name=str(payload["name"]),
            steps=steps,
            version=int(payload.get("version", 1)),
            metadata=dict(payload.get("metadata", {})),
        )


@dataclass
class MacroStore:
    """Stores macros as JSON files under a directory."""

    root_dir: Path

    def _path_for(self, macro_name: str) -> Path:
        safe_name = macro_name.strip().lower().replace(" ", "_")
        return self.root_dir / f"{safe_name}.json"

    def save(self, macro: Macro) -> Path:
        safe_root = assert_safe_output_path(self.root_dir)
        safe_root.mkdir(parents=True, exist_ok=True)
        path = assert_safe_output_path(self._path_for(macro.name))
        path.write_text(json.dumps(macro.to_dict(), indent=2), encoding="utf-8")
        return path

    def load(self, macro_name: str) -> Macro:
        path = self._path_for(macro_name)
        if not path.exists():
            raise MacroValidationError(f"Macro '{macro_name}' does not exist at {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        return Macro.from_dict(payload)

    def list_macros(self) -> list[str]:
        if not self.root_dir.exists():
            return []
        return sorted(path.stem for path in self.root_dir.glob("*.json"))


def _render_modifiers(modifiers: list[str] | tuple[str, ...] | None) -> str:
    if not modifiers:
        return ""
    normalized = [modifier.strip().lower() for modifier in modifiers]
    invalid = [modifier for modifier in normalized if modifier not in VALID_MODIFIERS]
    if invalid:
        raise MacroValidationError(f"Unsupported modifiers: {invalid}")
    rendered = ", ".join(normalized)
    return f" using {{{rendered}}}"


def _compile_step(step: MacroStep, process_name: str) -> tuple[str, int]:
    action = step.action
    payload = step.payload

    if action == "delay":
        seconds = float(payload.get("seconds", 0))
        if seconds < 0:
            raise MacroValidationError("delay seconds must be >= 0")
        script = f"delay {seconds}"
        return script, max(1, int(seconds + 2))

    if action == "applescript":
        script = str(payload.get("script", "")).strip()
        if not script:
            raise MacroValidationError("applescript step requires payload.script")
        timeout = int(payload.get("timeout", 8))
        return script, timeout

    if action == "keystroke":
        text = str(payload.get("text", ""))
        if not text:
            raise MacroValidationError("keystroke step requires payload.text")
        modifiers = _render_modifiers(payload.get("modifiers"))
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        script = f"""
tell application "System Events"
  tell process "{process_name}"
    set frontmost to true
    keystroke "{escaped}"{modifiers}
  end tell
end tell
"""
        timeout = int(payload.get("timeout", 8))
        return script, timeout

    if action == "key_code":
        key_code = int(payload.get("code", -1))
        if key_code < 0:
            raise MacroValidationError("key_code step requires payload.code >= 0")
        modifiers = _render_modifiers(payload.get("modifiers"))
        script = f"""
tell application "System Events"
  tell process "{process_name}"
    set frontmost to true
    key code {key_code}{modifiers}
  end tell
end tell
"""
        timeout = int(payload.get("timeout", 8))
        return script, timeout

    raise MacroValidationError(f"Unknown action '{action}'")


@dataclass
class MacroRunner:
    """Executes macro steps through an AppleScript runner function."""

    run_applescript_fn: Callable[[str, int], str]
    default_process_name: str = "Logic Pro X"

    def execute(self, macro: Macro, process_name: str | None = None) -> list[str]:
        target_process = process_name or self.default_process_name
        outputs: list[str] = []
        for step in macro.steps:
            script, timeout = _compile_step(step, target_process)
            try:
                outputs.append(self.run_applescript_fn(script, timeout))
            except Exception as exc:
                raise MacroExecutionError(f"Step '{step.action}' failed: {exc}") from exc
        return outputs

