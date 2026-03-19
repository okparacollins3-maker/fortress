#!/usr/bin/env python3.11
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import signal
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.brain.lessons import LessonsLedger
from src.logic.bridge import LOGIC_APP, LOGIC_APP_PATH, LOGIC_BUNDLE_ID

REPORTS = ROOT / "reports"
LOGS = ROOT / "logs"
DATA = ROOT / "data"
RUNTIME = ROOT / "runtime" / "waves"
RESEARCH = ROOT / "research"

EXPLICIT_PATH = DATA / "waves_explicit_theory_map.json"
CONTROL_MAP_PATH = DATA / "waves_control_map.json"
PARAMETERS_PATH = DATA / "waves_parameters.json"
DNA_PATH = DATA / "waves_plugin_dna.json"
TRUSTED_PATH = DATA / "waves_manual_brain_trusted.json"
STATUS_PATH = RUNTIME / "waves_all_plugins_status.json"
PROGRESS_PATH = RUNTIME / "standard_fx_exhaustive.progress.jsonl"
REPORT_JSON_PATH = REPORTS / "overnight_report.json"
REPORT_MD_PATH = REPORTS / "overnight_report.md"
LOG_JSONL_PATH = LOGS / "overnight_run.jsonl"
RUN_REPORTS_DIR = REPORTS / "overnight_runs"
RUN_LOGS_DIR = LOGS / "overnight_runs"
LOCK_PATH = LOGS / "overnight_runner.lock"

MAX_LOGIC_CRASHES = 8
CRASH_RECOVERY_SLEEP = 30.0
INTER_PLUGIN_SLEEP = 1.5
INTER_STEP_SLEEP = 0.4
PARAMETER_SWEEP_COOLDOWN = 0.2
SUBPROCESS_TIMEOUT = 45.0
CIRCUIT_BREAKER_WINDOW = 10
CIRCUIT_BREAKER_THRESHOLD = 0.75
CIRCUIT_BREAKER_PAUSE = 15.0
BOUNDARY_VALUES = [-1, 0, 1, 50, 100, 101, 127, 32767]
RAPID_FIRE_COUNT = 20
RAPID_FIRE_INTERVAL = 0.05
REOPEN_COUNT = 3
BYPASS_TOGGLE_COUNT = 10
CHECKPOINT_INTERVAL = 10
PERIODIC_RESTART_INTERVAL = 12  # Restart Logic every N plugins to prevent track accumulation
HEALTH_POLL_INTERVAL = 2.0
HEALTH_POLL_LIMIT_SECONDS = 300.0
MAX_STEP_RETRIES = 2

HARNESS_FAILURE_PATTERNS = (
    "no_mixer",
    "menu_not_open",
    "window_not_detected",
    "slot_index_out_of_range",
    "screencapture",
    "logic_process_missing",
    "logic_window_missing",
    "tracks_window_error",
    "audio_track_create_failed",
    "insert_failed",
    "instrument_window_not_detected",
)

RETRYABLE_HARNESS_PATTERNS = (
    "no_mixer",
    "menu_not_open",
    "window_not_detected",
    "slot_index_out_of_range",
    "screencapture",
    "logic_process_missing",
    "logic_window_missing",
    "tracks_window_error",
    "audio_track_create_failed",
)

CERTIFIABLE_BLOCKED_TOKENS = (
    "meter",
    "vu",
    "clip",
    "display",
    "label",
    "graph",
    "preset",
    "load",
    "save",
    "import",
    "export",
    "bypass",
    "patch",
    "indicator",
)

BLOCKED_PLUGIN_NAMES = {
    "Clarix LB",
    "Dugan Speech",
    "Feedback Hunter",
    "Primary Source Expander",
    "WaveShell1-VST3 16.7",
    "WaveShell1-VST3-ARA 16.7",
    "Waves StudioRack for OBS",
    # Crashes Logic Pro on cold_insert (Logic-native reverb room, incompatible insert path)
    "Abbey Road Chambers",
}

TIER_ORDER = {
    "tier_1_critical": 0,
    "tier_2_important": 1,
    "tier_3_complete": 2,
}

DEFAULT_STEPS = (
    "cold_insert",
    "window_open",
    "parameter_sweep",
    "rapid_fire",
    "boundary_probe",
    "reopen_stress",
    "bypass_toggle",
    "slot_change",
    "multi_instance",
    "remove_reinsert",
    "logic_health",
)

_INTERRUPTED = False


class C:
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    AMBER = "\033[93m"
    RED = "\033[91m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


@dataclass(frozen=True)
class ExecResult:
    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


@dataclass
class StepResult:
    step: str
    status: str
    duration_ms: int = 0
    detail: str = ""
    error: str = ""
    failure_kind: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    @property
    def failed(self) -> bool:
        return self.status == "failed"

    @property
    def unsupported(self) -> bool:
        return self.status in {"unsupported", "skipped"}


@dataclass
class PluginResult:
    plugin_name: str
    priority_tier: str
    host_kind: str
    theory_context: dict[str, Any]
    started: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    finished: str = ""
    total_ms: int = 0
    logic_crashed: bool = False
    recovered: bool = False
    skip_reason: str = ""
    failure_lesson_id: str | None = None

    def add(self, result: StepResult) -> None:
        self.steps.append(asdict(result))


@dataclass
class RunReport:
    run_id: str
    started: str
    finished: str = ""
    total_plugins: int = 0
    plugins_attempted: int = 0
    plugins_passed: int = 0
    plugins_partial: int = 0
    plugins_failed: int = 0
    plugins_skipped: int = 0
    total_steps_run: int = 0
    total_steps_passed: int = 0
    total_steps_failed: int = 0
    total_steps_unsupported: int = 0
    total_harness_failures: int = 0
    total_plugin_failures: int = 0
    logic_crashes: int = 0
    passes: int = 1
    dry_run: bool = False
    track: int = 1
    session_size: int = 5
    max_minutes: float | None = None
    interrupted: bool = False
    stop_reason: str = ""
    plugins_selected: list[str] = field(default_factory=list)
    plugin_results: list[dict[str, Any]] = field(default_factory=list)
    boundary_events: list[dict[str, Any]] = field(default_factory=list)
    recovery_events: list[dict[str, Any]] = field(default_factory=list)
    circuit_breaks: list[dict[str, Any]] = field(default_factory=list)
    step_failure_map: dict[str, int] = field(default_factory=dict)
    step_harness_failure_map: dict[str, int] = field(default_factory=dict)
    step_plugin_failure_map: dict[str, int] = field(default_factory=dict)
    step_unsupported_map: dict[str, int] = field(default_factory=dict)
    non_automatable_gaps: list[str] = field(default_factory=list)


@dataclass
class HostBinding:
    loader_track_index: int
    bridge_track_index: int
    slot_kind: str


class Ctx:
    @staticmethod
    def cyan(text: str) -> str:
        return f"{C.CYAN}{text}{C.RESET}"

    @staticmethod
    def green(text: str) -> str:
        return f"{C.GREEN}{text}{C.RESET}"

    @staticmethod
    def amber(text: str) -> str:
        return f"{C.AMBER}{text}{C.RESET}"

    @staticmethod
    def red(text: str) -> str:
        return f"{C.RED}{text}{C.RESET}"

    @staticmethod
    def dim(text: str) -> str:
        return f"{C.DIM}{text}{C.RESET}"

    @staticmethod
    def bold(text: str) -> str:
        return f"{C.BOLD}{text}{C.RESET}"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(tag: str, message: str, color=Ctx.cyan) -> None:
    print(f"{Ctx.dim(ts())}  {color(f'[{tag}]'.ljust(16))}  {message}", flush=True)


def rule(title: str = "") -> None:
    width = 72
    if title:
        pad = max(0, (width - len(title) - 2) // 2)
        print(f"\n{Ctx.dim('-' * pad)} {Ctx.bold(title)} {Ctx.dim('-' * pad)}\n", flush=True)
    else:
        print(Ctx.dim("-" * width), flush=True)


def canonical(value: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in value).strip("_")


def load_json(path: Path, default: Any | None = None) -> Any:
    if not path.exists():
        return {} if default is None else default
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2))


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload) + "\n")


async def _run_command_async(command: Sequence[str], *, cwd: Path | None = None, timeout: float = SUBPROCESS_TIMEOUT) -> ExecResult:
    proc = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return ExecResult(
            args=tuple(str(item) for item in command),
            returncode=int(proc.returncode or 0),
            stdout=(stdout or b"").decode("utf-8", errors="ignore"),
            stderr=(stderr or b"").decode("utf-8", errors="ignore"),
            timed_out=False,
        )
    except asyncio.TimeoutError:
        proc.kill()
        stdout, stderr = await proc.communicate()
        return ExecResult(
            args=tuple(str(item) for item in command),
            returncode=124,
            stdout=(stdout or b"").decode("utf-8", errors="ignore"),
            stderr=(stderr or b"").decode("utf-8", errors="ignore"),
            timed_out=True,
        )


def run_command(command: Sequence[str], *, cwd: Path | None = None, timeout: float = SUBPROCESS_TIMEOUT) -> ExecResult:
    return asyncio.run(_run_command_async(command, cwd=cwd, timeout=timeout))


def tier_matches(priority_tier: str, selected_tiers: Sequence[int] | None) -> bool:
    if not selected_tiers:
        return True
    wanted = {f"tier_{tier}_critical" for tier in selected_tiers}
    wanted |= {f"tier_{tier}_important" for tier in selected_tiers}
    wanted |= {f"tier_{tier}_complete" for tier in selected_tiers}
    wanted |= {str(tier) for tier in selected_tiers}
    wanted |= {f"tier_{tier}" for tier in selected_tiers}
    return priority_tier in wanted


def build_plugin_scope(
    root: Path,
    *,
    tiers: Sequence[int] | None = None,
    plugin_name: str | None = None,
    max_plugins: int | None = None,
) -> list[dict[str, Any]]:
    explicit = load_json(root / "data" / "waves_explicit_theory_map.json", {"plugins": []})
    status_payload = load_json(root / "runtime" / "waves" / "waves_all_plugins_status.json", {"plugins": []})
    status_lookup = {row["plugin"]: row for row in status_payload.get("plugins", [])}

    rows: list[dict[str, Any]] = []
    needle = canonical(plugin_name) if plugin_name else None
    for entry in explicit.get("plugins", []):
        name = entry["plugin"]
        if name in BLOCKED_PLUGIN_NAMES:
            continue
        if needle and needle not in canonical(name):
            continue
        if not tier_matches(entry.get("priority_tier", "tier_3_complete"), tiers):
            continue
        status_row = status_lookup.get(name, {})
        if status_row and not status_row.get("installed", False):
            continue
        if status_row and not status_row.get("controllable", False):
            continue
        rows.append(
            {
                "plugin": name,
                "priority_tier": entry.get("priority_tier", "tier_3_complete"),
                "host_kind": entry.get("technical", {}).get("host_kind", "standard_fx"),
            }
        )

    rows.sort(key=lambda item: (TIER_ORDER.get(item["priority_tier"], 99), item["plugin"].lower()))
    if max_plugins is not None:
        rows = rows[:max_plugins]
    return rows


def summarize_report(report: RunReport) -> None:
    report.plugins_passed = 0
    report.plugins_partial = 0
    report.plugins_failed = 0
    report.plugins_skipped = 0
    report.total_steps_run = 0
    report.total_steps_passed = 0
    report.total_steps_failed = 0
    report.total_steps_unsupported = 0
    report.total_harness_failures = 0
    report.total_plugin_failures = 0
    report.step_failure_map = {}
    report.step_harness_failure_map = {}
    report.step_plugin_failure_map = {}
    report.step_unsupported_map = {}

    non_automatable: set[str] = set()
    for plugin in report.plugin_results:
        pass_count = 0
        fail_count = 0
        unsupported_count = 0
        for step in plugin.get("steps", []):
            report.total_steps_run += 1
            if step["status"] == "passed":
                report.total_steps_passed += 1
                pass_count += 1
            elif step["status"] == "failed":
                report.total_steps_failed += 1
                fail_count += 1
                report.step_failure_map[step["step"]] = report.step_failure_map.get(step["step"], 0) + 1
                failure_kind = step.get("failure_kind") or "plugin"
                if failure_kind == "harness":
                    report.total_harness_failures += 1
                    report.step_harness_failure_map[step["step"]] = report.step_harness_failure_map.get(step["step"], 0) + 1
                else:
                    report.total_plugin_failures += 1
                    report.step_plugin_failure_map[step["step"]] = report.step_plugin_failure_map.get(step["step"], 0) + 1
            else:
                report.total_steps_unsupported += 1
                unsupported_count += 1
                report.step_unsupported_map[step["step"]] = report.step_unsupported_map.get(step["step"], 0) + 1
                non_automatable.add(f"{plugin['plugin_name']}: {step['step']} -> {step.get('detail') or step.get('error') or 'unsupported'}")

        if plugin.get("skip_reason") and pass_count == 0 and fail_count == 0:
            report.plugins_skipped += 1
        elif fail_count == 0 and pass_count > 0:
            report.plugins_passed += 1
        elif fail_count > 0 and pass_count > 0:
            report.plugins_partial += 1
        elif fail_count > 0:
            report.plugins_failed += 1
        else:
            report.plugins_skipped += 1

    report.non_automatable_gaps = sorted(non_automatable)


def render_markdown(report: RunReport) -> str:
    lines = [
        "# Fortress Overnight Report",
        "",
        f"- Run ID: `{report.run_id}`",
        f"- Started: `{report.started}`",
        f"- Finished: `{report.finished}`",
        f"- Passes: `{report.passes}`",
        f"- Dry run: `{report.dry_run}`",
        f"- Interrupted: `{report.interrupted}`",
        f"- Stop reason: `{report.stop_reason or 'completed'}`",
        f"- Track: `{report.track}`",
        "",
        "## Run Summary Table",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Attempted | {report.plugins_attempted} |",
        f"| Passed | {report.plugins_passed} |",
        f"| Partial | {report.plugins_partial} |",
        f"| Failed | {report.plugins_failed} |",
        f"| Crashed | {report.logic_crashes} |",
        f"| Skipped | {report.plugins_skipped} |",
        f"| Steps run | {report.total_steps_run} |",
        f"| Steps passed | {report.total_steps_passed} |",
        f"| Steps failed | {report.total_steps_failed} |",
        f"| Harness failures | {report.total_harness_failures} |",
        f"| Plugin failures | {report.total_plugin_failures} |",
        f"| Steps unsupported | {report.total_steps_unsupported} |",
        "",
    ]

    lines.extend(["## Failure Map by Step", ""])
    if report.step_failure_map:
        lines.extend(["| Step | Failures |", "| --- | --- |"])
        for step, count in sorted(report.step_failure_map.items(), key=lambda item: (-item[1], item[0])):
            lines.append(f"| {step} | {count} |")
    else:
        lines.append("No failed steps recorded.")
    lines.append("")

    lines.extend(["## Failure Taxonomy", ""])
    if report.total_steps_failed:
        lines.extend(["| Failure Kind | Count |", "| --- | --- |"])
        lines.append(f"| Harness | {report.total_harness_failures} |")
        lines.append(f"| Plugin | {report.total_plugin_failures} |")
    else:
        lines.append("No failed steps recorded.")
    lines.append("")

    lines.extend(["## Boundary Behavior Map", ""])
    if report.boundary_events:
        lines.extend(["| Plugin | Parameter | Value | Outcome | Expected Role | Gibson Z | Owsinski Use |", "| --- | --- | --- | --- | --- | --- | --- |"])
        for event in report.boundary_events:
            lines.append(
                f"| {event['plugin']} | {event['parameter']} | {event['value']} | {event['outcome']} | {event.get('mixing_role','')} | {event.get('gibson_z','')} | {event.get('owsinski_use_case','')} |"
            )
    else:
        lines.append("No boundary events recorded.")
    lines.append("")

    lines.extend(["## Plugin DNA Context For Failures", ""])
    failing_plugins = [plugin for plugin in report.plugin_results if any(step["status"] == "failed" for step in plugin.get("steps", []))]
    if failing_plugins:
        for plugin in failing_plugins:
            context = plugin.get("theory_context", {})
            lines.append(f"### {plugin['plugin_name']}")
            lines.append(f"- Mixing role: `{context.get('mixing_role', 'unknown')}`")
            lines.append(f"- Gibson: `{context.get('gibson_coordinates', {})}`")
            lines.append(f"- Owsinski use: `{context.get('owsinski_use_case', 'unknown')}`")
            lines.append(f"- Sonic signature: `{context.get('sonic_signature', 'unknown')}`")
            for step in plugin.get("steps", []):
                if step["status"] != "failed":
                    continue
                failure_kind = step.get("failure_kind") or "plugin"
                lines.append(f"- Failure `{step['step']}` ({failure_kind}): {step.get('error') or step.get('detail') or 'unknown error'}")
            lines.append("")
    else:
        lines.append("No plugin failures recorded.")
        lines.append("")

    lines.extend(["## Recovery Event Log", ""])
    if report.recovery_events:
        for event in report.recovery_events:
            lines.append(f"- Crash `{event['crash_number']}` at `{event['timestamp']}` -> `{event['outcome']}`")
    else:
        lines.append("No recovery events recorded.")
    lines.append("")

    lines.extend(["## Circuit Break Log", ""])
    if report.circuit_breaks:
        for event in report.circuit_breaks:
            lines.append(f"- `{event['timestamp']}` failure_rate=`{event['failure_rate']:.2f}` recent=`{event['recent_results']}` outcome=`{event['outcome']}`")
    else:
        lines.append("No circuit breaks recorded.")
    lines.append("")

    lines.extend(["## What Broke The Boundaries", ""])
    broken_boundaries = [
        event for event in report.boundary_events if event["outcome"] in {"crash", "execution_error"}
    ]
    if broken_boundaries:
        for event in broken_boundaries:
            lines.append(
                f"- `{event['plugin']}` `{event['parameter']}` value `{event['value']}` -> `{event['outcome']}` ({event.get('error', '')})"
            )
    else:
        lines.append("No boundary crash behavior detected. Boundary anomalies were clamping or rejection only.")
    lines.append("")

    lines.extend(["## Non-automatable Gaps", ""])
    if report.non_automatable_gaps:
        for gap in report.non_automatable_gaps:
            lines.append(f"- {gap}")
    else:
        lines.append("No non-automatable gaps were recorded in this run.")
    lines.append("")

    return "\n".join(lines)


def handle_sigint(_sig, _frame) -> None:
    global _INTERRUPTED
    _INTERRUPTED = True
    print("")
    log("INTERRUPT", "Finishing current plugin, then writing final report.", Ctx.amber)


signal.signal(signal.SIGINT, handle_sigint)


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_run_lock(root: Path) -> dict[str, Any]:
    lock_path = root / "logs" / "overnight_runner.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.exists():
        try:
            payload = json.loads(lock_path.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
        pid = int(payload.get("pid", 0) or 0)
        if pid and pid != os.getpid() and _process_alive(pid):
            raise RuntimeError(f"overnight_runner_already_active:{pid}")
    payload = {
        "pid": os.getpid(),
        "started": utc_now(),
        "cwd": str(root),
        "argv": sys.argv,
    }
    atomic_write_json(lock_path, payload)
    return payload


def release_run_lock(root: Path) -> None:
    lock_path = root / "logs" / "overnight_runner.lock"
    if not lock_path.exists():
        return
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception:
        payload = {}
    if int(payload.get("pid", 0) or 0) == os.getpid():
        lock_path.unlink(missing_ok=True)


class CircuitBreaker:
    def __init__(self, window: int = CIRCUIT_BREAKER_WINDOW, threshold: float = CIRCUIT_BREAKER_THRESHOLD) -> None:
        self.results: deque[bool] = deque(maxlen=window)
        self.threshold = threshold

    def record(self, passed: bool) -> None:
        self.results.append(passed)

    def failure_rate(self) -> float:
        if not self.results:
            return 0.0
        failures = sum(1 for item in self.results if not item)
        return failures / len(self.results)

    def should_trip(self) -> bool:
        return len(self.results) == self.results.maxlen and self.failure_rate() >= self.threshold

    def clear(self) -> None:
        self.results.clear()


class OvernightRunner:
    def __init__(
        self,
        root: Path,
        *,
        dry_run: bool = False,
        track: int = 1,
        session_size: int = 5,
        max_minutes: float | None = None,
        no_rebuild: bool = False,
        max_plugins: int | None = None,
        skip_multi_instance: bool = False,
    ) -> None:
        self.root = Path(root)
        self.dry_run = dry_run
        self.track = max(1, int(track))
        self.primary_loader_track_index = self.track - 1
        self.secondary_loader_track_index = self.primary_loader_track_index + 1
        self.session_size = int(session_size)
        self.max_minutes = float(max_minutes) if max_minutes is not None else None
        self.no_rebuild = no_rebuild
        self.max_plugins = max_plugins
        self.skip_multi_instance = skip_multi_instance
        self.progress_path = self.root / "runtime" / "waves" / "standard_fx_exhaustive.progress.jsonl"
        self.lessons = LessonsLedger(
            registry_path=self.root / "research" / "team_lessons.json",
            export_root=self.root / "research" / "side_brain" / "books" / "team_lessons",
        )
        self._loader = None
        self._bridge = None
        self._stress_helpers = None
        self._profile_lookup = None
        self._host_cache: dict[tuple[str, bool], HostBinding] = {}
        self.run_id: str | None = None
        self.current_report_json_path = self.root / "reports" / "overnight_report.json"
        self.current_report_md_path = self.root / "reports" / "overnight_report.md"
        self.current_log_jsonl_path = self.root / "logs" / "overnight_run.jsonl"
        self.logic_app_name, self.logic_process_name = self._detect_logic_target()
        self.explicit_lookup = {row["plugin"]: row for row in load_json(self.root / "data" / "waves_explicit_theory_map.json", {"plugins": []}).get("plugins", [])}
        self.dna_lookup = {row["plugin"]: row for row in load_json(self.root / "data" / "waves_plugin_dna.json", {"plugins": []}).get("plugins", [])}
        self.control_lookup = load_json(self.root / "data" / "waves_control_map.json", {})
        self.parameter_lookup = load_json(self.root / "data" / "waves_parameters.json", {"plugins": {}}).get("plugins", {})
        self.trusted_lookup = {row["plugin"]: row for row in load_json(self.root / "data" / "waves_manual_brain_trusted.json", {"plugins": []}).get("plugins", [])}

    def deadline_reached(self, report: RunReport) -> bool:
        if self.max_minutes is None or self.dry_run:
            return False
        started = datetime.fromisoformat(report.started)
        elapsed_minutes = (datetime.now(timezone.utc) - started).total_seconds() / 60.0
        return elapsed_minutes >= self.max_minutes

    def _detect_logic_target(self) -> tuple[str, str]:
        return LOGIC_APP, LOGIC_APP

    def set_run_context(self, run_id: str) -> None:
        self.run_id = run_id
        self.current_report_json_path = self.root / "reports" / "overnight_report.json"
        self.current_report_md_path = self.root / "reports" / "overnight_report.md"
        self.current_log_jsonl_path = self.root / "logs" / "overnight_run.jsonl"
        (self.root / "reports" / "overnight_runs").mkdir(parents=True, exist_ok=True)
        (self.root / "logs" / "overnight_runs").mkdir(parents=True, exist_ok=True)

    def run_history_json_path(self, run_id: str | None = None) -> Path:
        target = run_id or self.run_id or "unknown_run"
        return self.root / "reports" / "overnight_runs" / f"{target}.json"

    def run_history_md_path(self, run_id: str | None = None) -> Path:
        target = run_id or self.run_id or "unknown_run"
        return self.root / "reports" / "overnight_runs" / f"{target}.md"

    def run_history_log_path(self, run_id: str | None = None) -> Path:
        target = run_id or self.run_id or "unknown_run"
        return self.root / "logs" / "overnight_runs" / f"{target}.jsonl"

    def log_event(self, payload: dict[str, Any]) -> None:
        event = {"timestamp_utc": utc_now(), "run_id": self.run_id, **payload}
        append_jsonl(self.current_log_jsonl_path, event)
        if self.run_id:
            append_jsonl(self.run_history_log_path(), event)

    def loader(self):
        if self._loader is None:
            from logic_insert_robust import LogicInsertLoader

            self._loader = LogicInsertLoader(open_window_after_load=True)
        return self._loader

    def bridge(self):
        if self._bridge is None:
            from src.logic import LogicBridge

            self._bridge = LogicBridge(strict_verify=False)
        return self._bridge

    def stress_helpers(self):
        if self._stress_helpers is None:
            import waves_stress_runner as stress

            self._stress_helpers = stress
        return self._stress_helpers

    def profile_lookup(self) -> dict[str, Any]:
        if self._profile_lookup is None:
            profiles = self.stress_helpers()._build_waves_profiles(self.bridge())
            self._profile_lookup = {profile.name: profile for profile in profiles}
        return self._profile_lookup

    def plugin_profile(self, plugin_name: str):
        return self.profile_lookup().get(plugin_name)

    def actionable_specs(self, plugin_name: str) -> list[Any]:
        profile = self.plugin_profile(plugin_name)
        if profile is None:
            return []
        return self.stress_helpers()._live_candidate_specs(profile)

    def _rect_is_oversized(self, rect: tuple[int, int, int, int] | None) -> bool:
        if rect is None:
            return False
        _left, _top, width, height = rect
        if width <= 0 or height <= 0:
            return True
        return width >= 300 or height >= 180 or (width * height) >= 30_000

    def _is_derivative_parameter_name(self, key: str, available: set[str]) -> bool:
        if key.startswith("param_") and key[6:] in available:
            return True
        for suffix in ("_r", "_l", "_b", "_on", "_off", "_toggle", "_disabled", "_light"):
            if key.endswith(suffix) and key[: -len(suffix)] in available:
                return True
        numeric_base = re.sub(r"_\d+(?:_\d+)?$", "", key)
        if numeric_base != key and numeric_base in available:
            return True
        return False

    def certifiable_actionable_specs(self, plugin_name: str) -> list[Any]:
        specs = self.actionable_specs(plugin_name)
        if not specs:
            return []

        available = {canonical(getattr(spec, "name", "")) for spec in specs if getattr(spec, "name", "")}
        preferred: list[Any] = []
        fallback: list[Any] = []

        for spec in specs:
            name = str(getattr(spec, "name", "") or "")
            if not name:
                continue
            key = canonical(name)
            if not key:
                continue
            if any(token in key for token in CERTIFIABLE_BLOCKED_TOKENS):
                continue
            if self._rect_is_oversized(getattr(spec, "ui_rect", None)):
                continue
            if self._is_derivative_parameter_name(key, available):
                continue

            kind = str(getattr(spec, "ui_control_kind", "") or "").lower()
            if kind in {"knob", "slider", "continuous"}:
                preferred.append(spec)
                continue
            if kind in {"button", "toggle", "menu"}:
                fallback.append(spec)

        return preferred or fallback

    def theory_context(self, plugin_name: str) -> dict[str, Any]:
        explicit = self.explicit_lookup.get(plugin_name, {})
        dna = self.dna_lookup.get(plugin_name, {})
        gibson = explicit.get("gibson_coordinate_map") or dna.get("gibson_coordinate", {})
        owsinski_use = explicit.get("decision_logic", {}).get("use_when")
        if not owsinski_use:
            apps = explicit.get("owsinski_applications", {})
            if isinstance(apps, dict):
                owsinski_use = ", ".join(apps.get("primary", [])[:3])
        sonic_signature = (
            explicit.get("character", {}).get("primary")
            or dna.get("sonic_identity", {}).get("summary")
            or explicit.get("notes", [""])[0]
            if explicit.get("notes")
            else ""
        )
        return {
            "plugin": plugin_name,
            "mixing_role": explicit.get("mixing_role") or dna.get("supervision_hints", {}).get("primary_role") or "unknown",
            "gibson_coordinates": {axis: gibson.get(axis) for axis in ("x", "y", "z")},
            "owsinski_use_case": owsinski_use or "unknown",
            "sonic_signature": sonic_signature or "unknown",
            "manual_trusted": plugin_name in self.trusted_lookup,
        }

    def parameter_records(self, plugin_name: str) -> list[dict[str, Any]]:
        payload = self.parameter_lookup.get(plugin_name, {})
        rows = payload.get("parameters", []) if isinstance(payload, dict) else []
        return [row for row in rows if isinstance(row, dict)]

    def parameter_meta_lookup(self, plugin_name: str) -> dict[str, dict[str, Any]]:
        rows = self.parameter_records(plugin_name)
        return {str(row.get("name")): row for row in rows if row.get("name")}

    def run_command(self, command: Sequence[str], *, timeout: float = SUBPROCESS_TIMEOUT) -> ExecResult:
        result = run_command(command, cwd=self.root, timeout=timeout)
        return result

    def is_logic_alive(self) -> bool:
        result = self.run_command(
            ["osascript", "-e", f'if application id "{LOGIC_BUNDLE_ID}" is running then return "yes"'],
            timeout=SUBPROCESS_TIMEOUT,
        )
        if result.returncode == 0 and result.stdout.strip() == "yes":
            return True
        for process_name in {self.logic_process_name, "Logic Pro", "Logic Pro X"}:
            result = self.run_command(["pgrep", "-x", process_name], timeout=SUBPROCESS_TIMEOUT)
            if result.returncode == 0:
                return True
        return False

    def logic_window_count(self) -> int:
        script = f'''tell application "System Events"
  set matchingProcesses to application processes whose bundle identifier is "{LOGIC_BUNDLE_ID}"
  if (count of matchingProcesses) > 0 then
    tell item 1 of matchingProcesses
      return count of windows
    end tell
  end if
end tell
return 0'''
        result = self.run_command(["osascript", "-e", script], timeout=SUBPROCESS_TIMEOUT)
        value = result.stdout.strip()
        return int(value) if value.isdigit() else 0

    def logic_health(self) -> tuple[bool, str]:
        alive = self.is_logic_alive()
        if not alive:
            return False, "logic_process_missing"
        windows = self.logic_window_count()
        if windows <= 0:
            # Logic just launched or is loading a project — wait up to 20s for windows
            deadline = time.time() + 20.0
            while time.time() < deadline:
                time.sleep(1.5)
                windows = self.logic_window_count()
                if windows > 0:
                    break
            if windows <= 0:
                return False, "logic_window_missing"
        try:
            state = self.stress_helpers()._ensure_tracks_window()
        except Exception as exc:
            return False, f"tracks_window_error:{exc}"
        if state not in {"ok", "created"}:
            return False, str(state)
        return True, f"alive=True windows={windows} tracks={state}"

    def insert_surface_health(self) -> tuple[bool, str]:
        ok, detail = self.logic_health()
        if not ok:
            return False, detail
        try:
            loader = self.loader()
            loader._prepare_logic()
            loader.inspect_tracks()
        except Exception as exc:
            return False, f"insert_surface_error:{exc}"
        return True, f"{detail} mixer=ok"

    def _dismiss_logic_startup_dialogs(self) -> None:
        """Click through Logic's crash-recovery / choose-template blocking dialogs."""
        # Buttons Logic shows on startup that block all other automation:
        # - "Don't Recover" (crash recovery dialog)
        # - "Discard" / "Don't Save" (unsaved changes)
        # - "Empty Project" (choose template dialog)
        # - "Saved" / "Auto-saved" (project recovery chooser)
        dismiss_script = f"""
const se = Application('System Events');
const procs = se.applicationProcesses.whose({{bundleIdentifier: '{LOGIC_BUNDLE_ID}'}});
if (procs.length === 0) {{ 'no_process'; }} else {{
  const logic = procs[0];
  const TARGETS = ["Saved", "Auto-saved", "Don't Recover", "Don't Save", "Discard", "Empty Project"];
  let clicked = [];
  for (const win of logic.windows()) {{
    try {{
      for (const btn of win.buttons()) {{
        try {{
          const nm = String(btn.name());
          if (TARGETS.includes(nm)) {{
            btn.click();
            clicked.push(nm);
          }}
        }} catch(e) {{}}
      }}
    }} catch(e) {{}}
    try {{
      for (const sheet of win.sheets()) {{
        for (const btn of sheet.buttons()) {{
          try {{
            const nm = String(btn.name());
            if (TARGETS.includes(nm)) {{
              btn.click();
              clicked.push(nm);
            }}
          }} catch(e) {{}}
        }}
      }}
    }} catch(e) {{}}
  }}
  JSON.stringify(clicked);
}}
"""
        self.run_command(["osascript", "-l", "JavaScript", "-e", dismiss_script], timeout=15.0)

    def launch_logic(self) -> bool:
        # Open Logic with a specific project file to bypass the template chooser / recovery dialog.
        # The template chooser uses a custom NSCollectionView that is not reachable via AX buttons,
        # so opening a file directly is the only reliable way to skip it.
        anchor_project = Path.home() / "Music" / "Logic" / "Untitled 1.logicx"
        if anchor_project.exists():
            self.run_command(["open", str(anchor_project)], timeout=SUBPROCESS_TIMEOUT)
        else:
            result = self.run_command(["open", "-b", LOGIC_BUNDLE_ID], timeout=SUBPROCESS_TIMEOUT)
            if result.returncode != 0:
                self.run_command(["open", str(LOGIC_APP_PATH)], timeout=SUBPROCESS_TIMEOUT)
        # Give Logic a moment to load the project, then dismiss any residual dialogs
        time.sleep(10.0)
        self._dismiss_logic_startup_dialogs()
        time.sleep(2.0)
        deadline = time.time() + HEALTH_POLL_LIMIT_SECONDS
        while time.time() < deadline:
            self._dismiss_logic_startup_dialogs()
            time.sleep(HEALTH_POLL_INTERVAL)
            # Ensure the Mixer is visible (Logic may open without it after crash)
            try:
                from logic_insert_plugin import _ensure_mixer_visible
                _ensure_mixer_visible()
            except Exception:
                pass
            ok, _detail = self.insert_surface_health()
            if ok:
                return True
        return False

    def recover_logic(self, report: RunReport) -> bool:
        report.logic_crashes += 1
        crash_number = report.logic_crashes
        event = {"crash_number": crash_number, "timestamp": utc_now()}
        self.log_event({"type": "logic_crash_detected", **event})
        if crash_number > MAX_LOGIC_CRASHES:
            event["outcome"] = "abort"
            report.recovery_events.append(event)
            self.log_event({"type": "logic_recovery", **event})
            return False

        log("RECOVERY", "Logic health failed. Starting crash recovery.", Ctx.amber)
        self.run_command(["pkill", "-f", "auvaltool"], timeout=SUBPROCESS_TIMEOUT)
        time.sleep(3.0)
        self.run_command(["osascript", "-e", f'tell application id "{LOGIC_BUNDLE_ID}" to quit'], timeout=SUBPROCESS_TIMEOUT)
        time.sleep(3.0)
        if self.is_logic_alive():
            self.run_command(["pkill", "-9", "-f", self.logic_process_name], timeout=SUBPROCESS_TIMEOUT)
        time.sleep(CRASH_RECOVERY_SLEEP)
        self._host_cache.clear()
        self._loader = None
        recovered = self.launch_logic()
        event["outcome"] = "recovered" if recovered else "failed"
        report.recovery_events.append(event)
        self.log_event({"type": "logic_recovery", **event})
        return recovered

    def scheduled_restart(self, report: RunReport) -> bool:
        """Periodic Logic restart to clear accumulated tracks. Does not count as a crash."""
        log("RESTART", "Periodic track-cleanup restart (Logic relaunch).", Ctx.dim)
        self.run_command(["osascript", "-e", f'tell application id "{LOGIC_BUNDLE_ID}" to quit'], timeout=SUBPROCESS_TIMEOUT)
        time.sleep(3.0)
        if self.is_logic_alive():
            self.run_command(["pkill", "-9", "-f", self.logic_process_name], timeout=SUBPROCESS_TIMEOUT)
        time.sleep(CRASH_RECOVERY_SLEEP)
        self._host_cache.clear()
        self._loader = None
        ok = self.launch_logic()
        self.log_event({"type": "scheduled_restart", "outcome": "ok" if ok else "failed"})
        return ok

    def rebuild_artifacts(self) -> None:
        if self.dry_run or self.no_rebuild:
            return
        commands = [
            [sys.executable, str(self.root / "tools" / "build_tier1_certification_checklist.py")],
            [sys.executable, str(self.root / "tools" / "build_tier1_scan_review.py")],
            [sys.executable, str(self.root / "tools" / "build_tier1_no_excuses_gate.py")],
        ]
        for command in commands:
            result = self.run_command(command, timeout=SUBPROCESS_TIMEOUT)
            if result.returncode != 0:
                self.log_event(
                    {
                        "type": "rebuild_failed",
                        "command": list(command),
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                    }
                )
                break

    def prepare_host(self, plugin: dict[str, Any], *, secondary: bool = False) -> HostBinding:
        cache_key = (plugin["plugin"], secondary)
        if cache_key in self._host_cache:
            return self._host_cache[cache_key]
        loader = self.loader()
        host_kind = plugin["host_kind"]
        if host_kind == "standard_fx":
            try:
                loader_track = self._create_standard_audio_track()
            except Exception as exc:
                raise RuntimeError(f"standard_audio_host_unavailable:{exc}") from exc
            binding = HostBinding(loader_track_index=loader_track, bridge_track_index=loader_track + 1, slot_kind="audio_fx")
        elif host_kind == "instrument":
            host = loader.create_software_instrument_track()
            track_index = int(host["track"]["track_index"])
            binding = HostBinding(loader_track_index=track_index, bridge_track_index=track_index + 1, slot_kind="instrument")
        elif host_kind == "surround_or_multichannel":
            host = loader.create_surround_audio_track()
            track_index = int(host["track"]["track_index"])
            binding = HostBinding(loader_track_index=track_index, bridge_track_index=track_index + 1, slot_kind="audio_fx")
        elif host_kind == "immersive":
            host = loader.prepare_immersive_host_strip(probe_plugin=plugin["plugin"])
            if not host.get("success"):
                raise RuntimeError(host.get("error", "immersive_host_not_available"))
            track_index = int(host["track"]["track_index"])
            binding = HostBinding(loader_track_index=track_index, bridge_track_index=track_index + 1, slot_kind="audio_fx")
        else:
            raise RuntimeError(f"unsupported_host_kind:{host_kind}")
        self._host_cache[cache_key] = binding
        return binding

    def _create_standard_audio_track(self) -> int:
        loader = self.loader()
        try:
            host = loader.create_standard_audio_track()
            return int(host["track"]["track_index"])
        except Exception as exc:
            raise RuntimeError(f"audio_track_create_failed:{exc}") from exc

    def pre_host_probe(self) -> tuple[bool, str]:
        if self.dry_run:
            return True, "dry_run"
        try:
            self.stress_helpers()._close_non_tracks_windows()
        except Exception:
            pass
        try:
            track_index = self._create_standard_audio_track()
        except Exception as exc:
            self.log_event(
                {
                    "type": "pre_host_probe",
                    "status": "failed",
                    "error": str(exc),
                }
            )
            return False, str(exc)
        detail = f"standard_audio_track_created:{track_index}"
        self.log_event(
            {
                "type": "pre_host_probe",
                "status": "passed",
                "track_index": track_index,
                "detail": detail,
            }
        )
        self._host_cache.clear()
        return True, detail

    def load_plugin(self, plugin: dict[str, Any], *, secondary: bool = False, slot: int = 0) -> dict[str, Any]:
        loader = self.loader()
        surface_ok, surface_detail = self.insert_surface_health()
        if not surface_ok:
            raise RuntimeError(surface_detail)
        binding = self.prepare_host(plugin, secondary=secondary)
        if binding.slot_kind == "instrument":
            return loader.load_plugin(plugin["plugin"], track_index=binding.loader_track_index, slot_kind="instrument")
        return loader.load_plugin(plugin["plugin"], track_index=binding.loader_track_index, slot=slot, slot_kind=binding.slot_kind)

    def _bypass_spec(self, plugin_name: str):
        for row in self.parameter_records(plugin_name):
            name = str(row.get("name", ""))
            if "bypass" in canonical(name):
                return type(
                    "BypassSpec",
                    (),
                    {
                        "name": name,
                        "minimum": float(row.get("min", 0.0)),
                        "maximum": float(row.get("max", 1.0)),
                    },
                )()
        profile = self.plugin_profile(plugin_name)
        if profile is None:
            return None
        for spec in profile.parameters.values():
            if "bypass" in canonical(spec.name) and spec.maximum > spec.minimum:
                return spec
        return None

    def _parameter_triplets(self, plugin_name: str) -> list[tuple[str, float, float, float]]:
        triplets: list[tuple[str, float, float, float]] = []
        for spec in self.certifiable_actionable_specs(plugin_name):
            name = str(getattr(spec, "name", "") or "")
            if not name:
                continue
            minimum = float(getattr(spec, "minimum", 0.0))
            maximum = float(getattr(spec, "maximum", minimum))
            midpoint = minimum + ((maximum - minimum) / 2.0)
            triplets.append((name, minimum, midpoint, maximum))
        return triplets

    def wait_for_visible_insert_slot(self, track_index: int, slot: int, *, timeout_seconds: float = 3.0) -> bool:
        deadline = time.time() + timeout_seconds
        last_error = ""
        while time.time() < deadline:
            try:
                self.loader()._find_insert_slot_element(track_index, slot)
                return True
            except Exception as exc:
                last_error = str(exc)
                if "slot_index_out_of_range" not in last_error:
                    return False
                try:
                    self.loader()._prepare_logic()
                except Exception:
                    return False
                time.sleep(0.35)
        return False

    def _remove_plugin_from_audio_slot(self, plugin: dict[str, Any], *, slot: int = 0) -> tuple[bool, str]:
        if plugin["host_kind"] != "standard_fx":
            return False, "remove_not_supported_for_host_kind"
        try:
            from logic_insert_plugin import (
                _capture_screen,
                _find_text_row,
                _screen_scale_for_image,
                _text_click_point,
                _ocr_rows,
            )
        except Exception as exc:
            return False, f"remove_helper_import_failed:{exc}"
        loader = self.loader()
        try:
            slot_handle = loader._find_insert_slot_element(self.prepare_host(plugin).loader_track_index, slot)
            loader._open_insert_menu(slot_handle)
            with __import__('tempfile').TemporaryDirectory(prefix='fortress-remove-slot-') as tmpdir:
                image_path = Path(tmpdir) / 'menu.png'
                _capture_screen(image_path)
                rows = _ocr_rows(image_path)
                scale_x, scale_y = _screen_scale_for_image(image_path)
            target = None
            for label in ("No Plug-In", "No Plug-in", "No Plugin", "None"):
                target = _find_text_row(rows, label)
                if target:
                    break
            if not target:
                loader._dismiss_menu()
                return False, "remove_menu_item_missing"
            x, y = _text_click_point(target, scale_x, scale_y)
            import pyautogui

            pyautogui.click(x, y)
            time.sleep(0.8)
            return True, "removed"
        except Exception as exc:
            try:
                loader._dismiss_menu()
            except Exception:
                pass
            return False, str(exc)

    def reset_plugin_host(self, plugin: dict[str, Any]) -> None:
        for secondary in (False, True):
            self._host_cache.pop((plugin["plugin"], secondary), None)

    def classify_failure_kind(self, message: str) -> str:
        lowered = (message or "").lower()
        if any(pattern in lowered for pattern in HARNESS_FAILURE_PATTERNS):
            return "harness"
        return "plugin"

    def is_retryable_harness_failure(self, message: str) -> bool:
        lowered = (message or "").lower()
        return any(pattern in lowered for pattern in RETRYABLE_HARNESS_PATTERNS)

    def normalize_step_result(self, step: StepResult) -> StepResult:
        if step.failed and not step.failure_kind:
            step.failure_kind = self.classify_failure_kind(step.error or step.detail)
        return step

    def restore_plugin_context(self, plugin: dict[str, Any], step_name: str, report: RunReport) -> tuple[bool, str]:
        self.reset_plugin_host(plugin)
        try:
            self.stress_helpers()._close_non_tracks_windows()
        except Exception:
            pass
        self._loader = None
        ok, detail = self.insert_surface_health()
        if not ok and not self.recover_logic(report):
            return False, detail
        if step_name not in {"cold_insert", "logic_health"}:
            cold_insert = self.normalize_step_result(self.step_cold_insert(plugin))
            self.log_event(
                {
                    "type": "retry_restore",
                    "plugin": plugin["plugin"],
                    "step": step_name,
                    "status": cold_insert.status,
                    "detail": cold_insert.detail,
                    "error": cold_insert.error,
                    "failure_kind": cold_insert.failure_kind,
                }
            )
            if not cold_insert.passed:
                return False, cold_insert.error or cold_insert.detail or "restore_cold_insert_failed"
        return True, "restored"

    def execute_step_with_retries(self, plugin: dict[str, Any], step_name: str, report: RunReport) -> StepResult:
        step = self.normalize_step_result(self.run_step(plugin, step_name, report))
        attempt = 0
        while (
            step.failed
            and step.failure_kind == "harness"
            and self.is_retryable_harness_failure(step.error or step.detail)
            and attempt < MAX_STEP_RETRIES
        ):
            attempt += 1
            self.log_event(
                {
                    "type": "step_retry",
                    "plugin": plugin["plugin"],
                    "step": step_name,
                    "attempt": attempt,
                    "reason": step.error or step.detail,
                    "failure_kind": step.failure_kind,
                }
            )
            restored, detail = self.restore_plugin_context(plugin, step_name, report)
            if not restored:
                step.error = f"{step.error or step.detail or 'retry_failed'}; retry_restore_failed:{detail}"
                break
            step = self.normalize_step_result(self.run_step(plugin, step_name, report))
        if attempt:
            step.metadata["retry_attempts"] = attempt
        return step

    def step_cold_insert(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        try:
            try:
                self.stress_helpers()._close_non_tracks_windows()
                self.stress_helpers()._ensure_tracks_window()
            except Exception:
                pass
            result = self.load_plugin(plugin, secondary=False, slot=0)
            if result.get("success"):
                return StepResult("cold_insert", "passed", int((time.time() - started) * 1000), detail="inserted into slot 0", metadata=result)
            return StepResult("cold_insert", "failed", int((time.time() - started) * 1000), error=str(result.get("error", "insert_failed")), metadata=result)
        except Exception as exc:
            return StepResult("cold_insert", "failed", int((time.time() - started) * 1000), error=str(exc))

    def step_window_open(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        try:
            binding = self.prepare_host(plugin)
            result = self.loader().open_plugin_window(
                track_index=binding.loader_track_index,
                slot=0,
                slot_kind=binding.slot_kind,
                plugin_name=plugin["plugin"],
            )
            if result.get("window_opened"):
                return StepResult("window_open", "passed", int((time.time() - started) * 1000), detail="plugin window detected", metadata=result)
            return StepResult("window_open", "failed", int((time.time() - started) * 1000), error=str(result.get("error", "window_not_detected")), metadata=result)
        except Exception as exc:
            return StepResult("window_open", "failed", int((time.time() - started) * 1000), error=str(exc))

    def step_parameter_sweep(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        triplets = self._parameter_triplets(plugin["plugin"])
        if not triplets:
            return StepResult("parameter_sweep", "unsupported", 0, detail="no parameter triplets from control map + parameter scan")
        binding = self.prepare_host(plugin)
        failures = 0
        writes = 0
        for name, minimum, midpoint, maximum in triplets:
            for value in (minimum, midpoint, maximum):
                writes += 1
                try:
                    self.bridge().plugin_layer.set_parameter(
                        track_index=binding.bridge_track_index,
                        plugin_name=plugin["plugin"],
                        parameter_name=name,
                        value=value,
                    )
                except Exception as exc:
                    failures += 1
                    self.log_event({
                        "type": "parameter_write_failed",
                        "plugin": plugin["plugin"],
                        "parameter": name,
                        "value": value,
                        "error": str(exc),
                    })
        time.sleep(PARAMETER_SWEEP_COOLDOWN)
        status = "passed" if failures == 0 else "failed"
        return StepResult(
            "parameter_sweep",
            status,
            int((time.time() - started) * 1000),
            detail=f"{len(triplets)} params / {writes} writes / {failures} failures",
            error="" if failures == 0 else f"{failures} parameter writes failed",
        )

    def step_rapid_fire(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        triplets = self._parameter_triplets(plugin["plugin"])[:3]
        if not triplets:
            return StepResult("rapid_fire", "unsupported", 0, detail="no parameter triplets from control map + parameter scan")
        binding = self.prepare_host(plugin)
        failures = 0
        for index in range(RAPID_FIRE_COUNT):
            name, minimum, _midpoint, maximum = triplets[index % len(triplets)]
            value = minimum if index % 2 == 0 else maximum
            try:
                self.bridge().plugin_layer.set_parameter(
                    track_index=binding.bridge_track_index,
                    plugin_name=plugin["plugin"],
                    parameter_name=name,
                    value=value,
                )
            except Exception:
                failures += 1
            time.sleep(RAPID_FIRE_INTERVAL)
        status = "passed" if failures == 0 else "failed"
        return StepResult(
            "rapid_fire",
            status,
            int((time.time() - started) * 1000),
            detail=f"{RAPID_FIRE_COUNT - failures}/{RAPID_FIRE_COUNT} writes succeeded",
            error="" if failures == 0 else f"{failures} rapid-fire failures",
        )

    def step_boundary_probe(self, plugin: dict[str, Any], report: RunReport) -> StepResult:
        started = time.time()
        triplets = self._parameter_triplets(plugin["plugin"])[:3]
        if not triplets:
            return StepResult("boundary_probe", "unsupported", 0, detail="no parameter triplets from control map + parameter scan")
        binding = self.prepare_host(plugin)
        unexpected = 0
        clamps = 0
        rejects = 0
        context = self.theory_context(plugin["plugin"])
        for name, minimum, _midpoint, maximum in triplets:
            for value in BOUNDARY_VALUES:
                outcome = "accept"
                error_message = ""
                try:
                    self.bridge().plugin_layer.set_parameter(
                        track_index=binding.bridge_track_index,
                        plugin_name=plugin["plugin"],
                        parameter_name=name,
                        value=value,
                    )
                    if value < minimum or value > maximum:
                        outcome = "clamp"
                        clamps += 1
                    else:
                        outcome = "accept"
                except Exception as exc:
                    error_message = str(exc)
                    ok, _detail = self.logic_health()
                    if not ok:
                        outcome = "crash"
                        unexpected += 1
                    elif "range" in error_message.lower() or "bound" in error_message.lower() or "invalid" in error_message.lower():
                        outcome = "reject"
                        rejects += 1
                    else:
                        outcome = "execution_error"
                        unexpected += 1
                report.boundary_events.append(
                    {
                        "plugin": plugin["plugin"],
                        "parameter": name,
                        "value": value,
                        "outcome": outcome,
                        "error": error_message,
                        "mixing_role": context["mixing_role"],
                        "gibson_z": context["gibson_coordinates"].get("z"),
                        "owsinski_use_case": context["owsinski_use_case"],
                    }
                )
        status = "passed" if unexpected == 0 else "failed"
        return StepResult(
            "boundary_probe",
            status,
            int((time.time() - started) * 1000),
            detail=f"clamp={clamps} reject={rejects} unexpected={unexpected}",
            error="" if unexpected == 0 else f"{unexpected} unexpected boundary outcomes",
        )

    def step_reopen_stress(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        binding = self.prepare_host(plugin)
        failures = 0
        for _ in range(REOPEN_COUNT):
            try:
                self.stress_helpers()._close_non_tracks_windows()
                result = self.loader().open_plugin_window(
                    track_index=binding.loader_track_index,
                    slot=0,
                    slot_kind=binding.slot_kind,
                    plugin_name=plugin["plugin"],
                )
                if not result.get("window_opened"):
                    failures += 1
            except Exception:
                failures += 1
        status = "passed" if failures == 0 else "failed"
        return StepResult(
            "reopen_stress",
            status,
            int((time.time() - started) * 1000),
            detail=f"{REOPEN_COUNT - failures}/{REOPEN_COUNT} reopen attempts succeeded",
            error="" if failures == 0 else f"{failures} reopen failures",
        )

    def step_bypass_toggle(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        bypass_spec = self._bypass_spec(plugin["plugin"])
        if bypass_spec is None:
            return StepResult("bypass_toggle", "unsupported", 0, detail="no bypass parameter found")
        binding = self.prepare_host(plugin)
        failures = 0
        values = [bypass_spec.minimum, bypass_spec.maximum, bypass_spec.minimum] * (BYPASS_TOGGLE_COUNT // 3 + 1)
        for value in values[:BYPASS_TOGGLE_COUNT]:
            try:
                self.bridge().plugin_layer.set_parameter(
                    track_index=binding.bridge_track_index,
                    plugin_name=plugin["plugin"],
                    parameter_name=bypass_spec.name,
                    value=value,
                )
            except Exception:
                failures += 1
            time.sleep(RAPID_FIRE_INTERVAL)
        status = "passed" if failures == 0 else "failed"
        return StepResult(
            "bypass_toggle",
            status,
            int((time.time() - started) * 1000),
            detail=f"{BYPASS_TOGGLE_COUNT - failures}/{BYPASS_TOGGLE_COUNT} toggles succeeded",
            error="" if failures == 0 else f"{failures} bypass toggle failures",
        )

    def step_slot_change(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        if plugin["host_kind"] != "standard_fx":
            return StepResult("slot_change", "unsupported", 0, detail="slot change only applies to standard FX hosts")
        try:
            binding = self.prepare_host(plugin)
            if not self.wait_for_visible_insert_slot(binding.loader_track_index, 1):
                return StepResult(
                    "slot_change",
                    "unsupported",
                    int((time.time() - started) * 1000),
                    detail="slot_1_not_visible_in_mixer",
                )
            load_result = self.load_plugin(plugin, secondary=False, slot=1)
            if not load_result.get("success"):
                return StepResult("slot_change", "failed", int((time.time() - started) * 1000), error=str(load_result.get("error", "slot1_insert_failed")))
            removed, remove_detail = self._remove_plugin_from_audio_slot(plugin, slot=0)
            if removed:
                return StepResult("slot_change", "passed", int((time.time() - started) * 1000), detail="loaded slot 1 and removed slot 0")
            return StepResult("slot_change", "failed", int((time.time() - started) * 1000), error=f"slot1_loaded_but_remove_failed:{remove_detail}")
        except Exception as exc:
            return StepResult("slot_change", "failed", int((time.time() - started) * 1000), error=str(exc))

    def step_multi_instance(self, plugin: dict[str, Any]) -> StepResult:
        if self.skip_multi_instance:
            return StepResult("multi_instance", "skipped", 0, detail="disabled by configuration")
        started = time.time()
        try:
            result = self.load_plugin(plugin, secondary=True, slot=0)
            if result.get("success"):
                return StepResult("multi_instance", "passed", int((time.time() - started) * 1000), detail="second instance loaded")
            return StepResult("multi_instance", "failed", int((time.time() - started) * 1000), error=str(result.get("error", "second_instance_failed")))
        except Exception as exc:
            return StepResult("multi_instance", "failed", int((time.time() - started) * 1000), error=str(exc))

    def step_remove_reinsert(self, plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        removed, remove_detail = self._remove_plugin_from_audio_slot(plugin, slot=0)
        if not removed:
            return StepResult("remove_reinsert", "failed", int((time.time() - started) * 1000), error=f"remove_failed:{remove_detail}")
        try:
            result = self.load_plugin(plugin, secondary=False, slot=0)
            if result.get("success"):
                return StepResult("remove_reinsert", "passed", int((time.time() - started) * 1000), detail="removed and reinserted")
            return StepResult("remove_reinsert", "failed", int((time.time() - started) * 1000), error=str(result.get("error", "reinsert_failed")))
        except Exception as exc:
            return StepResult("remove_reinsert", "failed", int((time.time() - started) * 1000), error=str(exc))

    def step_logic_health(self, _plugin: dict[str, Any]) -> StepResult:
        started = time.time()
        ok, detail = self.logic_health()
        return StepResult("logic_health", "passed" if ok else "failed", int((time.time() - started) * 1000), detail=detail, error="" if ok else detail)

    def run_step(self, plugin: dict[str, Any], step_name: str, report: RunReport) -> StepResult:
        if step_name == "cold_insert":
            return self.step_cold_insert(plugin)
        if step_name == "window_open":
            return self.step_window_open(plugin)
        if step_name == "parameter_sweep":
            return self.step_parameter_sweep(plugin)
        if step_name == "rapid_fire":
            return self.step_rapid_fire(plugin)
        if step_name == "boundary_probe":
            return self.step_boundary_probe(plugin, report)
        if step_name == "reopen_stress":
            return self.step_reopen_stress(plugin)
        if step_name == "bypass_toggle":
            return self.step_bypass_toggle(plugin)
        if step_name == "slot_change":
            return self.step_slot_change(plugin)
        if step_name == "multi_instance":
            return self.step_multi_instance(plugin)
        if step_name == "remove_reinsert":
            return self.step_remove_reinsert(plugin)
        if step_name == "logic_health":
            return self.step_logic_health(plugin)
        raise RuntimeError(f"unknown_step:{step_name}")

    def ensure_preflight(self, report: RunReport) -> bool:
        if self.dry_run:
            return True
        ok, detail = self.insert_surface_health()
        if ok:
            strip_count = 0
            try:
                strip_count = int(self.loader()._fast_strip_count())
            except Exception:
                strip_count = 0
            if strip_count >= PERIODIC_RESTART_INTERVAL:
                log("PRE-CHECK", f"clean_start_required: visible_strips={strip_count}", Ctx.amber)
                if not self.scheduled_restart(report):
                    return False
                ok, detail = self.insert_surface_health()
                if not ok:
                    log("PRE-CHECK", detail, Ctx.red)
                    return False
            log("PRE-CHECK", detail, Ctx.green)
            host_ok, host_detail = self.pre_host_probe()
            if host_ok:
                log("PRE-HOST", host_detail, Ctx.green)
                return True
            log("PRE-HOST", host_detail, Ctx.amber)
            if not self.recover_logic(report):
                return False
            host_ok, host_detail = self.pre_host_probe()
            if host_ok:
                log("PRE-HOST", host_detail, Ctx.green)
                return True
            log("PRE-HOST", host_detail, Ctx.red)
            return False
        log("PRE-CHECK", detail, Ctx.amber)
        # If Logic is alive but just missing the Mixer window, open it before full recovery
        if self.is_logic_alive() and "no_mixer" in detail:
            try:
                from logic_insert_plugin import _ensure_mixer_visible
                _ensure_mixer_visible()
                time.sleep(1.5)
            except Exception:
                pass
            ok2, detail2 = self.insert_surface_health()
            if ok2:
                log("PRE-CHECK", f"mixer_recovered: {detail2}", Ctx.green)
                host_ok, host_detail = self.pre_host_probe()
                if host_ok:
                    log("PRE-HOST", host_detail, Ctx.green)
                    return True
                log("PRE-HOST", host_detail, Ctx.amber)
                if not self.recover_logic(report):
                    return False
                host_ok, host_detail = self.pre_host_probe()
                if host_ok:
                    log("PRE-HOST", host_detail, Ctx.green)
                    return True
                log("PRE-HOST", host_detail, Ctx.red)
                return False
        recovered = self.recover_logic(report) if self.is_logic_alive() else self.launch_logic()
        if not recovered:
            return False
        host_ok, host_detail = self.pre_host_probe()
        if host_ok:
            log("PRE-HOST", host_detail, Ctx.green)
            return True
        log("PRE-HOST", host_detail, Ctx.red)
        return False

    def checkpoint(self, report: RunReport) -> None:
        summarize_report(report)
        payload = asdict(report)
        markdown = render_markdown(report)
        atomic_write_json(self.current_report_json_path, payload)
        atomic_write_text(self.current_report_md_path, markdown)
        if self.run_id:
            atomic_write_json(self.run_history_json_path(), payload)
            atomic_write_text(self.run_history_md_path(), markdown)

    def create_failure_lesson(self, plugin: str, steps: Sequence[dict[str, Any]]) -> str | None:
        failing_steps = [step for step in steps if step.get("status") == "failed"]
        if not failing_steps:
            return None
        if all((step.get("failure_kind") or "plugin") == "harness" for step in failing_steps):
            return None
        problem = "; ".join(
            f"{step['step']}: {step.get('error') or step.get('detail') or 'failed'}" for step in failing_steps
        )
        result = self.lessons.add_lesson(
            title=f"Overnight runner failure: {plugin}",
            scenario="Automated stress run — all steps failed",
            problem=problem,
            root_cause="Unknown — requires human investigation",
            fix=f"Re-run with --plugin '{plugin}' after Logic restart",
            guardrail=f"Do not use {plugin} in automated mix decisions until resolved",
            tags=["overnight", "automation", "stress-runner"],
            related_plugins=[plugin],
            resolved=False,
            source="overnight_runner_auto",
        )
        return result["lesson"]["id"]

    def run_plugin(self, plugin: dict[str, Any], report: RunReport, breaker: CircuitBreaker) -> PluginResult:
        theory_context = self.theory_context(plugin["plugin"])
        result = PluginResult(
            plugin_name=plugin["plugin"],
            priority_tier=plugin["priority_tier"],
            host_kind=plugin["host_kind"],
            theory_context=theory_context,
            started=utc_now(),
        )

        if self.dry_run:
            for step_name in DEFAULT_STEPS:
                result.add(StepResult(step_name, "skipped", 0, detail="dry-run"))
            result.skip_reason = "dry-run"
            result.finished = utc_now()
            return result

        log("PLUGIN", Ctx.bold(plugin["plugin"]), Ctx.cyan)
        log("DNA", f"role={theory_context['mixing_role']} z={theory_context['gibson_coordinates'].get('z')} use={theory_context['owsinski_use_case']}", Ctx.dim)
        insert_ready = True
        for step_name in DEFAULT_STEPS:
            if not insert_ready and step_name not in {"cold_insert", "logic_health"}:
                reason = result.skip_reason or "insert_ready_false"
                step = StepResult(step_name, "skipped", 0, detail=f"skipped: {reason}")
                result.add(step)
                self.log_event(
                    {
                        "type": "step",
                        "plugin": plugin["plugin"],
                        "step": step_name,
                        "status": step.status,
                        "detail": step.detail,
                        "error": step.error,
                        "failure_kind": step.failure_kind,
                        "theory_context": theory_context,
                    }
                )
                log(step_name, f"{Ctx.amber('SKIP')} {step.detail}", Ctx.dim)
                time.sleep(INTER_STEP_SLEEP)
                continue
            ok, _detail = self.logic_health()
            if not ok:
                result.logic_crashed = True
                if not self.recover_logic(report):
                    result.skip_reason = "logic_recovery_failed"
                    break
                result.recovered = True
            try:
                step = self.execute_step_with_retries(plugin, step_name, report)
            except Exception as exc:
                step = StepResult(step_name, "failed", 0, error=str(exc), failure_kind=self.classify_failure_kind(str(exc)))
            result.add(step)
            if step_name == "cold_insert" and not step.passed:
                insert_ready = False
                if step.failure_kind == "harness":
                    result.skip_reason = "cold_insert_harness_failure"
            elif step.failed and step.failure_kind == "harness" and step_name != "logic_health":
                insert_ready = False
                result.skip_reason = f"{step_name}_harness_failure"
            self.log_event(
                {
                    "type": "step",
                    "plugin": plugin["plugin"],
                    "step": step_name,
                    "status": step.status,
                    "detail": step.detail,
                    "error": step.error,
                    "failure_kind": step.failure_kind,
                    "theory_context": theory_context,
                }
            )
            if step.status in {"passed", "failed"}:
                breaker.record(step.passed)
            marker = Ctx.green("PASS") if step.passed else Ctx.amber(step.status.upper()) if step.unsupported else Ctx.red("FAIL")
            log(step_name, f"{marker} {step.detail or step.error or '-'}", Ctx.dim)
            if breaker.should_trip():
                ok, detail = self.logic_health()
                self.stress_helpers()._close_non_tracks_windows()
                event = {
                    "timestamp": utc_now(),
                    "failure_rate": breaker.failure_rate(),
                    "recent_results": list(breaker.results),
                    "logic_health": detail,
                    "outcome": "continue" if ok else "recover",
                }
                report.circuit_breaks.append(event)
                self.log_event({"type": "circuit_break", **event})
                log("CIRCUIT", "Failure rate >= 75%. Pausing 15s and rechecking Logic.", Ctx.amber)
                time.sleep(CIRCUIT_BREAKER_PAUSE)
                ok, _detail = self.logic_health()
                if not ok and not self.recover_logic(report):
                    result.skip_reason = "circuit_breaker_abort"
                    event["outcome"] = "abort"
                    break
                breaker.clear()
            time.sleep(INTER_STEP_SLEEP)

        if result.steps and all(step["status"] == "failed" for step in result.steps):
            result.failure_lesson_id = self.create_failure_lesson(plugin["plugin"], result.steps)
        result.finished = utc_now()
        start_dt = datetime.fromisoformat(result.started)
        end_dt = datetime.fromisoformat(result.finished)
        result.total_ms = int((end_dt - start_dt).total_seconds() * 1000)
        time.sleep(INTER_PLUGIN_SLEEP)
        return result

    def estimate_write_load(self, plugins: Sequence[dict[str, Any]], passes: int) -> dict[str, Any]:
        total_steps = len(plugins) * len(DEFAULT_STEPS) * passes
        total_writes = 0
        for plugin in plugins:
            param_count = len(self.parameter_records(plugin["plugin"]))
            sampled = param_count
            total_writes += sampled * 3
            total_writes += RAPID_FIRE_COUNT
            total_writes += min(sampled, 3) * len(BOUNDARY_VALUES)
            if self._bypass_spec(plugin["plugin"]) is not None:
                total_writes += BYPASS_TOGGLE_COUNT
        estimated_seconds = (total_steps * INTER_STEP_SLEEP) + (len(plugins) * passes * INTER_PLUGIN_SLEEP) + (total_writes * 0.08)
        return {
            "total_steps": total_steps,
            "total_writes": total_writes,
            "estimated_seconds": estimated_seconds,
        }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run an overnight production-grade stress sweep across Waves plugins.")
    parser.add_argument("--tier", type=int, action="append", metavar="N", help="Restrict to one or more priority tiers.")
    parser.add_argument("--plugin", metavar="NAME", help="Run one specific plugin.")
    parser.add_argument("--passes", type=int, default=1, help="Repeat the selected scope this many times.")
    parser.add_argument("--status", action="store_true", help="Print the last overnight report and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Plan only. No Logic calls.")
    parser.add_argument("--track", type=int, default=1, help="1-based Logic track number to use for primary audio FX work.")
    parser.add_argument("--session-size", type=int, default=5, help="Session size hint for compatibility with daytime ear queues.")
    parser.add_argument("--max-minutes", type=float, help="Stop gracefully after approximately this many minutes and write a final report.")
    parser.add_argument("--no-rebuild", action="store_true", help="Skip artifact rebuild after the run completes.")
    parser.add_argument("--max-plugins", type=int, help="Trim the scope for testing.")
    parser.add_argument("--skip-multi-instance", action="store_true", help="Skip second-track multi-instance loading.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Fortress repository root.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    report_md_path = args.root / "reports" / "overnight_report.md"
    if args.status:
        if report_md_path.exists():
            print(report_md_path.read_text(encoding="utf-8"))
            return 0
        print("No overnight report found.")
        return 1

    (args.root / "logs").mkdir(parents=True, exist_ok=True)
    (args.root / "reports").mkdir(parents=True, exist_ok=True)
    plugins = build_plugin_scope(args.root, tiers=args.tier, plugin_name=args.plugin, max_plugins=args.max_plugins)
    runner = OvernightRunner(
        args.root,
        dry_run=args.dry_run,
        track=args.track,
        session_size=args.session_size,
        max_minutes=args.max_minutes,
        no_rebuild=args.no_rebuild,
        max_plugins=args.max_plugins,
        skip_multi_instance=args.skip_multi_instance,
    )
    if not plugins:
        report = RunReport(
            run_id=datetime.now().strftime("overnight_%Y%m%d_%H%M%S"),
            started=utc_now(),
            finished=utc_now(),
            total_plugins=0,
            passes=args.passes,
            dry_run=args.dry_run,
            track=args.track,
            session_size=args.session_size,
            max_minutes=args.max_minutes,
            interrupted=False,
        )
        runner.set_run_context(report.run_id)
        runner.checkpoint(report)
        print("No plugins matched the selected scope.")
        return 1

    report = RunReport(
        run_id=datetime.now().strftime("overnight_%Y%m%d_%H%M%S"),
        started=utc_now(),
        total_plugins=len(plugins) * args.passes,
        passes=args.passes,
        dry_run=args.dry_run,
        track=args.track,
        session_size=args.session_size,
        max_minutes=args.max_minutes,
        plugins_selected=[row["plugin"] for row in plugins],
    )
    runner.set_run_context(report.run_id)

    print("")
    print(Ctx.bold("FORTRESS Overnight Runner"))
    print(Ctx.dim(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"))
    if args.dry_run:
        print(Ctx.amber("Dry run only. No Logic calls will be made."))
    print("")

    if args.dry_run:
        estimate = runner.estimate_write_load(plugins, args.passes)
        rule("DRY RUN PLAN")
        log("SCOPE", f"{len(plugins)} plugins x {args.passes} pass(es)", Ctx.cyan)
        log("PLAN", f"{estimate['total_steps']} step executions", Ctx.dim)
        log("PLAN", f"~{estimate['total_writes']} parameter writes", Ctx.dim)
        log("PLAN", f"Estimated runtime: ~{estimate['estimated_seconds'] / 3600:.2f} hours", Ctx.amber)
        for plugin in plugins:
            report.plugin_results.append(
                asdict(
                    PluginResult(
                        plugin_name=plugin["plugin"],
                        priority_tier=plugin["priority_tier"],
                        host_kind=plugin["host_kind"],
                        theory_context=runner.theory_context(plugin["plugin"]),
                        started=utc_now(),
                        finished=utc_now(),
                        skip_reason="dry-run",
                    )
                )
            )
        report.finished = utc_now()
        report.stop_reason = "dry-run"
        runner.checkpoint(report)
        return 0

    try:
        acquire_run_lock(args.root)
    except RuntimeError as exc:
        report.finished = utc_now()
        report.stop_reason = str(exc)
        runner.checkpoint(report)
        print(str(exc))
        return 1

    if not runner.ensure_preflight(report):
        report.finished = utc_now()
        report.stop_reason = "preflight_failed"
        runner.checkpoint(report)
        release_run_lock(args.root)
        print("Logic is not ready.")
        return 1

    breaker = CircuitBreaker()
    runner.log_event(
        {
            "type": "run_start",
            "plugins_total": report.total_plugins,
            "passes": report.passes,
            "track": report.track,
            "dry_run": report.dry_run,
            "selected_plugins": report.plugins_selected,
        }
    )
    rule("STARTING RUN")
    try:
        for pass_number in range(1, args.passes + 1):
            if args.passes > 1:
                rule(f"PASS {pass_number}/{args.passes}")
            for index, plugin in enumerate(plugins, start=1):
                if _INTERRUPTED:
                    report.stop_reason = "sigint"
                    break
                if runner.deadline_reached(report):
                    report.stop_reason = f"max_minutes_reached:{args.max_minutes}"
                    break
                log("PROGRESS", f"{index}/{len(plugins)} {plugin['plugin']}", Ctx.dim)
                plugin_result = runner.run_plugin(plugin, report, breaker)
                report.plugins_attempted += 1
                report.plugin_results.append(asdict(plugin_result))
                if report.plugins_attempted % CHECKPOINT_INTERVAL == 0:
                    runner.checkpoint(report)
                # Restart Logic every N plugins to prevent JXA slowdown from accumulated tracks
                if report.plugins_attempted % PERIODIC_RESTART_INTERVAL == 0:
                    runner.scheduled_restart(report)
            if _INTERRUPTED or report.stop_reason.startswith("max_minutes_reached"):
                break
    finally:
        report.finished = utc_now()
        report.interrupted = _INTERRUPTED
        if not report.stop_reason:
            report.stop_reason = "completed"
        runner.log_event(
            {
                "type": "run_finish",
                "plugins_attempted": report.plugins_attempted,
                "stop_reason": report.stop_reason,
                "interrupted": report.interrupted,
            }
        )
        runner.checkpoint(report)
        summarize_report(report)
        runner.rebuild_artifacts()
        release_run_lock(args.root)

    rule("MORNING REPORT")
    log("SUMMARY", f"Attempted: {report.plugins_attempted}", Ctx.cyan)
    log("SUMMARY", f"Passed: {report.plugins_passed}", Ctx.green)
    log("SUMMARY", f"Partial: {report.plugins_partial}", Ctx.amber)
    log("SUMMARY", f"Failed: {report.plugins_failed}", Ctx.red)
    log("SUMMARY", f"Crashed: {report.logic_crashes}", Ctx.amber if report.logic_crashes else Ctx.green)
    log("SUMMARY", f"Stop reason: {report.stop_reason}", Ctx.amber if report.stop_reason != 'completed' else Ctx.green)
    log("REPORT", str(args.root / "reports" / "overnight_report.md"), Ctx.cyan)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
