from __future__ import annotations

from src.logic.bridge import run_jxa


SCRIPT = r"""
try {
  const logic = Application('Logic Pro');
  logic.activate();
  delay(0.2);
  const se = Application('System Events');
  const matches = se.applicationProcesses.whose({bundleIdentifier: 'com.apple.logic10'});
  const process = matches.length > 0 ? matches[0] : null;
  if (!process || !process.exists()) {
    JSON.stringify({status: 'no_process'});
  } else {
    process.frontmost = true;
    let targetWindow = null;
    for (const win of process.windows()) {
      try {
        if (String(win.name()).includes(' - Tracks')) {
          targetWindow = win;
          break;
        }
      } catch (e) {}
    }
    if (!targetWindow) {
      const windows = process.windows();
      if (windows.length > 0) {
        targetWindow = windows[0];
      }
    }
    if (!targetWindow) {
      JSON.stringify({status: 'no_window'});
    } else {
      const all = targetWindow.entireContents();
      const slots = [];
      for (const el of all) {
        try {
          if (String(el.role()) === 'AXButton' && String(el.description()) === 'audio plug-in') {
            let pos = [0, 0];
            try { pos = el.position(); } catch (e) {}
            slots.push({ref: el, x: Number(pos[0]), y: Number(pos[1])});
          }
        } catch (e) {}
      }
      slots.sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
      if (slots.length === 0) {
        JSON.stringify({status: 'no_slot'});
      } else {
        const slot = slots[0].ref;
        try {
          const actions = slot.actions();
          if (actions.length > 1) {
            actions[1].perform();
          } else {
            slot.actions.byName('AXPress').perform();
          }
        } catch (e) {
          try { slot.actions.byName('AXPress').perform(); } catch (e2) {}
        }
        delay(0.25);

        function findMenuItem(title) {
          for (const el of process.entireContents()) {
            try {
              if (String(el.role()) === 'AXMenuItem' && String(el.title()) === title) {
                return el;
              }
            } catch (e) {}
          }
          return null;
        }

        const audioUnits = findMenuItem('Audio Units');
        if (!audioUnits) {
          JSON.stringify({status: 'missing_audio_units'});
        } else {
          try { audioUnits.actions.byName('AXPress').perform(); } catch (e) {}
          delay(0.2);
          const waves = findMenuItem('Waves');
          if (!waves) {
            JSON.stringify({status: 'missing_waves'});
          } else {
            try { waves.actions.byName('AXPress').perform(); } catch (e) {}
            delay(0.2);
            const target = findMenuItem('Abbey Road Chambers (s)');
            if (!target) {
              JSON.stringify({status: 'missing_target'});
            } else {
              try { target.actions.byName('AXPress').perform(); } catch (e) {}
              delay(0.8);
              const titles = [];
              for (const win of process.windows()) {
                try { titles.push(String(win.name())); } catch (e) {}
              }
              JSON.stringify({status: 'pressed_target', windows: titles});
            }
          }
        }
      }
    }
  }
} catch (e) {
  JSON.stringify({status: 'exception', message: String(e)});
}
"""


def main() -> None:
    print(run_jxa(SCRIPT, timeout=90))


if __name__ == "__main__":
    main()
