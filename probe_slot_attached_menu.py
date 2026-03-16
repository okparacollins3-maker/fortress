from __future__ import annotations

import json
import time

from src.logic.bridge import LOGIC_APP, run_jxa


SCRIPT = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.25);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{status: 'no_process'}});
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
    JSON.stringify({{status: 'no_window'}});
  }} else {{
    const all = targetWindow.entireContents();
    const slots = [];
    for (const el of all) {{
      try {{
        if (String(el.role()) === 'AXButton' && String(el.description()) === 'audio plug-in') {{
          let pos = [0, 0];
          try {{ pos = el.position(); }} catch (e) {{}}
          slots.push({{
            ref: el,
            x: Number(pos[0]),
            y: Number(pos[1]),
          }});
        }}
      }} catch (e) {{}}
    }}
    if (slots.length === 0) {{
      JSON.stringify({{status: 'no_slot'}});
    }} else {{
      slots.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
      const slot = slots[0].ref;
      const slotPos = [slots[0].x, slots[0].y];
      try {{ slot.actions.byName('AXPress').perform(); }} catch (e) {{}}
      delay(0.4);

      const menuItems = [];
      let menuCount = 0;
      try {{
        const menus = slot.menus();
        menuCount = menus.length;
        if (menus.length > 0) {{
          for (const item of menus[0].menuItems()) {{
            try {{
              menuItems.push({{
                title: String(item.title()),
                enabled: Boolean(item.enabled()),
              }});
            }} catch (e) {{}}
          }}
        }}
      }} catch (e) {{}}

      const processMenuItems = [];
      try {{
        for (const el of process.entireContents()) {{
          try {{
            if (String(el.role()) === 'AXMenuItem') {{
              processMenuItems.push(String(el.title()));
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}

      JSON.stringify({{
        status: 'ok',
        slot: slotPos,
        slot_menu_count: menuCount,
        slot_menu_items: menuItems.slice(0, 300),
        process_menu_item_count: processMenuItems.length,
        process_menu_items: processMenuItems.slice(0, 300),
      }});
    }}
  }}
}}
"""


def main() -> None:
    for attempt in range(1, 6):
        try:
            raw = run_jxa(SCRIPT, timeout=30)
            payload = json.loads(raw)
        except Exception as exc:
            print(f"attempt={attempt} error={exc}")
            time.sleep(0.25)
            continue
        print(json.dumps(payload, indent=2))
        if payload.get("status") != "no_window":
            break
        time.sleep(0.25)


if __name__ == "__main__":
    main()
