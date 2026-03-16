from __future__ import annotations

import json

from src.logic.bridge import LOGIC_APP, run_jxa


def main() -> None:
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.2);
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ui_process_available:false, elements:[]}});
}} else {{
  process.frontmost = true;
  const windows = process.windows();
  if (windows.length === 0) {{
    JSON.stringify({{ui_process_available:true, elements:[]}});
  }} else {{
    const all = windows[0].entireContents();
    const elements = [];
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
        const description = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
        const item = {{
          role: role,
          title: title,
          description: description
        }};
        if (role === 'AXLayoutItem' && description.startsWith('Track ')) {{
          let position = [0, 0];
          let size = [0, 0];
          let selected = false;
          try {{ position = el.position(); }} catch (e) {{}}
          try {{ size = el.size(); }} catch (e) {{}}
          try {{ selected = Boolean(el.selected()); }} catch (e) {{}}
          item.position = position;
          item.size = size;
          item.selected = selected;
        }}
        elements.push(item);
      }} catch (e) {{}}
    }}
    JSON.stringify({{ui_process_available:true, elements:elements}});
  }}
}}
"""
    raw = run_jxa(script, timeout=40)
    payload = json.loads(raw)
    elements = payload.get("elements", [])
    print(f"logic_app={LOGIC_APP}")
    print(f"ui_process_available={payload.get('ui_process_available')}")
    print(f"elements={len(elements)}")
    print("play_matches", sum(1 for e in elements if e.get("role") == "AXCheckBox" and e.get("title") == "Play"))
    print("stop_matches", sum(1 for e in elements if e.get("role") == "AXButton" and e.get("title") == "Stop"))
    print(
        "tempo_matches",
        sum(1 for e in elements if e.get("role") == "AXSlider" and e.get("description") == "Tempo"),
    )
    print(
        "playhead_matches",
        sum(
            1
            for e in elements
            if e.get("role") == "AXValueIndicator" and e.get("description") == "Playhead thumb"
        ),
    )
    tracks = [
        e
        for e in elements
        if e.get("role") == "AXLayoutItem"
        and str(e.get("description", "")).startswith("Track ")
    ]
    print(f"track_items={len(tracks)}")
    print("first_20")
    for item in elements[:20]:
        print(item)


if __name__ == "__main__":
    main()
