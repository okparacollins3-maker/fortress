from __future__ import annotations

import os
from pathlib import Path


LIVE_LOGIC_TEST_FILES = {
    "test_insert_loader.py",
    "test_keyboard_control_now.py",
    "test_logic.py",
}


def _path_name(collection_path) -> str:
    if isinstance(collection_path, Path):
        return collection_path.name
    return getattr(collection_path, "basename", "") or Path(str(collection_path)).name


def pytest_ignore_collect(collection_path, config) -> bool:  # pragma: no cover - pytest hook
    del config
    if os.environ.get("FORTRESS_LIVE_LOGIC_TEST") == "1":
        return False
    return _path_name(collection_path) in LIVE_LOGIC_TEST_FILES
