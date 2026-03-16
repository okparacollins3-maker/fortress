from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .plugin_dna import PluginDNALayer
from .strategy_layer import StrategyLayer


DEFAULT_ROOT = Path("/Users/dxxb/trap-machine/fortress")
EXPLICIT_MAP_PATH = DEFAULT_ROOT / "data/waves_explicit_theory_map.json"
MANUAL_DOSSIERS_PATH = DEFAULT_ROOT / "data/waves_manual_validated_dossiers.json"
QUESTIONS_PATH = DEFAULT_ROOT / "data/daily_plugin_validation_questions.json"
PLAN_PATH = DEFAULT_ROOT / "research/daily_plugin_validation_plan.json"
SESSIONS_JSONL_PATH = DEFAULT_ROOT / "research/daily_plugin_validation_sessions.jsonl"
SESSIONS_DIR = DEFAULT_ROOT / "research/daily_plugin_validation_sessions"
TRACKER_JSON_PATH = DEFAULT_ROOT / "research/daily_plugin_validation_tracker.json"
TRACKER_MD_PATH = DEFAULT_ROOT / "research/daily_plugin_validation_tracker.md"


PRIORITY_ORDER = {
    "tier_1_critical": 0,
    "tier_2_important": 1,
    "tier_3_complete": 2,
}


@dataclass(frozen=True)
class ValidationQuestion:
    id: str
    prompt: str
    kind: str
    options: tuple[str, ...] = ()
    default: str | None = None


class DailyValidationRoutine:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.explicit_map = json.loads((self.root / "data/waves_explicit_theory_map.json").read_text())
        self.manual_dossiers = json.loads((self.root / "data/waves_manual_validated_dossiers.json").read_text())
        self.questions_payload = json.loads((self.root / "data/daily_plugin_validation_questions.json").read_text())
        self.strategy = StrategyLayer(self.root)
        self.plugin_dna = PluginDNALayer(self.root)
        self._explicit_lookup = {entry["plugin"]: entry for entry in self.explicit_map["plugins"]}
        self._dossier_lookup = {entry["plugin"]: entry for entry in self.manual_dossiers["plugins"]}
        self.sessions_dir = self.root / "research/daily_plugin_validation_sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def ordered_plugins(self) -> list[dict[str, Any]]:
        plugins = list(self.explicit_map["plugins"])
        plugins.sort(key=lambda entry: (PRIORITY_ORDER.get(entry.get("priority_tier", ""), 99), entry["plugin"].lower()))
        return plugins

    def load_sessions(self) -> list[dict[str, Any]]:
        path = self.root / "research/daily_plugin_validation_sessions.jsonl"
        if not path.exists():
            return []
        sessions = []
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            sessions.append(json.loads(line))
        return sessions

    def latest_session_by_plugin(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for session in self.load_sessions():
            latest[session["plugin"]] = session
        return latest

    def build_plan(self) -> dict[str, Any]:
        latest = self.latest_session_by_plugin()
        ordered = []
        completed_count = 0
        for index, plugin in enumerate(self.ordered_plugins(), start=1):
            name = plugin["plugin"]
            host_kind = plugin.get("technical", {}).get("host_kind", "standard_fx")
            strategy_profile = self.strategy.get_plugin(name)
            if name in self._dossier_lookup:
                status = "validated_dossier"
                completed_count += 1
            elif name in latest and latest[name].get("session_status") == "complete":
                status = "session_complete"
                completed_count += 1
            elif name in latest and latest[name].get("session_status") == "load_failed":
                status = "load_failed"
            else:
                status = "pending"
            ordered.append(
                {
                    "order_index": index,
                    "plugin": name,
                    "priority_tier": plugin.get("priority_tier"),
                    "host_kind": host_kind,
                    "category": plugin.get("category"),
                    "subcategory": plugin.get("subcategory"),
                    "strategy_primary_role": strategy_profile.primary_strategy_role,
                    "status": status,
                    "last_session_date": latest.get(name, {}).get("session_date"),
                    "last_trust_recommendation": latest.get(name, {}).get("answers", {}).get("trust_recommendation"),
                }
            )

        next_pending = next((entry["plugin"] for entry in ordered if entry["status"] not in {"validated_dossier", "session_complete"}), None)
        plan = {
            "version": 1,
            "description": "Daily 2-hour Waves plugin validation routine plan across all 252 real runtime plugins.",
            "summary": {
                "total_plugins": len(ordered),
                "completed_plugins": completed_count,
                "remaining_plugins": len(ordered) - completed_count,
                "next_plugin": next_pending,
            },
            "plugins": ordered,
        }
        return plan

    def write_plan(self) -> dict[str, Any]:
        plan = self.build_plan()
        (self.root / "research/daily_plugin_validation_plan.json").write_text(json.dumps(plan, indent=2))
        self.write_tracker(plan)
        return plan

    def next_plugin(self) -> str | None:
        plan = self.build_plan()
        return plan["summary"]["next_plugin"]

    def plugin_context(self, plugin_name: str) -> dict[str, Any]:
        explicit = self._explicit_lookup[plugin_name]
        strategy_profile = self.strategy.get_plugin(plugin_name)
        dna_profile = self.plugin_dna.get_plugin(plugin_name)
        z_axis = explicit.get("gibson_3d", {}).get("z_axis_natural", "Depends")
        return {
            "plugin": plugin_name,
            "priority_tier": explicit.get("priority_tier"),
            "host_kind": explicit.get("technical", {}).get("host_kind", "standard_fx"),
            "category": explicit.get("category"),
            "subcategory": explicit.get("subcategory"),
            "primary_role_default": strategy_profile.primary_strategy_role,
            "z_axis_default": self._normalize_depth(z_axis),
            "dna_summary": dna_profile.sonic_summary,
            "dna_manual_claim": dna_profile.manual_claim,
            "dna_foreground_background": dna_profile.foreground_background,
            "role_choices": tuple(self.questions_payload["role_choices"]),
            "depth_choices": tuple(self.questions_payload["depth_choices"]),
            "trust_choices": tuple(self.questions_payload["trust_choices"]),
        }

    def questions_for_plugin(self, plugin_name: str) -> list[ValidationQuestion]:
        ctx = self.plugin_context(plugin_name)
        defaults = {
            "load_open_status": "ok",
            "vocal_fit": "3",
            "drum_fit": "3",
            "bass_fit": "3",
            "primary_role": ctx["primary_role_default"],
            "z_axis_effect": ctx["z_axis_default"],
            "trust_recommendation": "REVIEW",
            "notes": "",
        }
        questions = []
        for entry in self.questions_payload["questions"]:
            default = defaults.get(entry["id"], entry.get("default"))
            options = tuple(entry.get("options", []))
            if entry["id"] == "primary_role":
                options = ctx["role_choices"]
            elif entry["id"] == "z_axis_effect":
                options = ctx["depth_choices"]
            elif entry["id"] == "trust_recommendation":
                options = ctx["trust_choices"]
            questions.append(
                ValidationQuestion(
                    id=entry["id"],
                    prompt=entry["prompt"],
                    kind=entry["kind"],
                    options=options,
                    default=default,
                )
            )
        return questions

    def progress_bar(self, completed: int, total: int, width: int = 28) -> str:
        if total <= 0:
            return "[no-plugins]"
        ratio = completed / total
        filled = int(ratio * width)
        return "[" + "#" * filled + "-" * (width - filled) + f"] {completed}/{total} ({ratio:.1%})"

    def visual_block_bar(self, completed: int, total: int, width: int = 42) -> str:
        if total <= 0:
            return "░" * width
        ratio = completed / total
        filled = int(round(ratio * width))
        if completed > 0 and filled == 0:
            filled = 1
        return "█" * filled + "░" * (width - filled)

    def completed_sessions(self) -> list[dict[str, Any]]:
        return [session for session in self.load_sessions() if session.get("session_status") == "complete"]

    def current_streak_days(self) -> int:
        completed = self.completed_sessions()
        if not completed:
            return 0
        unique_days = sorted({session["session_date"] for session in completed}, reverse=True)
        streak = 0
        previous: date | None = None
        for day_str in unique_days:
            current = date.fromisoformat(day_str)
            if previous is None:
                previous = current
                streak = 1
                continue
            if previous - current == timedelta(days=1):
                streak += 1
                previous = current
                continue
            break
        return streak

    def latest_completed_session(self) -> dict[str, Any] | None:
        completed = self.completed_sessions()
        if not completed:
            return None
        return max(completed, key=lambda session: session.get("session_timestamp", ""))

    def latest_validated_dossier(self) -> dict[str, Any] | None:
        dossiers = self.manual_dossiers.get("plugins", [])
        if not dossiers:
            return None
        return max(dossiers, key=lambda entry: entry.get("validation_date", ""))

    def estimated_completion_date(self, remaining_plugins: int, today: date | None = None) -> date:
        today = today or date.today()
        return today + timedelta(days=remaining_plugins)

    def tracker_snapshot(self, plan: dict[str, Any] | None = None) -> dict[str, Any]:
        plan = plan or self.build_plan()
        summary = plan["summary"]
        completed = int(summary["completed_plugins"])
        total = int(summary["total_plugins"])
        remaining = int(summary["remaining_plugins"])
        latest = self.latest_completed_session()
        if latest is not None:
            today_label = f"{latest['plugin']} COMPLETE"
        else:
            latest_dossier = self.latest_validated_dossier()
            today_label = (
                f"{latest_dossier['plugin']} DOSSIER VALIDATED"
                if latest_dossier is not None
                else "No completed daily session yet"
            )
        streak_days = self.current_streak_days()
        completion_date = self.estimated_completion_date(remaining)
        progress_percent = round((completed / total) * 100, 1) if total else 0.0
        return {
            "title": "FORTRESS PLUGIN VALIDATION PROGRESS",
            "completed_plugins": completed,
            "total_plugins": total,
            "remaining_plugins": remaining,
            "progress_percent": progress_percent,
            "percentage_bar": "━" * 43 + f" {progress_percent:.1f}%" if total else "━" * 43 + " 0.0%",
            "block_bar": self.visual_block_bar(completed, total),
            "count_line": f"{completed}/{total}",
            "today_label": today_label,
            "streak_days": streak_days,
            "estimated_completion_date": completion_date.isoformat(),
            "estimated_completion_display": completion_date.strftime("%B %d, %Y"),
            "next_plugin": summary["next_plugin"],
            "next_session_label": (
                f"{summary['next_plugin']} (scheduled target for tomorrow at 7:00 PM)"
                if summary["next_plugin"]
                else "All plugins completed"
            ),
        }

    def render_tracker(self, plan: dict[str, Any] | None = None) -> str:
        tracker = self.tracker_snapshot(plan)
        return "\n".join(
            [
                tracker["title"],
                "",
                tracker["percentage_bar"],
                f"{tracker['block_bar']} {tracker['count_line']}",
                "",
                f"TODAY: {tracker['today_label']}",
                f"STREAK: {tracker['streak_days']} days",
                f"REMAINING: {tracker['remaining_plugins']} plugins",
                f"ESTIMATED COMPLETION: {tracker['estimated_completion_display']}",
                "",
                f"NEXT: {tracker['next_session_label']}",
            ]
        )

    def write_tracker(self, plan: dict[str, Any] | None = None) -> dict[str, Any]:
        tracker = self.tracker_snapshot(plan)
        TRACKER_JSON_PATH.write_text(json.dumps(tracker, indent=2))
        TRACKER_MD_PATH.write_text(self.render_tracker(plan) + "\n")
        return tracker

    def save_session(self, session: dict[str, Any]) -> None:
        jsonl_path = self.root / "research/daily_plugin_validation_sessions.jsonl"
        with jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(session) + "\n")
        slug = self._slugify(session["plugin"])
        (self.sessions_dir / f"{slug}.json").write_text(json.dumps(session, indent=2))
        self.write_plan()

    def create_session_record(
        self,
        plugin_name: str,
        *,
        session_status: str,
        answers: dict[str, str],
        load_result: dict[str, Any] | None,
    ) -> dict[str, Any]:
        ctx = self.plugin_context(plugin_name)
        now = datetime.now().isoformat(timespec="seconds")
        return {
            "plugin": plugin_name,
            "session_date": now.split("T")[0],
            "session_timestamp": now,
            "session_status": session_status,
            "priority_tier": ctx["priority_tier"],
            "host_kind": ctx["host_kind"],
            "category": ctx["category"],
            "subcategory": ctx["subcategory"],
            "dna_summary": ctx["dna_summary"],
            "dna_manual_claim": ctx["dna_manual_claim"],
            "dna_foreground_background": ctx["dna_foreground_background"],
            "answers": answers,
            "load_result": load_result,
        }

    def _slugify(self, value: str) -> str:
        return "".join(ch.lower() if ch.isalnum() else "_" for ch in value).strip("_")

    def _normalize_depth(self, z_axis: str) -> str:
        low = z_axis.lower()
        if "front" in low:
            return "front"
        if "back" in low:
            return "back"
        if "mid" in low or "middle" in low:
            return "mid"
        return "depends"
