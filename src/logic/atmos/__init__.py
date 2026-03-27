"""
src/logic/atmos — Dolby Atmos control layer for Fortress Brain

Public API:
    set_param(param_key, value, track_name)   — set any Atmos param by NLP key
    get_param(param_key, track_name)          — read current value
    set_position_3d(x, y, z, track_name)     — XYZ panner in one call
    configure_renderer(settings)             — renderer settings dict
    parse_atmos_command(text)                — NLP text → param_key + value
    handle_atmos_intent(text, track_name)    — full NLP → execute pipeline
    check_ax_paths()                         — report AX path wiring status
    load_ax_paths_from_map()                 — load paths from data/ JSON map

Backends:
    AU  — AX-click on 3D Object Panner canvas (X/Y position)
    AX  — Accessibility tree (binaural, monitor format, renderer bypass)
    JXA — Logic automation lane injection (Z, spread, LFE, size fallback)
"""
from .atmos_control import (
    set_param,
    get_param,
    set_position_3d,
    configure_renderer,
    check_ax_paths,
    load_ax_paths_from_map,
    patch_ax_path,
    PARAM_SPECS,
    AX_PATHS,
    AU_PARAM,
    Backend,
)
from .atmos_nlp_vocab import parse_atmos_command, resolve_param_key, resolve_value
from .atmos_integration import handle_atmos_intent


__all__ = [
    # Control
    "set_param",
    "get_param",
    "set_position_3d",
    "configure_renderer",
    "check_ax_paths",
    "load_ax_paths_from_map",
    "patch_ax_path",
    # NLP
    "parse_atmos_command",
    "resolve_param_key",
    "resolve_value",
    # Full pipeline
    "handle_atmos_intent",
    # Data
    "PARAM_SPECS",
    "AX_PATHS",
    "AU_PARAM",
    "Backend",
]
