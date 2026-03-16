from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


class AUHostBackend:
    """
    Direct Audio Unit host backend for Waves plugins.

    This backend avoids Logic UI automation by instantiating AU components
    directly and reading/writing AU parameters.
    """

    def __init__(self, project_root: Path | None = None) -> None:
        if project_root is None:
            project_root = Path(__file__).resolve().parents[3]
        self.project_root = project_root
        self.source_path = self.project_root / "tools" / "au_waves_host.swift"
        self.binary_path = self.project_root / "runtime" / "bin" / "au_waves_host"

    def ensure_compiled(self) -> None:
        if not self.source_path.exists():
            raise RuntimeError(f"AU host source not found: {self.source_path}")

        needs_build = True
        if self.binary_path.exists():
            needs_build = self.binary_path.stat().st_mtime < self.source_path.stat().st_mtime

        if not needs_build:
            return

        self.binary_path.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                "swiftc",
                "-framework",
                "AVFoundation",
                "-framework",
                "AudioToolbox",
                "-o",
                str(self.binary_path),
                str(self.source_path),
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"Failed compiling AU host tool: {stderr}")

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
            raise RuntimeError(f"AU host returned empty output: {stderr}")

        payload: dict[str, Any] | None = None
        lines = [line.strip() for line in stdout.splitlines() if line.strip()]
        for line in reversed(lines):
            try:
                parsed = json.loads(line)
            except Exception:
                continue
            if isinstance(parsed, dict):
                payload = parsed
                break

        if payload is None:
            # Waves can print startup logs around JSON. Try raw decode from any '{'.
            decoder = json.JSONDecoder()
            for idx, ch in enumerate(stdout):
                if ch != "{":
                    continue
                try:
                    parsed, _end = decoder.raw_decode(stdout[idx:])
                except Exception:
                    continue
                if isinstance(parsed, dict):
                    payload = parsed
                    break

        if payload is None:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"Failed to parse AU host JSON output. stdout={stdout[-400:]} stderr={stderr[-200:]}")

        if not isinstance(payload, dict):
            raise RuntimeError("AU host output was not a JSON object")
        return payload

    def set_parameter(
        self,
        *,
        plugin_query: str,
        parameter_query: str,
        value: float,
        timeout: int = 45,
    ) -> dict[str, Any]:
        payload = self._run(
            [
                "set",
                "--plugin",
                plugin_query,
                "--parameter",
                parameter_query,
                "--value",
                str(float(value)),
            ],
            timeout=timeout,
        )
        return payload

    def scan(self, *, plugin_query: str, limit: int = 10_000, timeout: int = 45) -> dict[str, Any]:
        return self._run(
            [
                "scan",
                "--plugin",
                plugin_query,
                "--limit",
                str(int(limit)),
            ],
            timeout=timeout,
        )

    def list_components(self, *, contains: str | None = None, limit: int = 400) -> dict[str, Any]:
        args = ["list", "--limit", str(int(limit))]
        if contains:
            args.extend(["--contains", contains])
        return self._run(args, timeout=30)

    def probe(self, *, plugin_query: str, value: float = 50.0, timeout: int = 45) -> dict[str, Any]:
        return self._run(
            [
                "probe",
                "--plugin",
                plugin_query,
                "--value",
                str(float(value)),
            ],
            timeout=timeout,
        )
