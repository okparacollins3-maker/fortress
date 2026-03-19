# FORTRESS

Local trap-production assistant scaffold built from the tutorial pages.

## Quick Start

```bash
cd ~/trap-machine/fortress
python hello.py
python simple_parser.py
python test_parser.py
python main.py
```

`main.py` runs in live Logic mode by default.
To force offline mode:

```bash
FORTRESS_MODE=fake python main.py
```

## Logic Automation Check

Open Logic Pro X and create an empty project, then run:

```bash
python test_logic.py
python logic_capabilities.py
```

## Logic Pro X Automation Note

On this macOS/Logic build, Logic's scripting dictionary does not expose track classes, so
native JXA calls like `logic.make({new: "audio track"})` fail. The project now uses a UI
automation fallback (`Option+Command+N`, then `Enter`) for track creation.

If fallback commands fail, enable Accessibility for Terminal:
`System Settings > Privacy & Security > Accessibility`.

## New Control Subsystems

The project now includes four production-oriented control layers:

1. `src/logic/midi_engine.py`
- deterministic MIDI generation (`kick`, `snare`, `hihat`, `bass`, `trap`, `chords`)
- writes standard `.mid` files for import into Logic

2. `src/logic/plugin_control.py`
- plugin profile registry + parameter range validation
- pluggable backends (`macro`, `midi cc`, `ui automation`) with ordered fallback
- auto-loads `macros/plugin_map.json` when present

3. `src/logic/macro_fallback.py`
- macro DSL (`keystroke`, `key_code`, `delay`, `applescript`)
- JSON persistence and replay engine
- live macro folder: `macros/`

4. `src/logic/reliability.py`
- error-level aware retries
- persistent execution journal
- state recovery primitives

## Parser Intents Added

The parser now supports:

1. `create_midi_pattern`
2. `set_plugin_parameter`
3. `trigger_plugin_control`
4. `run_macro`

## Test Suite

Run the full stable suite:

```bash
python3.11 -m pytest -q tests
```

Current status: run `python3.11 -m pytest -q tests` for the latest count; the suite is expected to stay green as it grows.

Quick local hardening commands:

```bash
make ci
make smoke
python3.11 main.py --help
python3.11 autonomy.py status
python3.11 -m pytest -q tests
python3.11 tools/clean_env_smoke.py --skip-tests
```

`tools/clean_env_smoke.py` creates a temporary virtualenv, installs `requirements.txt`,
and runs a small smoke pass so environment drift shows up early.

## Plugin Macro Mapping

Bridge auto-configuration:

1. put macros in `macros/*.json`
2. define mappings in `macros/plugin_map.json`

Example:

```json
{
  "channel_eq": {
    "high_cut_hz": "set_eq_high_cut"
  }
}
```

## Waves Coverage Audit

These commands are read-only against Waves install directories:

```bash
python3.11 waves_inventory.py
python3.11 waves_control_audit.py
```

Outputs:

1. `runtime/waves/waves_catalog.json` (raw plugin/control metadata)
2. `runtime/waves/control_audit.json` (control-mode coverage summary)

## Waves Stress Runner

Run full control-path stress for Waves profiles:

```bash
python3.11 waves_stress_runner.py --track-index 1
```

Static pass covers all mapped Waves controls through validation + backend routing.
Live pass targets currently open plugin windows in Logic.

To attempt automated plugin insertion/open before live stress:

```bash
python3.11 waves_stress_runner.py --track-index 1 --auto-open
```

For faster live-only iteration:

```bash
python3.11 waves_stress_runner.py --skip-static --track-index 1 --auto-open --max-auto-open-attempts 10
```

If Logic window titles do not include plugin names, you can opt into a soft floating-window fallback:

```bash
python3.11 waves_stress_runner.py --skip-static --track-index 1 --auto-open --allow-window-fallback
```

Output:

`runtime/waves/stress_report_*.json`

## Side Brain

Fortress now has a local document pipeline for a "side brain" that can ingest books,
manuals, or notes and turn them into searchable chunks.

Preferred source formats:

1. text-readable PDF
2. Markdown (`.md`)
3. plain text (`.txt`)

Scanned PDFs are not supported unless you provide extracted text separately.

Ingest the default library folder:

```bash
python3.11 side_brain.py ingest
```

Ingest specific files or folders:

```bash
python3.11 side_brain.py ingest ~/notes/mix-book.txt ~/manuals
```

Query the index:

```bash
python3.11 side_brain.py query "parallel compression on vocals"
python3.11 side_brain.py query "slapback delay" --context
python3.11 side_brain.py context "slapback delay"
```

The same functionality is available through the main Fortress CLI without touching
the interactive Logic control loop:

```bash
python3.11 main.py brain ingest
python3.11 main.py brain query "compressor threshold meaning"
python3.11 main.py brain context "fabfilter pro q high shelf"
```

Stable `brain` command surface:

1. `brain ingest`
2. `brain query`
3. `brain context`
4. `brain status`

## Research Harvester

Fortress also includes a structural research supervisor for the Waves theory map:

```bash
python3.11 tools/research_harvester.py
python3.11 -m pytest -q tests/test_plugin_integrity.py
```

What it does:

1. reads the explicit map, manual semantic review, and manual text corpus
2. applies deterministic Owsinski/Gibson/Izhaki-style rule sets from `research/book_rule_sets.json`
3. writes `mixing_role`, `gibson_coordinate_map`, and `control_axis_hints` back into `data/waves_explicit_theory_map.json`
4. writes a supervisor report to `research/waves_research_harvest_report.json`

This is structural harvesting, not ear verification. It does not mark plugins as ear-validated.

## Reverse Engineering Map

Fortress can also fuse the Waves runtime scan, parameter scan, control map,
manual semantics, theory map, and imported books into one read-only dossier per
plugin:

```bash
python3.11 tools/build_waves_reverse_engineering_map.py
python3.11 -m pytest -q tests/test_waves_reverse_engineering.py
```

This writes:

1. `data/waves_reverse_engineering_map.json`
2. `research/waves_reverse_engineering_report.json`

The map is read-only analysis. It does not patch or modify installed Waves bundles.

## Logic Laws

Fortress can also compile mix-book guidance into structured planning laws. The
first lawbook is an Owsinski-style extraction of the arrangement elements:

`research/logic_laws/owsinski_six_elements.json`

The autonomy planner now loads these laws and exposes them in intent plans
through:

1. `arrangement_element`
2. `governing_laws`
3. `law_alignment_score`
4. `law_alignment_reasons`

That means a plan can show not just what Fortress picked, but which law it was
obeying when it picked it.

## Tier-1 Gate

Tier-1 plugins also have a strict no-excuses gate focused on the promise that
the most important tools are both controllable and properly backed by the books:

```bash
python3.11 tools/build_tier1_no_excuses_gate.py
python3.11 -m pytest -q tests/test_tier1_no_excuses_gate.py
```

This writes:

1. `reports/TIER1_NO_EXCUSES_GATE.json`
2. `reports/TIER1_NO_EXCUSES_GATE.md`

The gate currently checks:

1. research ready
2. book backed
3. manual trusted
4. inventory controllable
5. parameter scan success
6. control map match
7. live control passed

## Reference Books

You can import local reference books into the Fortress side-brain library:

```bash
python3.11 tools/import_reference_books.py
python3.11 main.py brain ingest
```

Current local import support is strongest for PDF and EPUB. MOBI is intentionally left
unsupported unless it can be converted cleanly.

## Team Lessons

Fortress can also keep structured lessons so the project learns from mistakes
instead of rediscovering them:

```bash
python3.11 main.py lessons add \
  --title "Phase before width" \
  --problem "Stereo widening made the center collapse in mono." \
  --cause "Width was pushed before phase and anchor checks." \
  --fix "Pull back width, fix phase, then re-open the sides." \
  --guardrail "Always check mono and phase before widening."

python3.11 main.py lessons query "mono phase width"
python3.11 main.py lessons status
```

Lessons are stored in:

`research/team_lessons.json`

Markdown exports are written to:

`research/side_brain/books/team_lessons/`

That means the lessons can also be pulled into the document brain with:

```bash
python3.11 main.py brain ingest
```

## Validation Sessions

Use the validation supervisor to turn the remaining plugin backlog into paced,
resumable ear-validation sessions:

```bash
python3.11 tools/validation_session.py plan
python3.11 tools/validation_session.py status
python3.11 tools/validation_session.py start
```

Defaults are accuracy-first:

1. max `3` plugins per session
2. max `1` complex host session item (`immersive` or `surround_or_multichannel`)
3. stop early after repeated blockers

Status lives in:

`runtime/side_brain/index.json`

Default source folder:

`research/side_brain/books/`

Only ingest books or manuals you own or have permission to process.
