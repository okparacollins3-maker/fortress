# Logic Insert Loader

`logic_insert_robust.py` is the AX-based insert loader for the current Logic session.

## What it fixes

- Stops guessing insert-slot coordinates from fixed window layouts.
- Reads the detached Logic mixer AX tree and targets the actual strip row controls.
- Opens insert menus from the exact slot that will be modified.
- Verifies the plugin was inserted by reading the slot label back from Logic.

## Current model

- Primary surface: the detached `Mixer` window.
- `track_index`: 0-based visible mixer strip index, excluding `Master` and `Stereo Out`.
- `slot`: 0-based audio-FX row inside that strip.
- The loader handles occupied rows (`open/list` controls) and empty rows (`audio plug-in` legacy action).

## Usage

Inspect visible strips and rows:

```bash
cd ~/trap-machine/fortress
python3.11 logic_insert_robust.py --inspect
python3.11 logic_insert_robust.py --inspect-hosts
```

Load a plugin:

```bash
python3.11 logic_insert_robust.py "H-Reverb" --track-index 2 --slot 3
python3.11 logic_insert_robust.py "WavesTune LT" --track-index 3 --slot 3
```

Create a surround-capable host strip, then load a surround plugin:

```bash
python3.11 logic_insert_robust.py --create-surround-track
python3.11 logic_insert_robust.py "Dorrough Surround 5.1" --track-index 9 --slot 0
```

Create or reuse a software instrument host and load a Waves instrument:

```bash
python3.11 load_instrument.py CODEX --track-index 10 --probe
python3.11 load_instrument.py CODEX --track-index 10
python3.11 load_instrument.py "Bass Fingers"
```

Skip reopening the plugin window:

```bash
python3.11 logic_insert_robust.py "CLA-76" --track-index 1 --slot 4 --no-open
```

## Live tests

Run the dedicated live harness:

```bash
python3.11 test_insert_loader.py
```

If you run `pytest`, the live tests are skipped unless explicitly enabled:

```bash
FORTRESS_LIVE_LOGIC_TEST=1 pytest test_insert_loader.py -q
```

## Notes

- The loader keeps Logic activation only around the slot press. Once the insert menu is open, submenu navigation stays hover-driven so Logic does not collapse the menu chain.
- For Waves, the current reliable path is:
  - open insert row
  - hover `Audio Units`
  - hover `Waves`
  - scroll inside the Waves submenu with small wheel steps
  - click the OCR-matched plugin row
- Standard FX verification is based on the slot label after insertion.
- Instrument verification is based on reopening the instrument editor and locating the plugin window contents.
- `waves_stress_runner.py` now prefers `logic_insert_robust.py` for auto-open and reopen, with fallback to the older helper when the robust path cannot complete.

## Known limits

- `track_index` is based on visible mixer strips, not the full hidden project track list.
- Surround host creation is supported for plugins like `Dorrough Surround 5.1`.
- Immersive/Spherix host creation is still an honest probe path. If the current Logic project does not expose Spherix in the Waves submenu, the loader reports that instead of faking success.
- Notification overlays can pollute OCR. If macOS notification banners are active, keep Focus mode on during long sweeps.
