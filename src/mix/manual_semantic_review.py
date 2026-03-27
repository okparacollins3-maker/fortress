from __future__ import annotations

import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _find_repo_root() -> Path:
    """Return the main repository root, resolving git worktrees correctly."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            cwd=Path(__file__).parent,
        )
        if result.returncode == 0:
            common_dir = Path(result.stdout.strip())
            if not common_dir.is_absolute():
                common_dir = (Path(__file__).parent / common_dir).resolve()
            return common_dir.parent
    except Exception:
        pass
    return Path(__file__).resolve().parents[2]


REPO_ROOT = _find_repo_root()
CORPUS_INDEX_PATH = REPO_ROOT / "research/waves_manual_corpus_index.json"
EXPLICIT_MAP_PATH = REPO_ROOT / "data/waves_explicit_theory_map.json"
STRATEGY_MAP_PATH = REPO_ROOT / "data/waves_strategy_map.json"
RECOVERED_TEXT_FALLBACKS = {
    "Lil Tube": REPO_ROOT / "research/waves_manual_text/lil_tube_pypdf.txt",
}

HEADING_KEYWORDS = (
    "introduction",
    "about",
    "product overview",
    "overview",
    "quick start",
    "signal flow",
    "components",
    "interface",
    "controls",
    "chapter",
    "appendix",
    "features",
    "concepts and terminology",
    "controls and interface",
)

SENTENCE_BOILERPLATE = (
    "thank you for choosing waves",
    "to get the most out",
    "free waves account",
    "sign up at www.waves.com",
    "waves support pages",
    "company contact information",
    "technical articles about installation",
    "waves update plan",
    "wup",
    "wavesystem toolbar",
    "to install software and manage your licenses",
)

CAPABILITY_RULES: dict[str, tuple[str, ...]] = {
    "compression": (r"\bcompressor\b", r"\bcompression\b", r"\bgain reduction\b"),
    "limiting": (r"\blimiter\b", r"\blimiting\b", r"\bbrickwall\b", r"\bpeak limiting\b"),
    "equalization": (
        r"\bequalizer\b",
        r"\bequalisation\b",
        r"\bequalization\b",
        r"\beq\b",
        r"\bhigh-pass\b",
        r"\blow-pass\b",
        r"\bshelf\b",
        r"\bbell\b",
    ),
    "reverb": (r"\breverb\b", r"\bhall\b", r"\broom\b", r"\bplate\b", r"\bchamber\b"),
    "delay": (r"\bdelay\b", r"\becho\b", r"\bslapback\b", r"\bfeedback\b"),
    "saturation": (
        r"\bsaturation\b",
        r"\bsaturator\b",
        r"\btube\b",
        r"\btape\b",
        r"\bharmonic",
        r"\bdrive\b",
        r"\banalog modeling\b",
        r"\banalog modelling\b",
    ),
    "modulation": (r"\bmodulation\b", r"\bchorus\b", r"\bflanger\b", r"\bphaser\b", r"\blfo\b"),
    "de-essing": (r"\bde-ess", r"\bdeessing\b", r"\bde-esser\b", r"\bsibilance\b"),
    "gating": (r"\bgate\b", r"\bgating\b", r"\bexpander\b"),
    "sidechain": (r"\bsidechain\b", r"\bside chain\b", r"\bexternal sidechain\b"),
    "imaging": (
        r"\bstereo width\b",
        r"\bimager\b",
        r"\bmid/side\b",
        r"\bm/s\b",
        r"\bstereo image\b",
        r"\bsurround\b",
        r"\bimmersive\b",
        r"\bbinaural\b",
    ),
    "metering": (r"\bloudness\b", r"\blufs\b", r"\btrue peak\b", r"\bcorrelation\b"),
    "noise reduction": (
        r"\bdenoise\b",
        r"\bde-noise\b",
        r"\bnoise reduction\b",
        r"\bnoise suppress",
        r"\bnoise suppressor\b",
        r"\bbackground noise\b",
        r"\brestoration\b",
    ),
    "pitch processing": (r"\bpitch\b", r"\btune\b", r"\bformant\b", r"\bcorrection\b", r"\bvibrato\b"),
    "transient shaping": (r"\btransient\b", r"\bpunch\b"),
    "synthesis": (r"\boscillator\b", r"\bsynth\b", r"\bwavetable\b", r"\bmodulation matrix\b", r"\barpeggiator\b", r"\bsequencer\b"),
    "sampling": (r"\bsampler\b", r"\bmulti-sample\b", r"\bone-shot\b"),
    "spatial monitoring": (r"\bhead tracking\b", r"\bbinaural\b", r"\bheadphone\b", r"\broom modeling\b", r"\broom modelling\b", r"\bmonitoring\b"),
}

CONTROL_VERBS = (
    "controls",
    "sets",
    "lets",
    "toggles",
    "selects",
    "adjusts",
    "links",
    "bypasses",
    "applies",
    "displays",
)

OVERVIEW_HEADINGS = (
    "product overview",
    "about",
    "introduction",
)

COMPONENT_HINTS = ("component", "mono", "stereo", "surround", "5.1", "7.1", "immersive", "long")
ROUTING_HINTS = (
    "sidechain",
    "side chain",
    "logic",
    "bus",
    "mono",
    "stereo",
    "surround",
    "immersive",
    "mid/side",
    "m/s",
    "host",
    "routing",
)


@dataclass(frozen=True)
class CorpusPluginRecord:
    plugin: str
    status: str
    manual_path: str | None
    text_path: str | None
    page_count: int | None
    char_count: int | None
    word_count: int | None
    line_count: int | None
    headings: list[str]
    error: str | None = None


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text())


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _normalize_space(text: str) -> str:
    text = text.replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def _normalize_line(line: str) -> str:
    clean = _normalize_space(line).strip()
    clean = re.sub(r"\.{2,}", " ", clean)
    clean = re.sub(r"\s{2,}", " ", clean)
    return clean.strip(" -:\u2022")


def _canonical_heading(line: str) -> str:
    line = _normalize_line(line)
    line = re.sub(r"^\d+(\.\d+)*\s*", "", line)
    line = re.sub(r"^chapter\s+\d+\s*[–-]\s*", "", line, flags=re.IGNORECASE)
    return line.strip()


def _is_heading_candidate(line: str) -> bool:
    if not line:
        return False
    low = line.lower()
    if any(keyword in low for keyword in HEADING_KEYWORDS):
        return True
    if re.match(r"^\d+(\.\d+)*\s+[A-Z][A-Za-z].{0,80}$", line):
        return True
    words = line.split()
    if 1 <= len(words) <= 8 and sum(1 for ch in line if ch.isalpha()) >= 4:
        alpha_ratio = sum(1 for ch in line if ch.isalpha() or ch.isspace()) / max(len(line), 1)
        if alpha_ratio > 0.85 and line == line.title():
            return True
    return False


def _extract_sentences(text: str) -> list[str]:
    normalized = _normalize_space(text).replace("\n", " ")
    normalized = re.sub(r"\s+", " ", normalized)
    parts = re.split(r"(?<=[.!?])\s+", normalized)
    sentences = []
    for part in parts:
        clean = part.strip()
        if len(clean) < 20:
            continue
        if any(needle in clean.lower() for needle in SENTENCE_BOILERPLATE):
            continue
        sentences.append(clean)
    return sentences


def _summarize_sentences(sentences: list[str], max_sentences: int = 3, max_chars: int = 520) -> str:
    chosen: list[str] = []
    total = 0
    for sentence in sentences:
        if total + len(sentence) > max_chars and chosen:
            break
        chosen.append(sentence)
        total += len(sentence) + 1
        if len(chosen) >= max_sentences:
            break
    return " ".join(chosen).strip()


def _make_snippet(text: str, max_chars: int = 180) -> str:
    cleaned = _normalize_space(text).replace("\n", " ").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    seen = set()
    for item in items:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _extract_control_names(text: str) -> list[str]:
    candidates: list[str] = []
    lines = [_normalize_line(line) for line in text.splitlines()]
    stop_names = {"guide", "comp", "page", "control", "range", "default", "rs", "envelope", "nvelope"}
    patterns = [
        re.compile(
            r"^(?:\d+\.\s*)?([A-Za-z0-9][A-Za-z0-9 /+&().'\-]{1,40})\s+("
            + "|".join(CONTROL_VERBS)
            + r")\b",
            flags=re.IGNORECASE,
        ),
        re.compile(r"^(?:\d+\.\s*)?([A-Za-z0-9][A-Za-z0-9 /+&().'\-]{1,28})\s+Range:", flags=re.IGNORECASE),
    ]
    for line in lines:
        if not line or len(line) > 120:
            continue
        for pattern in patterns:
            match = pattern.match(line)
            if not match:
                continue
            name = match.group(1).strip(" -:")
            if len(name) < 2 or name.lower() in stop_names:
                continue
            candidates.append(name)
            break
    for match in re.finditer(
        r"\b([A-Z][A-Za-z0-9/+&().'\-]{1,28})\s+(?:controls|sets|lets|toggles|selects|adjusts|links|bypasses|applies|displays)\b",
        text,
    ):
        name = match.group(1).strip()
        if name.lower() not in stop_names:
            candidates.append(name)
    appendix_region = text[text.lower().rfind("appendix") :] if "appendix" in text.lower() else text[-2500:]
    dense_table_matches = re.findall(
        r"\b([A-Z][A-Za-z0-9/+&().'\-]{1,24})\s+(?=(?:-?\d|Off\b|On\b|[0-9]{1,2}:|GR\b|IN\b|OUT\b))",
        appendix_region,
    )
    for name in dense_table_matches:
        if name.lower() in stop_names or name.lower() in {"reset", "initial"}:
            continue
        candidates.append(name.strip())
    filtered = []
    for name in _dedupe(candidates):
        token_count = len(name.split())
        if not name:
            continue
        if name[0].isdigit():
            continue
        if not name[0].isupper():
            continue
        if token_count > 4:
            continue
        if name.split()[0].lower() in {"the", "a", "an", "this", "that", "these", "those", "with"}:
            continue
        if any(ch in name for ch in ("\n", ":", ";")):
            continue
        if re.search(r"\b(?:waves|guide|plugin|chapter|appendix)\b", name, flags=re.IGNORECASE):
            continue
        filtered.append(name)
    return filtered[:40]


def _extract_matches(text: str, hints: tuple[str, ...], limit: int = 8) -> list[str]:
    sentences = _extract_sentences(text)
    matches = []
    for sentence in sentences:
        low = sentence.lower()
        if any(hint in low for hint in hints):
            matches.append(sentence)
    return _dedupe(matches)[:limit]


def _extract_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = "Document"
    sections[current] = []
    for raw_line in text.splitlines():
        line = _normalize_line(raw_line)
        if not line:
            continue
        if _is_heading_candidate(line):
            current = _canonical_heading(line)
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {heading: "\n".join(lines).strip() for heading, lines in sections.items() if lines}


def _extract_overview(sections: dict[str, str], text: str) -> tuple[str, list[dict[str, str]]]:
    def choose_best_match(matches: list[re.Match[str]], heading: str) -> tuple[str, list[dict[str, str]]] | None:
        best: tuple[int, str] | None = None
        for match in matches:
            sentences = _extract_sentences(match.group(1))
            summary = _summarize_sentences(sentences)
            if not summary:
                continue
            score = len(summary)
            if summary and summary[0].isupper():
                score += 50
            if "waves.com" not in summary.lower():
                score += 25
            if best is None or score > best[0]:
                best = (score, summary)
        if best is None:
            return None
        return best[1], [{"heading": heading, "snippet": _make_snippet(best[1])}]

    ordered_patterns = [
        (
            "Product Overview",
            re.compile(
                r"product overview\s+(.*?)(?=(?:concepts and terminology|quick start|signal flow|components|interface|controls|chapter \d|wavesystem toolbar|appendix))",
                flags=re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "About",
            re.compile(
                r"about [a-z0-9 /&+.'-]{0,80}\s+(.*?)(?=(?:quick start|signal flow|components|interface|controls|chapter \d|wavesystem toolbar|appendix))",
                flags=re.IGNORECASE | re.DOTALL,
            ),
        ),
        (
            "Introduction",
            re.compile(
                r"introduction\s+(.*?)(?=(?:product overview|quick start|signal flow|components|interface|controls|chapter \d|wavesystem toolbar|appendix))",
                flags=re.IGNORECASE | re.DOTALL,
            ),
        ),
    ]
    for heading, pattern in ordered_patterns:
        matches = list(pattern.finditer(text))
        chosen = choose_best_match(matches, heading)
        if chosen:
            return chosen
    for heading in sections:
        low = heading.lower()
        if not any(candidate in low for candidate in OVERVIEW_HEADINGS):
            continue
        sentences = _extract_sentences(sections[heading])
        if sentences:
            summary = _summarize_sentences(sentences)
            if summary:
                return summary, [{"heading": heading, "snippet": _make_snippet(summary)}]
    sentences = _extract_sentences(text)
    summary = _summarize_sentences(sentences)
    if not summary:
        return "", []
    return summary, [{"heading": "Document", "snippet": _make_snippet(summary)}]


def _extract_capabilities(text: str) -> list[str]:
    low = text.lower()
    hits = [label for label, patterns in CAPABILITY_RULES.items() if any(re.search(pattern, low) for pattern in patterns)]
    return _dedupe(hits)


def _classify_confidence(source_status: str, overview: str, capabilities: list[str]) -> str:
    if source_status == "bundle_metadata_fallback":
        return "low"
    if source_status == "manual_text_recovered_partial":
        return "medium"
    if overview and len(capabilities) >= 4:
        return "high"
    if overview and capabilities:
        return "medium"
    return "low"


def _confidence_reasons(
    source_status: str,
    overview: str,
    capabilities: list[str],
    controls: list[str],
    gaps: list[str],
) -> list[str]:
    reasons: list[str] = []
    if source_status == "bundle_metadata_fallback":
        reasons.append("No local manual PDF; review is based on bundle metadata only.")
    elif source_status == "manual_text_recovered_partial":
        reasons.append("Manual text is partial recovery, not clean primary extraction.")
    else:
        reasons.append("Primary source is extracted manual text.")

    if overview:
        reasons.append("Overview summary extracted from source.")
    else:
        reasons.append("Overview summary could not be extracted.")

    if len(capabilities) >= 4:
        reasons.append("Capability coverage is broad enough for autonomous reasoning.")
    elif capabilities:
        reasons.append("Capability coverage is limited; use review-first behavior.")
    else:
        reasons.append("No capabilities extracted; manual review required.")

    if controls:
        reasons.append("Control domains extracted from source text.")
    else:
        reasons.append("Control extraction is weak or absent.")

    reasons.extend(gaps)
    return reasons


def _collect_evidence(
    heading_to_text: dict[str, str],
    capabilities: list[str],
    controls: list[str],
    component_variants: list[str],
    routing_notes: list[str],
) -> dict[str, list[dict[str, str]]]:
    capability_evidence: list[dict[str, str]] = []
    low_map = {heading: body.lower() for heading, body in heading_to_text.items()}
    for capability in capabilities[:10]:
        keyword_hits = CAPABILITY_RULES.get(capability, ())
        for heading, body in low_map.items():
            if any(re.search(pattern, body) for pattern in keyword_hits):
                snippet = next(
                    (
                        sent
                        for sent in _extract_sentences(heading_to_text[heading])
                        if any(re.search(pattern, sent.lower()) for pattern in keyword_hits)
                    ),
                    "",
                )
                capability_evidence.append({"heading": heading, "snippet": _make_snippet(snippet or heading_to_text[heading])})
                break

    control_evidence = [{"heading": "Controls", "snippet": control} for control in controls[:12]]
    component_evidence = [{"heading": "Components", "snippet": _make_snippet(sentence)} for sentence in component_variants[:8]]
    routing_evidence = [{"heading": "Routing", "snippet": _make_snippet(sentence)} for sentence in routing_notes[:8]]
    return {
        "capabilities": capability_evidence[:12],
        "controls": control_evidence,
        "components": component_evidence,
        "routing": routing_evidence,
    }


def _parse_bundle_metadata(plugin_name: str) -> dict[str, Any]:
    bundle = Path(f"/Applications/Waves/Plug-Ins V16/{plugin_name}.bundle")
    param_xml = bundle / "Contents/Resources/ParamXML/1000.xml"
    process_xml = bundle / "Contents/Resources/ProcessXML/1001.xml"
    gui_xml = bundle / "Contents/Resources/GUIXML/1000.xml"
    labels: list[str] = []
    process_ids: list[str] = []

    if param_xml.exists():
        try:
            root = ET.fromstring(param_xml.read_text(errors="ignore"))
            labels = [node.text.strip() for node in root.findall(".//Label") if node.text and node.text.strip()]
        except ET.ParseError:
            labels = []
    if process_xml.exists():
        try:
            root = ET.fromstring(process_xml.read_text(errors="ignore"))
            process_ids = [node.attrib.get("ID", "").strip() for node in root.findall(".//ProcessCodeDescription") if node.attrib.get("ID")]
        except ET.ParseError:
            process_ids = []
    if gui_xml.exists() and not labels:
        try:
            root = ET.fromstring(gui_xml.read_text(errors="ignore"))
            labels = [node.attrib.get("Name", "").strip() for node in root.findall(".//cCONTROLLER") if node.attrib.get("Name")]
        except ET.ParseError:
            labels = []

    normalized_labels = _dedupe([label for label in labels if label])
    low_labels = " ".join(label.lower() for label in normalized_labels)
    capabilities = []
    if any(token in low_labels for token in ("head", "yaw", "pitch", "roll", "headphone", "reflection")):
        capabilities.extend(["spatial monitoring", "imaging"])
    if any(token in " ".join(process_ids).lower() for token in ("7dot1", "quad", "bfmt")):
        capabilities.append("surround")
    if any(token in low_labels for token in ("gain", "outgain")):
        capabilities.append("gain control")

    overview = (
        "Local bundle metadata indicates a monitoring/spatial processor with head-tracking, "
        "headphone-specific controls, and multiple surround-to-stereo process variants."
    )
    return {
        "source_status": "bundle_metadata_fallback",
        "source_path": str(bundle),
        "overview": overview,
        "headings": ["Bundle metadata"],
        "capabilities": _dedupe(capabilities),
        "controls": normalized_labels[:24],
        "component_variants": process_ids[:24],
        "routing_notes": _dedupe(
            [
                "Bundle metadata exposes Nx process variants including stereo, quad-to-stereo, and 7.x-derived modes."
                if process_ids
                else "",
                "Parameter metadata includes head yaw, pitch, roll, headphone type, and reflection controls."
                if normalized_labels
                else "",
            ]
        ),
        "gaps": ["No local PDF manual found; review built from bundle metadata only."],
    }


class ManualSemanticReviewer:
    def __init__(
        self,
        repo_root: Path = REPO_ROOT,
        corpus_index_path: Path = CORPUS_INDEX_PATH,
        explicit_map_path: Path = EXPLICIT_MAP_PATH,
        strategy_map_path: Path = STRATEGY_MAP_PATH,
    ) -> None:
        self.repo_root = repo_root
        self.corpus = _load_json(corpus_index_path)
        self.explicit_map = _load_json(explicit_map_path)
        self.strategy_map = _load_json(strategy_map_path)
        self.explicit_lookup = {entry["plugin"]: entry for entry in self.explicit_map["plugins"]}
        self.strategy_lookup = {entry["plugin"]: entry for entry in self.strategy_map["plugins"]}
        self.corpus_lookup = {
            entry["plugin"]: CorpusPluginRecord(
                plugin=entry["plugin"],
                status=entry["status"],
                manual_path=entry.get("manual_path"),
                text_path=entry.get("text_path"),
                page_count=entry.get("page_count"),
                char_count=entry.get("char_count"),
                word_count=entry.get("word_count"),
                line_count=entry.get("line_count"),
                headings=entry.get("headings", []),
                error=entry.get("error"),
            )
            for entry in self.corpus["plugins"]
        }

    def build_review(self, plugin_name: str) -> dict[str, Any]:
        corpus_record = self.corpus_lookup[plugin_name]
        explicit_entry = self.explicit_lookup.get(plugin_name, {})
        strategy_entry = self.strategy_lookup.get(plugin_name, {})

        source_status = corpus_record.status
        source_path = corpus_record.text_path or corpus_record.manual_path
        text = ""
        headings: list[str] = list(corpus_record.headings)
        gaps: list[str] = []

        if corpus_record.status == "extracted" and corpus_record.text_path:
            text = Path(corpus_record.text_path).read_text(errors="ignore")
            source_status = "manual_text"
        elif corpus_record.plugin in RECOVERED_TEXT_FALLBACKS and RECOVERED_TEXT_FALLBACKS[corpus_record.plugin].exists():
            source_path = str(RECOVERED_TEXT_FALLBACKS[corpus_record.plugin])
            text = RECOVERED_TEXT_FALLBACKS[corpus_record.plugin].read_text(errors="ignore")
            source_status = "manual_text_recovered_partial"
            gaps.append("Primary PDF extraction failed; recovered from alternate local parse.")
        elif corpus_record.status == "missing_pdf":
            fallback = _parse_bundle_metadata(plugin_name)
            return self._finalize_review(plugin_name, corpus_record, explicit_entry, strategy_entry, fallback)
        else:
            gaps.append(corpus_record.error or "Manual text unavailable.")

        text = _normalize_space(text)
        sections = _extract_sections(text)
        overview, overview_evidence = _extract_overview(sections, text)
        if (not overview or "waves.com" in overview.lower() or overview.lower().startswith("to get the most out")) and plugin_name.lower() in text.lower():
            plugin_idx = text.lower().find(plugin_name.lower())
            fallback_sentences = _extract_sentences(text[plugin_idx : plugin_idx + 2500])
            fallback_overview = _summarize_sentences(fallback_sentences)
            if fallback_overview:
                overview = fallback_overview
                overview_evidence = [{"heading": "Plugin Name Fallback", "snippet": _make_snippet(fallback_overview)}]
        capabilities = _extract_capabilities(text)
        component_variants = _extract_matches(sections.get("Components", "") or text, COMPONENT_HINTS)
        routing_notes = _extract_matches(text, ROUTING_HINTS)
        controls = _extract_control_names(text)
        evidence = _collect_evidence(sections, capabilities, controls, component_variants, routing_notes)
        evidence["overview"] = overview_evidence

        review_payload = {
            "source_status": source_status,
            "source_path": source_path,
            "overview": overview,
            "headings": headings or list(sections)[:16],
            "capabilities": capabilities,
            "controls": controls,
            "component_variants": component_variants,
            "routing_notes": routing_notes,
            "gaps": gaps,
            "evidence": evidence,
        }
        return self._finalize_review(plugin_name, corpus_record, explicit_entry, strategy_entry, review_payload)

    def _finalize_review(
        self,
        plugin_name: str,
        corpus_record: CorpusPluginRecord,
        explicit_entry: dict[str, Any],
        strategy_entry: dict[str, Any],
        review_payload: dict[str, Any],
    ) -> dict[str, Any]:
        capabilities = review_payload.get("capabilities", [])
        overview = review_payload.get("overview", "")
        source_status = review_payload["source_status"]

        gaps = list(review_payload.get("gaps", []))
        if not overview:
            gaps.append("Overview summary could not be extracted.")
        if not capabilities:
            gaps.append("No capability keywords matched during semantic parsing.")

        confidence = _classify_confidence(source_status, overview, capabilities)
        return {
            "plugin": plugin_name,
            "source_status": source_status,
            "source_path": review_payload.get("source_path"),
            "review_status": {
                "semantic_review_generated": True,
                "human_line_by_line_reviewed": False,
                "confidence": confidence,
                "manual_ready_for_autonomy": confidence == "high",
                "confidence_reasons": _confidence_reasons(
                    source_status,
                    overview,
                    capabilities,
                    review_payload.get("controls", []),
                    _dedupe([gap for gap in gaps if gap]),
                ),
            },
            "text_metrics": {
                "page_count": corpus_record.page_count,
                "char_count": corpus_record.char_count,
                "word_count": corpus_record.word_count,
                "line_count": corpus_record.line_count,
            },
            "manual_structure": {
                "heading_count": len(review_payload.get("headings", [])),
                "headings": review_payload.get("headings", [])[:24],
            },
            "manual_semantics": {
                "overview": overview,
                "processor_classes": capabilities,
                "core_capabilities": capabilities,
                "control_domains": review_payload.get("controls", [])[:24],
                "component_variants": review_payload.get("component_variants", [])[:12],
                "routing_and_host_notes": review_payload.get("routing_notes", [])[:12],
            },
            "project_context": {
                "explicit_category": explicit_entry.get("category"),
                "explicit_subcategory": explicit_entry.get("subcategory"),
                "strategy_primary_role": strategy_entry.get("primary_strategy_role"),
                "strategy_secondary_roles": strategy_entry.get("secondary_strategy_roles", []),
                "validation_status": explicit_entry.get("validation_status"),
            },
            "evidence": review_payload.get("evidence", {}),
            "gaps": _dedupe([gap for gap in gaps if gap]),
        }

    def build_all_reviews(self) -> dict[str, Any]:
        reviews = [self.build_review(plugin_name) for plugin_name in sorted(self.corpus_lookup)]
        source_counter = Counter(review["source_status"] for review in reviews)
        confidence_counter = Counter(review["review_status"]["confidence"] for review in reviews)
        gaps = [review["plugin"] for review in reviews if review["gaps"]]
        return {
            "version": 1,
            "description": "Deterministic semantic review of Waves manual text corpus and local metadata fallbacks.",
            "source_artifacts": {
                "corpus_index": str(CORPUS_INDEX_PATH),
                "explicit_theory_map": str(EXPLICIT_MAP_PATH),
                "strategy_map": str(STRATEGY_MAP_PATH),
            },
            "summary": {
                "runtime_plugins": len(reviews),
                "semantic_reviews": len(reviews),
                "source_status_breakdown": dict(source_counter),
                "confidence_breakdown": dict(confidence_counter),
                "plugins_with_gaps": len(gaps),
                "gap_plugins": gaps,
            },
            "plugins": reviews,
        }
