from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
import time
from typing import Any, Callable

from .bridge import CommandExecutor
from .safety import assert_safe_output_path


class ErrorLevel(Enum):
    VALIDATION = "validation"
    TRANSIENT = "transient"
    CRITICAL = "critical"
    FATAL = "fatal"


@dataclass(frozen=True)
class RetryPolicy:
    validation_retries: int = 0
    transient_retries: int = 2
    critical_retries: int = 1
    fatal_retries: int = 0
    retry_delay_seconds: float = 0.8


@dataclass
class ExecutionEvent:
    timestamp_utc: str
    command: dict[str, Any]
    outcome: str
    attempt: int
    level: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "timestamp_utc": self.timestamp_utc,
            "command": self.command,
            "outcome": self.outcome,
            "attempt": self.attempt,
            "level": self.level,
            "message": self.message,
        }


@dataclass
class ReliabilityState:
    last_successful_command: dict[str, Any] | None = None
    consecutive_failures: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class JsonStateStore:
    path: Path
    max_events: int = 400

    def load(self) -> ReliabilityState:
        if not self.path.exists():
            return ReliabilityState()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        return ReliabilityState(
            last_successful_command=payload.get("last_successful_command"),
            consecutive_failures=int(payload.get("consecutive_failures", 0)),
            events=list(payload.get("events", [])),
        )

    def save(self, state: ReliabilityState) -> None:
        safe_path = assert_safe_output_path(self.path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        trimmed_events = state.events[-self.max_events :]
        payload = {
            "last_successful_command": state.last_successful_command,
            "consecutive_failures": state.consecutive_failures,
            "events": trimmed_events,
        }
        safe_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _now_utc() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def classify_error(exc: Exception) -> ErrorLevel:
    name = exc.__class__.__name__
    if name == "ValidationError":
        return ErrorLevel.VALIDATION
    if name == "LogicBusyError":
        return ErrorLevel.TRANSIENT
    if name in {"LogicCrashedError", "AutomationCapabilityError"}:
        return ErrorLevel.CRITICAL
    return ErrorLevel.FATAL


def _allowed_retries(level: ErrorLevel, policy: RetryPolicy) -> int:
    if level == ErrorLevel.VALIDATION:
        return policy.validation_retries
    if level == ErrorLevel.TRANSIENT:
        return policy.transient_retries
    if level == ErrorLevel.CRITICAL:
        return policy.critical_retries
    return policy.fatal_retries


@dataclass
class ReliableExecutor(CommandExecutor):
    """
    Reliability wrapper around a command executor.

    Features:
    - Error-level aware retries
    - Persistent state and event journal
    - Optional health probe and critical recovery callback
    """

    executor: CommandExecutor
    state_store: JsonStateStore
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    health_probe: Callable[[], bool] | None = None
    critical_recovery: Callable[[], None] | None = None

    def _append_event(self, state: ReliabilityState, event: ExecutionEvent) -> None:
        state.events.append(event.as_dict())

    def _record_failure(
        self,
        *,
        state: ReliabilityState,
        command: dict[str, Any],
        level: ErrorLevel,
        attempt: int,
        message: str,
    ) -> None:
        state.consecutive_failures += 1
        self._append_event(
            state,
            ExecutionEvent(
                timestamp_utc=_now_utc(),
                command=command,
                outcome="failure",
                attempt=attempt,
                level=level.value,
                message=message,
            ),
        )

    def _record_success(
        self,
        *,
        state: ReliabilityState,
        command: dict[str, Any],
        attempt: int,
        message: str,
    ) -> None:
        state.consecutive_failures = 0
        state.last_successful_command = command
        self._append_event(
            state,
            ExecutionEvent(
                timestamp_utc=_now_utc(),
                command=command,
                outcome="success",
                attempt=attempt,
                level="none",
                message=message,
            ),
        )

    def execute(self, command: dict[str, Any]) -> str:
        state = self.state_store.load()

        if self.health_probe is not None and not self.health_probe():
            self._record_failure(
                state=state,
                command=command,
                level=ErrorLevel.CRITICAL,
                attempt=1,
                message="Health probe failed before execution",
            )
            self.state_store.save(state)
            raise RuntimeError("Health probe failed before execution")

        attempt = 0
        while True:
            attempt += 1
            try:
                result = self.executor.execute(command)
                self._record_success(
                    state=state,
                    command=command,
                    attempt=attempt,
                    message=str(result),
                )
                self.state_store.save(state)
                return result
            except Exception as exc:
                level = classify_error(exc)
                self._record_failure(
                    state=state,
                    command=command,
                    level=level,
                    attempt=attempt,
                    message=str(exc),
                )
                self.state_store.save(state)

                if level == ErrorLevel.CRITICAL and self.critical_recovery is not None:
                    self.critical_recovery()

                retries_allowed = _allowed_retries(level, self.retry_policy)
                if attempt >= retries_allowed + 1:
                    raise

                time.sleep(self.retry_policy.retry_delay_seconds)
