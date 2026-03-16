from __future__ import annotations

import json
from pathlib import Path

from src.logic.bridge import LOGIC_APP, run_jxa


def _snapshot(open_list: bool) -> dict:
    script = f"""
const logic = Application('{LOGIC_APP}');
logic.activate();
delay(0.25);

const se = Application('System Events');
const process = se.processes.byName('{LOGIC_APP}');
if (!process.exists()) {{
  JSON.stringify({{ok:false, reason:'no_process'}});
}} else {{
  process.frontmost = true;
  const windows = process.windows();
  let tracks = null;
  for (const win of windows) {{
    try {{
      if (String(win.name()).includes(' - Tracks')) {{
        tracks = win;
        break;
      }}
    }} catch (e) {{}}
  }}
  if (!tracks && windows.length > 0) {{
    tracks = windows[0];
  }}
  if (!tracks) {{
    JSON.stringify({{ok:false, reason:'no_window'}});
  }} else {{
    const all = tracks.entireContents();
    let audioSlot = null;
    let slotPos = [0, 0];
    let listButton = null;
    let openButton = null;
    let bestList = 999999;
    let bestOpen = 999999;
    for (const el of all) {{
      try {{
        const role = String(el.role());
        const desc = String(el.description());
        if (role === 'AXButton' && desc === 'audio plug-in' && !audioSlot) {{
          audioSlot = el;
          try {{ slotPos = el.position(); }} catch (e) {{}}
        }}
      }} catch (e) {{}}
    }}
    if (!audioSlot) {{
      JSON.stringify({{ok:false, reason:'no_audio_slot'}});
    }} else {{
      for (const el of all) {{
        try {{
          const role = String(el.role());
          const desc = String(el.description());
          let pos = [0, 0];
          try {{ pos = el.position(); }} catch (e) {{}}
          const dx = Math.abs(Number(pos[0]) - Number(slotPos[0]));
          const dy = Math.abs(Number(pos[1]) - Number(slotPos[1]));
          const score = dx + (dy * 3);
          if (role === 'AXButton' && desc === 'list' && score < bestList) {{
            bestList = score;
            listButton = el;
          }}
          if (role === 'AXButton' && desc === 'open' && score < bestOpen) {{
            bestOpen = score;
            openButton = el;
          }}
        }} catch (e) {{}}
      }}

      if ({str(open_list).lower()} && listButton) {{
        try {{
          listButton.actions.byName('AXPress').perform();
          delay(0.45);
        }} catch (e) {{}}
      }}

      const wins = [];
      for (const win of process.windows()) {{
        try {{
          let pos = [0, 0];
          let size = [0, 0];
          try {{ pos = win.position(); }} catch (e) {{}}
          try {{ size = win.size(); }} catch (e) {{}}
          wins.push({{
            name: String(win.name()),
            pos: [Number(pos[0]), Number(pos[1])],
            size: [Number(size[0]), Number(size[1])]
          }});
        }} catch (e) {{}}
      }}

      const interesting = [];
      const source = process.entireContents();
      for (const el of source) {{
        try {{
          const role = String(el.role());
          const title = (() => {{ try {{ return String(el.title()); }} catch (e) {{ return ''; }} }})();
          const desc = (() => {{ try {{ return String(el.description()); }} catch (e) {{ return ''; }} }})();
          const value = (() => {{ try {{ return String(el.value()); }} catch (e) {{ return ''; }} }})();
          const blob = `${{role}} | ${{title}} | ${{desc}} | ${{value}}`.toLowerCase();
          if (
            role === 'AXMenuItem' ||
            role === 'AXMenu' ||
            role === 'AXPopUpButton' ||
            role === 'AXMenuButton' ||
            role === 'AXTextField' ||
            role === 'AXSearchField' ||
            role === 'AXSheet' ||
            role === 'AXDialog' ||
            role === 'AXList' ||
            role === 'AXOutline' ||
            blob.includes('audio unit') ||
            blob.includes('waves') ||
            blob.includes('plugin') ||
            blob.includes('plug-in') ||
            blob.includes('abbey') ||
            blob.includes('search')
          ) {{
            let pos = [0, 0];
            let size = [0, 0];
            try {{ pos = el.position(); }} catch (e) {{}}
            try {{ size = el.size(); }} catch (e) {{}}
            interesting.push({{
              role: role,
              title: title,
              desc: desc,
              value: value,
              pos: [Number(pos[0]), Number(pos[1])],
              size: [Number(size[0]), Number(size[1])]
            }});
          }}
        }} catch (e) {{}}
      }}

      JSON.stringify({{
        ok:true,
        tracks_window: String(tracks.name()),
        windows: wins,
        list_button_found: Boolean(listButton),
        open_button_found: Boolean(openButton),
        interesting: interesting
      }});
    }}
  }}
}}
"""
    return json.loads(run_jxa(script, timeout=30))


def main() -> None:
    before = _snapshot(open_list=False)
    after = _snapshot(open_list=True)
    out = {
        "before": before,
        "after": after,
    }
    path = Path("runtime") / "waves" / "fx_menu_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"written={path.resolve()}")
    print(f"before_ok={before.get('ok')} after_ok={after.get('ok')}")
    print(f"before_windows={len(before.get('windows', []))} after_windows={len(after.get('windows', []))}")
    print(f"before_interesting={len(before.get('interesting', []))} after_interesting={len(after.get('interesting', []))}")


if __name__ == "__main__":
    main()
