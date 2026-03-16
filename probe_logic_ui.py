from __future__ import annotations

import json

from src.logic.bridge import LOGIC_APP, run_jxa


def main() -> None:
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.3);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ok:false, reason:'no_process'}});
}} else {{
  const wins = process.windows();
  if (wins.length === 0) {{
    JSON.stringify({{ok:false, reason:'no_window'}});
  }} else {{
    const win = wins[0];
    const all = win.entireContents();
    const sample = [];
    for (const el of all) {{
      try {{
        sample.push({{
          role: String(el.role()),
          subrole: (() => {{ try {{ return String(el.subrole()); }} catch (e) {{ return ''; }} }})(),
          title: (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})(),
          desc: (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})(),
          value: (() => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }})(),
        }});
      }} catch (e) {{}}
    }}
    JSON.stringify({{
      ok:true,
      window_name:String(win.name()),
      count:sample.length,
      sample:sample.slice(0, 400),
    }});
  }}
}}
"""
    payload = json.loads(run_jxa(script, timeout=60))
    print(f"ok={payload.get('ok')}")
    print(f"reason={payload.get('reason')}")
    print(f"window={payload.get('window_name')}")
    print(f"count={payload.get('count')}")
    for i, item in enumerate(payload.get("sample", []), start=1):
        print(
            f"{i:03d} role={item.get('role')} subrole={item.get('subrole')} "
            f"title={item.get('title')} desc={item.get('desc')} value={item.get('value')}"
        )


if __name__ == "__main__":
    main()
