from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any


DEFAULT_ROOT = Path(__file__).resolve().parents[2]

MAP_OUTPUT_PATH = DEFAULT_ROOT / "data" / "waves_reverse_engineering_map.json"
REPORT_OUTPUT_PATH = DEFAULT_ROOT / "research" / "waves_reverse_engineering_report.json"

_UTILITY_PARAM_TOKENS = {
    "auto",
    "bypass",
    "calibration",
    "clip",
    "cursor",
    "display",
    "graph",
    "head",
    "input_clip",
    "light",
    "menu",
    "meter",
    "mouse",
    "output_clip",
    "overs",
    "page",
    "peak",
    "popup",
    "scroll",
    "sensor",
    "show",
    "view",
    "vu",
}
_MUSICAL_PARAM_TOKENS = {
    "air",
    "ambience",
    "analog",
    "attack",
    "bass",
    "body",
    "brightness",
    "center",
    "color",
    "compression",
    "crossover",
    "cut",
    "damping",
    "decay",
    "delay",
    "depth",
    "diffusion",
    "drive",
    "dry",
    "eq",
    "feedback",
    "filter",
    "freq",
    "frequency",
    "gain",
    "glue",
    "hi",
    "high",
    "input",
    "knee",
    "level",
    "lf",
    "lo",
    "low",
    "makeup",
    "mix",
    "output",
    "pan",
    "pitch",
    "predelay",
    "presence",
    "punch",
    "q",
    "ratio",
    "release",
    "resonance",
    "return",
    "reverb",
    "rotate",
    "room",
    "saturation",
    "sensitivity",
    "shape",
    "shelf",
    "side",
    "spread",
    "stereo",
    "thresh",
    "threshold",
    "time",
    "tone",
    "transient",
    "trim",
    "type",
    "warmth",
    "wet",
    "width",
    "x",
    "y",
    "z",
}
_PRIORITY_ORDER = {
    "tier_1_critical": 0,
    "tier_2_important": 1,
    "tier_3_complete": 2,
}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _canonical_tokens(value: str) -> set[str]:
    return {token for token in _canonical(value).split("_") if token}


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def _top_counter(counter: Counter[str], limit: int = 8) -> list[str]:
    return [item for item, _ in counter.most_common(limit)]


def _sort_plugins(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        payloads,
        key=lambda item: (
            _PRIORITY_ORDER.get(item.get("priority_tier", "tier_3_complete"), 99),
            item["plugin"].lower(),
        ),
    )


def _interesting_param_score(name: str) -> int:
    canonical = _canonical(name)
    tokens = _canonical_tokens(name)
    score = 0
    if any(token in canonical for token in ("threshold", "thresh", "attack", "release", "ratio", "mix")):
        score += 5
    score += sum(2 for token in tokens if token in _MUSICAL_PARAM_TOKENS)
    score -= sum(4 for token in tokens if token in _UTILITY_PARAM_TOKENS)
    if canonical.endswith(("meter", "clip", "graph", "view")):
        score -= 4
    if len(canonical) <= 2:
        score -= 3
    return score


def _parameter_summary(parameter_payload: dict[str, Any] | None) -> dict[str, Any]:
    if not parameter_payload:
        return {
            "scan_status": "missing",
            "parameter_count": 0,
            "continuous_parameters": 0,
            "discrete_parameters": 0,
            "control_methods": [],
            "unit_families": [],
        }

    parameters = list(parameter_payload.get("parameters", []))
    method_counter: Counter[str] = Counter()
    unit_counter: Counter[str] = Counter()
    continuous = 0
    discrete = 0
    for item in parameters:
        if item.get("type") == "continuous":
            continuous += 1
        else:
            discrete += 1
        for method in item.get("control_methods", []):
            method_counter[str(method)] += 1
        unit = str(item.get("unit") or "unknown").strip()
        if unit:
            unit_counter[unit] += 1

    return {
        "scan_status": parameter_payload.get("scan_status", "missing"),
        "parameter_count": int(parameter_payload.get("param_count") or len(parameters)),
        "continuous_parameters": continuous,
        "discrete_parameters": discrete,
        "control_methods": _top_counter(method_counter),
        "unit_families": _top_counter(unit_counter),
    }


def _build_parameter_lookup(parameter_payload: dict[str, Any] | None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    if not parameter_payload:
        return {}, []

    lookup: dict[str, dict[str, Any]] = {}
    ordered_names: list[str] = []
    for item in parameter_payload.get("parameters", []):
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        ordered_names.append(name)
        lookup[_canonical(name)] = item
    return lookup, ordered_names


def _candidate_controls(
    explicit_entry: dict[str, Any],
    status_entry: dict[str, Any] | None,
    semantic_entry: dict[str, Any] | None,
) -> list[str]:
    candidates: list[str] = []
    if status_entry and status_entry.get("parameter"):
        candidates.append(str(status_entry["parameter"]))

    technical = explicit_entry.get("technical", {})
    if technical.get("sample_parameter"):
        candidates.append(str(technical["sample_parameter"]))

    for move in explicit_entry.get("safe_starting_moves", []):
        parameter = move.get("parameter")
        if parameter:
            candidates.append(str(parameter))

    for hint in explicit_entry.get("control_axis_hints", []):
        control = hint.get("control")
        if control:
            candidates.append(str(control))

    if semantic_entry:
        manual_semantics = semantic_entry.get("manual_semantics", {})
        for control in manual_semantics.get("control_domains", []):
            candidates.append(str(control))

    return _dedupe([candidate for candidate in candidates if candidate.strip()])


def _match_primary_controls(
    explicit_entry: dict[str, Any],
    status_entry: dict[str, Any] | None,
    semantic_entry: dict[str, Any] | None,
    parameter_payload: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    parameter_lookup, ordered_parameter_names = _build_parameter_lookup(parameter_payload)
    if not parameter_lookup:
        return []

    matched_names: list[str] = []
    for candidate in _candidate_controls(explicit_entry, status_entry, semantic_entry):
        candidate_key = _canonical(candidate)
        candidate_tokens = {token for token in _canonical_tokens(candidate) if len(token) >= 3}
        best_name: str | None = None
        best_score = 0
        for name in ordered_parameter_names:
            param_key = _canonical(name)
            param_tokens = _canonical_tokens(name)
            score = 0
            if param_key == candidate_key:
                score = 10
            elif candidate_key and (candidate_key in param_key or param_key in candidate_key):
                score = 7
            elif candidate_tokens:
                overlap = candidate_tokens & param_tokens
                if overlap:
                    score = len(overlap) * 2
                    if candidate_tokens <= param_tokens:
                        score += 2
            if score > best_score:
                best_name = name
                best_score = score
        if best_name and best_score >= 3:
            matched_names.append(best_name)

    matched_names = _dedupe(matched_names)
    if len(matched_names) < 6:
        ranked_fill = sorted(
            ordered_parameter_names,
            key=lambda item: (-_interesting_param_score(item), item.lower()),
        )
        for name in ranked_fill:
            if name in matched_names:
                continue
            if _interesting_param_score(name) < 2:
                continue
            matched_names.append(name)
            if len(matched_names) >= 6:
                break

    controls: list[dict[str, Any]] = []
    for name in matched_names[:8]:
        parameter = parameter_lookup[_canonical(name)]
        controls.append(
            {
                "name": name,
                "id": parameter.get("id"),
                "type": parameter.get("type"),
                "range": {
                    "min": parameter.get("min"),
                    "max": parameter.get("max"),
                    "default": parameter.get("default"),
                },
                "unit": parameter.get("unit"),
                "control_methods": list(parameter.get("control_methods", [])),
            }
        )
    return controls


def _manual_evidence(semantic_entry: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not semantic_entry:
        return []
    evidence = semantic_entry.get("evidence", {})
    output: list[dict[str, Any]] = []
    for bucket in ("overview", "capabilities", "controls", "routing"):
        for item in evidence.get(bucket, [])[:2]:
            output.append(
                {
                    "bucket": bucket,
                    "heading": item.get("heading", ""),
                    "snippet": item.get("snippet", ""),
                }
            )
    return output[:6]


def _trusted_override(dossier_entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not dossier_entry:
        return None
    return {
        "trust_level": dossier_entry.get("trust_level"),
        "confidence_score": dossier_entry.get("confidence_score"),
        "validated_by": dossier_entry.get("validated_by"),
        "validation_date": dossier_entry.get("validation_date"),
        "source_count": dossier_entry.get("source_count"),
    }


def _fusion_grade(
    manual_source_status: str,
    has_book_grounding: bool,
    has_parameter_scan: bool,
    has_control_map: bool,
    ear_verified: bool,
) -> str:
    if ear_verified:
        return "ear_verified"
    if manual_source_status == "manual_text" and has_book_grounding and has_parameter_scan and has_control_map:
        return "manual_grounded"
    if manual_source_status == "manual_text_recovered_partial" and has_book_grounding and has_parameter_scan and has_control_map:
        return "partial_manual_grounded"
    if manual_source_status == "bundle_metadata_fallback" and has_book_grounding and has_parameter_scan and has_control_map:
        return "metadata_backfill"
    return "structural_only"


def _next_action(
    grade: str,
    manual_ready: bool,
    manual_source_status: str,
    ear_verified: bool,
) -> str:
    if ear_verified or grade == "ear_verified":
        return "locked"
    if manual_source_status == "bundle_metadata_fallback":
        return "acquire_manual_or_listen"
    if manual_source_status == "manual_text_recovered_partial":
        return "recover_manual_text_then_listen"
    if not manual_ready:
        return "review_manual_semantics"
    return "ear_validation"


def _missing_sources(
    status_entry: dict[str, Any] | None,
    registry_entry: dict[str, Any] | None,
    parameter_payload: dict[str, Any] | None,
    control_entry: dict[str, Any] | None,
    semantic_entry: dict[str, Any] | None,
    corpus_entry: dict[str, Any] | None,
    dna_entry: dict[str, Any] | None,
    has_book_grounding: bool,
) -> list[str]:
    missing: list[str] = []
    if not status_entry:
        missing.append("runtime_status")
    if not registry_entry:
        missing.append("plugin_registry")
    if not parameter_payload or parameter_payload.get("scan_status") != "success":
        missing.append("parameter_scan")
    if not control_entry:
        missing.append("control_map")
    if not semantic_entry:
        missing.append("manual_semantic_review")
    if not corpus_entry:
        missing.append("manual_corpus_index")
    if not dna_entry:
        missing.append("plugin_dna")
    if not has_book_grounding:
        missing.append("book_grounding")
    return missing


def build_reverse_engineering_map(root: str | Path | None = None) -> dict[str, Any]:
    repo_root = Path(root) if root is not None else DEFAULT_ROOT

    explicit = _load_json(repo_root / "data" / "waves_explicit_theory_map.json")
    status = _load_json(repo_root / "runtime" / "waves" / "waves_all_plugins_status.json")
    registry = _load_json(repo_root / "data" / "waves_plugin_registry.json")
    parameters = _load_json(repo_root / "data" / "waves_parameters.json")
    control_map = _load_json(repo_root / "data" / "waves_control_map.json")
    semantic = _load_json(repo_root / "research" / "waves_manual_semantic_review.json")
    corpus = _load_json(repo_root / "research" / "waves_manual_corpus_index.json")
    plugin_dna = _load_json(repo_root / "data" / "waves_plugin_dna.json")
    dossiers = _load_json(repo_root / "data" / "waves_manual_validated_dossiers.json")

    status_lookup = {item["plugin"]: item for item in status["plugins"] if item.get("controllable") is True}
    registry_lookup = {item["name"]: item for item in registry["plugins"]}
    parameter_lookup = dict(parameters["plugins"])
    semantic_lookup = {item["plugin"]: item for item in semantic["plugins"]}
    corpus_lookup = {item["plugin"]: item for item in corpus["plugins"]}
    dna_lookup = {item["plugin"]: item for item in plugin_dna["plugins"]}
    dossier_lookup = {item["plugin"]: item for item in dossiers.get("plugins", [])}

    entries: list[dict[str, Any]] = []

    for explicit_entry in explicit["plugins"]:
        plugin_name = explicit_entry["plugin"]
        status_entry = status_lookup.get(plugin_name)
        registry_entry = registry_lookup.get(plugin_name)
        parameter_payload = parameter_lookup.get(plugin_name)
        control_entry = control_map.get(plugin_name)
        semantic_entry = semantic_lookup.get(plugin_name)
        corpus_entry = corpus_lookup.get(plugin_name)
        dna_entry = dna_lookup.get(plugin_name)
        dossier_entry = dossier_lookup.get(plugin_name)

        manual_grounding = explicit_entry.get("research_harvest", {})
        book_grounding = list(manual_grounding.get("book_grounding", []))
        has_book_grounding = bool(book_grounding)

        dna_manual = (dna_entry or {}).get("manual_grounding", {})
        dna_ear = (dna_entry or {}).get("ear_validation", {})
        manual_status = semantic_entry.get("source_status", "missing") if semantic_entry else "missing"
        manual_ready = bool(dna_manual.get("manual_ready_for_autonomy")) or bool(
            semantic_entry and semantic_entry.get("review_status", {}).get("manual_ready_for_autonomy")
        )
        ear_verified = bool(dna_ear.get("verified")) or bool(dossier_entry and dossier_entry.get("ear_verified"))
        parameter_summary = _parameter_summary(parameter_payload)
        grade = _fusion_grade(
            manual_status,
            has_book_grounding,
            parameter_summary["scan_status"] == "success",
            control_entry is not None,
            ear_verified,
        )
        missing = _missing_sources(
            status_entry,
            registry_entry,
            parameter_payload,
            control_entry,
            semantic_entry,
            corpus_entry,
            dna_entry,
            has_book_grounding,
        )
        next_action = _next_action(grade, manual_ready, manual_status, ear_verified)
        primary_controls = _match_primary_controls(
            explicit_entry,
            status_entry,
            semantic_entry,
            parameter_payload,
        )

        runtime_component = None
        if status_entry and status_entry.get("component"):
            runtime_component = status_entry["component"]
        elif explicit_entry.get("technical", {}).get("component"):
            runtime_component = explicit_entry["technical"]["component"]

        corpus_metrics = {
            "status": corpus_entry.get("status", "missing") if corpus_entry else "missing",
            "page_count": corpus_entry.get("page_count") if corpus_entry else None,
            "word_count": corpus_entry.get("word_count") if corpus_entry else None,
            "char_count": corpus_entry.get("char_count") if corpus_entry else None,
            "line_count": corpus_entry.get("line_count") if corpus_entry else None,
        }

        entry = {
            "plugin": plugin_name,
            "aliases": list(explicit_entry.get("aliases", [])),
            "priority_tier": explicit_entry.get("priority_tier"),
            "host_kind": explicit_entry.get("technical", {}).get("host_kind", "standard_fx"),
            "fusion_grade": grade,
            "reverse_engineering_status": {
                "read_only_analysis": True,
                "plugin_bundle_modified": False,
                "installed": bool(status_entry and status_entry.get("installed")),
                "controllable": bool(status_entry and status_entry.get("controllable")),
                "manual_ready_for_autonomy": manual_ready,
                "ear_verified": ear_verified,
                "next_action": next_action,
                "missing_sources": missing,
            },
            "runtime_surface": {
                "bundle_path": registry_entry.get("bundle_path") if registry_entry else None,
                "version": registry_entry.get("version") if registry_entry else None,
                "manufacturer": registry_entry.get("manufacturer") if registry_entry else None,
                "au_type": registry_entry.get("au_type") if registry_entry else None,
                "component": runtime_component,
                "sample_parameter": (
                    status_entry.get("parameter")
                    if status_entry and status_entry.get("parameter")
                    else explicit_entry.get("technical", {}).get("sample_parameter")
                ),
                **parameter_summary,
                "control_map_total_params": control_entry.get("total_params") if control_entry else None,
                "control_map_aligned": bool(
                    control_entry
                    and parameter_summary["parameter_count"]
                    and control_entry.get("total_params") == parameter_summary["parameter_count"]
                ),
            },
            "primary_controls": primary_controls,
            "manual_grounding": {
                "source_status": manual_status,
                "source_path": semantic_entry.get("source_path") if semantic_entry else None,
                "text_metrics": corpus_metrics,
                "overview": dna_manual.get("overview")
                or (semantic_entry or {}).get("manual_semantics", {}).get("overview", ""),
                "processor_classes": list(dna_manual.get("processor_classes", []))
                or list((semantic_entry or {}).get("manual_semantics", {}).get("processor_classes", [])),
                "control_domains": list(dna_manual.get("control_domains", []))
                or list((semantic_entry or {}).get("manual_semantics", {}).get("control_domains", [])),
                "routing_notes": list((semantic_entry or {}).get("manual_semantics", {}).get("routing_and_host_notes", []))[:6],
                "component_variants": list((semantic_entry or {}).get("manual_semantics", {}).get("component_variants", []))[:6],
                "evidence": _manual_evidence(semantic_entry),
                "gaps": list((semantic_entry or {}).get("gaps", [])),
            },
            "theory_grounding": {
                "mixing_role": explicit_entry.get("mixing_role"),
                "mixing_role_confidence": manual_grounding.get("mixing_role_confidence"),
                "mixing_role_evidence": list(manual_grounding.get("mixing_role_evidence", [])),
                "gibson_coordinate_map": explicit_entry.get("gibson_coordinate_map", {}),
                "control_axis_hints": list(explicit_entry.get("control_axis_hints", [])),
                "book_grounding": book_grounding[:3],
            },
            "sonic_reasoning": {
                "summary": (dna_entry or {}).get("sonic_identity", {}).get("summary"),
                "manual_claim": (dna_entry or {}).get("sonic_identity", {}).get("manual_claim"),
                "selection_cues": list((dna_entry or {}).get("supervision_hints", {}).get("selection_cues", [])),
                "avoid_cues": list((dna_entry or {}).get("supervision_hints", {}).get("avoid_cues", [])),
                "listen_for": (dna_entry or {}).get("ear_validation", {}).get("listen_for", {}),
            },
            "trusted_override": _trusted_override(dossier_entry),
            "artifact_refs": {
                "manual_text_path": semantic_entry.get("source_path") if semantic_entry else None,
                "book_library_index": str(repo_root / "research" / "book_library_index.json"),
                "parameter_scan_path": str(repo_root / "data" / "waves_parameters.json"),
                "control_map_path": str(repo_root / "data" / "waves_control_map.json"),
            },
        }
        entries.append(entry)

    entries = _sort_plugins(entries)

    fusion_breakdown = Counter(entry["fusion_grade"] for entry in entries)
    next_action_breakdown = Counter(entry["reverse_engineering_status"]["next_action"] for entry in entries)
    manual_status_breakdown = Counter(entry["manual_grounding"]["source_status"] for entry in entries)
    host_kind_breakdown = Counter(entry["host_kind"] for entry in entries)

    payload = {
        "version": 1,
        "description": "Read-only fused reverse-engineering map for controllable Waves plugins, combining runtime scans, control surfaces, manuals, theory rules, and book grounding.",
        "source_artifacts": {
            "runtime_status": str(repo_root / "runtime" / "waves" / "waves_all_plugins_status.json"),
            "plugin_registry": str(repo_root / "data" / "waves_plugin_registry.json"),
            "parameter_scan": str(repo_root / "data" / "waves_parameters.json"),
            "control_map": str(repo_root / "data" / "waves_control_map.json"),
            "manual_semantic_review": str(repo_root / "research" / "waves_manual_semantic_review.json"),
            "manual_corpus_index": str(repo_root / "research" / "waves_manual_corpus_index.json"),
            "explicit_theory_map": str(repo_root / "data" / "waves_explicit_theory_map.json"),
            "plugin_dna": str(repo_root / "data" / "waves_plugin_dna.json"),
            "manual_validated_dossiers": str(repo_root / "data" / "waves_manual_validated_dossiers.json"),
            "book_library_index": str(repo_root / "research" / "book_library_index.json"),
        },
        "summary": {
            "total_plugins": len(entries),
            "plugins_with_runtime_status": sum(1 for entry in entries if entry["reverse_engineering_status"]["installed"]),
            "plugins_with_parameter_scan_success": sum(
                1 for entry in entries if entry["runtime_surface"]["scan_status"] == "success"
            ),
            "plugins_with_control_map": sum(
                1 for entry in entries if entry["runtime_surface"]["control_map_total_params"] is not None
            ),
            "plugins_with_manual_semantics": sum(
                1 for entry in entries if entry["manual_grounding"]["source_status"] != "missing"
            ),
            "plugins_with_full_manual_text": manual_status_breakdown.get("manual_text", 0),
            "plugins_with_partial_manual_text": manual_status_breakdown.get("manual_text_recovered_partial", 0),
            "plugins_with_metadata_fallback": manual_status_breakdown.get("bundle_metadata_fallback", 0),
            "plugins_with_book_grounding": sum(
                1 for entry in entries if entry["theory_grounding"]["book_grounding"]
            ),
            "plugins_with_trusted_override": sum(1 for entry in entries if entry["trusted_override"] is not None),
            "plugins_requiring_ear_validation": sum(
                1 for entry in entries if not entry["reverse_engineering_status"]["ear_verified"]
            ),
            "fusion_grade_breakdown": dict(sorted(fusion_breakdown.items())),
            "next_action_breakdown": dict(sorted(next_action_breakdown.items())),
            "host_kind_breakdown": dict(sorted(host_kind_breakdown.items())),
        },
        "plugins": entries,
    }
    return payload


def build_reverse_engineering_report(payload: dict[str, Any]) -> dict[str, Any]:
    plugins = payload["plugins"]
    metadata_backfill = [item["plugin"] for item in plugins if item["fusion_grade"] == "metadata_backfill"]
    partial_manual = [item["plugin"] for item in plugins if item["fusion_grade"] == "partial_manual_grounded"]
    manual_review = [
        item["plugin"]
        for item in plugins
        if item["reverse_engineering_status"]["next_action"] == "review_manual_semantics"
    ]
    ear_validation = [
        {
            "plugin": item["plugin"],
            "priority_tier": item["priority_tier"],
            "host_kind": item["host_kind"],
            "mixing_role": item["theory_grounding"]["mixing_role"],
        }
        for item in plugins
        if item["reverse_engineering_status"]["next_action"] == "ear_validation"
    ]
    top_ear_queue = _sort_plugins(
        [
            {
                "plugin": item["plugin"],
                "priority_tier": item["priority_tier"],
                "host_kind": item["host_kind"],
                "mixing_role": item["mixing_role"],
            }
            for item in ear_validation
        ]
    )[:25]

    return {
        "version": payload["version"],
        "description": "Operational report for the fused Waves reverse-engineering map.",
        "summary": payload["summary"],
        "queues": {
            "metadata_backfill": metadata_backfill,
            "partial_manual_grounded": partial_manual,
            "manual_review_needed": manual_review,
            "ear_validation": ear_validation,
            "top_priority_ear_validation": top_ear_queue,
        },
    }


def write_reverse_engineering_artifacts(root: str | Path | None = None) -> tuple[Path, Path]:
    repo_root = Path(root) if root is not None else DEFAULT_ROOT
    payload = build_reverse_engineering_map(repo_root)
    report = build_reverse_engineering_report(payload)
    map_path = repo_root / "data" / "waves_reverse_engineering_map.json"
    report_path = repo_root / "research" / "waves_reverse_engineering_report.json"
    _write_json(map_path, payload)
    _write_json(report_path, report)
    return map_path, report_path
