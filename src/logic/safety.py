from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOWNLOADS_FILES_ROOT = Path("~/Downloads/files").expanduser()

PROTECTED_WAVES_ROOTS = [
    Path("/Applications/Waves"),
    Path("/Library/Audio/Plug-Ins"),
    Path("/Library/Application Support/Waves Audio"),
    Path("~/Library/Application Support/Waves Audio").expanduser(),
    Path("/Library/Preferences/Waves Audio"),
    Path("~/Library/Preferences/Waves Audio").expanduser(),
    Path("~/Music/Audio Music Apps/Plug-In Settings/Waves").expanduser(),
]

PROTECTED_WAVES_PARAMETER_TOKENS = {
    "activate",
    "authorize",
    "authorise",
    "clear",
    "deactivate",
    "delete",
    "erase",
    "export",
    "factory",
    "import",
    "license",
    "load",
    "overwrite",
    "preset",
    "remove",
    "reset",
    "restore",
    "save",
}


def _resolve(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        _resolve(path).relative_to(_resolve(root))
        return True
    except ValueError:
        return False


def _temporary_roots() -> list[Path]:
    roots = [Path('/tmp'), Path('/private/tmp'), Path(tempfile.gettempdir())]
    tmpdir = os.environ.get('TMPDIR')
    if tmpdir:
        roots.append(Path(tmpdir))
    deduped: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        resolved = str(_resolve(root))
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(root)
    return deduped


def assert_safe_output_path(path: Path, *, extra_allowed_roots: list[Path] | None = None) -> Path:
    resolved = _resolve(path)
    allowed_roots = [PROJECT_ROOT, DOWNLOADS_FILES_ROOT, *_temporary_roots()]
    if extra_allowed_roots:
        allowed_roots.extend(extra_allowed_roots)

    for protected_root in PROTECTED_WAVES_ROOTS:
        if _is_relative_to(resolved, protected_root):
            raise RuntimeError(f"Refusing to write inside protected Waves path: {resolved}")

    if not any(_is_relative_to(resolved, root) for root in allowed_roots):
        raise RuntimeError(f"Refusing to write outside allowed work roots: {resolved}")

    return resolved


def waves_safe_mode_enabled() -> bool:
    return os.environ.get('FORTRESS_WAVES_SAFE_MODE', '1') != '0'


def waves_macro_control_enabled() -> bool:
    return os.environ.get('FORTRESS_WAVES_ALLOW_MACROS', '0') == '1'


def protected_waves_parameter(name: str) -> bool:
    tokens = [token for token in re.split(r'[^a-z0-9]+', name.strip().lower()) if token]
    return any(token in PROTECTED_WAVES_PARAMETER_TOKENS for token in tokens)
