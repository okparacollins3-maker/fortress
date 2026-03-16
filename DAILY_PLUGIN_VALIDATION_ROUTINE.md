# Daily Plugin Validation Routine

Run the same 2-hour routine every day for the full `252` real Waves plugins.

## Fixed Routine

Time block:
- `7:00 PM - 9:00 PM`

Checklist:
- `7:00` Open Terminal and run `python3.11 daily_plugin_validation.py`
- `7:05` Script loads the next plugin in Logic automatically
- `7:10` Listen to the plugin on three test sources: vocal, drum, bass
- `7:30` Answer the same 8 questions in the terminal
- `7:50` Review the answers on screen
- `7:55` Script saves the session automatically
- `8:00` Progress bar updates automatically
- `8:00` Day complete

## Command

```bash
cd ~/trap-machine/fortress
python3.11 daily_plugin_validation.py
```

Status only:

```bash
python3.11 daily_plugin_validation.py --status
```

Run a specific plugin:

```bash
python3.11 daily_plugin_validation.py --plugin "API-550"
```

## What the Script Does

1. Picks the next pending plugin from the `252`-plugin plan.
2. Uses the correct host path:
   - `standard_fx`
   - `instrument`
   - `surround_or_multichannel`
   - `immersive`
3. Opens the plugin in Logic when the host path is available.
4. Prompts the same 8 questions every session.
5. Saves:
   - per-session JSON
   - append-only JSONL history
   - updated progress plan

## Output Files

- Plan: [daily_plugin_validation_plan.json](/Users/dxxb/trap-machine/fortress/research/daily_plugin_validation_plan.json)
- Tracker JSON: [daily_plugin_validation_tracker.json](/Users/dxxb/trap-machine/fortress/research/daily_plugin_validation_tracker.json)
- Tracker text: [daily_plugin_validation_tracker.md](/Users/dxxb/trap-machine/fortress/research/daily_plugin_validation_tracker.md)
- Session log: [daily_plugin_validation_sessions.jsonl](/Users/dxxb/trap-machine/fortress/research/daily_plugin_validation_sessions.jsonl)
- Session folder: [daily_plugin_validation_sessions](/Users/dxxb/trap-machine/fortress/research/daily_plugin_validation_sessions)
- Questions: [daily_plugin_validation_questions.json](/Users/dxxb/trap-machine/fortress/data/daily_plugin_validation_questions.json)

## Accuracy Boundary

- A completed daily session means the plugin has been listened to and reviewed in the fixed routine.
- It does **not** automatically mean the plugin is promoted into the trusted brain.
- Promotion into the trusted brain should still require a curated validated dossier when accuracy matters.
