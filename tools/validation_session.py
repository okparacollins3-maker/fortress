#!/usr/bin/env python3
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Iterable


ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.mix.daily_validation_routine import DailyValidationRoutine


PLAN_JSON_PATH = ROOT / "research" / "validation_session_plan.json"
PLAN_MD_PATH = ROOT / "research" / "validation_session_plan.md"

HOST_POINTS = {
    "standard_fx": 1,
    "instrument": 2,
    "surround_or_multichannel": 3,
    "immersive": 3,
}
PRIORITY_POINTS = {
    "tier_1_critical": 100,
    "tier_2_important": 70,
    "tier_3_complete": 40,
}
CONFIDENCE_POINTS = {
    "low": 18,
    "medium": 9,
    "high": 0,
}


@dataclass(frozen=True)
class SessionCandidate:
    plugin: str
    priority_tier: str
    host_kind: str
    category: str
    manufacturer_family: str
    strategy_primary_role: str
    status: str
    research_confidence: str
    verified_by_ear: bool
    book_grounding_count: int
    manual_source_status: str
    dna_summary: str
    dna_manual_claim: str
    current_mixing_role: str
    current_depth: str
    book_grounding: tuple[dict[str, Any], ...]

    @property
    def host_points(self) -> int:
        return HOST_POINTS.get(self.host_kind, 2)


def _latest_status_rank(status: str) -> int:
    order = {
        "pending": 0,
        "load_failed": 1,
        "session_complete": 2,
        "validated_dossier": 3,
    }
    return order.get(status, 99)


def _candidate_base_score(candidate: SessionCandidate) -> int:
    score = PRIORITY_POINTS.get(candidate.priority_tier, 0)
    score += CONFIDENCE_POINTS.get(candidate.research_confidence, 0)
    score += 6 if candidate.status == "pending" else 2 if candidate.status == "load_failed" else 0
    score += 5 if candidate.manual_source_status != "manual_text" else 0
    score += 3 if candidate.book_grounding_count == 0 else 0
    score -= candidate.host_points * 3
    return score


def select_next_candidate(
    candidates: Iterable[SessionCandidate],
    selected: list[SessionCandidate],
    *,
    remaining_points: int,
    max_complex_hosts: int,
) -> SessionCandidate | None:
    selected_categories = {item.category for item in selected}
    selected_families = {item.manufacturer_family for item in selected if item.manufacturer_family}
    complex_hosts = sum(1 for item in selected if item.host_points >= 3)

    ranked: list[tuple[tuple[int, int, int, int, str], SessionCandidate]] = []
    for candidate in candidates:
        if candidate.host_points > remaining_points:
            continue
        if candidate.host_points >= 3 and complex_hosts >= max_complex_hosts:
            continue

        diversity_penalty = 0
        if candidate.category in selected_categories:
            diversity_penalty += 10
        if candidate.manufacturer_family and candidate.manufacturer_family in selected_families:
            diversity_penalty += 6
        if any(item.strategy_primary_role == candidate.strategy_primary_role for item in selected):
            diversity_penalty += 4

        rank = (
            -(_candidate_base_score(candidate) - diversity_penalty),
            candidate.host_points,
            _latest_status_rank(candidate.status),
            diversity_penalty,
            candidate.plugin.lower(),
        )
        ranked.append((rank, candidate))

    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0])
    return ranked[0][1]


def build_sessions(
    candidates: list[SessionCandidate],
    *,
    batch_budget: int = 4,
    max_plugins: int = 3,
    max_complex_hosts: int = 1,
) -> list[dict[str, Any]]:
    pool = list(candidates)
    sessions: list[dict[str, Any]] = []
    session_id = 1

    while pool:
        selected: list[SessionCandidate] = []
        remaining_points = batch_budget
        while len(selected) < max_plugins:
            next_candidate = select_next_candidate(
                pool,
                selected,
                remaining_points=remaining_points,
                max_complex_hosts=max_complex_hosts,
            )
            if next_candidate is None:
                break
            selected.append(next_candidate)
            pool.remove(next_candidate)
            remaining_points -= next_candidate.host_points

        if not selected:
            selected.append(pool.pop(0))

        estimated_minutes = 15 + sum(25 if item.host_points >= 2 else 20 for item in selected)
        estimated_minutes += max(0, len(selected) - 1) * 7
        sessions.append(
            {
                "session_id": session_id,
                "plugin_count": len(selected),
                "total_points": sum(item.host_points for item in selected),
                "estimated_minutes": estimated_minutes,
                "plugins": [
                    {
                        "plugin": item.plugin,
                        "priority_tier": item.priority_tier,
                        "host_kind": item.host_kind,
                        "host_points": item.host_points,
                        "category": item.category,
                        "manufacturer_family": item.manufacturer_family,
                        "strategy_primary_role": item.strategy_primary_role,
                        "research_confidence": item.research_confidence,
                        "current_mixing_role": item.current_mixing_role,
                        "current_depth": item.current_depth,
                        "dna_summary": item.dna_summary,
                        "dna_manual_claim": item.dna_manual_claim,
                        "book_grounding": list(item.book_grounding[:2]),
                    }
                    for item in selected
                ],
            }
        )
        session_id += 1

    return sessions


class ValidationSessionSupervisor:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else ROOT
        self.routine = DailyValidationRoutine(self.root)
        self.explicit_map = json.loads((self.root / "data/waves_explicit_theory_map.json").read_text())
        self._explicit_lookup = {entry["plugin"]: entry for entry in self.explicit_map["plugins"]}

    def candidate_pool(self, *, include_load_failed: bool = True) -> list[SessionCandidate]:
        plan = self.routine.build_plan()
        candidates: list[SessionCandidate] = []
        for item in plan["plugins"]:
            if item["status"] in {"validated_dossier", "session_complete"}:
                continue
            if item["status"] == "load_failed" and not include_load_failed:
                continue

            explicit = self._explicit_lookup[item["plugin"]]
            harvest = explicit.get("research_harvest", {})
            coordinate = explicit.get("gibson_coordinate_map", {})
            candidates.append(
                SessionCandidate(
                    plugin=item["plugin"],
                    priority_tier=item["priority_tier"],
                    host_kind=item["host_kind"],
                    category=item.get("category") or explicit.get("category", "unknown"),
                    manufacturer_family=explicit.get("manufacturer_family", ""),
                    strategy_primary_role=item["strategy_primary_role"],
                    status=item["status"],
                    research_confidence=explicit.get("research_confidence", "medium"),
                    verified_by_ear=bool(explicit.get("verified_by_ear", False)),
                    book_grounding_count=len(harvest.get("book_grounding", [])),
                    manual_source_status=harvest.get("manual_source_status", "missing"),
                    dna_summary=self.routine.plugin_context(item["plugin"])["dna_summary"],
                    dna_manual_claim=self.routine.plugin_context(item["plugin"])["dna_manual_claim"],
                    current_mixing_role=explicit.get("mixing_role", "unknown"),
                    current_depth=coordinate.get("z_label", "unknown"),
                    book_grounding=tuple(harvest.get("book_grounding", [])),
                )
            )
        return candidates

    def build_session_plan(
        self,
        *,
        batch_budget: int = 4,
        max_plugins: int = 3,
        max_complex_hosts: int = 1,
        include_load_failed: bool = True,
    ) -> dict[str, Any]:
        candidates = self.candidate_pool(include_load_failed=include_load_failed)
        sessions = build_sessions(
            candidates,
            batch_budget=batch_budget,
            max_plugins=max_plugins,
            max_complex_hosts=max_complex_hosts,
        )

        next_session_id = sessions[0]["session_id"] if sessions else None
        summary = {
            "remaining_plugins": len(candidates),
            "planned_sessions": len(sessions),
            "next_session_id": next_session_id,
            "batch_budget": batch_budget,
            "max_plugins": max_plugins,
            "max_complex_hosts": max_complex_hosts,
            "estimated_days_remaining": len(sessions),
            "estimated_completion_date": (
                (date.today() + timedelta(days=len(sessions))).isoformat()
                if sessions
                else date.today().isoformat()
            ),
        }
        return {
            "version": 1,
            "description": "Low-burnout validation roadmap for all remaining Fortress plugin ear-validation sessions.",
            "burnout_safeguards": {
                "max_plugins_per_session": max_plugins,
                "batch_budget": batch_budget,
                "max_complex_hosts_per_session": max_complex_hosts,
                "stop_after_two_blockers": True,
                "default_break_minutes": 7,
            },
            "summary": summary,
            "sessions": sessions,
        }

    def render_markdown(self, payload: dict[str, Any], preview_sessions: int = 8) -> str:
        lines = [
            "# Validation Session Plan",
            "",
            f"- Remaining plugins: `{payload['summary']['remaining_plugins']}`",
            f"- Planned sessions: `{payload['summary']['planned_sessions']}`",
            f"- Next session: `{payload['summary']['next_session_id']}`",
            f"- Estimated completion: `{payload['summary']['estimated_completion_date']}`",
            "",
            "## Burnout Safeguards",
            "",
            f"- Max plugins/session: `{payload['burnout_safeguards']['max_plugins_per_session']}`",
            f"- Session point budget: `{payload['burnout_safeguards']['batch_budget']}`",
            f"- Max complex hosts/session: `{payload['burnout_safeguards']['max_complex_hosts_per_session']}`",
            f"- Stop after two blockers: `{payload['burnout_safeguards']['stop_after_two_blockers']}`",
            "",
        ]
        for session in payload["sessions"][:preview_sessions]:
            lines.append(f"## Session {session['session_id']}")
            lines.append("")
            lines.append(
                f"- Plugin count: `{session['plugin_count']}` | Points: `{session['total_points']}` | Estimated minutes: `{session['estimated_minutes']}`"
            )
            for plugin in session["plugins"]:
                lines.append(
                    f"- `{plugin['plugin']}` | `{plugin['priority_tier']}` | `{plugin['host_kind']}` | role `{plugin['current_mixing_role']}` | depth `{plugin['current_depth']}`"
                )
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def write_plan(self, payload: dict[str, Any]) -> None:
        PLAN_JSON_PATH.write_text(json.dumps(payload, indent=2))
        PLAN_MD_PATH.write_text(self.render_markdown(payload))

    def latest_session_result(self, plugin_name: str) -> dict[str, Any] | None:
        latest = self.routine.latest_session_by_plugin()
        return latest.get(plugin_name)

    def should_stop_early(
        self,
        results: list[dict[str, Any]],
        *,
        started_at: float,
        max_session_minutes: int,
        blocker_limit: int = 2,
    ) -> bool:
        blocker_count = 0
        for result in results:
            if result.get("session_status") == "load_failed":
                blocker_count += 1
                continue
            trust = result.get("answers", {}).get("trust_recommendation")
            if trust == "BLOCK":
                blocker_count += 1
        elapsed_minutes = (time.time() - started_at) / 60
        return blocker_count >= blocker_limit or elapsed_minutes >= max_session_minutes

    def print_session(self, session: dict[str, Any]) -> None:
        print(f"Session {session['session_id']}")
        print(f"Plugins: {session['plugin_count']} | Points: {session['total_points']} | Estimated minutes: {session['estimated_minutes']}")
        print("")
        for index, plugin in enumerate(session["plugins"], start=1):
            print(f"[{index}] {plugin['plugin']}")
            print(f"  Host: {plugin['host_kind']} | Tier: {plugin['priority_tier']} | Role: {plugin['current_mixing_role']} | Depth: {plugin['current_depth']}")
            print(f"  DNA: {plugin['dna_summary']}")
            print(f"  Manual claim: {plugin['dna_manual_claim']}")
            for grounding in plugin.get("book_grounding", [])[:2]:
                print(f"  Book: {grounding['title']} | keywords={','.join(grounding['keywords'])}")
            print("")

    def start_session(
        self,
        session: dict[str, Any],
        *,
        skip_load: bool = False,
        audio_track_index: int = 0,
        revisit: bool = False,
        max_session_minutes: int = 95,
    ) -> int:
        print("Accuracy mode: stop after two blockers or when the session time limit is reached.")
        print("")
        self.print_session(session)

        results: list[dict[str, Any]] = []
        started_at = time.time()
        for index, plugin in enumerate(session["plugins"], start=1):
            command = [
                sys.executable,
                str(self.root / "daily_plugin_validation.py"),
                "--plugin",
                plugin["plugin"],
                "--audio-track-index",
                str(audio_track_index),
            ]
            if skip_load:
                command.append("--skip-load")
            if revisit:
                command.append("--revisit")

            print(f"Starting {plugin['plugin']} ({index}/{session['plugin_count']})")
            completed = subprocess.run(command, cwd=self.root, check=False)
            latest = self.latest_session_result(plugin["plugin"])
            if latest is not None:
                results.append(latest)
            if completed.returncode != 0:
                print(f"Validation exited nonzero for {plugin['plugin']}: {completed.returncode}")

            if self.should_stop_early(results, started_at=started_at, max_session_minutes=max_session_minutes):
                print("")
                print("Session stopped early to protect listening accuracy.")
                return 1

            if index < session["plugin_count"]:
                input("Take a 7-minute break. Press Enter when you are ready for the next plugin...")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Supervise low-burnout Fortress validation sessions.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan = subparsers.add_parser("plan", help="Build and write the full validation session roadmap.")
    plan.add_argument("--batch-budget", type=int, default=4)
    plan.add_argument("--max-plugins", type=int, default=3)
    plan.add_argument("--max-complex-hosts", type=int, default=1)
    plan.add_argument("--exclude-load-failed", action="store_true")

    status = subparsers.add_parser("status", help="Show the current session roadmap summary.")
    status.add_argument("--batch-budget", type=int, default=4)
    status.add_argument("--max-plugins", type=int, default=3)
    status.add_argument("--max-complex-hosts", type=int, default=1)

    show = subparsers.add_parser("show", help="Show a specific or next planned validation session.")
    show.add_argument("--session-id", type=int)
    show.add_argument("--batch-budget", type=int, default=4)
    show.add_argument("--max-plugins", type=int, default=3)
    show.add_argument("--max-complex-hosts", type=int, default=1)

    start = subparsers.add_parser("start", help="Run the next or specified validation session.")
    start.add_argument("--session-id", type=int)
    start.add_argument("--batch-budget", type=int, default=4)
    start.add_argument("--max-plugins", type=int, default=3)
    start.add_argument("--max-complex-hosts", type=int, default=1)
    start.add_argument("--skip-load", action="store_true")
    start.add_argument("--audio-track-index", type=int, default=0)
    start.add_argument("--revisit", action="store_true")
    start.add_argument("--max-session-minutes", type=int, default=95)
    return parser


def _pick_session(payload: dict[str, Any], session_id: int | None) -> dict[str, Any]:
    sessions = payload["sessions"]
    if not sessions:
        raise SystemExit("no_pending_validation_sessions")
    if session_id is None:
        return sessions[0]
    for session in sessions:
        if session["session_id"] == session_id:
            return session
    raise SystemExit(f"unknown_session_id:{session_id}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    supervisor = ValidationSessionSupervisor(ROOT)

    payload = supervisor.build_session_plan(
        batch_budget=getattr(args, "batch_budget", 4),
        max_plugins=getattr(args, "max_plugins", 3),
        max_complex_hosts=getattr(args, "max_complex_hosts", 1),
        include_load_failed=not getattr(args, "exclude_load_failed", False),
    )

    if args.command == "plan":
        supervisor.write_plan(payload)
        print(json.dumps(payload["summary"], indent=2))
        print(f"wrote {PLAN_JSON_PATH}")
        print(f"wrote {PLAN_MD_PATH}")
        return 0

    if args.command == "status":
        print(json.dumps(payload["summary"], indent=2))
        if payload["sessions"]:
            print("")
            supervisor.print_session(payload["sessions"][0])
        return 0

    if args.command == "show":
        session = _pick_session(payload, args.session_id)
        supervisor.print_session(session)
        return 0

    if args.command == "start":
        session = _pick_session(payload, args.session_id)
        supervisor.write_plan(payload)
        return supervisor.start_session(
            session,
            skip_load=args.skip_load,
            audio_track_index=args.audio_track_index,
            revisit=args.revisit,
            max_session_minutes=args.max_session_minutes,
        )

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
