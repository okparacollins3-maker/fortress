from __future__ import annotations

from dataclasses import dataclass, asdict
import json
from pathlib import Path
import plistlib
import re
from typing import Any
import xml.etree.ElementTree as ET

from .safety import assert_safe_output_path


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _safe_float(value: str | None, fallback: float = 0.0) -> float:
    if value is None:
        return fallback
    raw = value.strip()
    if not raw or "$(" in raw:
        return fallback
    try:
        return float(raw)
    except Exception:
        return fallback


def _safe_int(value: str | None, fallback: int = 0) -> int:
    if value is None:
        return fallback
    raw = value.strip()
    if not raw or "$(" in raw:
        return fallback
    try:
        return int(float(raw))
    except Exception:
        return fallback


@dataclass(frozen=True)
class WavesParameter:
    internal_name: str
    label: str
    minimum: float
    maximum: float
    units: str
    scale_type: str
    display_only: bool


@dataclass(frozen=True)
class WavesControl:
    name: str
    class_type: str
    direction: str | None
    rect_l: int
    rect_t: int
    rect_w: int
    rect_h: int
    param_names: tuple[str, ...]


@dataclass(frozen=True)
class WavesPluginCatalog:
    plugin_name: str
    plugin_version: str
    bundle_path: str
    bundle_stem: str
    executable_name: str
    parameters: tuple[WavesParameter, ...]
    controls: tuple[WavesControl, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin_name": self.plugin_name,
            "plugin_version": self.plugin_version,
            "bundle_path": self.bundle_path,
            "bundle_stem": self.bundle_stem,
            "executable_name": self.executable_name,
            "parameters": [asdict(item) for item in self.parameters],
            "controls": [asdict(item) for item in self.controls],
        }


def _parse_param_xml(path: Path) -> dict[str, WavesParameter]:
    if not path.exists():
        return {}
    tree = ET.parse(path)
    root = tree.getroot()
    output: dict[str, WavesParameter] = {}

    for node in root.findall("Parameter"):
        internal = node.attrib.get("Name", "").strip()
        if not internal:
            continue
        label = (node.findtext("Label") or internal).strip()
        units = (node.findtext("Units") or "").strip()
        scale_type = (node.findtext("Scale/ScaleType") or "").strip()
        minimum = _safe_float(node.findtext("Scale/Minimum"), 0.0)
        maximum = _safe_float(node.findtext("Scale/Maximum"), 1.0)
        if minimum == maximum:
            maximum = minimum + 1.0
        flags_node = node.find("Flags")
        display_only = flags_node is not None and flags_node.find("DisplayOnlyParam") is not None
        output[internal] = WavesParameter(
            internal_name=internal,
            label=label,
            minimum=minimum,
            maximum=maximum,
            units=units,
            scale_type=scale_type,
            display_only=display_only,
        )
    return output


def _parse_gui_xml(path: Path) -> list[WavesControl]:
    if not path.exists():
        return []
    tree = ET.parse(path)
    root = tree.getroot()
    controls: list[WavesControl] = []

    for controller in root.findall(".//cCONTROLLER"):
        name = controller.attrib.get("Name", "").strip()
        if not name or "$(" in name:
            continue
        class_type = (controller.find("Class").attrib.get("Type", "") if controller.find("Class") is not None else "").strip()
        direction = (controller.findtext("Direction") or "").strip() or None
        rect = controller.find("ControlRect")
        if rect is not None:
            l = _safe_int(rect.attrib.get("l"), 0)
            t = _safe_int(rect.attrib.get("t"), 0)
            w = _safe_int(rect.attrib.get("w"), 0)
            h = _safe_int(rect.attrib.get("h"), 0)
        else:
            l = t = w = h = 0
        param_names: list[str] = []
        for param in controller.findall("./ParameterList/Param"):
            param_name = param.attrib.get("Name", "").strip()
            if "$(" in param_name:
                continue
            if param_name:
                param_names.append(param_name)
        controls.append(
            WavesControl(
                name=name,
                class_type=class_type,
                direction=direction,
                rect_l=l,
                rect_t=t,
                rect_w=w,
                rect_h=h,
                param_names=tuple(param_names),
            )
        )
    return controls


def parse_waves_plugin_bundle(bundle_path: Path) -> WavesPluginCatalog | None:
    contents = bundle_path / "Contents"
    info_plist = contents / "Info.plist"
    param_xml = contents / "Resources" / "ParamXML" / "1000.xml"
    gui_xml = contents / "Resources" / "GUIXML" / "1000.xml"

    if not info_plist.exists():
        return None

    plist_data: dict[str, Any] = {}
    try:
        plist_data = plistlib.loads(info_plist.read_bytes())
    except Exception:
        plist_text = info_plist.read_text(encoding="utf-8", errors="ignore")
        for key in ("CFBundleName", "CFBundleExecutable", "CFBundleShortVersionString"):
            match = re.search(rf"<key>{key}</key>\s*<string>([^<]+)</string>", plist_text)
            if match:
                plist_data[key] = match.group(1).strip()

    bundle_stem = bundle_path.stem
    executable_name = str(plist_data.get("CFBundleExecutable") or bundle_stem).strip() or bundle_stem
    plugin_name = str(plist_data.get("CFBundleName") or executable_name).strip() or executable_name
    plugin_version = str(plist_data.get("CFBundleShortVersionString") or "").strip()

    parameters = tuple(_parse_param_xml(param_xml).values())
    controls = tuple(_parse_gui_xml(gui_xml))
    return WavesPluginCatalog(
        plugin_name=plugin_name,
        plugin_version=plugin_version,
        bundle_path=str(bundle_path),
        bundle_stem=bundle_stem,
        executable_name=executable_name,
        parameters=parameters,
        controls=controls,
    )


def scan_waves_plugins(root: Path = Path("/Applications/Waves/Plug-Ins V16")) -> list[WavesPluginCatalog]:
    if not root.exists():
        return []
    bundles = sorted(path for path in root.glob("*.bundle") if path.is_dir())
    plugins: list[WavesPluginCatalog] = []
    for bundle in bundles:
        try:
            item = parse_waves_plugin_bundle(bundle)
            if item is not None:
                plugins.append(item)
        except Exception:
            # Never fail full scan for one problematic plugin.
            continue
    return plugins


def catalog_summary(catalog: list[WavesPluginCatalog]) -> dict[str, Any]:
    total_controls = sum(len(plugin.controls) for plugin in catalog)
    total_params = sum(len(plugin.parameters) for plugin in catalog)
    return {
        "plugin_count": len(catalog),
        "total_controls": total_controls,
        "total_parameters": total_params,
    }


def write_catalog_json(catalog: list[WavesPluginCatalog], output_path: Path) -> Path:
    payload = {
        "summary": catalog_summary(catalog),
        "plugins": [plugin.to_dict() for plugin in catalog],
    }
    safe_output_path = assert_safe_output_path(output_path)
    safe_output_path.parent.mkdir(parents=True, exist_ok=True)
    safe_output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return safe_output_path
