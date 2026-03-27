"""
au_atmos_backend.py — Swift-backed AU host for AUSoundFieldPanner enumeration.

This backend wraps tools/au_atmos_host.swift (compiled to runtime/bin/au_atmos_host).
It handles:
  - scan: enumerate all parameters on AUSoundFieldPanner (aupn/ambi/appl)
  - info: list all Panner-type AUs installed on the system

NOTE on scope:
  The standalone Swift binary instantiates AUSoundFieldPanner OUTSIDE Logic's
  running audio engine, so parameter *writes* via this binary do NOT affect
  Logic's live session. Use au_atmos_backend for enumeration/discovery only.
  Live parameter control goes through the AX backend (atmos_control.py).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


class AUAtmosBackend:
    """AU host backend specifically for AUSoundFieldPanner discovery."""

    SOURCE_NAME = "au_atmos_host.swift"
    BINARY_NAME = "au_atmos_host"

    def __init__(self, project_root: Path | None = None) -> None:
        if project_root is None:
            project_root = self._find_project_root()
        self.project_root = project_root
        self.source_path = self.project_root / "tools" / self.SOURCE_NAME
        self.binary_path = self.project_root / "runtime" / "bin" / self.BINARY_NAME

    @staticmethod
    def _find_project_root() -> Path:
        """
        Walk upward from this file to find the Fortress project root.
        The root is identified by containing 'runtime/bin' or 'main.py'.
        Handles both normal layout and git worktree layout.
        """
        here = Path(__file__).resolve()
        # Walk up to 8 levels to handle deep worktree paths like
        # .claude/worktrees/nice-borg/src/logic/atmos/au_atmos_backend.py
        for ancestor in [here, *here.parents[:8]]:
            if (ancestor / "main.py").exists() or (ancestor / "runtime").exists():
                return ancestor
        # Fallback: 4 levels up (original behaviour)
        return here.parents[4]

    # ── Build management ──────────────────────────────────────────────────────

    def ensure_compiled(self) -> None:
        if not self.source_path.exists():
            raise RuntimeError(f"AU Atmos host source not found: {self.source_path}")

        needs_build = True
        if self.binary_path.exists():
            needs_build = self.binary_path.stat().st_mtime < self.source_path.stat().st_mtime

        if not needs_build:
            return

        self.binary_path.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                "swiftc",
                "-framework", "AVFoundation",
                "-framework", "AudioToolbox",
                "-o", str(self.binary_path),
                str(self.source_path),
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"Failed compiling au_atmos_host: {stderr}")

    def _run(self, args: list[str], timeout: int = 30) -> dict[str, Any]:
        self.ensure_compiled()
        result = subprocess.run(
            [str(self.binary_path), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        stdout = (result.stdout or "").strip()
        if not stdout:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"au_atmos_host returned empty output: {stderr}")

        # Parse JSON — binary may emit log lines before/after JSON
        payload: dict[str, Any] | None = None
        for line in reversed(stdout.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    payload = parsed
                    break
            except Exception:
                continue

        if payload is None:
            raise RuntimeError(
                f"Failed to parse au_atmos_host JSON. "
                f"stdout={stdout[-400:]} stderr={(result.stderr or '')[-200:]}"
            )
        return payload

    # ── Public API ────────────────────────────────────────────────────────────

    def info(self) -> dict[str, Any]:
        """List all Panner-type AUs installed on the system."""
        return self._run(["info"])

    def scan(self, limit: int = 200) -> dict[str, Any]:
        """
        Enumerate all parameters on AUSoundFieldPanner.

        Returns:
            {ok: bool, component: str, count: int, parameters: [...]}
            Each parameter: {id, identifier, name, value, min, max}
        """
        return self._run(["scan", "--limit", str(limit)])

    def get_param(self, param_id: int) -> dict[str, Any]:
        """Read a parameter value by ID (standalone instance — not Logic's live value)."""
        return self._run(["get", "--param-id", str(param_id)])

    def set_param(self, param_id: int, value: float) -> dict[str, Any]:
        """
        Set a parameter value (standalone instance only — does NOT affect Logic).
        Returns the result dict including a note explaining the limitation.
        """
        return self._run(["set", "--param-id", str(param_id), "--value", str(value)])

    def get_param_map(self) -> dict[str, dict]:
        """
        Return a dict of param_name → {id, name, min, max, default} for all params.
        Useful for building the param ID → name mapping at startup.
        """
        result = self.scan()
        if not result.get("ok"):
            return {}
        params = {}
        for p in result.get("parameters", []):
            key = p.get("identifier") or p.get("name", f"param_{p['id']}")
            params[key] = {
                "id":      p["id"],
                "name":    p.get("name", key),
                "min":     p.get("min", 0.0),
                "max":     p.get("max", 1.0),
                "default": p.get("default", p.get("value", 0.0)),
            }
        return params


# ── Module-level singleton ────────────────────────────────────────────────────
_backend: AUAtmosBackend | None = None


def get_backend() -> AUAtmosBackend:
    global _backend
    if _backend is None:
        _backend = AUAtmosBackend()
    return _backend


def scan_panner_params() -> dict[str, Any]:
    """Enumerate AUSoundFieldPanner parameters."""
    return get_backend().scan()


def compile_binary() -> bool:
    """Compile the Swift binary. Returns True on success."""
    try:
        get_backend().ensure_compiled()
        return True
    except RuntimeError as e:
        print(f"Compile error: {e}")
        return False


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="AUSoundFieldPanner AU backend")
    parser.add_argument("--compile", action="store_true", help="Compile the Swift binary")
    parser.add_argument("--info",    action="store_true", help="List panner-type AUs")
    parser.add_argument("--scan",    action="store_true", help="Enumerate panner params")
    parser.add_argument("--map",     action="store_true", help="Print param name → ID map")
    args = parser.parse_args()

    backend = AUAtmosBackend()

    if args.compile:
        print("Compiling au_atmos_host...")
        backend.ensure_compiled()
        print(f"Compiled → {backend.binary_path}")
        sys.exit(0)

    if args.info:
        result = backend.info()
        print(json.dumps(result, indent=2))
        sys.exit(0)

    if args.scan:
        result = backend.scan()
        print(json.dumps(result, indent=2))
        sys.exit(0)

    if args.map:
        pmap = backend.get_param_map()
        print(f"\nAUSoundFieldPanner parameter map ({len(pmap)} params):\n")
        for key, info in pmap.items():
            print(f"  [{info['id']:3d}]  {key:<35} [{info['min']:.2f} – {info['max']:.2f}]  default={info['default']:.3f}")
        sys.exit(0)

    parser.print_help()
