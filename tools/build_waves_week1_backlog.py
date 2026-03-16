from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATUS_PATH = ROOT / "runtime" / "waves" / "waves_all_plugins_status.json"
THEORY_PATH = ROOT / "data" / "waves_theory_map.json"
FAMILY_TEMPLATE_PATH = ROOT / "data" / "waves_family_templates.json"
OUTPUT_PATH = ROOT / "data" / "waves_mapping_backlog.json"


@dataclass(frozen=True)
class FamilyRule:
    family: str
    patterns: tuple[str, ...]


FAMILY_RULES = (
    FamilyRule(
        "vocal_processing",
        (
            "vocal",
            "voice",
            "rvox",
            "ovox",
            "harmony",
            "tune",
            "silk vocal",
            "sync vx",
            "debreath",
            "deesser",
            "sibilance",
            "vocal rider",
        ),
    ),
    FamilyRule(
        "cleanup_restoration",
        (
            "clarity vx",
            "dereverb",
            "ns1",
            "wns",
            "x-click",
            "x-crackle",
            "x-fdbk",
            "x-hum",
            "x-noise",
            "z-noise",
            "feedback hunter",
            "primary source expander",
            "tract",
        ),
    ),
    FamilyRule(
        "mastering_metering",
        (
            "wlm",
            "paz",
            "vu meter",
            "dorrough",
            "tg mastering",
            "mixdown",
            "l1",
            "l2",
            "l3",
            "l4",
            "ultramaximizer",
        ),
    ),
    FamilyRule(
        "multichannel_spatial",
        (
            "360",
            "dts neural",
            "surround",
            "um",
            "ir-360",
        ),
    ),
    FamilyRule(
        "monitoring_imaging",
        (
            "s1",
            "nx",
            "studio 3",
            "center",
            "ps22",
            "germano studios",
            "ocean way nashville",
            "emo-",
        ),
    ),
    FamilyRule(
        "instrument_sound_design",
        (
            "codex",
            "cosmos",
            "sampler",
            "clavinet",
            "electric",
            "grandrhapsody",
            "flow motion",
            "bass fingers",
            "bass slapper",
            "element2",
            "studioverse instruments",
        ),
    ),
    FamilyRule(
        "guitar_amp_fx",
        (
            "gtr",
            "prs supermodels",
            "cla guitars",
            "voltage amps guitar",
            "voltage amps bass",
        ),
    ),
    FamilyRule(
        "bass_low_end",
        (
            "bass rider",
            "cla bass",
            "maxxbass",
            "rbass",
            "loair",
            "submarine",
            "sub align",
        ),
    ),
    FamilyRule(
        "channel_strip",
        (
            "channel",
            "mixhub",
            "omni",
            "audiotrack",
            "mixcentric",
            "tonecentric",
            "voicecentric",
            "magmachannelstrip",
        ),
    ),
    FamilyRule(
        "eq_tonal_shaping",
        (
            "eq",
            "f6",
            "q10",
            "q-clone",
            "req",
            "veq",
            "lineq",
            "geq",
            "api-550",
            "api-560",
            "puigtec",
            "kramerhls",
            "rs56",
            "h-eq",
            "curves",
        ),
    ),
    FamilyRule(
        "compressor_dynamics",
        (
            "cla-2a",
            "cla-3a",
            "cla-76",
            "api-2500",
            "c1",
            "c4",
            "c6",
            "rcomp",
            "mv2",
            "mv360",
            "maxxvolume",
            "idx intelligent dynamics",
            "dpr-402",
            "pie",
            "rs124",
            "dbx-160",
            "vcomp",
            "puigchild",
            "transx",
            "smack attack",
            "sslcomp",
            "h-comp",
            "spherix immersive compressor",
            "spherix immersive limiter",
        ),
    ),
    FamilyRule(
        "reverb_space",
        (
            "reverb",
            "chambers",
            "plates",
            "ir-1",
            "ir-l",
            "irlive",
            "springs",
            "trueverb",
            "rverb",
            "mannym-reverb",
        ),
    ),
    FamilyRule(
        "delay_time",
        (
            "delay",
            "doubler",
            "supertap",
            "echosphere",
            "reel adt",
            "doppler",
            "ultrapitch",
        ),
    ),
    FamilyRule(
        "saturation_color",
        (
            "saturator",
            "tape",
            "tube",
            "distortion",
            "berzerk",
            "aphex",
            "j37",
            "bb tubes",
            "lil tube",
            "retro fi",
            "magma stressbox",
            "redd",
            "tg12345",
            "nls",
            "saphira",
            "okdriver",
        ),
    ),
    FamilyRule(
        "creative_fx",
        (
            "brauer motion",
            "enigma",
            "kaleidoscopes",
            "metafilter",
            "metaflanger",
            "mondomod",
            "multimod",
            "morphoder",
            "space rider",
            "impusher",
            "cla effects",
            "cla epic",
            "gemstones",
            "soundshifter",
        ),
    ),
    FamilyRule(
        "utility_phase",
        (
            "inphase",
            "intrigger",
            "key detector",
            "signalgenerator",
            "playlistrider",
            "stream",
            "tuner",
            "kingsmic",
        ),
    ),
)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def infer_host_kind(item: dict) -> str:
    name = item["plugin"]
    component = (item.get("component") or "").lower()
    lowered = name.lower()
    if item.get("controllable") is False:
        return "blocked"
    if item.get("controllable") is None:
        return "wrapper_or_unknown"
    if "(0->2)" in component:
        return "instrument"
    if "immersive" in lowered or "7.1.2" in component or "atmos" in lowered:
        return "immersive"
    if "surround" in lowered or re.search(r"\((?:\d+->\d+|5\.0|5\.1|7\.1)\)", component):
        return "surround_or_multichannel"
    return "standard_fx"


def infer_family(name: str, host_kind: str) -> str:
    lowered = name.lower()
    if host_kind == "immersive":
        return "immersive_spatial"
    if host_kind == "instrument":
        return "instrument_sound_design"
    if host_kind == "surround_or_multichannel":
        return "multichannel_spatial"
    for rule in FAMILY_RULES:
        if any(pattern in lowered for pattern in rule.patterns):
            return rule.family
    return "other_generic"


def infer_mapping_tier(host_kind: str, plugin_name: str, explicit_plugins: set[str]) -> str:
    if plugin_name in explicit_plugins:
        return "tier_1_core_mapped"
    if host_kind == "standard_fx":
        return "tier_2_standard_fx_expansion"
    if host_kind == "instrument":
        return "tier_3_instruments"
    if host_kind == "surround_or_multichannel":
        return "tier_4_surround_multichannel"
    if host_kind == "immersive":
        return "tier_5_immersive"
    return "tier_6_skip_or_blocked"


def infer_runtime_dependency(host_kind: str) -> str:
    if host_kind == "instrument":
        return "instrument_host"
    if host_kind == "surround_or_multichannel":
        return "surround_host"
    if host_kind == "immersive":
        return "immersive_host"
    if host_kind == "blocked":
        return "missing_component"
    if host_kind == "wrapper_or_unknown":
        return "non_runtime_target"
    return "none"


def infer_week1_action(host_kind: str, plugin_name: str, explicit_plugins: set[str]) -> str:
    if plugin_name in explicit_plugins:
        return "already_mapped_in_week1_core_set"
    if host_kind == "standard_fx":
        return "use_family_template_now_then_refine_plugin_specific_moves"
    if host_kind == "instrument":
        return "use_instrument_template_and_refine_after_instrument_sweep"
    if host_kind == "surround_or_multichannel":
        return "use_multichannel_template_and_refine_after_host_validation"
    if host_kind == "immersive":
        return "defer_runtime_mapping_until_atmos_host_is_real"
    if host_kind == "blocked":
        return "exclude_until_component_exists"
    return "exclude_from_decision_engine_runtime"


def main() -> int:
    status = load_json(STATUS_PATH)
    theory = load_json(THEORY_PATH)
    family_templates = load_json(FAMILY_TEMPLATE_PATH)
    explicit_plugins = {entry["plugin"] for entry in theory["plugins"]}
    template_families = {
        entry["family"] for entry in family_templates["families"]
    }

    plugins: list[dict] = []
    for item in status["plugins"]:
        plugin_name = item["plugin"]
        host_kind = infer_host_kind(item)
        family = infer_family(plugin_name, host_kind)
        if family not in template_families:
            raise ValueError(f"missing family template for inferred family: {family}")
        mapping_tier = infer_mapping_tier(host_kind, plugin_name, explicit_plugins)
        if plugin_name in explicit_plugins:
            coverage_source = "explicit_plugin_map"
        elif host_kind in {"blocked", "wrapper_or_unknown"}:
            coverage_source = "intentional_exclusion"
        else:
            coverage_source = "family_template"
        plugins.append(
            {
                "plugin": plugin_name,
                "installed": item.get("installed"),
                "inventory_controllable": item.get("controllable"),
                "component": item.get("component"),
                "sample_parameter": item.get("parameter"),
                "error": item.get("error"),
                "host_kind": host_kind,
                "family": family,
                "mapping_tier": mapping_tier,
                "coverage_source": coverage_source,
                "runtime_dependency": infer_runtime_dependency(host_kind),
                "week1_action": infer_week1_action(host_kind, plugin_name, explicit_plugins),
                "week1_resolved": coverage_source in {
                    "explicit_plugin_map",
                    "family_template",
                    "intentional_exclusion",
                },
            }
        )

    plugins.sort(key=lambda entry: (entry["mapping_tier"], entry["family"], entry["plugin"].lower()))

    tier_counts: dict[str, int] = {}
    host_counts: dict[str, int] = {}
    family_counts: dict[str, int] = {}
    coverage_counts: dict[str, int] = {}
    unresolved = 0
    for entry in plugins:
        tier_counts[entry["mapping_tier"]] = tier_counts.get(entry["mapping_tier"], 0) + 1
        host_counts[entry["host_kind"]] = host_counts.get(entry["host_kind"], 0) + 1
        family_counts[entry["family"]] = family_counts.get(entry["family"], 0) + 1
        coverage_counts[entry["coverage_source"]] = (
            coverage_counts.get(entry["coverage_source"], 0) + 1
        )
        if not entry["week1_resolved"]:
            unresolved += 1

    payload = {
        "version": 2,
        "description": "Inventory-backed Week 1 mapping backlog for all Waves plugins.",
        "summary": {
            "total_plugins": len(plugins),
            "mapped_core_plugins": len(explicit_plugins),
            "unresolved_plugins": unresolved,
            "tiers": tier_counts,
            "host_kinds": host_counts,
            "families": family_counts,
            "coverage_sources": coverage_counts,
        },
        "plugins": plugins,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    print(json.dumps(payload["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
