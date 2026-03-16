# Project Status

Updated: `2026-03-16`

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
  - `21 passed`

## In Progress

- Making the live Logic automation path reliable enough for true overnight certification
- Fixing Logic UI host creation for standard FX runs
- Stabilizing the path:
  - create standard audio track
  - open `New Tracks…`
  - restore mixer/insert surface
  - then run `cold_insert`
- Improving preflight/recovery logging so failed live runs say exactly why they failed

## Next

- Fix the Logic UI state machine around:
  - `new_tracks_sheet_not_visible`
  - `no_mixer`
- Add stronger live diagnostics for:
  - current Logic windows
  - tracks window state
  - mixer window state
  - whether `Track -> New Tracks…` actually opened the sheet
- Re-test with one plugin only:
  - `Abbey Road Chambers`
- If that works, re-test:
  - `Abbey Road RS124`
  - `Abbey Road Saturator`
- Only after single-plugin success, rerun tier-1 overnight coverage

## Blocked

- Overnight live control is not trustworthy yet for certification
- Current blocker is not plugin research
- Current blocker is Logic GUI reliability in host creation and mixer restoration

## Current Truth

- Waves runtime target set: `252` controllable plugins
- Overnight failure classification is now honest:
  - latest 3-plugin live run: `3 harness failures`, `0 plugin failures`
- Latest single-plugin run failed in preflight before any plugin step
- Main debug handoff:
  - `reports/OVERNIGHT_DEBUG_HANDOFF_2026-03-16.md`

## Next Command

```bash
cd /Users/dxxb/trap-machine/fortress
python3.11 tools/overnight_runner.py --plugin "Abbey Road Chambers" --max-plugins 1
```
