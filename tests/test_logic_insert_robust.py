from logic_insert_robust import LogicInsertLoader, SlotHandle
from pathlib import Path


def test_navigate_to_plugin_retries_until_menu_root_appears(monkeypatch, tmp_path: Path) -> None:
    loader = LogicInsertLoader.__new__(LogicInsertLoader)
    rows_sequence = [
        [],
        [{"text": "Audio Units", "x": 10, "y": 20, "width": 100, "height": 10}],
        [{"text": "Audio Units", "x": 10, "y": 20, "width": 100, "height": 10}],
    ]
    ocr_calls = {"count": 0}

    class _TempDir:
        def __init__(self, path: Path) -> None:
            self.path = path

        def __enter__(self) -> str:
            return str(self.path)

        def __exit__(self, exc_type, exc, tb) -> bool:
            del exc_type, exc, tb
            return False

    class _PyAuto:
        @staticmethod
        def moveTo(*_args, **_kwargs):
            return None

        @staticmethod
        def click(*_args, **_kwargs):
            return None

    monkeypatch.setattr("logic_insert_robust.tempfile.TemporaryDirectory", lambda prefix="": _TempDir(tmp_path))
    monkeypatch.setattr("logic_insert_robust.pyautogui", _PyAuto())
    monkeypatch.setattr("logic_insert_robust.Image", None)
    monkeypatch.setattr("logic_insert_robust._capture_screen", lambda _path: None)
    monkeypatch.setattr("logic_insert_robust._screen_scale_for_image", lambda _path: (1.0, 1.0))
    monkeypatch.setattr("logic_insert_robust._preferred_plugin_display_names", lambda _name: ["CLA-76"])
    monkeypatch.setattr("logic_insert_robust._find_text_row", lambda rows, label: rows[0] if rows else None)
    monkeypatch.setattr("logic_insert_robust.time.sleep", lambda _seconds: None)
    monkeypatch.setattr(loader, "_debug_capture_state", lambda **_kwargs: {"ok": False})

    def fake_ocr(_path):
        index = min(ocr_calls["count"], len(rows_sequence) - 1)
        ocr_calls["count"] += 1
        return rows_sequence[index]

    monkeypatch.setattr("logic_insert_robust._ocr_rows", fake_ocr)

    result = loader._navigate_to_plugin("CLA-76", anchor_x=None, anchor_y=None, click_target=False)

    assert result["success"] is False
    assert result["error"] == "missing_vendor:Waves"
    assert ocr_calls["count"] >= 2


def test_find_insert_slot_element_with_wait_retries_out_of_range(monkeypatch) -> None:
    loader = LogicInsertLoader.__new__(LogicInsertLoader)
    calls = {"count": 0}

    def fake_find(_track_index: int, _slot: int):
        calls["count"] += 1
        if calls["count"] < 3:
            raise RuntimeError("slot_index_out_of_range:0")
        return SlotHandle(
            track_index=0,
            track_name="Audio 1",
            strip_layout_index=0,
            slot_index=0,
            state="empty",
            label="",
            press_x=100,
            press_y=200,
            row_y=200,
        )

    monkeypatch.setattr(loader, "_find_insert_slot_element", fake_find)
    monkeypatch.setattr(loader, "_prepare_logic", lambda: None)

    handle = loader._find_insert_slot_element_with_wait(0, 0, timeout_seconds=2.0)

    assert handle.slot_index == 0
    assert calls["count"] == 3


def test_find_insert_slot_element_with_wait_does_not_swallow_other_errors(monkeypatch) -> None:
    loader = LogicInsertLoader.__new__(LogicInsertLoader)

    monkeypatch.setattr(loader, "_find_insert_slot_element", lambda _track_index, _slot: (_ for _ in ()).throw(RuntimeError("no_mixer")))
    monkeypatch.setattr(loader, "_prepare_logic", lambda: None)

    try:
        loader._find_insert_slot_element_with_wait(0, 0, timeout_seconds=0.1)
    except RuntimeError as exc:
        assert str(exc) == "no_mixer"
    else:  # pragma: no cover - defensive
        raise AssertionError("Expected RuntimeError")
