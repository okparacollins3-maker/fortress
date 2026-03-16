from __future__ import annotations

import os


if "PYTEST_CURRENT_TEST" in os.environ and os.environ.get("FORTRESS_LIVE_LOGIC_TEST") != "1":
    import pytest

    pytest.skip("live Logic test skipped; set FORTRESS_LIVE_LOGIC_TEST=1 to enable", allow_module_level=True)


from logic_insert_robust import LogicInsertLoader


def _find_empty_slots(loader: LogicInsertLoader, count: int) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for track in loader.inspect_tracks():
        for slot_index, row in enumerate(track.get("rows", [])):
            if row.get("state") != "empty":
                continue
            found.append((int(track["track_index"]), slot_index))
            if len(found) >= count:
                return found
    raise RuntimeError(f"not_enough_empty_slots:{count}")


def test_load_h_reverb() -> None:
    loader = LogicInsertLoader()
    track_index, slot = _find_empty_slots(loader, 1)[0]
    result = loader.load_plugin("H-Reverb", slot=slot, track_index=track_index)
    assert result["success"] is True, result
    print(f"OK H-Reverb loaded on track {track_index} slot {slot}")


def test_load_waves_tune_lt() -> None:
    loader = LogicInsertLoader()
    track_index, slot = _find_empty_slots(loader, 1)[0]
    result = loader.load_plugin("WavesTune LT", slot=slot, track_index=track_index)
    assert result["success"] is True, result
    print(f"OK WavesTune LT loaded on track {track_index} slot {slot}")


def test_multiple_slots() -> None:
    loader = LogicInsertLoader()
    slots = _find_empty_slots(loader, 3)
    plugins = ["CLA-76", "SSL EV2 Channel", "H-Delay"]
    for (track_index, slot), plugin in zip(slots, plugins):
        result = loader.load_plugin(plugin, slot=slot, track_index=track_index)
        assert result["success"] is True, result
        print(f"OK {plugin} loaded on track {track_index} slot {slot}")


if __name__ == "__main__":
    test_load_h_reverb()
    test_load_waves_tune_lt()
    test_multiple_slots()
    print("\nALL LIVE INSERT LOADER TESTS PASSED")
