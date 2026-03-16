from __future__ import annotations

from pathlib import Path

from src.logic.waves_catalog import parse_waves_plugin_bundle


def test_parse_waves_bundle_prefers_executable_and_reads_metadata(tmp_path: Path) -> None:
    bundle = tmp_path / "H-Delay.bundle"
    contents = bundle / "Contents"
    resources = contents / "Resources"
    param_xml = resources / "ParamXML"
    gui_xml = resources / "GUIXML"
    param_xml.mkdir(parents=True)
    gui_xml.mkdir(parents=True)

    (contents / "Info.plist").write_text(
        """
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
 "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>H-Delay 16.7.33</string>
  <key>CFBundleExecutable</key><string>H-Delay</string>
  <key>CFBundleShortVersionString</key><string>16.7.33</string>
</dict>
</plist>
""".strip(),
        encoding="utf-8",
    )

    (param_xml / "1000.xml").write_text(
        """
<ROOT>
  <Parameter Name="P_GAIN">
    <Label>Gain</Label>
    <Units>dB</Units>
    <Scale>
      <ScaleType>Linear</ScaleType>
      <Minimum>-24</Minimum>
      <Maximum>24</Maximum>
    </Scale>
  </Parameter>
</ROOT>
""".strip(),
        encoding="utf-8",
    )
    (gui_xml / "1000.xml").write_text(
        """
<ROOT>
  <Control_List>
    <cCONTROLLER Name="Gain">
      <Class Type="Slider" />
      <Direction>horizontal</Direction>
      <ControlRect l="10" t="20" w="120" h="18" />
      <ParameterList>
        <Param Name="P_GAIN" />
      </ParameterList>
    </cCONTROLLER>
  </Control_List>
</ROOT>
""".strip(),
        encoding="utf-8",
    )

    parsed = parse_waves_plugin_bundle(bundle)
    assert parsed is not None
    assert parsed.plugin_name == "H-Delay 16.7.33"
    assert parsed.executable_name == "H-Delay"
    assert parsed.plugin_version == "16.7.33"
    assert parsed.bundle_stem == "H-Delay"
    assert len(parsed.parameters) == 1
    assert len(parsed.controls) == 1
