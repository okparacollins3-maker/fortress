from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKLOG_PATH = ROOT / "data" / "waves_mapping_backlog.json"
THEORY_PATH = ROOT / "data" / "waves_theory_map.json"
ROLE_PATH = ROOT / "data" / "mixing_roles.json"
TEMPLATE_PATH = ROOT / "data" / "waves_family_templates.json"
OUTPUT_PATH = ROOT / "data" / "waves_explicit_theory_map.json"

TIER_1_CRITICAL = {
    "F6",
    "CLA-76",
    "CLA-2A",
    "API-2500",
    "H-Reverb",
    "Abbey Road Chambers",
    "S1",
    "J37",
    "L2",
    "WLM",
    "InPhase",
    "Vitamin",
    "SSL EV2 Channel",
    "REQ",
    "RComp",
    "MV2",
    "RVox",
    "H-Delay",
    "Abbey Road Saturator",
    "Scheps Omni Channel",
    "API-550",
    "API-560",
    "Abbey Road RS124",
    "AudioTrack",
    "C1",
    "C4",
    "C6",
    "CLA MixHub",
    "CLA Vocals",
    "Clarity Vx",
    "DeEsser",
    "dbx-160",
    "H-Comp",
    "H-EQ",
    "IR-L",
    "KramerTape",
    "L1",
    "L3-16",
    "LinEQ",
    "LinMB",
    "MaxxBass",
    "RBass",
    "RChannel",
    "RDeEsser",
    "RVerb",
    "Sibilance",
    "Smack Attack",
    "SSL E-Channel",
    "SSLComp",
    "Vocal Rider",
}


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _manufacturer_family(plugin_name: str) -> str:
    name = plugin_name.lower()
    if name.startswith("cla"):
        return "Chris Lord-Alge"
    if name.startswith("abbey road") or name.startswith("ar "):
        return "Abbey Road Collection"
    if name.startswith("api-"):
        return "API Collection"
    if name.startswith("ssl"):
        return "SSL Collection"
    if name.startswith("scheps"):
        return "Andrew Scheps"
    if name.startswith("mannym-"):
        return "Manny Marroquin"
    if name.startswith("maserati"):
        return "Tony Maserati"
    if name.startswith("greg wells"):
        return "Greg Wells"
    if name.startswith("eddiekramer"):
        return "Eddie Kramer"
    if name.startswith("jjp-"):
        return "Jack Joseph Puig"
    if name.startswith("kramer"):
        return "Kramer Collection"
    if name.startswith("puig"):
        return "Puig Collection"
    if name.startswith("r") or name in {"rvox", "req", "rcomp", "rverb", "rbass", "rchannel", "rdeesser"}:
        return "Renaissance / Core Waves"
    if name.startswith("h-"):
        return "Hybrid Series"
    if "clarity vx" in name:
        return "Clarity / Neural Processing"
    if "curves" in name:
        return "Curves Series"
    if "magma" in name:
        return "Magma Series"
    if "dts neural" in name:
        return "DTS Neural"
    if "spherix" in name:
        return "Spherix Immersive"
    if "studioverse" in name:
        return "StudioVerse"
    if "nx" in name or "studio 3" in name:
        return "Nx Monitoring"
    if "waves tune" in name or "wavestune" in name or "ovox" in name or "harmony" in name:
        return "Pitch / Vocal Processing"
    return "Core Waves"


def _subcategory(category: str, topology: str, host_kind: str) -> str:
    if host_kind == "instrument":
        return "Instrument"
    if host_kind == "surround_or_multichannel":
        return "Surround / Multichannel"
    if host_kind == "immersive":
        return "Immersive / Atmos"
    if category == "compressor":
        return f"Compressor - {topology.replace('_', ' ').title()}"
    if category == "eq":
        return f"EQ - {topology.replace('_', ' ').title()}"
    if category == "reverb":
        return f"Reverb - {topology.replace('_', ' ').title()}"
    if category == "delay":
        return f"Delay - {topology.replace('_', ' ').title()}"
    if category == "saturation":
        return f"Saturation - {topology.replace('_', ' ').title()}"
    if category == "channel_strip":
        return "Channel Strip"
    if category == "vocal_processor":
        return "Vocal Processor"
    if category == "stereo_imager":
        return "Stereo / Imaging"
    if category == "restoration":
        return "Restoration / Cleanup"
    if category == "metering_or_mastering":
        return "Metering / Mastering"
    return category.replace("_", " ").title()


def _character_primary(category: str, topology: str, mix_goals: list[str]) -> str:
    if category == "compressor":
        if "fet" in topology:
            return "Aggressive and forward"
        if "opto" in topology:
            return "Smooth and dense"
        if "vari" in topology:
            return "Thick and musical"
        if "multiband" in topology:
            return "Controlled and band-specific"
        return "Controlled and punch-aware"
    if category == "eq":
        if "linear" in topology:
            return "Transparent and corrective"
        if "graphic" in topology:
            return "Broad and assertive"
        return "Musical and shaping-oriented"
    if category == "reverb":
        if "convolution" in topology:
            return "Real-space and realistic"
        if "chamber" in topology:
            return "Vintage and deep"
        return "Depth-oriented and spatial"
    if category == "delay":
        return "Rhythmic and spacious"
    if category == "saturation":
        return "Harmonic and characterful"
    if category == "channel_strip":
        return "Pragmatic and mix-ready"
    if category == "vocal_processor":
        return "Voice-focused and presence-oriented"
    if category == "restoration":
        return "Corrective and cleanup-focused"
    if category == "stereo_imager":
        return "Spatial and image-aware"
    if category == "instrument":
        return "Source-creating and role-dependent"
    if mix_goals:
        return mix_goals[0].replace("_", " ")
    return "Context-dependent"


def _harmonic_profile(category: str, topology: str) -> str:
    if category in {"eq", "restoration", "metering_or_mastering"}:
        return "Minimal intentional harmonic coloration"
    if category == "saturation":
        if "tape" in topology:
            return "Tape-style harmonic enrichment with softened transients"
        if "tube" in topology:
            return "Tube-leaning even-order warmth with added density"
        return "Audible harmonic coloration that changes perceived weight"
    if category == "compressor":
        if "fet" in topology:
            return "Edge and upper-mid energy when driven"
        if "opto" in topology:
            return "Smooth density with restrained overt aggression"
        if "vari" in topology:
            return "Rounded thickness and low-mid bloom when pushed"
        return "Mostly dynamic coloration with moderate tonal shift"
    if category == "channel_strip":
        return "Console-style shaping with mild color depending on gain staging"
    if category == "vocal_processor":
        return "Secondary to intelligibility; coloration depends on intensity"
    return "Character depends on source, gain staging, and settings"


def _transient_response(category: str, topology: str) -> str:
    if category == "compressor":
        if "fet" in topology:
            return "Fast transient clamp with obvious front-push"
        if "opto" in topology:
            return "Slower, smoother transient rounding"
        if "transient" in topology:
            return "Direct attack and sustain redesign"
        if "multiband" in topology:
            return "Band-specific transient influence"
        return "Moderate transient control"
    if category == "saturation":
        return "Rounds peaks before obvious clipping if used conservatively"
    if category == "reverb":
        return "Perceived transient distance changes through early reflections and tail"
    if category == "delay":
        return "Preserves source transient while repeating filtered copies"
    return "Mostly determined by source rather than this processor"


def _tonal_shift(y_tone: str) -> str:
    mapping = {
        "upper_mid_forward": "Shifts attention toward upper mids and presence",
        "smooth_upper_mid": "Smooths upper mids while retaining vocal focus",
        "mid_punch": "Strengthens midrange impact and punch perception",
        "tail_shaping": "Tone depends on reverb decay filtering and damping",
        "darkened_depth": "Darkens and pushes material back in the stage",
        "neutral": "Aims for minimal tonal bias when used conservatively",
        "harmonic_forwardness": "Adds density that often reads as more forward",
        "adaptive_tonal_control": "Tone shift depends on selected module path",
        "musical_tonal_balance": "Supports broad, musical rebalancing",
        "real_space_signature": "Adopts the tone of the chosen impulse or space",
        "transparent_rebalancing": "Supports broad tone moves with minimal phase smear",
    }
    return mapping.get(y_tone, y_tone.replace("_", " ").capitalize())


def _width_impact(x_width: int) -> str:
    if x_width <= 0:
        return "Little to no deliberate width increase"
    if x_width == 1:
        return "Can widen the image or perceived space if used in stereo paths"
    if x_width == 2:
        return "Deliberately broadens or redistributes the stereo image"
    if x_width == 3:
        return "Works across surround positions and front/back balance"
    return "Targets immersive field width, spread, and height perception"


def _depth_technique(z_depth: str) -> str:
    mapping = {
        "front": "Use on anchor elements or transient-forward material",
        "front_mid": "Good for important elements that need control without dominating everything",
        "neutral": "Use for correction without forcing front/back movement",
        "back_mid": "Supports space and contrast without washing out the center",
        "back": "Best for support layers, returns, and tail-based depth",
        "surround_field": "Use only when the multichannel host path is real and verified",
        "height_field": "Use only in a verified immersive project format",
        "global": "Apply only after track-level balance is already correct",
        "none": "Does not directly create front/back movement",
    }
    return mapping.get(z_depth, z_depth.replace("_", " "))


ROLE_FREQ_HINTS = {
    "lead_vocal": ("Presence and intelligibility usually live around 2-6 kHz", "2-6 kHz"),
    "backing_vocal": ("Support presence usually sits under the lead and wider in the field", "1.5-5 kHz"),
    "kick": ("Fundamental weight and attack usually live in the 40-100 Hz and 2-4 kHz regions", "40-100 Hz / 2-4 kHz"),
    "bass": ("Weight and note definition often sit in the 40-120 Hz and 700 Hz regions", "40-120 Hz"),
    "808": ("Sub energy and first harmonic usually drive audibility here", "30-110 Hz"),
    "snare": ("Body and crack typically sit around 180-250 Hz and 2-5 kHz", "180-250 Hz / 2-5 kHz"),
    "drum_bus": ("Punch and cohesion are usually heard through low-mid control and transient management", "60 Hz-4 kHz"),
    "mix_bus": ("Broadband decisions should be subtle and translation-focused", "Full spectrum"),
    "guitar": ("Midrange occupancy usually decides whether guitars feel expensive or crowded", "150 Hz-4 kHz"),
    "keys": ("Competing with vocals often happens in the low mids and presence zone", "120 Hz-3 kHz"),
}


def _frequency_response(track_roles: list[str], category: str, topology: str) -> dict[str, str]:
    primary_role = track_roles[0] if track_roles else "mix_bus"
    role_hint, sweet_spot = ROLE_FREQ_HINTS.get(
        primary_role,
        ("Behavior depends on arrangement role and source recording", "Context dependent"),
    )
    bass = "Low-band impact depends on source and gain staging"
    mids = role_hint
    highs = "High-frequency behavior depends on the source and whether the tool adds or removes edge"
    if category == "saturation":
        highs = "Top end can soften or roughen depending on drive and bias"
    elif category == "restoration":
        highs = "High-frequency artifacts should be monitored while reducing problems"
    elif category == "reverb":
        highs = "High-frequency damping largely controls perceived distance"
    elif category == "compressor" and "fet" in topology:
        highs = "Fast compression can emphasize upper-mid bite if pushed"

    return {
        "bass": bass,
        "mids": mids,
        "highs": highs,
        "sweet_spot": sweet_spot,
    }


def _applications(track_roles: list[str], avoid_when: list[str]) -> dict[str, list[str]]:
    primary = track_roles[:3]
    secondary = track_roles[3:6]
    if not secondary:
        secondary = track_roles[:2]
    return {
        "primary": primary,
        "secondary": secondary,
        "avoid": avoid_when[:4],
    }


def _decision_logic(plugin_name: str, mix_goals: list[str], avoid_when: list[str], category: str) -> dict[str, str]:
    use_when = ", ".join(goal.replace("_", " ") for goal in mix_goals[:3]) or "a matching role needs it"
    dont_use = ", ".join(reason.replace("_", " ") for reason in avoid_when[:3]) or "the context calls for a different class of processor"
    pro_tip = {
        "compressor": "Start with gain reduction goals, not ratio obsession.",
        "eq": "Make the smallest move that creates separation in context.",
        "reverb": "Set depth in solo, then pull it back in the mix.",
        "delay": "Filter repeats earlier than you think.",
        "saturation": "Parallel blend usually beats full-insert aggression.",
        "channel_strip": "Solve the biggest problem first, not every problem at once.",
        "vocal_processor": "Protect consonants and lyric clarity over sheen.",
        "restoration": "Stop as soon as the problem is less distracting than artifacts.",
        "stereo_imager": "Mono-check before and after any width move.",
        "instrument": "Fit the arrangement role before chasing soloed excitement.",
    }.get(category, "Use conservative moves and re-measure after each stage.")
    common_mistake = {
        "compressor": "Using it to fix balance or tone problems that should be solved earlier.",
        "eq": "Making broad moves without checking what else that displaces in the arrangement.",
        "reverb": "Leaving too much wet level because the soloed sound feels exciting.",
        "delay": "Letting repeats occupy the same space as the lead line.",
        "saturation": "Adding character until the source loses definition.",
        "channel_strip": "Treating every module as mandatory on every track.",
        "vocal_processor": "Over-processing the vocal before solving arrangement masking.",
        "restoration": "Removing life along with the problem.",
        "stereo_imager": "Widening before fixing phase or arrangement overlap.",
        "instrument": "Designing a huge solo sound that collapses in the track.",
    }.get(category, "Using the plugin because it exists rather than because the mix state calls for it.")
    return {
        "use_when": use_when,
        "dont_use_when": dont_use,
        "pro_tip": pro_tip,
        "common_mistake": common_mistake,
    }


def _research_status(plugin_name: str, curated_plugins: set[str]) -> tuple[str, str]:
    if plugin_name in curated_plugins:
        return "curated_seed", "high"
    return "generated_candidate", "medium"


def _priority_tiers(all_entries: list[dict]) -> dict[str, str]:
    real_plugins = [entry["plugin"] for entry in all_entries]
    tier_1 = [name for name in real_plugins if name in TIER_1_CRITICAL]
    remaining = [name for name in real_plugins if name not in TIER_1_CRITICAL]
    tier_2 = remaining[:100]
    return {
        name: (
            "tier_1_critical"
            if name in tier_1
            else "tier_2_important"
            if name in tier_2
            else "tier_3_complete"
        )
        for name in real_plugins
    }


def _topology_hint(template: dict, explicit: dict | None, backlog_entry: dict) -> str:
    if explicit and explicit.get("topology"):
        return explicit["topology"]
    component = backlog_entry.get("component") or ""
    if "(0->2)" in component:
        return "instrument"
    return template.get("topology", "unknown")


def _build_explicit_entry(
    backlog_entry: dict,
    explicit_entry: dict | None,
    template: dict,
    roles_index: dict[str, dict],
    all_entries: list[dict],
    curated_plugins: set[str],
    priority_map: dict[str, str],
    generated_at: str,
) -> dict:
    plugin_name = backlog_entry["plugin"]
    topology = _topology_hint(template, explicit_entry, backlog_entry)
    category = explicit_entry.get("category") if explicit_entry else template["category"]
    mix_goals = list(explicit_entry.get("mix_goals", [])) if explicit_entry else list(template["mix_goals"])
    track_roles = list(explicit_entry.get("track_roles", [])) if explicit_entry else list(template["default_track_roles"])
    avoid_when = list(explicit_entry.get("avoid_when", [])) if explicit_entry else list(template["avoid_when"])
    spatial = explicit_entry.get("spatial_effect") if explicit_entry else template["spatial_effect"]
    safe_moves = list(explicit_entry.get("safe_starting_moves", [])) if explicit_entry else list(template["safe_starting_moves"])
    aliases = list(explicit_entry.get("aliases", [])) if explicit_entry else []
    validation_status, confidence = _research_status(plugin_name, curated_plugins)
    priority_tier = priority_map[plugin_name]

    manufacturer_family = _manufacturer_family(plugin_name)
    same_manufacturer = [
        entry["plugin"]
        for entry in all_entries
        if entry["plugin"] != plugin_name and _manufacturer_family(entry["plugin"]) == manufacturer_family
    ][:3]
    similar_processors = [
        entry["plugin"]
        for entry in all_entries
        if entry["plugin"] != plugin_name and entry["family"] == backlog_entry["family"]
    ][:3]

    return {
        "plugin": plugin_name,
        "aliases": aliases,
        "validation_status": validation_status,
        "priority_tier": priority_tier,
        "research_confidence": confidence,
        "verified_by_ear": False,
        "needs_manual_validation": True,
        "last_updated": generated_at,
        "generation_method": (
            "curated_explicit_seed"
            if plugin_name in curated_plugins
            else "family_template_expansion"
        ),
        "category": category.replace("_", " ").title(),
        "subcategory": _subcategory(category, topology, backlog_entry["host_kind"]),
        "manufacturer_family": manufacturer_family,
        "character": {
            "primary": _character_primary(category, topology, mix_goals),
            "harmonic_profile": _harmonic_profile(category, topology),
            "transient_response": _transient_response(category, topology),
            "tonal_shift": _tonal_shift(spatial["y_tone"]),
        },
        "gibson_3d": {
            "z_axis_natural": spatial["z_depth"].replace("_", " ").title(),
            "width_impact": _width_impact(spatial["x_width"]),
            "height_shift": _tonal_shift(spatial["y_tone"]),
            "depth_technique": _depth_technique(spatial["z_depth"]),
        },
        "frequency_response": _frequency_response(track_roles, category, topology),
        "owsinski_applications": _applications(track_roles, avoid_when),
        "compare_to": {
            "same_manufacturer_family": same_manufacturer,
            "similar_processors": similar_processors,
            "selection_bias": (
                "Choose this when the named character and role fit better than a generic family alternative."
            ),
        },
        "decision_logic": _decision_logic(plugin_name, mix_goals, avoid_when, category),
        "safe_starting_moves": safe_moves,
        "track_roles": [
            {
                "role": role,
                "anchor_priority": roles_index.get(role, {}).get("anchor_priority"),
            }
            for role in track_roles
        ],
        "technical": {
            "topology": topology,
            "host_kind": backlog_entry["host_kind"],
            "runtime_dependency": backlog_entry["runtime_dependency"],
            "component": backlog_entry["component"],
            "sample_parameter": backlog_entry["sample_parameter"],
            "inventory_controllable": backlog_entry["inventory_controllable"],
        },
        "authoritative_sources": [],
        "recommended_research_sources": [
            f"Waves official manual for {plugin_name}",
            "Bobby Owsinski - The Mixing Engineer's Handbook",
            "David Gibson - The Art of Mixing",
            "Manual listening pass in Logic Pro",
        ],
        "research_sources": [
            "FORTRESS explicit theory map seed",
            "FORTRESS family templates",
            "FORTRESS Waves inventory backlog",
            "FORTRESS role model",
        ],
        "research_completion": {
            "profile_written": True,
            "manual_reviewed": False,
            "gibson_3d_reviewed": False,
            "owsinski_cross_checked": False,
            "authoritative_source_count": 0,
            "minimum_sources_met": False,
            "ear_verified": False,
            "complete": False,
        },
        "quality_gates": {
            "all_fields_filled": True,
            "specific_language_reviewed": False,
            "comparison_section_present": True,
            "minimum_authoritative_sources": 2,
            "requires_ear_verification": True,
        },
        "notes": [
            "This entry is explicit and plugin-specific, but not automatically research-complete.",
            "Manual listening and documentation review are still required before marking verified_by_ear true.",
        ],
    }


def build_explicit_map(include_excluded: bool = False) -> dict:
    backlog = _load_json(BACKLOG_PATH)
    theory = _load_json(THEORY_PATH)
    role_data = _load_json(ROLE_PATH)
    templates = _load_json(TEMPLATE_PATH)

    curated_map = {entry["plugin"]: entry for entry in theory["plugins"]}
    curated_plugins = set(curated_map)
    template_map = {entry["family"]: entry for entry in templates["families"]}
    roles_index = {entry["role"]: entry for entry in role_data["roles"]}

    all_plugins = backlog["plugins"]
    real_plugins = [
        entry
        for entry in all_plugins
        if entry["host_kind"] not in {"blocked", "wrapper_or_unknown"}
    ]
    excluded_plugins = [
        entry
        for entry in all_plugins
        if entry["host_kind"] in {"blocked", "wrapper_or_unknown"}
    ]
    target_entries = all_plugins if include_excluded else real_plugins
    generated_at = datetime.now().date().isoformat()
    priority_map = _priority_tiers(target_entries)

    plugin_entries = [
        _build_explicit_entry(
            backlog_entry=entry,
            explicit_entry=curated_map.get(entry["plugin"]),
            template=template_map[entry["family"]],
            roles_index=roles_index,
            all_entries=target_entries,
            curated_plugins=curated_plugins,
            priority_map=priority_map,
            generated_at=generated_at,
        )
        for entry in target_entries
    ]
    plugin_entries.sort(key=lambda entry: entry["plugin"].lower())

    validation_counts: dict[str, int] = {}
    for entry in plugin_entries:
        validation_counts[entry["validation_status"]] = (
            validation_counts.get(entry["validation_status"], 0) + 1
        )

    return {
        "version": 1,
        "description": "Explicit per-plugin theory map for real Waves runtime plugins. Generated from curated seeds plus family-template expansion.",
        "summary": {
            "total_explicit_plugins": len(plugin_entries),
            "curated_seed_plugins": validation_counts.get("curated_seed", 0),
            "generated_candidate_plugins": validation_counts.get("generated_candidate", 0),
            "priority_tiers": {
                "tier_1_critical": sum(1 for entry in plugin_entries if entry["priority_tier"] == "tier_1_critical"),
                "tier_2_important": sum(1 for entry in plugin_entries if entry["priority_tier"] == "tier_2_important"),
                "tier_3_complete": sum(1 for entry in plugin_entries if entry["priority_tier"] == "tier_3_complete"),
            },
            "excluded_plugins": len(excluded_plugins),
            "include_excluded": include_excluded,
        },
        "plugins": plugin_entries,
        "excluded_plugins": [
            {
                "plugin": entry["plugin"],
                "host_kind": entry["host_kind"],
                "reason": entry["week1_action"],
                "error": entry["error"],
            }
            for entry in excluded_plugins
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--include-excluded", action="store_true")
    args = parser.parse_args()

    payload = build_explicit_map(include_excluded=args.include_excluded)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")
    print(json.dumps(payload["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
