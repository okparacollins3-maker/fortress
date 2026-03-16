#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any


REPO_ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EXPLICIT_MAP_PATH = REPO_ROOT / "data" / "waves_explicit_theory_map.json"
SEMANTIC_REVIEW_PATH = REPO_ROOT / "research" / "waves_manual_semantic_review.json"
MANUAL_CORPUS_PATH = REPO_ROOT / "research" / "waves_manual_corpus_index.json"
BOOK_RULES_PATH = REPO_ROOT / "research" / "book_rule_sets.json"
BOOK_LIBRARY_INDEX_PATH = REPO_ROOT / "research" / "book_library_index.json"
REPORT_PATH = REPO_ROOT / "research" / "waves_research_harvest_report.json"

MIXING_ROLE_ORDER = ["Foundation", "Rhythm", "Lead", "Pad", "Fill"]
ROLE_BOOK_QUERIES = {
    "Foundation": ["foundation", "low end", "glue", "bass", "kick"],
    "Rhythm": ["rhythm", "groove", "transient", "attack"],
    "Lead": ["lead", "presence", "focus", "front"],
    "Pad": ["depth", "space", "background", "reverb"],
    "Fill": ["effect", "delay", "movement", "interest"],
}
AXIS_BOOK_QUERIES = {
    "x": ["width", "stereo", "spread", "panorama", "surround", "immersive"],
    "y": ["air", "brightness", "presence", "dark", "tone"],
    "z": ["depth", "front", "back", "distance", "impact"],
}


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _normalize_space(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _today() -> str:
    return date.today().isoformat()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _iter_text_fragments(entry: dict[str, Any], semantic: dict[str, Any] | None, manual_text: str) -> list[str]:
    gibson = entry.get("gibson_3d", {})
    character = entry.get("character", {})
    frequency = entry.get("frequency_response", {})
    decision_logic = entry.get("decision_logic", {})
    technical = entry.get("technical", {})
    semantic_block = semantic.get("manual_semantics", {}) if semantic else {}

    parts = [
        entry.get("plugin", ""),
        entry.get("category", ""),
        entry.get("subcategory", ""),
        entry.get("manufacturer_family", ""),
        character.get("primary", ""),
        character.get("harmonic_profile", ""),
        character.get("transient_response", ""),
        character.get("tonal_shift", ""),
        gibson.get("z_axis_natural", ""),
        gibson.get("width_impact", ""),
        gibson.get("height_shift", ""),
        gibson.get("depth_technique", ""),
        frequency.get("bass", ""),
        frequency.get("mids", ""),
        frequency.get("highs", ""),
        frequency.get("sweet_spot", ""),
        decision_logic.get("use_when", ""),
        decision_logic.get("dont_use_when", ""),
        " ".join(item.get("role", "") for item in entry.get("track_roles", [])),
        " ".join(entry.get("owsinski_applications", {}).get("primary", [])),
        " ".join(entry.get("owsinski_applications", {}).get("secondary", [])),
        technical.get("topology", ""),
        technical.get("component", ""),
        semantic.get("source_status", "") if semantic else "",
        semantic_block.get("overview", ""),
        " ".join(semantic_block.get("core_capabilities", [])),
        " ".join(semantic_block.get("control_domains", [])),
        manual_text,
    ]
    return [part for part in parts if part]


def _score_keyword_block(text: str, keyword_weights: dict[str, int]) -> tuple[int, list[str]]:
    lowered = text.lower()
    total = 0
    matched: list[str] = []
    for keyword, weight in keyword_weights.items():
        if keyword in lowered:
            total += int(weight)
            matched.append(keyword)
    return total, matched


def _best_snippet(text: str, keywords: list[str], max_chars: int = 220) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    lowered = compact.lower()
    for keyword in keywords:
        position = lowered.find(keyword.lower())
        if position < 0:
            continue
        start = max(0, position - 60)
        end = min(len(compact), start + max_chars)
        snippet = compact[start:end].strip()
        if start > 0:
            snippet = "..." + snippet
        if end < len(compact):
            snippet = snippet.rstrip() + "..."
        return snippet
    return compact[:max_chars].rstrip() + ("..." if len(compact) > max_chars else "")


def _load_book_library() -> dict[str, dict[str, Any]]:
    if not BOOK_LIBRARY_INDEX_PATH.exists():
        return {}

    payload = _load_json(BOOK_LIBRARY_INDEX_PATH)
    books = {}
    for item in payload.get("books", []):
        if item.get("status") != "imported":
            continue
        text_path = item.get("text_path")
        if not text_path:
            continue
        path = Path(text_path)
        if not path.exists():
            continue
        books[item["slug"]] = {
            **item,
            "text": _normalize_space(path.read_text(encoding="utf-8", errors="ignore")),
        }
    return books


def _derive_mixing_role(
    entry: dict[str, Any],
    semantic: dict[str, Any] | None,
    manual_text: str,
    rules: dict[str, Any],
) -> tuple[str, str, list[str], dict[str, int]]:
    text = "\n".join(_iter_text_fragments(entry, semantic, manual_text))
    lowered = text.lower()
    role_scores = {role: 0 for role in MIXING_ROLE_ORDER}
    role_evidence = {role: [] for role in MIXING_ROLE_ORDER}

    for role_entry in entry.get("track_roles", []):
        track_role = str(role_entry.get("role", ""))
        anchor_priority = int(role_entry.get("anchor_priority") or 0)
        for role_name, config in rules["mixing_roles"].items():
            if track_role in config.get("track_roles", []):
                weight = 4 if anchor_priority >= 90 else 3 if anchor_priority >= 70 else 2
                role_scores[role_name] += weight
                role_evidence[role_name].append(f"track_role:{track_role}")

    applications = entry.get("owsinski_applications", {})
    for bucket in ("primary", "secondary"):
        app_weight = 3 if bucket == "primary" else 2
        for application in applications.get(bucket, []):
            for role_name, config in rules["mixing_roles"].items():
                if application in config.get("track_roles", []):
                    role_scores[role_name] += app_weight
                    role_evidence[role_name].append(f"{bucket}:{application}")

    for role_name, config in rules["mixing_roles"].items():
        category_hits = []
        for keyword in config.get("category_keywords", []):
            if keyword in lowered:
                role_scores[role_name] += 2
                category_hits.append(keyword)
        if category_hits:
            role_evidence[role_name].append("category:" + ",".join(sorted(set(category_hits))))

        keyword_score, matched_keywords = _score_keyword_block(
            lowered,
            config.get("text_keywords", {}),
        )
        role_scores[role_name] += keyword_score
        if matched_keywords:
            role_evidence[role_name].append("text:" + ",".join(sorted(set(matched_keywords))[:8]))

    chosen_role = max(
        MIXING_ROLE_ORDER,
        key=lambda role: (role_scores[role], -MIXING_ROLE_ORDER.index(role)),
    )

    sorted_scores = sorted(role_scores.values(), reverse=True)
    score_gap = sorted_scores[0] - sorted_scores[1] if len(sorted_scores) > 1 else sorted_scores[0]
    if role_scores[chosen_role] >= 10 and score_gap >= 3 and manual_text:
        confidence = "high"
    elif role_scores[chosen_role] >= 6:
        confidence = "medium"
    else:
        confidence = "low"

    evidence = role_evidence[chosen_role] or ["fallback:category_and_existing_map"]
    return chosen_role, confidence, evidence, role_scores


def _clamp(value: int, minimum: int = -10, maximum: int = 10) -> int:
    return max(minimum, min(maximum, value))


def _axis_label(axis: str, value: int) -> str:
    if axis == "x":
        if value >= 3:
            return "wide"
        if value <= -3:
            return "focused"
        return "neutral"
    if axis == "y":
        if value >= 3:
            return "bright_high"
        if value <= -3:
            return "dark_low"
        return "neutral"
    if value >= 3:
        return "forward"
    if value <= -3:
        return "deep_back"
    return "midfield"


def _derive_coordinate_map(
    entry: dict[str, Any],
    semantic: dict[str, Any] | None,
    manual_text: str,
    rules: dict[str, Any],
) -> dict[str, Any]:
    text = "\n".join(_iter_text_fragments(entry, semantic, manual_text))
    lowered = text.lower()

    axes: dict[str, dict[str, Any]] = {}
    for axis_name in ("x", "y", "z"):
        positive_score, positive_terms = _score_keyword_block(
            lowered,
            rules["axis_keywords"][axis_name]["positive"],
        )
        negative_score, negative_terms = _score_keyword_block(
            lowered,
            rules["axis_keywords"][axis_name]["negative"],
        )
        value = _clamp(positive_score - negative_score)
        axes[axis_name] = {
            "value": value,
            "label": _axis_label(axis_name, value),
            "positive_evidence": sorted(set(positive_terms))[:10],
            "negative_evidence": sorted(set(negative_terms))[:10],
        }

    primary_axis = max(("x", "y", "z"), key=lambda axis: abs(axes[axis]["value"]))
    if abs(axes[primary_axis]["value"]) < 2:
        primary_axis = "neutral"

    return {
        "x": axes["x"]["value"],
        "y": axes["y"]["value"],
        "z": axes["z"]["value"],
        "x_label": axes["x"]["label"],
        "y_label": axes["y"]["label"],
        "z_label": axes["z"]["label"],
        "primary_axis": primary_axis,
        "evidence": {
            "x": {
                "positive": axes["x"]["positive_evidence"],
                "negative": axes["x"]["negative_evidence"],
            },
            "y": {
                "positive": axes["y"]["positive_evidence"],
                "negative": axes["y"]["negative_evidence"],
            },
            "z": {
                "positive": axes["z"]["positive_evidence"],
                "negative": axes["z"]["negative_evidence"],
            },
        },
    }


def _derive_control_axis_hints(
    semantic: dict[str, Any] | None,
    rules: dict[str, Any],
) -> list[dict[str, Any]]:
    if not semantic:
        return []

    controls = semantic.get("manual_semantics", {}).get("control_domains", [])
    hints: list[dict[str, Any]] = []
    seen = set()
    for control in controls:
        lowered = str(control).lower()
        scores = {axis: 0 for axis in ("x", "y", "z")}
        reasons = {axis: [] for axis in ("x", "y", "z")}
        for axis, keywords in rules["control_axis_keywords"].items():
            for keyword in keywords:
                if keyword in lowered:
                    scores[axis] += 1
                    reasons[axis].append(keyword)

        axis = max(("x", "y", "z"), key=lambda item: scores[item])
        if scores[axis] == 0:
            continue
        key = (lowered, axis)
        if key in seen:
            continue
        seen.add(key)
        hints.append(
            {
                "control": control,
                "axis": axis,
                "reason": sorted(set(reasons[axis])),
            }
        )
    return hints[:16]


def _derive_book_grounding(
    entry: dict[str, Any],
    mixing_role: str,
    coordinate_map: dict[str, Any],
    book_library: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not book_library:
        return []

    requested_keywords = list(ROLE_BOOK_QUERIES.get(mixing_role, []))
    primary_axis = coordinate_map.get("primary_axis")
    if primary_axis in AXIS_BOOK_QUERIES:
        requested_keywords.extend(AXIS_BOOK_QUERIES[primary_axis])
    if entry.get("technical", {}).get("host_kind") == "immersive":
        requested_keywords.extend(["immersive", "surround", "atmos", "spatial"])

    unique_keywords = []
    for keyword in requested_keywords:
        if keyword not in unique_keywords:
            unique_keywords.append(keyword)

    grounded = []
    for slug, book in book_library.items():
        lowered = book["text"].lower()
        hits = [keyword for keyword in unique_keywords if keyword in lowered]
        if not hits:
            continue
        grounded.append(
            {
                "book_slug": slug,
                "title": book["title"],
                "keywords": hits[:6],
                "snippet": _best_snippet(book["text"], hits),
            }
        )
    return grounded[:4]


def _manual_text_lookup(corpus: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["plugin"]: entry for entry in corpus["plugins"]}


def _semantic_lookup(review: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["plugin"]: entry for entry in review["plugins"]}


def _read_manual_text(corpus_entry: dict[str, Any] | None) -> str:
    if not corpus_entry:
        return ""
    text_path = corpus_entry.get("text_path")
    if not text_path:
        return ""
    path = Path(text_path)
    if not path.exists():
        return ""
    return _normalize_space(path.read_text(encoding="utf-8", errors="ignore"))


def harvest_plugins(limit: int | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    explicit = _load_json(EXPLICIT_MAP_PATH)
    semantic = _load_json(SEMANTIC_REVIEW_PATH)
    corpus = _load_json(MANUAL_CORPUS_PATH)
    rules = _load_json(BOOK_RULES_PATH)
    book_library = _load_book_library()

    semantic_by_plugin = _semantic_lookup(semantic)
    corpus_by_plugin = _manual_text_lookup(corpus)

    plugins = explicit["plugins"]
    if limit is not None:
        plugins = plugins[:limit]

    report_plugins = []
    role_counter = Counter()
    manual_text_count = 0

    for entry in plugins:
        plugin_name = entry["plugin"]
        semantic_entry = semantic_by_plugin.get(plugin_name)
        corpus_entry = corpus_by_plugin.get(plugin_name)
        manual_text = _read_manual_text(corpus_entry)
        if manual_text:
            manual_text_count += 1

        mixing_role, role_confidence, role_evidence, role_scores = _derive_mixing_role(
            entry,
            semantic_entry,
            manual_text,
            rules,
        )
        coordinate_map = _derive_coordinate_map(
            entry,
            semantic_entry,
            manual_text,
            rules,
        )
        control_axis_hints = _derive_control_axis_hints(semantic_entry, rules)
        book_grounding = _derive_book_grounding(
            entry,
            mixing_role,
            coordinate_map,
            book_library,
        )

        entry["mixing_role"] = mixing_role
        entry["gibson_coordinate_map"] = coordinate_map
        entry["control_axis_hints"] = control_axis_hints
        entry["research_harvest"] = {
            "version": 1,
            "updated_at": _utc_now(),
            "book_rule_sets": [
                "owsinski_role_logic",
                "gibson_3d_spatial_rules",
                "izhaki_coordinate_rules",
                "impact_forward_depth_rules",
            ],
            "manual_source_status": semantic_entry.get("source_status", "missing") if semantic_entry else "missing",
            "manual_text_available": bool(manual_text),
            "mixing_role_confidence": role_confidence,
            "mixing_role_evidence": role_evidence,
            "mixing_role_scores": role_scores,
            "control_axis_hint_count": len(control_axis_hints),
            "book_grounding": book_grounding,
        }
        entry["last_updated"] = _today()

        role_counter[mixing_role] += 1
        report_plugins.append(
            {
                "plugin": plugin_name,
                "mixing_role": mixing_role,
                "mixing_role_confidence": role_confidence,
                "manual_source_status": semantic_entry.get("source_status", "missing") if semantic_entry else "missing",
                "manual_text_available": bool(manual_text),
                "gibson_coordinate_map": coordinate_map,
                "control_axis_hint_count": len(control_axis_hints),
                "book_grounding_count": len(book_grounding),
            }
        )

    report = {
        "version": 1,
        "generated_at": _utc_now(),
        "description": "Structural Waves research harvest derived from the explicit theory map, manual corpus, and deterministic book rule sets.",
        "source_artifacts": {
            "explicit_theory_map": str(EXPLICIT_MAP_PATH),
            "manual_semantic_review": str(SEMANTIC_REVIEW_PATH),
            "manual_corpus_index": str(MANUAL_CORPUS_PATH),
            "book_rule_sets": str(BOOK_RULES_PATH),
            "book_library_index": str(BOOK_LIBRARY_INDEX_PATH),
        },
        "summary": {
            "total_plugins": len(plugins),
            "manual_text_available": manual_text_count,
            "book_library_available": bool(book_library),
            "book_grounded_plugins": sum(1 for item in report_plugins if item["book_grounding_count"] > 0),
            "mixing_roles": dict(role_counter),
            "has_mixing_role_for_all": all(item["mixing_role"] for item in report_plugins),
            "has_z_coordinate_for_all": all(
                isinstance(item["gibson_coordinate_map"].get("z"), int)
                for item in report_plugins
            ),
            "plugins_with_control_axis_hints": sum(
                1 for item in report_plugins if item["control_axis_hint_count"] > 0
            ),
        },
        "plugins": report_plugins,
    }
    return explicit, report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Harvest structural mixing-role and coordinate metadata for the Waves explicit theory map."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build the harvest in memory without rewriting the explicit theory map.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Only process the first N plugins for debugging.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    explicit, report = harvest_plugins(limit=args.limit)

    if not args.dry_run:
        _write_json(EXPLICIT_MAP_PATH, explicit)
    _write_json(REPORT_PATH, report)

    print(json.dumps(report["summary"], indent=2))
    if args.dry_run:
        print("dry-run: explicit theory map not rewritten")
    else:
        print(f"wrote {EXPLICIT_MAP_PATH}")
    print(f"wrote {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
