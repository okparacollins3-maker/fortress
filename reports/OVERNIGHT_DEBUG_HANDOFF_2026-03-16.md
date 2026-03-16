# Fortress Overnight Runner Debug Handoff

Date: 2026-03-16

## Goal

Make the overnight/tier-1 agent reliably control Logic and Waves plugins in live GUI runs, with accurate failure attribution.

This is not a plugin research problem. It is currently a Logic UI automation reliability problem in the host creation + mixer/track restoration path.

## Current State

Recent code hardening is in place:

- Tier filtering is fixed in `/Users/dxxb/trap-machine/fortress/tools/overnight_runner.py`
- Harness failures are separated from plugin failures
- Retry logic exists for retryable harness failures
- Run-scoped logs/reports exist
- Shared Logic app identity is used in the overnight runner

Tests are green:

- `python3.11 -m pytest -q /Users/dxxb/trap-machine/fortress/tests/test_overnight_runner.py /Users/dxxb/trap-machine/fortress/tests/test_tier1_agent.py`
- Result: `21 passed`

But live Logic runs are still failing.

## Latest Failing Runs

### Run 1: plugin-level attempt reached `cold_insert`

Artifacts:

- `/Users/dxxb/trap-machine/fortress/reports/overnight_runs/overnight_20260316_091349.md`
- `/Users/dxxb/trap-machine/fortress/logs/overnight_runs/overnight_20260316_091349.jsonl`

Observed behavior:

- Attempted plugins:
  - `Abbey Road Chambers`
  - `Abbey Road RS124`
  - `Abbey Road Saturator`
- Every plugin failed at `cold_insert`
- All failures were classified as `harness`, not `plugin`
- After each `cold_insert` failure, the remaining steps were correctly skipped
- Logic recovery repeatedly succeeded after those failures

Key sequence repeated for all 3 plugins:

1. `standard_host_fallback`
2. error: `audio_track_create_failed:new_tracks_sheet_not_visible`
3. `step_retry` for `cold_insert`
4. final `cold_insert` failure: `no_mixer`

Important conclusion:

The first real breakage is not the plugin insert itself. It is failure to create or surface a standard audio host track:

- `new_tracks_sheet_not_visible`

Then the runner falls forward into a broken insert surface and ends up with:

- `no_mixer`

So `no_mixer` is downstream. The likely primary issue is track-window/main-window focus or menu routing before host creation.

### Run 2: preflight-level attempt failed before any plugin step

Artifacts:

- `/Users/dxxb/trap-machine/fortress/reports/overnight_runs/overnight_20260316_092959.md`
- `/Users/dxxb/trap-machine/fortress/logs/overnight_runs/overnight_20260316_092959.jsonl`

Observed behavior:

- Scope: `Abbey Road Chambers`
- `plugins_attempted=0`
- `stop_reason=preflight_failed`
- Recovery event:
  - crash `1`
  - recovery outcome `failed`

Important conclusion:

The newer preflight now blocks earlier, which is correct, but logging is still too thin here. We know recovery failed, but the log does not currently preserve the precise failed insert-surface detail from preflight.

## Strongest Evidence

The log history shows this exact pattern:

- `audio_track_create_failed:new_tracks_sheet_not_visible`
- then `no_mixer`
- then Logic recovery

That points to UI state restoration, not plugin-specific control or missing Waves data.

## Code Hotspots

### Shared Logic activation / UI helpers

File:

- `/Users/dxxb/trap-machine/fortress/logic_insert_plugin.py`

Relevant functions:

- `_activate_logic()` at line 36
- `_ensure_mixer_visible()` at line 113
- `_focus_tracks_window()` at line 143

Notes:

- `_activate_logic()` was updated to use shared app identity and bundle id
- `_focus_tracks_window()` was added to help the loader raise the Tracks window before creating hosts

### Robust host creation / insert loader

File:

- `/Users/dxxb/trap-machine/fortress/logic_insert_robust.py`

Relevant function:

- `_open_new_tracks_sheet()` at line 1512

Notes:

- This now tries to focus the Tracks window before clicking `Track -> New Tracks…`
- It also retries after reopening the main window
- Despite that, live runs still show `new_tracks_sheet_not_visible`

### Overnight runner

File:

- `/Users/dxxb/trap-machine/fortress/tools/overnight_runner.py`

Relevant functions:

- `insert_surface_health()` at line 830
- `prepare_host()` around lines 893-928
- `load_plugin()` at line 957
- `restore_plugin_context()` at line 1065
- `ensure_preflight()` at line 1401

Notes:

- `insert_surface_health()` now verifies more than “Logic is open”; it checks the insert surface
- `prepare_host()` now refuses to silently continue if host creation failed and the fallback surface is unusable
- `load_plugin()` now checks insert-surface health before loading
- `restore_plugin_context()` resets loader/host state before retry

## What Is Working

- Failure taxonomy is better: harness vs plugin is now honest
- The runner no longer blames plugins for obvious UI-state failures
- Retry logic is in place
- Run isolation is in place
- Tier filtering is in place

## What Is Still Broken

1. The Logic UI path for creating a standard audio track is not reliable

- `new_tracks_sheet_not_visible`

2. The insert surface is still not consistently restorable after host creation or recovery

- `no_mixer`

3. Preflight failure logging is not specific enough in the final failed preflight case

- recovery outcome `failed`
- but no preserved insert-surface reason in the run log

## Most Likely Root Cause

The current best theory is:

1. Logic is alive
2. Tracks window exists or can be created
3. But the UI focus is still not on the correct window/menu target when the loader tries `Track -> New Tracks…`
4. So host creation fails with `new_tracks_sheet_not_visible`
5. Then insert loading falls into a surface that still does not expose a valid mixer strip
6. That becomes `no_mixer`

This may be caused by one or more of:

- wrong frontmost window even though Logic is active
- menu bar commands targeting the wrong window state
- “Tracks” window not truly raised/focused in AX
- mixer window not restored after opening/closing windows
- sheet timing too optimistic

## Recommended Next Fixes

### 1. Instrument preflight and recovery with exact detail

Add logging around:

- `insert_surface_health()`
- `launch_logic()`
- `recover_logic()`
- `_open_new_tracks_sheet()`

Specifically log:

- current Logic window titles
- whether Tracks window exists
- whether Mixer window exists
- whether `Track -> New Tracks…` click returned true
- whether `_sheet_is_visible()` was ever true

Right now the latest preflight-failed run does not preserve enough detail.

### 2. Add a direct “can create standard track” probe before plugin work

Before `cold_insert`, run an explicit probe:

- focus Tracks window
- open `New Tracks…`
- verify sheet visibility
- close sheet

If that probe fails, stop immediately as a harness failure instead of attempting `cold_insert`.

### 3. Stop relying on fallback track 0 when host creation fails

The current code is better than before, but the safest path is:

- if standard audio host creation fails, do not continue into insert loading unless the fallback surface was explicitly verified as valid

That should stay strict.

### 4. Add stronger Tracks/Main window focus helpers

Potential missing primitive:

- explicit `_ensure_tracks_window_visible_and_main()`

This should:

- activate Logic
- list current windows
- raise Tracks window if present
- if absent, open main window
- verify a ` - Tracks` window exists
- only then continue

### 5. Reproduce with one plugin only

Do not use a 3-plugin batch until the host-creation path is stable.

Use:

```bash
cd /Users/dxxb/trap-machine/fortress
python3.11 tools/overnight_runner.py --plugin "Abbey Road Chambers" --max-plugins 1
```

If that still fails, the next debugging target is host creation, not plugin insertion.

## Recommended Debug Commands

### Show latest report

```bash
python3.11 tools/overnight_runner.py --status
```

### Single-plugin live probe

```bash
python3.11 tools/overnight_runner.py --plugin "Abbey Road Chambers" --max-plugins 1
```

### Dry-run sanity

```bash
python3.11 tools/overnight_runner.py --dry-run --plugin "Abbey Road Chambers" --max-plugins 1
```

## Important Guardrails

- Do not mark these as plugin failures yet
- Do not modify Waves plugins
- Do not trust the overnight harness for certification until standard audio host creation is stable
- Treat `new_tracks_sheet_not_visible` and `no_mixer` as Logic/UI harness failures

## Fast Summary

Fortress is failing before it reaches real plugin control.

Current failure chain:

- standard audio host creation fails
- then mixer/insert surface is missing
- then `cold_insert` fails with `no_mixer`

This is a Logic UI state machine problem, not a Waves plugin data problem.
