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
  JSON.stringify({{ok:false, reason:'no_process', items:[]}});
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
    JSON.stringify({{ok:false, reason:'no_window', items:[]}});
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
      JSON.stringify({{ok:false, reason:'no_slot', items:[]}});
    }} else {{
      try {{ slot.actions.byName('AXPress').perform(); }} catch (e) {{}}
      delay(0.4);

      const menuItems = [];
      const menus = process.menus();
      if (menus.length > 0) {{
        const menu = menus[0];
        for (const menuItem of menu.menuItems()) {{
          try {{
            menuItems.push({{
              title: String(menuItem.title()),
              enabled: Boolean(menuItem.enabled())
            }});
          }} catch (e) {{}}
        }}
      }}
      JSON.stringify({{ok:true, reason:'', count:menuItems.length, items:menuItems.slice(0,400)}});
    }}
  }}
}}
"""
    payload = json.loads(run_jxa(script, timeout=45))
    print(f"ok={payload.get('ok')} reason={payload.get('reason')} count={payload.get('count')}")
    for item in payload.get("items", []):
        title = item.get("title", "")
        if title:
            print(title)


if __name__ == "__main__":
    main()
