from __future__ import annotations

import json

from src.logic.bridge import LOGIC_APP, run_jxa


def main() -> None:
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.25);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ok:false, reason:'no_process', titles:[]}});
}} else {{
  process.frontmost = true;
  const windows = process.windows();
  let targetWindow = null;
  for (const win of windows) {{
    try {{
      if (String(win.name()).includes(' - Tracks')) {{
        targetWindow = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!targetWindow && windows.length > 0) {{
    targetWindow = windows[0];
  }}
  if (!targetWindow) {{
    JSON.stringify({{ok:false, reason:'no_window', titles:[]}});
  }} else {{
    const all = targetWindow.entireContents();
    let slot = null;
    for (const el of all) {{
      try {{
        if (String(el.role()) === 'AXButton' && String(el.description()) === 'audio plug-in') {{
          slot = el;
          break;
        }}
      }} catch (e) {{}}
    }}
    if (!slot) {{
      JSON.stringify({{ok:false, reason:'no_slot', titles:[]}});
    }} else {{
      try {{ slot.actions.byName('AXPress').perform(); }} catch (e) {{}}
      delay(0.4);
      const titles = [];
      try {{
        const menus = process.menus();
        if (menus.length > 0) {{
          for (const item of menus[0].menuItems()) {{
            try {{ titles.push(String(item.title())); }} catch (e) {{}}
          }}
        }}
      }} catch (e) {{}}
      JSON.stringify({{ok:true, reason:'', titles:titles}});
    }}
  }}
}}
"""
    payload = json.loads(run_jxa(script, timeout=20))
    print(payload.get("ok"), payload.get("reason"))
    print("count", len(payload.get("titles", [])))
    for title in payload.get("titles", []):
        if title:
            print("-", title)


if __name__ == "__main__":
    main()
