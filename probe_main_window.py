from __future__ import annotations

import json

from src.logic.bridge import LOGIC_APP, run_jxa


def main() -> None:
    script = f"""
const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ok:false, reason:'no_process', hits:[]}});
}} else {{
  const windows = process.windows();
  let target = null;
  for (const win of windows) {{
    try {{
      if (String(win.name()).includes(' - Tracks')) {{
        target = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!target && windows.length > 0) {{
    target = windows[0];
  }}
  if (!target) {{
    JSON.stringify({{ok:false, reason:'no_window', hits:[]}});
  }} else {{
    const all = target.entireContents();
    const hits = [];
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
        const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
        const value = (() => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }})();
        const blob = `${{role}} | ${{title}} | ${{desc}} | ${{value}}`.toLowerCase();
        if (
          blob.includes('audio plug-in') ||
          blob.includes('open') ||
          blob.includes('delay') ||
          blob.includes('waves') ||
          blob.includes('insert') ||
          blob.includes('h-delay')
        ) {{
          hits.push({{role, title, desc, value}});
        }}
      }} catch (e) {{}}
    }}
    JSON.stringify({{ok:true, reason:'', hits:hits}});
  }}
}}
"""
    payload = json.loads(run_jxa(script, timeout=40))
    print(f"ok={payload.get('ok')} reason={payload.get('reason')}")
    for item in payload.get("hits", []):
        print(item)


if __name__ == "__main__":
    main()
