from __future__ import annotations

import json

from src.logic.bridge import LOGIC_BUNDLE_ID, run_jxa


def main() -> None:
    script = f"""
const logic = Application('{LOGIC_BUNDLE_ID}');
logic.activate();
delay(0.25);

const se = Application('System Events');
const matchingProcesses = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
const process = matchingProcesses.length > 0 ? matchingProcesses[0] : null;
if (!process || !process.exists()) {{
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
    const out = [];
    const all = targetWindow.entireContents();
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
        const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
        if (role === 'AXButton' && (desc === 'audio plug-in' || desc === 'open' || desc === 'MIDI plug-in')) {{
          let pos = [0, 0];
          let size = [0, 0];
          let value = '';
          try {{ pos = el.position(); }} catch (e) {{}}
          try {{ size = el.size(); }} catch (e) {{}}
          try {{ value = String(el.value()); }} catch (e) {{}}
          out.push({{
            role: role,
            desc: desc,
            title: title,
            value: value,
            x: Number(pos[0]),
            y: Number(pos[1]),
            w: Number(size[0]),
            h: Number(size[1]),
          }});
        }}
      }} catch (e) {{}}
    }}
    JSON.stringify({{ok:true, reason:'', items:out}});
  }}
}}
"""
    payload = json.loads(run_jxa(script, timeout=40))
    print(f"ok={payload.get('ok')} reason={payload.get('reason')}")
    for item in payload.get("items", []):
        print(item)


if __name__ == "__main__":
    main()
