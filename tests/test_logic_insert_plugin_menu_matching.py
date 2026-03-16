from __future__ import annotations

from logic_insert_plugin import _find_best_plugin_row


def _row(text: str, y: float) -> dict[str, object]:
    return {"text": text, "x": 400.0, "y": y, "width": 180.0, "height": 18.0}


def test_unsuffixed_plugin_name_prefers_direct_component_row_over_converter_variant() -> None:
    rows = [
        _row("Abbey Road Chambers (m->s)", 40.0),
        _row("Abbey Road Chambers (m)", 60.0),
    ]

    target = _find_best_plugin_row(rows, ["Abbey Road Chambers"], min_x=0.0)

    assert target is not None
    assert target["text"] == "Abbey Road Chambers (m)"


def test_explicit_stereo_target_prefers_stereo_component() -> None:
    rows = [
        _row("Abbey Road RS124 (m)", 40.0),
        _row("Abbey Road RS124 (s)", 60.0),
    ]

    target = _find_best_plugin_row(rows, ["Abbey Road RS124 (s)", "Abbey Road RS124"], min_x=0.0)

    assert target is not None
    assert target["text"] == "Abbey Road RS124 (s)"
