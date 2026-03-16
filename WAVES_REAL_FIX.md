# Waves Real Fix Plan

## Current Truth

- "Discoverable" means AU component/parameter metadata was found.
- It does **not** guarantee live Logic parameter control.
- On this setup, direct AU writes are mostly no-op and Logic UI auto-open is timing out in deep AX traversal.

## What Works Reliably Today

1. Discovery and cataloging of installed Waves plugins.
2. Parameter scanning through standalone AU host.
3. Honest reporting of blocked/unknown plugins.

## What Is Not Reliable Yet

1. Live plugin window auto-open for every Waves plugin.
2. Verified parameter mutation in live Logic instance for all plugins.
3. Universal fallback without per-plugin setup.

## Stability Strategy

1. Stop false-success reporting.
   - Use `waves_verified_control.py`.
   - In strict mode, success requires verification.
2. Keep diagnostics honest.
   - Use `waves_honest_diagnostic.py` after every stress run.
3. Use MIDI where available.
   - Configure mappings for high-value parameters/plugins first.
4. Keep UI automation as explicit fallback.
   - Do not claim verified control unless readback confirms change.

## Commands

```bash
cd ~/trap-machine/fortress

# 1) Honest state snapshot
python3 waves_honest_diagnostic.py

# 2) Strict verified write attempt (will fail closed if unverifiable)
python3 waves_verified_control.py \
  --plugin "H-Reverb" \
  --parameter "mix" \
  --value 50 \
  --pretty

# 3) Non-strict mode (for debugging only)
python3 waves_verified_control.py \
  --plugin "H-Reverb" \
  --parameter "mix" \
  --value 50 \
  --no-strict \
  --pretty
```

## Recommended Next Build Steps

1. Add per-plugin UI anchors (known window title + control selectors) for top 20 plugins.
2. Add readback adapters per method:
   - MIDI: read mapped parameter text/value from live plugin UI.
   - UI drag/type: re-read same control after action.
3. Add pass/fail matrix per plugin and parameter class (continuous, toggle, selector).
4. Promote only verified plugin-method pairs into production control map.
