#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# Allow running from either fortress root or deployment folder.
for _candidate in [
    Path(__file__).resolve().parent,
    Path.cwd(),
    Path("~/trap-machine/fortress").expanduser(),
    Path("/Users/dxxb/trap-machine/fortress"),
]:
    if (_candidate / "src" / "logic" / "waves" / "controller.py").exists():
        candidate_str = str(_candidate)
        if candidate_str not in sys.path:
            sys.path.insert(0, candidate_str)
        break

from src.logic.waves.controller import ControlMethod, WavesController


@dataclass
class Readback:
    source: str
    plugin_query: str
    component: str
    parameter_identifier: str
    parameter_display_name: str
    value: float


class VerifiedWavesController:
    """
    Strict wrapper around WavesController.

    "verified=True" means we observed a numeric readback change through the
    AU-host readback path for AU writes. For non-AU methods we do not currently
    have stable per-parameter readback from the live Logic plugin instance.
    """

    def __init__(self, *, strict: bool = True, epsilon: float = 1e-4) -> None:
        self.controller = WavesController()
        self.strict = strict
        self.epsilon = float(epsilon)

    @staticmethod
    def _canonical(value: str) -> str:
        return "".join(ch if ch.isalnum() else "_" for ch in value.strip().lower()).strip("_")

    def _candidate_plugin_queries(self, resolved_plugin: str, plugin_query: str) -> List[str]:
        queries: List[str] = [resolved_plugin, plugin_query]
        key = self._canonical(resolved_plugin)
        for alias, preferred_list in self.controller.PLUGIN_ALIAS_PREFERENCES.items():
            if self._canonical(alias) == key:
                queries = [*preferred_list, *queries]
                break

        deduped: List[str] = []
        for item in queries:
            if item and item not in deduped:
                deduped.append(item)
        return deduped

    def _match_parameter_from_scan(
        self,
        *,
        parameter_query: str,
        scanned_parameters: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        if not scanned_parameters:
            return None

        query_key = self._canonical(parameter_query)
        query_tokens = [token for token in query_key.split("_") if token]

        best: tuple[int, Dict[str, Any]] | None = None
        for row in scanned_parameters:
            identifier = str(row.get("identifier", ""))
            display = str(row.get("display_name", ""))
            haystack_key = self._canonical(f"{identifier}_{display}")
            haystack_tokens = [token for token in haystack_key.split("_") if token]

            score = 0
            if haystack_key == query_key:
                score += 10_000
            if query_key and query_key in haystack_key:
                score += 1_500
            overlap = len(set(query_tokens) & set(haystack_tokens))
            score += overlap * 100

            if score <= 0:
                continue
            if best is None or score > best[0]:
                best = (score, row)

        if best:
            return best[1]

        # Fallback: first parameter with numeric value.
        for row in scanned_parameters:
            try:
                float(row.get("value"))
                return row
            except Exception:
                continue
        return None

    def _readback_au_scan(
        self,
        *,
        plugin_query: str,
        resolved_plugin: str,
        parameter_query: str,
    ) -> tuple[Optional[Readback], Optional[str]]:
        backend = self.controller._au_host  # noqa: SLF001
        if backend is None:
            return None, "au_host_unavailable"

        errors: List[str] = []
        for candidate_query in self._candidate_plugin_queries(resolved_plugin, plugin_query):
            try:
                payload = backend.scan(plugin_query=candidate_query, limit=10000, timeout=45)
            except Exception as exc:
                errors.append(f"{candidate_query}: {exc}")
                continue

            if not payload.get("ok"):
                errors.append(f"{candidate_query}: {payload.get('error', 'scan_failed')}")
                continue

            scanned = payload.get("parameters")
            if not isinstance(scanned, list) or not scanned:
                errors.append(f"{candidate_query}: no_parameters")
                continue

            match = self._match_parameter_from_scan(
                parameter_query=parameter_query,
                scanned_parameters=scanned,
            )
            if match is None:
                errors.append(f"{candidate_query}: parameter_not_found")
                continue

            try:
                value = float(match.get("value"))
            except Exception:
                errors.append(f"{candidate_query}: parameter_value_not_numeric")
                continue

            return (
                Readback(
                    source="au_scan_standalone",
                    plugin_query=candidate_query,
                    component=str(payload.get("component", "")),
                    parameter_identifier=str(match.get("identifier", "")),
                    parameter_display_name=str(match.get("display_name", "")),
                    value=value,
                ),
                None,
            )

        return None, " | ".join(errors) if errors else "readback_failed"

    def set_parameter_verified(
        self,
        plugin_name: str,
        param_name: str,
        value: float,
        *,
        methods_override: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        started = time.time()

        resolved_plugin = self.controller._resolve_plugin_name(plugin_name)  # noqa: SLF001
        if not resolved_plugin:
            return {
                "success": False,
                "verified": False,
                "error": f"Unknown plugin: {plugin_name}",
                "method": None,
            }

        parameter_candidates = self.controller._resolve_parameter_candidates(  # noqa: SLF001
            resolved_plugin,
            param_name,
        )
        if not parameter_candidates:
            return {
                "success": False,
                "verified": False,
                "error": f"Unknown parameter: {plugin_name}.{param_name}",
                "method": None,
                "resolved_plugin": resolved_plugin,
            }

        resolved_parameter = parameter_candidates[0]
        param_info = self.controller._get_parameter_info(resolved_plugin, resolved_parameter)  # noqa: SLF001
        if not isinstance(param_info, dict):
            return {
                "success": False,
                "verified": False,
                "error": f"Missing parameter metadata for {resolved_plugin}.{resolved_parameter}",
                "method": None,
            }

        candidate_value = self.controller._adapt_value_to_range(float(value), param_info)  # noqa: SLF001
        methods = methods_override or param_info.get(
            "control_methods",
            [
                ControlMethod.AU_PARAMETER.value,
                ControlMethod.MIDI_CC.value,
                ControlMethod.KEYBOARD_VALUE.value,
                ControlMethod.MACRO.value,
                ControlMethod.UI_AUTOMATION.value,
            ],
        )
        if (
            ControlMethod.KEYBOARD_VALUE.value not in methods
            and ControlMethod.UI_AUTOMATION.value in methods
        ):
            methods = list(methods)
            ui_index = methods.index(ControlMethod.UI_AUTOMATION.value)
            methods.insert(ui_index, ControlMethod.KEYBOARD_VALUE.value)

        before, before_error = self._readback_au_scan(
            plugin_query=plugin_name,
            resolved_plugin=resolved_plugin,
            parameter_query=resolved_parameter,
        )

        raw_result: Dict[str, Any] = {"success": False, "method": None, "error": None}
        method_errors: List[str] = []
        for method in methods:
            method_value = method.value if isinstance(method, ControlMethod) else str(method)
            try:
                if method_value == ControlMethod.AU_PARAMETER.value:
                    raw_result = self.controller._set_via_au(  # noqa: SLF001
                        resolved_plugin,
                        resolved_parameter,
                        candidate_value,
                        param_info,
                    )
                elif method_value == ControlMethod.MIDI_CC.value:
                    raw_result = self.controller._set_via_midi(  # noqa: SLF001
                        resolved_plugin,
                        resolved_parameter,
                        candidate_value,
                        param_info,
                    )
                elif method_value == ControlMethod.KEYBOARD_VALUE.value:
                    raw_result = self.controller._set_via_keyboard(  # noqa: SLF001
                        resolved_plugin,
                        resolved_parameter,
                        candidate_value,
                        param_info,
                    )
                elif method_value == ControlMethod.MACRO.value:
                    raw_result = self.controller._set_via_macro(  # noqa: SLF001
                        resolved_plugin,
                        resolved_parameter,
                        candidate_value,
                        param_info,
                    )
                elif method_value == ControlMethod.UI_AUTOMATION.value:
                    self.controller._ensure_logic_frontmost()  # noqa: SLF001
                    self.controller._attempt_open_plugin_window(resolved_plugin)  # noqa: SLF001
                    raw_result = self.controller._set_via_ui(  # noqa: SLF001
                        resolved_plugin,
                        resolved_parameter,
                        candidate_value,
                        param_info,
                    )
                else:
                    continue
            except Exception as exc:
                method_errors.append(f"{method_value}: {exc}")
                continue

            if raw_result.get("success"):
                break

        if not raw_result.get("success"):
            raw_result = {
                "success": False,
                "method": None,
                "error": " | ".join(method_errors) if method_errors else "no_method_succeeded",
            }

        after, after_error = self._readback_au_scan(
            plugin_query=plugin_name,
            resolved_plugin=resolved_plugin,
            parameter_query=resolved_parameter,
        )

        method = str(raw_result.get("method") or "")
        verified = False
        verification_reason = "unverified"
        observed_delta: Optional[float] = None

        if not raw_result.get("success"):
            verification_reason = "controller_failed_before_verification"
        elif method == ControlMethod.AU_PARAMETER.value and before and after:
            observed_delta = after.value - before.value
            changed = not math.isclose(after.value, before.value, abs_tol=self.epsilon)

            near_target = math.isclose(after.value, candidate_value, abs_tol=max(self.epsilon, 0.01))
            verified = changed and near_target
            if not changed:
                verification_reason = "au_readback_no_change"
            elif not near_target:
                verification_reason = "au_readback_not_near_target"
            else:
                verification_reason = "au_readback_changed_and_near_target"
        elif method == ControlMethod.KEYBOARD_VALUE.value:
            before_raw = raw_result.get("before")
            after_raw = raw_result.get("after")
            try:
                before_v = float(before_raw)
                after_v = float(after_raw)
                observed_delta = after_v - before_v
                changed = not math.isclose(after_v, before_v, abs_tol=self.epsilon)
                near_target = math.isclose(after_v, candidate_value, abs_tol=max(self.epsilon, 0.01))
                verified = changed and near_target
                if not changed:
                    verification_reason = "keyboard_no_change"
                elif not near_target:
                    verification_reason = "keyboard_not_near_target"
                else:
                    verification_reason = "keyboard_changed_and_near_target"
            except Exception:
                verification_reason = "keyboard_missing_numeric_readback"
        elif method == ControlMethod.AU_PARAMETER.value:
            verification_reason = f"au_readback_missing(before_error={before_error}, after_error={after_error})"
        else:
            verification_reason = "no_live_logic_parameter_readback_for_non_au_method"

        raw_success = bool(raw_result.get("success"))
        success = raw_success and verified if self.strict else raw_success

        elapsed_ms = round((time.time() - started) * 1000.0, 2)
        return {
            "success": success,
            "verified": verified,
            "strict_mode": self.strict,
            "method": method or None,
            "plugin": plugin_name,
            "resolved_plugin": resolved_plugin,
            "parameter": param_name,
            "resolved_parameter": resolved_parameter,
            "requested_value": float(value),
            "effective_value": float(candidate_value),
            "before": None
            if before is None
            else {
                "value": before.value,
                "component": before.component,
                "parameter_identifier": before.parameter_identifier,
                "parameter_display_name": before.parameter_display_name,
                "source": before.source,
                "plugin_query": before.plugin_query,
            },
            "after": None
            if after is None
            else {
                "value": after.value,
                "component": after.component,
                "parameter_identifier": after.parameter_identifier,
                "parameter_display_name": after.parameter_display_name,
                "source": after.source,
                "plugin_query": after.plugin_query,
            },
            "delta": observed_delta,
            "verification_reason": verification_reason,
            "readback_errors": {
                "before": before_error,
                "after": after_error,
            },
            "method_errors": method_errors,
            "raw_controller_result": raw_result,
            "time_ms": elapsed_ms,
        }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Set Waves parameter with strict verification (no false success)."
    )
    parser.add_argument("--plugin", required=True, help="Plugin name, e.g. H-Reverb")
    parser.add_argument("--parameter", required=True, help="Parameter name, e.g. mix")
    parser.add_argument("--value", required=True, type=float, help="Target value")
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Return success when controller reports success even if verification fails.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    parser.add_argument(
        "--methods",
        default="",
        help="Optional comma-separated method order override (au_parameter,midi_cc,macro,ui_automation).",
    )
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    controller = VerifiedWavesController(strict=not args.no_strict)
    methods_override = [item.strip() for item in args.methods.split(",") if item.strip()]
    result = controller.set_parameter_verified(
        args.plugin,
        args.parameter,
        args.value,
        methods_override=methods_override or None,
    )
    if args.pretty:
        print(json.dumps(result, indent=2))
    else:
        print(json.dumps(result))


if __name__ == "__main__":
    main()
