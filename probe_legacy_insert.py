from __future__ import annotations

import json

from src.logic.bridge import LOGIC_APP, run_jxa


def main() -> None:
    script = f"""
try {{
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
          slots.push({{ref: el, x: Number(pos[0]), y: Number(pos[1])}});
        }}
      }} catch (e) {{}}
    }}
    slots.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
    if (slots.length === 0) {{
      JSON.stringify({{status: 'no_slot'}});
    }} else {{
      const slot = slots[0].ref;
      const slotPos = [slots[0].x, slots[0].y];
      let usedAction = 'AXPress';
      try {{
        const actions = slot.actions();
        if (actions.length > 1) {{
          usedAction = String(actions[1].name());
          actions[1].perform();
        }} else {{
          slot.actions.byName('AXPress').perform();
        }}
      }} catch (e) {{
        try {{
          slot.actions.byName('AXPress').perform();
        }} catch (e2) {{}}
      }}
      delay(0.35);

      let searchFound = false;
      let searchValue = '';
      try {{
        const refreshed = targetWindow.entireContents();
        for (const el of refreshed) {{
          try {{
            if (String(el.role()) === 'AXTextField' && String(el.description()) === 'FOCUS_SET_TEST') {{
              searchFound = true;
              try {{
                el.value = 'Abbey Road Chambers';
              }} catch (e) {{}}
              delay(0.1);
              try {{
                searchValue = String(el.value());
              }} catch (e) {{}}
              break;
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}

      try {{
        se.keyCode(36);
        delay(0.2);
        se.keyCode(36);
      }} catch (e) {{}}
      delay(0.8);

      const nearby = [];
      try {{
        const refreshed2 = targetWindow.entireContents();
        for (const el of refreshed2) {{
          try {{
            let pos = [0, 0];
            try {{ pos = el.position(); }} catch (e) {{}}
            const dy = Math.abs(Number(pos[1]) - Number(slotPos[1]));
            if (dy > 12) {{
              continue;
            }}
            const role = String(el.role());
            const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
            const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
            const value = (() => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }})();
            if (role === 'AXButton' || role === 'AXTextField' || role === 'AXStaticText') {{
              nearby.push({{role: role, title: title, desc: desc, value: value, x: Number(pos[0])}});
            }}
          }} catch (e) {{}}
        }}
      }} catch (e) {{}}

      const windowTitles = [];
      for (const win of process.windows()) {{
        try {{
          windowTitles.push(String(win.name()));
        }} catch (e) {{}}
      }}

      JSON.stringify({{
        status: 'ok',
        usedAction: usedAction,
        searchFound: searchFound,
        searchValue: searchValue,
        nearby: nearby.slice(0, 120),
        windows: windowTitles,
      }});
    }}
  }}
}}
}} catch (e) {{
  JSON.stringify({{status: 'exception', message: String(e)}});
}}
"""
    print(run_jxa(script, timeout=30))


if __name__ == '__main__':
    main()
