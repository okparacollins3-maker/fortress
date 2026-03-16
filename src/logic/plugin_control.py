from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import re
from typing import Any, Callable

from .macro_fallback import Macro, MacroRunner, MacroStep, MacroStore, MacroValidationError


class PluginControlError(Exception):
    """Base plugin control error."""


class PluginValidationError(PluginControlError):
    """Raised when plugin command input is invalid."""


class PluginExecutionError(PluginControlError):
    """Raised when backend execution fails."""


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _find_best_key(query_key: str, candidates: list[str]) -> str | None:
    """
    Resolve a non-exact key using deterministic substring heuristics.
    """
    if not query_key or not candidates:
        return None

    if query_key in candidates:
        return query_key

    contains = [candidate for candidate in candidates if query_key in candidate]
    if contains:
        # Prefer startswith, then shortest canonical token.
        starts = [candidate for candidate in contains if candidate.startswith(query_key)]
        ranked = starts if starts else contains
        return sorted(ranked, key=lambda item: (len(item), item))[0]

    reverse_contains = [candidate for candidate in candidates if candidate in query_key]
    if reverse_contains:
        return sorted(reverse_contains, key=lambda item: (len(item), item))[0]

    return None


@dataclass(frozen=True)
class ParameterSpec:
    """Validation rules for a plugin parameter."""

    name: str
    minimum: float
    maximum: float
    unit: str = "linear"
    macro_id: str | None = None
    cc_number: int | None = None
    ui_slider: tuple[int, int, int] | None = None  # absolute fallback (x_min, x_max, y)
    ui_rect: tuple[int, int, int, int] | None = None  # relative plugin window rect (l, t, w, h)
    ui_direction: str | None = None
    ui_control_kind: str | None = None

    def normalize(self, value: float) -> float:
        if value < self.minimum or value > self.maximum:
            raise PluginValidationError(
                f"{self.name} out of range ({self.minimum}..{self.maximum}): {value}"
            )
        return float(value)


@dataclass(frozen=True)
class PluginProfile:
    """Parameter map for a plugin."""

    name: str
    parameters: dict[str, ParameterSpec]

    def resolve_parameter(self, parameter_name: str) -> ParameterSpec:
        key = _canonical(parameter_name)
        spec = self.parameters.get(key)
        if spec is not None:
            return spec

        best_key = _find_best_key(key, list(self.parameters))
        if best_key is not None:
            return self.parameters[best_key]

        suggestions = sorted(self.parameters)[:12]
        raise PluginValidationError(
            f"Unknown parameter '{parameter_name}' for plugin '{self.name}'. "
            f"Known (sample): {suggestions}"
        )


@dataclass
class PluginRegistry:
    """Registry of plugin profiles."""

    _profiles: dict[str, PluginProfile] = field(default_factory=dict)

    def register(self, profile: PluginProfile) -> None:
        self._profiles[_canonical(profile.name)] = profile

    def get(self, plugin_name: str) -> PluginProfile | None:
        key = _canonical(plugin_name)
        profile = self._profiles.get(key)
        if profile is not None:
            return profile

        best_key = _find_best_key(key, list(self._profiles))
        if best_key is None:
            return None
        return self._profiles[best_key]

    def require(self, plugin_name: str) -> PluginProfile:
        profile = self.get(plugin_name)
        if profile is None:
            raise PluginValidationError(
                f"Unknown plugin '{plugin_name}'. Known: {sorted(self._profiles)}"
            )
        return profile

    @classmethod
    def with_defaults(cls) -> "PluginRegistry":
        registry = cls()
        registry.register(
            PluginProfile(
                name="channel_eq",
                parameters={
                    "high_cut_hz": ParameterSpec(
                        "high_cut_hz",
                        20.0,
                        20_000.0,
                        "hz",
                        macro_id="set_eq_high_cut",
                    ),
                    "low_cut_hz": ParameterSpec("low_cut_hz", 20.0, 20_000.0, "hz"),
                    "high_shelf_db": ParameterSpec("high_shelf_db", -24.0, 24.0, "db"),
                    "low_shelf_db": ParameterSpec("low_shelf_db", -24.0, 24.0, "db"),
                },
            )
        )
        registry.register(
            PluginProfile(
                name="compressor",
                parameters={
                    "threshold_db": ParameterSpec("threshold_db", -60.0, 0.0, "db"),
                    "ratio": ParameterSpec("ratio", 1.0, 30.0, "ratio"),
                    "attack_ms": ParameterSpec("attack_ms", 0.1, 200.0, "ms"),
                    "release_ms": ParameterSpec("release_ms", 1.0, 5000.0, "ms"),
                },
            )
        )
        registry.register(
            PluginProfile(
                name="overdrive",
                parameters={
                    "drive_db": ParameterSpec("drive_db", -12.0, 36.0, "db", cc_number=20),
                    "tone": ParameterSpec("tone", 0.0, 100.0, "percent", cc_number=21),
                    "output_db": ParameterSpec("output_db", -24.0, 24.0, "db", cc_number=22),
                },
            )
        )
        return registry


@dataclass(frozen=True)
class PluginParameterRequest:
    track_index: int
    plugin_name: str
    parameter_name: str
    value: float
    parameter_spec: ParameterSpec | None = None


@dataclass(frozen=True)
class PluginApplyResult:
    plugin_name: str
    parameter_name: str
    value: float
    verified: bool
    message: str


class PluginBackend(ABC):
    """Backend interface for applying plugin parameter changes."""

    @abstractmethod
    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        raise NotImplementedError


@dataclass
class MemoryPluginBackend(PluginBackend):
    """
    In-memory backend used by tests and offline development.

    Structure:
    state[track_index][plugin_key][parameter_key] = value
    """

    state: dict[int, dict[str, dict[str, float]]] = field(default_factory=dict)

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        track_state = self.state.setdefault(request.track_index, {})
        plugin_state = track_state.setdefault(_canonical(request.plugin_name), {})
        plugin_state[_canonical(request.parameter_name)] = request.value
        return PluginApplyResult(
            plugin_name=request.plugin_name,
            parameter_name=request.parameter_name,
            value=request.value,
            verified=True,
            message="Applied in memory backend",
        )


class NullPluginBackend(PluginBackend):
    """Explicit backend for unconfigured live plugin automation."""

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        raise PluginExecutionError(
            "Plugin backend is not configured for live UI control yet. "
            "Use macro mappings or a concrete backend."
        )


def _render_macro_value(macro: Macro, value: float) -> Macro:
    token = "{{value}}"
    rendered_steps: list[MacroStep] = []
    for step in macro.steps:
        payload: dict[str, Any] = {}
        for key, payload_value in step.payload.items():
            if isinstance(payload_value, str):
                payload[key] = payload_value.replace(token, str(value))
            else:
                payload[key] = payload_value
        rendered_steps.append(MacroStep(action=step.action, payload=payload))
    return Macro(
        name=macro.name,
        steps=tuple(rendered_steps),
        version=macro.version,
        metadata=macro.metadata,
    )


@dataclass
class MacroMappedPluginBackend(PluginBackend):
    """Applies plugin parameters by executing mapped macros."""

    macro_store: MacroStore
    macro_runner: MacroRunner
    mapping: dict[str, dict[str, str]] = field(default_factory=dict)

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        plugin_key = _canonical(request.plugin_name)
        parameter_key = _canonical(request.parameter_name)
        plugin_map = self.mapping.get(plugin_key, {})
        macro_name = plugin_map.get(parameter_key)
        if not macro_name and request.parameter_spec is not None:
            macro_name = request.parameter_spec.macro_id
        if not macro_name:
            raise PluginExecutionError(
                f"No macro mapping for {request.plugin_name}.{request.parameter_name}"
            )

        try:
            macro = self.macro_store.load(macro_name)
        except MacroValidationError as exc:
            raise PluginExecutionError(str(exc)) from exc
        rendered = _render_macro_value(macro, request.value)
        outputs = self.macro_runner.execute(rendered)
        verified = len(outputs) == len(rendered.steps)
        return PluginApplyResult(
            plugin_name=request.plugin_name,
            parameter_name=request.parameter_name,
            value=request.value,
            verified=verified,
            message=f"Executed macro '{macro_name}'",
        )


@dataclass
class MIDIPluginBackend(PluginBackend):
    """
    Plugin backend that sends MIDI CC values.

    sender(cc_number, midi_value_0_to_127) must be provided by integration code.
    """

    sender: Callable[[int, int], None] | None = None

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        spec = request.parameter_spec
        if spec is None or spec.cc_number is None:
            raise PluginExecutionError(
                f"No CC mapping for {request.plugin_name}.{request.parameter_name}"
            )
        if self.sender is None:
            raise PluginExecutionError("MIDI sender is not configured")

        span = spec.maximum - spec.minimum
        if span <= 0:
            raise PluginExecutionError("Invalid parameter range for MIDI backend")

        normalized = (request.value - spec.minimum) / span
        midi_value = max(0, min(127, int(round(normalized * 127))))
        self.sender(spec.cc_number, midi_value)
        return PluginApplyResult(
            plugin_name=request.plugin_name,
            parameter_name=request.parameter_name,
            value=request.value,
            verified=True,
            message=f"Sent MIDI CC {spec.cc_number} value {midi_value}",
        )


@dataclass
class UIAutomationPluginBackend(PluginBackend):
    """
    Plugin backend using coordinate click fallback.

    runner(script, timeout) executes AppleScript.
    """

    runner: Callable[[str, int], str] | None = None
    process_name: str = "Logic Pro X"
    window_locator: Callable[[str], tuple[int, int, int, int] | None] | None = None

    def _click(self, x: int, y: int) -> None:
        if self.runner is None:
            raise PluginExecutionError("UI runner is not configured")
        script = f"""
tell application "System Events"
  tell process "{self.process_name}"
    set frontmost to true
    click at {{{x}, {y}}}
  end tell
end tell
"""
        self.runner(script, 8)

    @staticmethod
    def _normalized(spec: ParameterSpec, value: float) -> float:
        span = spec.maximum - spec.minimum
        if span <= 0:
            raise PluginExecutionError("Invalid parameter range for UI backend")
        normalized = (value - spec.minimum) / span
        return max(0.0, min(1.0, normalized))

    @staticmethod
    def _target_from_rect(
        spec: ParameterSpec,
        *,
        window_rect: tuple[int, int, int, int],
        value: float,
    ) -> tuple[int, int]:
        wx, wy, _ww, _wh = window_rect
        l, t, w, h = spec.ui_rect or (0, 0, 1, 1)
        clamped = UIAutomationPluginBackend._normalized(spec, value)
        direction = (spec.ui_direction or "vertical").lower()
        if direction == "horizontal":
            target_x = int(round(wx + l + (w * clamped)))
            target_y = int(round(wy + t + (h / 2)))
        else:
            target_x = int(round(wx + l + (w / 2)))
            target_y = int(round(wy + t + (h * (1.0 - clamped))))
        return target_x, target_y

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        spec = request.parameter_spec
        if spec is None:
            raise PluginExecutionError(
                f"No UI mapping for {request.plugin_name}.{request.parameter_name}"
            )

        # Best path: relative rect inside plugin window + value/direction mapping.
        if spec.ui_rect is not None and self.window_locator is not None:
            window = self.window_locator(request.plugin_name)
            if window is not None:
                control_kind = (spec.ui_control_kind or "").lower()
                if control_kind in {"button", "toggle", "trigger"}:
                    l, t, w, h = spec.ui_rect
                    wx, wy, _ww, _wh = window
                    target_x = int(round(wx + l + (w / 2)))
                    target_y = int(round(wy + t + (h / 2)))
                else:
                    target_x, target_y = self._target_from_rect(
                        spec,
                        window_rect=window,
                        value=request.value,
                    )
                self._click(target_x, target_y)
                return PluginApplyResult(
                    plugin_name=request.plugin_name,
                    parameter_name=request.parameter_name,
                    value=request.value,
                    verified=True,
                    message=f"UI click in plugin window at ({target_x}, {target_y})",
                )

        # Fallback: absolute slider click map.
        if spec.ui_slider is None:
            raise PluginExecutionError(
                f"No UI slider mapping for {request.plugin_name}.{request.parameter_name}"
            )
        x_min, x_max, y = spec.ui_slider
        clamped = self._normalized(spec, request.value)
        x = int(round(x_min + ((x_max - x_min) * clamped)))
        self._click(x, int(y))
        return PluginApplyResult(
            plugin_name=request.plugin_name,
            parameter_name=request.parameter_name,
            value=request.value,
            verified=True,
            message=f"UI click at ({x}, {int(y)})",
        )


@dataclass
class FallbackPluginBackend(PluginBackend):
    """Try multiple plugin backends in order."""

    backends: list[PluginBackend]

    def apply(self, request: PluginParameterRequest) -> PluginApplyResult:
        errors: list[str] = []
        for backend in self.backends:
            try:
                return backend.apply(request)
            except PluginExecutionError as exc:
                errors.append(f"{backend.__class__.__name__}: {exc}")
        raise PluginExecutionError(
            "All plugin backends failed: " + " | ".join(errors)
        )


@dataclass
class PluginControlLayer:
    """High-level plugin parameter control."""

    registry: PluginRegistry = field(default_factory=PluginRegistry.with_defaults)
    backend: PluginBackend = field(default_factory=NullPluginBackend)
    strict_verify: bool = True

    @classmethod
    def with_fallback_backends(
        cls,
        *,
        macro_store: MacroStore,
        macro_runner: MacroRunner,
        macro_mapping: dict[str, dict[str, str]] | None = None,
        midi_sender: Callable[[int, int], None] | None = None,
        ui_runner: Callable[[str, int], str] | None = None,
        window_locator: Callable[[str], tuple[int, int, int, int] | None] | None = None,
        process_name: str = "Logic Pro X",
    ) -> "PluginControlLayer":
        macro_backend = MacroMappedPluginBackend(
            macro_store=macro_store,
            macro_runner=macro_runner,
            mapping=macro_mapping or {},
        )
        midi_backend = MIDIPluginBackend(sender=midi_sender)
        ui_backend = UIAutomationPluginBackend(
            runner=ui_runner,
            process_name=process_name,
            window_locator=window_locator,
        )
        fallback = FallbackPluginBackend(
            backends=[macro_backend, midi_backend, ui_backend]
        )
        return cls(backend=fallback)

    def set_parameter(
        self,
        *,
        track_index: int,
        plugin_name: str,
        parameter_name: str,
        value: float | int,
    ) -> PluginApplyResult:
        if track_index < 1:
            raise PluginValidationError("track_index must be >= 1")
        profile = self.registry.require(plugin_name)
        spec = profile.resolve_parameter(parameter_name)

        normalized_value = spec.normalize(float(value))
        request = PluginParameterRequest(
            track_index=track_index,
            plugin_name=profile.name,
            parameter_name=spec.name,
            value=normalized_value,
            parameter_spec=spec,
        )
        result = self.backend.apply(request)
        if self.strict_verify and not result.verified:
            raise PluginExecutionError(
                f"Backend reported unverified parameter write: {result.message}"
            )
        return result

    def backend_state(self) -> dict[str, Any]:
        if isinstance(self.backend, MemoryPluginBackend):
            return self.backend.state
        return {}
