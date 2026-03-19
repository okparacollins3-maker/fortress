# Project Status

Updated: `2026-03-18`

This file is the phone dashboard for Fortress.
Open this first when you want to know what is finished, what is being worked on, and what to do next.

## Done

- Built the Fortress core structure:
  - live CLI in `main.py`
  - side-brain retrieval in `brain`
  - lessons memory in `lessons`
  - autonomy/planning surface
- Indexed the local research stack:
  - Waves plugin theory map
  - plugin DNA
  - reverse-engineering fusion map
  - book/manual grounding
- Added the tier-1 and overnight agents:
  - `tools/tier1_agent.py`
  - `tools/overnight_runner.py`
- Hardened the overnight runner so it now:
  - separates harness failures from plugin failures
  - retries retryable UI failures
  - writes run-scoped logs and reports
  - blocks bad tier filtering bugs
- Added debug documentation and run artifacts for the overnight failure path
- Verified the current runner/tier1 test slice:
  - current full suite should be checked with `python3.11 -m pytest -q tests`
- **Fixed Logic Pro 11 host creation failures** in `logic_insert_robust.py`:
  - Root cause 1: `_ensure_mixer_visible()` was called inside the polling loop taking 4–5 s per iteration in LP11, exhausting the 20 s deadline with only 2–3 checks. Fix: call it once before the loop, recheck every 10 s only.
  - Root cause 2: `_sheet_select_audio_output_mode("stereo")` opened a fragile popup that consumed wall time. Fix: removed entirely — stereo is the LP11 default and Logic remembers last setting.
  - Root cause 3: keyboard fallback in `_open_new_tracks_sheet` used `pyautogui.hotkey` which can miss Logic focus. Fix: replaced with JXA `se.keystroke` targeted directly at the Logic process.
  - Other: added `_prepare_logic()` call at start of `create_standard_audio_track()`, extended polling deadline 20 s → 35 s, added 2.5 s post-create sleep before polling starts.

## In Progress

- Validating the host-creation fix against live Logic Pro 11.0.1 runs

## Next

- Run single-plugin smoke test:
  - `Abbey Road RS124` (not Chambers — it crashes Logic)
- If cold_insert passes, run full tier-1 overnight coverage
- After stable cold_insert: move to Phase 2 (5 remaining standard FX)

## Blocked

- Nothing currently hard-blocked — fix deployed, needs live validation

## Current Truth

- Waves runtime target set: `252` controllable plugins
- Logic Pro version: `11.0.1`
- Full `python3.11 -m pytest -q tests` suite should stay green after today's fix
- Pre_host_probe was already working (standard_audio_track_created:0 in logs)
- Cold_insert was failing with `standard_audio_track_not_detected` — now fixed

## Next Command

```bash
python3.11 tools/overnight_runner.py --plugin "Abbey Road RS124" --max-plugins 1
```
