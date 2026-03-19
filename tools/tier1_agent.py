#!/usr/bin/env python3.11
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.brain.lessons import LessonsLedger


TIER1_EAR_PRIORITY = [
    "API-2500",
    "Abbey Road RS124",
    "Abbey Road Saturator",
    "F6",
    "Clarity Vx",
    "L3-16",
    "SSLComp",
    "RVox",
    "Sibilance",
    "Vitamin",
    "CLA-2A",
    "dbx-160",
    "H-Reverb",
    "H-Comp",
    "SSL E-Channel",
    "Abbey Road Chambers",
    "L1",
    "L2",
    "LinMB",
    "LinEQ",
    "API-550",
    "API-560",
    "C1",
    "C4",
    "C6",
    "DeEsser",
    "RDeEsser",
    "RComp",
    "REQ",
    "H-EQ",
    "S1",
    "InPhase",
    "J37",
    "KramerTape",
    "MaxxBass",
    "RBass",
    "MV2",
    "RChannel",
    "RVerb",
    "Scheps Omni Channel",
    "Smack Attack",
    "SSL EV2 Channel",
    "TransX",
    "Vocal Rider",
    "WLM",
    "CLA MixHub",
    "CLA Vocals",
    "AudioTrack",
]
TIER1_EAR_ORDER = {plugin: index for index, plugin in enumerate(TIER1_EAR_PRIORITY)}

TRUST_PROMOTION_CRITERIA = {
    "sources_gte_2": "At least two authoritative sources are present.",
    "gibson_coordinates_present": "The explicit theory map provides x/y/z coordinates.",
    "owsinski_or_role_present": "The explicit theory map provides an Owsinski use-case or a mixing role.",
    "manual_confirmed": "The explicit theory map marks the plugin as manually reviewed.",
    "no_open_lessons": "No unresolved lesson currently blocks promotion.",
}


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


class Tier1AgentError(RuntimeError):
    """Raised when the tier-1 agent cannot continue safely."""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def progress_bar(completed: int, total: int, width: int = 24) -> str:
    if total <= 0:
        return "[no-data]"
    ratio = completed / total
    filled = max(0, min(width, int(round(ratio * width))))
    return "[" + "#" * filled + "-" * (width - filled) + f"] {completed}/{total}"


def default_command_runner(command: Sequence[str], cwd: Path) -> CommandResult:
    process = subprocess.run(
        list(command),
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    return CommandResult(
        returncode=process.returncode,
        stdout=process.stdout,
        stderr=process.stderr,
    )


class Tier1Agent:
    def __init__(
        self,
        root: Path = ROOT,
        *,
        dry_run: bool = False,
        command_runner: Callable[[Sequence[str], Path], CommandResult] = default_command_runner,
        input_reader: Callable[[str], str] = input,
    ) -> None:
        self.root = Path(root)
        self.dry_run = dry_run
        self.command_runner = command_runner
        self.input_reader = input_reader
        self.data_dir = self.root / "data"
        self.reports_dir = self.root / "reports"
        self.research_dir = self.root / "research"
        self.runtime_dir = self.root / "runtime" / "waves"
        self.progress_path = self.runtime_dir / "standard_fx_exhaustive.progress.jsonl"
        self.promotion_records_path = self.data_dir / "waves_manual_promotion_records.json"
        self.ear_records_path = self.data_dir / "waves_ear_verification_records.json"
        self.ear_sessions_path = self.research_dir / "tier1_ear_validation_sessions.jsonl"
        self.live_batch_report_path = self.reports_dir / "TIER1_LIVE_BATCH.json"
        self.lessons = LessonsLedger(
            registry_path=self.research_dir / "team_lessons.json",
            export_root=self.research_dir / "side_brain" / "books" / "team_lessons",
        )

    def load_json(self, path: Path, default: Any | None = None) -> Any:
        if not path.exists():
            return {} if default is None else default
        return json.loads(path.read_text(encoding="utf-8"))

    def save_json(self, path: Path, payload: Any) -> None:
        if self.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def append_jsonl(self, path: Path, payload: dict[str, Any]) -> None:
        if self.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload) + "\n")

    def load_live_batch_report(self) -> dict[str, Any]:
        payload = self.load_json(
            self.live_batch_report_path,
            {
                "version": 1,
                "description": "Tier-1 live batch report written by tier1_agent using overnight_runner proofs.",
                "updated_at": utc_now(),
                "summary": {"runs": 0, "passed": 0, "partial": 0, "failed": 0},
                "runs": [],
            },
        )
        payload.setdefault("runs", [])
        return payload

    def save_live_batch_report(self, payload: dict[str, Any]) -> None:
        runs = payload.get("runs", [])
        payload["updated_at"] = utc_now()
        payload["summary"] = {
            "runs": len(runs),
            "passed": sum(1 for row in runs if row.get("status") == "passed"),
            "partial": sum(1 for row in runs if row.get("status") == "partial"),
            "failed": sum(1 for row in runs if row.get("status") == "failed"),
            "crashed": sum(1 for row in runs if row.get("status") == "crashed"),
        }
        self.save_json(self.live_batch_report_path, payload)

    def gate_payload(self) -> dict[str, Any]:
        return self.load_json(self.reports_dir / "TIER1_NO_EXCUSES_GATE.json", {"summary": {}, "plugins": []})

    def gate_rows(self) -> list[dict[str, Any]]:
        return list(self.gate_payload().get("plugins", []))

    def gate_lookup(self) -> dict[str, dict[str, Any]]:
        return {row["plugin"]: row for row in self.gate_rows()}

    def certification_payload(self) -> dict[str, Any]:
        return self.load_json(self.reports_dir / "TIER1_CERTIFICATION_CHECKLIST.json", {"summary": {}, "plugins": []})

    def certification_rows(self) -> list[dict[str, Any]]:
        return list(self.certification_payload().get("plugins", []))

    def certification_lookup(self) -> dict[str, dict[str, Any]]:
        return {row["plugin"]: row for row in self.certification_rows()}

    def reverse_lookup(self) -> dict[str, dict[str, Any]]:
        payload = self.load_json(self.data_dir / "waves_reverse_engineering_map.json", {"plugins": []})
        return {row["plugin"]: row for row in payload.get("plugins", [])}

    def explicit_lookup(self) -> dict[str, dict[str, Any]]:
        payload = self.load_json(self.data_dir / "waves_explicit_theory_map.json", {"plugins": []})
        return {row["plugin"]: row for row in payload.get("plugins", [])}

    def semantic_lookup(self) -> dict[str, dict[str, Any]]:
        payload = self.load_json(self.research_dir / "waves_manual_semantic_review.json", {"plugins": []})
        return {row["plugin"]: row for row in payload.get("plugins", [])}

    def load_promotion_records(self) -> dict[str, Any]:
        payload = self.load_json(
            self.promotion_records_path,
            {
                "version": 1,
                "description": "Tier-1 autonomy promotion records for trusted manual usage.",
                "updated_at": utc_now(),
                "summary": {"approved": 0},
                "plugins": [],
            },
        )
        payload.setdefault("plugins", [])
        return payload

    def save_promotion_records(self, payload: dict[str, Any]) -> None:
        approved = [entry for entry in payload.get("plugins", []) if entry.get("status") == "approved"]
        payload["updated_at"] = utc_now()
        payload["summary"] = {"approved": len(approved)}
        payload["plugins"] = sorted(payload.get("plugins", []), key=lambda item: item["plugin"].lower())
        self.save_json(self.promotion_records_path, payload)

    def load_ear_records(self) -> dict[str, Any]:
        payload = self.load_json(
            self.ear_records_path,
            {
                "version": 1,
                "description": "Tier-1 ear-verification records written by the tier1_agent.",
                "updated_at": utc_now(),
                "summary": {"approved": 0, "rejected": 0},
                "plugins": [],
            },
        )
        payload.setdefault("plugins", [])
        return payload

    def save_ear_records(self, payload: dict[str, Any]) -> None:
        approved = sum(1 for entry in payload.get("plugins", []) if entry.get("status") == "approved")
        rejected = sum(1 for entry in payload.get("plugins", []) if entry.get("status") == "rejected")
        payload["updated_at"] = utc_now()
        payload["summary"] = {"approved": approved, "rejected": rejected}
        payload["plugins"] = sorted(payload.get("plugins", []), key=lambda item: item["plugin"].lower())
        self.save_json(self.ear_records_path, payload)

    def open_lessons_for_plugin(self, plugin: str) -> list[dict[str, Any]]:
        lessons = self.lessons.load().get("lessons", [])
        return [
            lesson
            for lesson in lessons
            if plugin in lesson.get("related_plugins", []) and not lesson.get("resolved", False)
        ]

    def latest_live_progress(self, plugin: str) -> dict[str, Any] | None:
        if not self.progress_path.exists():
            return None
        latest = None
        for line in self.progress_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if payload.get("plugin") == plugin:
                latest = payload
        return latest

    def live_progress_passed(self, payload: dict[str, Any] | None) -> bool:
        if not payload:
            return False
        if payload.get("status") != "complete":
            return False
        failures = payload.get("plugin_control_failures", payload.get("control_failures", 0))
        return int(failures or 0) == 0

    def tier1_live_batch_targets(self, batch_size: int, plugin: str | None = None) -> list[str]:
        rows = [row for row in self.gate_rows() if row.get("host_kind")]
        if plugin is not None:
            return [plugin]
        live_blockers = [row["plugin"] for row in rows if not row.get("live_control_passed")]
        proven = [row["plugin"] for row in rows if row.get("live_control_passed")]
        ordered = sorted(live_blockers, key=self.tier1_ear_order_key) + sorted(proven, key=self.tier1_ear_order_key)
        return ordered[:batch_size]

    def latest_overnight_report(self, previous: set[str]) -> dict[str, Any] | None:
        run_dir = self.reports_dir / "overnight_runs"
        if not run_dir.exists():
            return None
        current = {path.name: path for path in run_dir.glob("overnight_*.json")}
        new_paths = [path for name, path in current.items() if name not in previous]
        target: Path | None
        if new_paths:
            target = max(new_paths, key=lambda path: path.stat().st_mtime)
        elif current:
            target = max(current.values(), key=lambda path: path.stat().st_mtime)
        else:
            return None
        return self.load_json(target, {})

    @staticmethod
    def _process_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _run_overnight_subprocess(
        self,
        command: list[str],
        *,
        timeout_seconds: float,
    ) -> tuple[int, bool]:
        """Run overnight_runner as a child process with a hard wall-clock timeout.

        Returns (returncode, was_killed).
        Always cleans up the stale lock file after the child exits.

        If a non-default command_runner has been injected (e.g. in tests), delegate to it
        and return (returncode, False) — the injected runner controls the side effects.
        """
        if self.command_runner is not default_command_runner:
            result = self.command_runner(command, self.root)
            return result.returncode, False

        lock_path = self.root / "logs" / "overnight_runner.lock"
        proc = subprocess.Popen(
            command,
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        was_killed = False
        try:
            proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            was_killed = True
            try:
                proc.send_signal(signal.SIGTERM)
            except OSError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                proc.wait()

        # Clean up stale lock file left by the child (or a previously orphaned run).
        if lock_path.exists():
            try:
                payload = json.loads(lock_path.read_text(encoding="utf-8"))
                pid = int(payload.get("pid", 0) or 0)
                if pid == proc.pid or not self._process_alive(pid):
                    lock_path.unlink(missing_ok=True)
            except Exception:
                lock_path.unlink(missing_ok=True)

        return (proc.returncode or 0), was_killed

    def run_live_batch_phase(self, *, batch_size: int, plugin: str | None, max_minutes: float) -> int:
        targets = self.tier1_live_batch_targets(batch_size=batch_size, plugin=plugin)
        if not targets:
            print("Live batch phase: no targets.")
            return 0

        payload = self.load_live_batch_report()
        historical = {entry["plugin"]: entry for entry in payload.get("runs", [])}
        failures = 0

        for plugin_name in targets:
            # Idempotency: skip plugins that already have a recorded result.
            if plugin_name in historical:
                prior = historical[plugin_name]
                print(f"[live-batch] {plugin_name}  SKIP (already {prior.get('status', '?')} on {prior.get('updated_at', '?')})")
                if prior.get("status") not in {"passed", "partial"}:
                    failures += 1
                continue

            command = [
                sys.executable,
                str(self.root / "tools" / "overnight_runner.py"),
                "--plugin",
                plugin_name,
                "--max-plugins",
                "1",
                "--max-minutes",
                str(max_minutes),
            ]
            print(f"[live-batch] {plugin_name}")
            if self.dry_run:
                print("  DRY RUN " + " ".join(command))
                continue

            before_reports = {
                path.name
                for path in (self.reports_dir / "overnight_runs").glob("overnight_*.json")
            }
            # Hard wall-clock timeout = max_minutes * 1.5, plus a 60-second buffer for Logic launch.
            timeout_sec = max_minutes * 60.0 * 1.5 + 60.0
            returncode, was_killed = self._run_overnight_subprocess(command, timeout_seconds=timeout_sec)

            run_report = self.latest_overnight_report(before_reports) or {}
            unsupported_steps = sorted(
                step["step"]
                for plugin_row in run_report.get("plugin_results", [])
                if plugin_row.get("plugin_name") == plugin_name
                for step in plugin_row.get("steps", [])
                if step.get("status") in {"unsupported", "skipped"}
            )

            if was_killed:
                status = "crashed"
            elif returncode != 0 and not run_report:
                status = "crashed"
            elif int(run_report.get("plugins_passed", 0) or 0) >= 1 and int(run_report.get("plugins_failed", 0) or 0) == 0 and int(run_report.get("plugins_partial", 0) or 0) == 0:
                status = "passed"
            elif int(run_report.get("plugins_partial", 0) or 0) > 0:
                status = "partial"
            else:
                status = "failed"

            entry = {
                "plugin": plugin_name,
                "status": status,
                "command": command,
                "returncode": returncode,
                "was_killed": was_killed,
                "run_id": run_report.get("run_id"),
                "stop_reason": run_report.get("stop_reason"),
                "logic_crashes": int(run_report.get("logic_crashes", 0) or 0),
                "unsupported_steps": unsupported_steps,
                "updated_at": utc_now(),
            }
            historical[plugin_name] = entry
            payload["runs"] = sorted(historical.values(), key=lambda item: self.tier1_ear_order_key(item["plugin"]))
            self.save_live_batch_report(payload)

            if status == "passed":
                print(f"  PASS run={entry['run_id']} unsupported={', '.join(unsupported_steps) if unsupported_steps else 'none'}")
                continue

            failures += 1
            if status == "crashed":
                print(f"  CRASHED killed={was_killed} rc={returncode} run={entry['run_id']}")
            else:
                print(f"  {status.upper()} run={entry['run_id']} stop={entry['stop_reason']}")
        return 1 if failures else 0

    def render_status(self) -> str:
        gate = self.gate_payload()
        cert = self.certification_payload()
        live_batch = self.load_live_batch_report()
        rows = gate.get("plugins", [])
        summary = gate.get("summary", {})
        total = int(summary.get("total_plugins", len(rows)))
        no_excuses_ready = int(summary.get("check_totals", {}).get("no_excuses_ready", 0))
        live_pass = int(summary.get("check_totals", {}).get("live_control_passed", 0))
        manual_trusted = int(summary.get("check_totals", {}).get("manual_trusted", 0))
        ear_verified = int(cert.get("summary", {}).get("check_totals", {}).get("ear_verified", 0))
        trust_gap = list(summary.get("blocker_buckets", {}).get("manual_trusted", []))
        live_gap = list(summary.get("blocker_buckets", {}).get("live_control_passed", []))
        cert_rows = [row for row in cert.get("plugins", []) if row.get("source") is not None]
        ear_gap = [row["plugin"] for row in cert_rows if not row.get("ear_verified") and row["plugin"] in self.gate_lookup()]
        promoted = self.load_promotion_records().get("summary", {}).get("approved", 0)
        ear_records = self.load_ear_records().get("summary", {})
        live_batch_summary = live_batch.get("summary", {})
        next_ear = self.ear_targets(session_size=5)
        return "\n".join(
            [
                "FORTRESS Tier-1 Agent",
                "",
                f"No-excuses ready : {progress_bar(no_excuses_ready, total)}",
                f"Manual trusted   : {progress_bar(manual_trusted, total)}",
                f"Live control     : {progress_bar(live_pass, total)}",
                f"Ear verified     : {progress_bar(ear_verified, total)}",
                "",
                f"Promotion records: {promoted}",
                f"Ear records      : approved={ear_records.get('approved', 0)} rejected={ear_records.get('rejected', 0)}",
                f"Live batch runs  : passed={live_batch_summary.get('passed', 0)} partial={live_batch_summary.get('partial', 0)} failed={live_batch_summary.get('failed', 0)} crashed={live_batch_summary.get('crashed', 0)}",
                "",
                f"Trust blockers   : {', '.join(trust_gap) if trust_gap else 'none'}",
                f"Live blockers    : {', '.join(live_gap) if live_gap else 'none'}",
                f"Next ear queue   : {', '.join(next_ear) if next_ear else 'none'}",
                f"Ear backlog      : {len(ear_gap)}",
            ]
        )

    def print_status(self) -> None:
        print(self.render_status())

    def rebuild_artifacts(self) -> None:
        commands = [
            [sys.executable, str(self.root / "tools" / "build_trusted_manual_brain.py")],
            [sys.executable, str(self.root / "tools" / "build_waves_plugin_dna.py")],
            [sys.executable, str(self.root / "tools" / "build_waves_research_checklist.py")],
            [sys.executable, str(self.root / "tools" / "build_waves_reverse_engineering_map.py")],
            [sys.executable, str(self.root / "tools" / "build_tier1_certification_checklist.py")],
            [sys.executable, str(self.root / "tools" / "build_tier1_scan_review.py")],
            [sys.executable, str(self.root / "tools" / "build_tier1_no_excuses_gate.py")],
        ]
        if self.dry_run:
            print("DRY RUN rebuild:")
            for command in commands:
                print("  " + " ".join(command))
            return
        for command in commands:
            result = self.command_runner(command, self.root)
            if result.returncode != 0:
                raise Tier1AgentError(
                    f"artifact_rebuild_failed:{' '.join(command)}\n{result.stdout}\n{result.stderr}".strip()
                )

    def evaluate_trust_candidate(self, plugin: str) -> dict[str, Any]:
        reverse = self.reverse_lookup().get(plugin, {})
        explicit = self.explicit_lookup()[plugin]
        blocking_lessons = self.open_lessons_for_plugin(plugin)
        coordinates = reverse.get("theory_grounding", {}).get("gibson_coordinate_map") or explicit.get("gibson_coordinate_map", {})
        authoritative_sources = list(explicit.get("authoritative_sources", []))
        mixing_role = explicit.get("mixing_role") or reverse.get("theory_grounding", {}).get("mixing_role")
        owsinski_use_case = explicit.get("decision_logic", {}).get("use_when", "")
        criteria = {
            "sources_gte_2": len(authoritative_sources) >= 2,
            "gibson_coordinates_present": all(axis in coordinates for axis in ("x", "y", "z")),
            "owsinski_or_role_present": bool(owsinski_use_case or mixing_role),
            "manual_confirmed": bool(explicit.get("research_completion", {}).get("manual_reviewed")),
            "no_open_lessons": not blocking_lessons,
        }
        failures = [label for label, passed in criteria.items() if not passed]
        evidence_summary = {
            "authoritative_source_count": len(authoritative_sources),
            "authoritative_sources": authoritative_sources,
            "mixing_role": mixing_role,
            "owsinski_use_case": owsinski_use_case,
            "gibson_coordinate_map": {axis: coordinates.get(axis) for axis in ("x", "y", "z")},
            "open_lesson_ids": [lesson["id"] for lesson in blocking_lessons],
        }
        reason = (
            f"{evidence_summary['authoritative_source_count']} authoritative sources, "
            f"manual_confirmed={criteria['manual_confirmed']}, "
            f"mixing role {evidence_summary['mixing_role'] or 'none'}, "
            f"owsinski_use_case {evidence_summary['owsinski_use_case'] or 'none'}, Gibson coordinates "
            f"({coordinates.get('x')}, {coordinates.get('y')}, {coordinates.get('z')}), "
            "and no unresolved lessons are blocking promotion."
        )
        return {
            "plugin": plugin,
            "approved": not failures,
            "criteria": criteria,
            "failed_criteria": failures,
            "evidence_summary": evidence_summary,
            "reason": reason,
            "criteria_labels": {key: TRUST_PROMOTION_CRITERIA[key] for key in criteria},
        }

    def upsert_promotion_record(self, evaluation: dict[str, Any]) -> None:
        payload = self.load_promotion_records()
        records = {entry["plugin"]: entry for entry in payload.get("plugins", [])}
        records[evaluation["plugin"]] = {
            "plugin": evaluation["plugin"],
            "status": "approved",
            "trust_level": "HIGH",
            "promoted_by": "tier1_agent",
            "promotion_date": utc_now(),
            "reason": evaluation["reason"],
            "criteria": evaluation["criteria"],
            "failed_criteria": [],
            "evidence_summary": evaluation["evidence_summary"],
        }
        payload["plugins"] = list(records.values())
        self.save_promotion_records(payload)

    def upsert_ear_record(self, plugin: str, status: str, context: dict[str, Any]) -> None:
        payload = self.load_ear_records()
        records = {entry["plugin"]: entry for entry in payload.get("plugins", [])}
        records[plugin] = {
            "plugin": plugin,
            "status": status,
            "validated_by": "tier1_agent",
            "validation_date": utc_now(),
            "context": context,
        }
        payload["plugins"] = list(records.values())
        self.save_ear_records(payload)

    def create_failure_lesson(
        self,
        *,
        plugin: str,
        title: str,
        problem: str,
        root_cause: str,
        fix: str,
        guardrail: str,
        tags: Sequence[str],
        related_files: Sequence[str],
    ) -> dict[str, Any]:
        return self.lessons.add_lesson(
            title=title,
            scenario="Tier-1 certification pipeline",
            problem=problem,
            root_cause=root_cause,
            fix=fix,
            guardrail=guardrail,
            tags=tags,
            related_plugins=[plugin],
            related_files=related_files,
            source="tier1_agent",
        )

    def run_live_phase(self) -> int:
        targets = [row["plugin"] for row in self.gate_rows() if not row.get("live_control_passed")]
        if not targets:
            print("Live phase: no blockers.")
            return 0
        failures = 0
        for plugin in targets:
            command = [
                sys.executable,
                str(self.root / "waves_stress_runner.py"),
                "--plugin",
                plugin,
                "--skip-static",
                "--auto-open",
                "--allow-window-fallback",
                "--progress-jsonl",
                str(self.progress_path),
            ]
            print(f"[live] {plugin}")
            if self.dry_run:
                print("  DRY RUN " + " ".join(command))
                continue
            result = self.command_runner(command, self.root)
            progress = self.latest_live_progress(plugin)
            passed = self.live_progress_passed(progress)
            if passed:
                print(f"  PASS {plugin}")
                self.rebuild_artifacts()
                continue
            failures += 1
            root_cause = result.stderr.strip() or result.stdout.strip() or json.dumps(progress or {"status": "missing"})
            lesson = self.create_failure_lesson(
                plugin=plugin,
                title=f"Live control failed for {plugin}",
                problem=f"Tier-1 live control sweep did not complete cleanly for {plugin}.",
                root_cause=root_cause[:600],
                fix="Inspect reopen path, control aliases, and host-strip assumptions, then rerun the live sweep.",
                guardrail=f"Do not mark {plugin} tier-1 ready until the live sweep completes with zero plugin-level failures.",
                tags=["tier1", "live-control", "automation"],
                related_files=[
                    str(self.root / "waves_stress_runner.py"),
                    str(self.root / "logic_insert_robust.py"),
                    str(self.progress_path),
                ],
            )
            print(f"  FAIL {plugin} -> lesson {lesson['lesson']['id']}")
        return 1 if failures else 0

    def run_trust_phase(self) -> int:
        targets = [row["plugin"] for row in self.gate_rows() if not row.get("manual_trusted")]
        if not targets:
            print("Trust phase: no blockers.")
            return 0
        blocked = 0
        for plugin in targets:
            evaluation = self.evaluate_trust_candidate(plugin)
            print(f"[trust] {plugin}")
            if evaluation["approved"]:
                print(f"  APPROVED {evaluation['reason']}")
                if not self.dry_run:
                    self.upsert_promotion_record(evaluation)
                    self.rebuild_artifacts()
                continue
            blocked += 1
            missing = ", ".join(evaluation["failed_criteria"])
            print(f"  BLOCKED {missing}")
        return 1 if blocked else 0

    def tier1_ear_order_key(self, plugin: str) -> tuple[int, str]:
        return (TIER1_EAR_ORDER.get(plugin, 999), plugin.lower())

    def ear_targets(self, session_size: int | None = None, plugin: str | None = None) -> list[str]:
        gate = self.gate_lookup()
        cert = self.certification_lookup()
        if plugin is not None:
            return [plugin]
        ready = [
            row["plugin"]
            for row in self.gate_rows()
            if row.get("no_excuses_ready") and not cert.get(row["plugin"], {}).get("ear_verified", False)
        ]
        ready.sort(key=self.tier1_ear_order_key)
        if session_size is not None:
            ready = ready[:session_size]
        return ready

    def plugin_context(self, plugin: str) -> dict[str, Any]:
        reverse = self.reverse_lookup()[plugin]
        explicit = self.explicit_lookup()[plugin]
        semantic = self.semantic_lookup().get(plugin, {})
        coordinate_map = reverse.get("theory_grounding", {}).get("gibson_coordinate_map", {})
        return {
            "plugin": plugin,
            "host_kind": reverse.get("host_kind"),
            "mixing_role": explicit.get("mixing_role") or reverse.get("theory_grounding", {}).get("mixing_role"),
            "gibson_coordinate_map": {axis: coordinate_map.get(axis) for axis in ("x", "y", "z")},
            "manual_claim": reverse.get("manual_grounding", {}).get("overview") or semantic.get("manual_semantics", {}).get("overview", ""),
            "listen_for": explicit.get("decision_logic", {}).get("use_when", ""),
            "owsinski_use_case": explicit.get("decision_logic", {}).get("use_when", ""),
            "sonic_signature": explicit.get("character", {}).get("primary", ""),
            "underground_tweak": explicit.get("research_harvest", {}).get("underground_tweak", ""),
            "sources": list(explicit.get("authoritative_sources", [])),
            "book_grounding_count": len(reverse.get("theory_grounding", {}).get("book_grounding", [])),
            "manual_trusted": self.gate_lookup()[plugin].get("manual_trusted"),
            "live_control_passed": self.gate_lookup()[plugin].get("live_control_passed"),
        }

    def load_plugin_for_ear(self, plugin: str, audio_track_index: int) -> dict[str, Any]:
        from logic_insert_robust import LogicInsertLoader

        gate = self.gate_lookup()[plugin]
        host_kind = gate.get("host_kind", "standard_fx")
        loader = LogicInsertLoader(open_window_after_load=True)
        if host_kind == "standard_fx":
            return loader.load_plugin(plugin, track_index=audio_track_index, slot=0, slot_kind="audio_fx")
        if host_kind == "instrument":
            host = loader.create_software_instrument_track()
            track_index = int(host["track"]["track_index"])
            result = loader.load_plugin(plugin, track_index=track_index, slot_kind="instrument")
            result["host_creation"] = host
            return result
        if host_kind == "surround_or_multichannel":
            host = loader.create_surround_audio_track()
            track_index = int(host["track"]["track_index"])
            result = loader.load_plugin(plugin, track_index=track_index, slot=0, slot_kind="audio_fx")
            result["host_creation"] = host
            return result
        if host_kind == "immersive":
            host = loader.prepare_immersive_host_strip(probe_plugin=plugin)
            if not host.get("success"):
                return {"success": False, "error": host.get("error", "immersive_host_not_available"), "host_creation": host}
            track_index = int(host["track"]["track_index"])
            result = loader.load_plugin(plugin, track_index=track_index, slot=0, slot_kind="audio_fx")
            result["host_creation"] = host
            return result
        return {"success": False, "error": f"unsupported_host_kind:{host_kind}"}

    def run_ear_phase(self, *, session_size: int, plugin: str | None, audio_track_index: int, skip_load: bool) -> int:
        targets = self.ear_targets(session_size=session_size, plugin=plugin)
        if not targets:
            print("Ear phase: no ready plugins.")
            return 0
        failures = 0
        for plugin_name in targets:
            context = self.plugin_context(plugin_name)
            print(f"[ear] {plugin_name}")
            print(f"  mixing_role={context['mixing_role']}")
            print(f"  gibson_z={context['gibson_coordinate_map'].get('z')}")
            print(f"  sonic_signature={context['sonic_signature'] or 'unknown'}")
            print(f"  owsinski_use_case={context['owsinski_use_case'] or 'unknown'}")
            print(f"  underground_tweak={context['underground_tweak'] or 'none'}")
            print(f"  sources={', '.join(context['sources']) if context['sources'] else 'none'}")
            print(f"  manual={context['manual_claim'][:220]}")
            if self.dry_run:
                print("  DRY RUN load + wait for Y/N/S/Q")
                continue
            if not skip_load:
                load_result = self.load_plugin_for_ear(plugin_name, audio_track_index)
                if not load_result.get("success"):
                    failures += 1
                    lesson = self.create_failure_lesson(
                        plugin=plugin_name,
                        title=f"Ear session load failed for {plugin_name}",
                        problem=f"Tier-1 ear session could not load {plugin_name} in Logic.",
                        root_cause=json.dumps(load_result)[:600],
                        fix="Verify host type, insert path, and Logic session readiness before retrying the ear session.",
                        guardrail=f"Do not schedule {plugin_name} for ear verification until the Logic load path succeeds.",
                        tags=["tier1", "ear-validation", "load-failure"],
                        related_files=[
                            str(self.root / "logic_insert_robust.py"),
                            str(self.root / "daily_plugin_validation.py"),
                        ],
                    )
                    print(f"  LOAD FAIL -> lesson {lesson['lesson']['id']}")
                    continue
            verdict = self.input_reader("  Verdict [Y/N/S/Q]: ").strip().upper() or "S"
            while verdict not in {"Y", "N", "S", "Q"}:
                verdict = self.input_reader("  Verdict [Y/N/S/Q]: ").strip().upper() or "S"
            session_payload = {
                "timestamp_utc": utc_now(),
                "plugin": plugin_name,
                "verdict": verdict,
                "context": context,
            }
            self.append_jsonl(self.ear_sessions_path, session_payload)
            if verdict == "Q":
                print("  QUIT")
                self.rebuild_artifacts()
                break
            if verdict == "S":
                print("  SKIP")
                self.rebuild_artifacts()
                continue
            if verdict == "Y":
                self.upsert_ear_record(plugin_name, "approved", context)
                self.rebuild_artifacts()
                print("  APPROVED")
                continue
            difference = self.input_reader("  What did you hear differently? ").strip()
            self.upsert_ear_record(plugin_name, "rejected", context)
            lesson = self.create_failure_lesson(
                plugin=plugin_name,
                title=f"Ear validation rejected for {plugin_name}",
                problem=f"{plugin_name} did not match its current theory during tier-1 ear validation. Heard instead: {difference or 'No note provided.'}",
                root_cause=f"Ear verdict rejected the current theory for {plugin_name}. Difference noted: {difference or 'No note provided.'}",
                fix="Recheck manual semantics, theory grounding, recommended starting moves, and the mismatch note before retrying ear validation.",
                guardrail=f"Do not mark {plugin_name} ear-verified until a fresh listening pass matches the theory entry.",
                tags=["tier1", "ear-validation", "theory-mismatch"],
                related_files=[
                    str(self.root / "data" / "waves_explicit_theory_map.json"),
                    str(self.root / "data" / "waves_reverse_engineering_map.json"),
                    str(self.ear_records_path),
                ],
            )
            self.rebuild_artifacts()
            print(f"  REJECTED -> lesson {lesson['lesson']['id']}")
        return 1 if failures else 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Autonomous tier-1 certification agent for Fortress.")
    parser.add_argument("--phase", choices=["all", "live", "live_batch", "trust", "ear"], default="all")
    parser.add_argument("--status", action="store_true", help="Print current tier-1 state and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without writing files or touching Logic.")
    parser.add_argument("--batch-size", type=int, default=3, help="Maximum plugins to include in a tier-1 live batch.")
    parser.add_argument("--live-plugin", help="Run the tier-1 live batch path for one specific plugin.")
    parser.add_argument("--live-max-minutes", type=float, default=10.0, help="Per-plugin max minutes for tier-1 live batch runs.")
    parser.add_argument("--session-size", type=int, default=5, help="Maximum ear-verification items to run this session.")
    parser.add_argument("--ear-plugin", help="Run ear verification for one specific plugin.")
    parser.add_argument("--audio-track-index", type=int, default=0, help="Visible mixer strip index used for standard FX loading.")
    parser.add_argument("--skip-load", action="store_true", help="Do not auto-load the plugin during ear sessions.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Fortress repository root.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    selected_phase = args.phase
    if args.ear_plugin and selected_phase == "all":
        selected_phase = "ear"
    if args.live_plugin and selected_phase == "all":
        selected_phase = "live_batch"
    agent = Tier1Agent(root=args.root, dry_run=args.dry_run)

    if args.status:
        agent.print_status()
        return 0

    agent.print_status()
    print("")

    exit_codes: list[int] = []
    if selected_phase in {"all", "live"}:
        exit_codes.append(agent.run_live_phase())
        print("")
    if selected_phase in {"all", "live_batch"}:
        exit_codes.append(
            agent.run_live_batch_phase(
                batch_size=args.batch_size,
                plugin=args.live_plugin,
                max_minutes=args.live_max_minutes,
            )
        )
        print("")
    if selected_phase in {"all", "trust"}:
        exit_codes.append(agent.run_trust_phase())
        print("")
    if selected_phase in {"all", "ear"}:
        exit_codes.append(
            agent.run_ear_phase(
                session_size=args.session_size,
                plugin=args.ear_plugin,
                audio_track_index=args.audio_track_index,
                skip_load=args.skip_load,
            )
        )
        print("")

    agent.print_status()
    return 1 if any(code != 0 for code in exit_codes) else 0


if __name__ == "__main__":
    raise SystemExit(main())
