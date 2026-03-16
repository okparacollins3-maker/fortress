from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from src.logic.reliability import JsonStateStore, ReliableExecutor, RetryPolicy, classify_error


class LogicBusyError(Exception):
    pass


class ValidationError(Exception):
    pass


@dataclass
class FlakyExecutor:
    failures_before_success: int
    error_factory: Callable[[], Exception]
    calls: int = 0
    commands: list[dict] = field(default_factory=list)

    def execute(self, command: dict) -> str:
        self.calls += 1
        self.commands.append(command)
        if self.calls <= self.failures_before_success:
            raise self.error_factory()
        return "ok"


def test_classify_error() -> None:
    assert classify_error(ValidationError()).value == "validation"
    assert classify_error(LogicBusyError()).value == "transient"
    assert classify_error(RuntimeError()).value == "fatal"


def test_reliable_executor_retries_transient(tmp_path: Path) -> None:
    flaky = FlakyExecutor(2, LogicBusyError)
    store = JsonStateStore(tmp_path / "state" / "reliability.json")
    executor = ReliableExecutor(
        executor=flaky,
        state_store=store,
        retry_policy=RetryPolicy(transient_retries=3, retry_delay_seconds=0.01),
    )
    result = executor.execute({"intent": "playback"})
    assert result == "ok"
    assert flaky.calls == 3

    state = store.load()
    assert state.consecutive_failures == 0
    assert state.last_successful_command == {"intent": "playback"}
    assert len(state.events) >= 3


def test_reliable_executor_persists_failure(tmp_path: Path) -> None:
    flaky = FlakyExecutor(5, ValidationError)
    store = JsonStateStore(tmp_path / "state" / "reliability.json")
    executor = ReliableExecutor(
        executor=flaky,
        state_store=store,
        retry_policy=RetryPolicy(validation_retries=0, retry_delay_seconds=0.01),
    )
    try:
        executor.execute({"intent": "bad"})
        assert False, "Expected ValidationError"
    except ValidationError:
        pass

    state = store.load()
    assert state.consecutive_failures == 1
    assert state.last_successful_command is None
    assert state.events[-1]["outcome"] == "failure"
