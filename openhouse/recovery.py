"""Bounded recovery recipes whose success requires a verified operation."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from openhouse.bot_events import (
    BotEventName,
    BotEventStatus,
    EventBus,
    FailureClass,
)
from openhouse.failure_classification import (
    FailureClassification,
)


class RecoveryActionStatus(str, Enum):
    APPLIED = "applied"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    SKIPPED_BY_POLICY = "skipped_by_policy"


@dataclass(frozen=True)
class RecoveryActionResult:
    status: RecoveryActionStatus
    detail: str


@dataclass(frozen=True)
class RecoveryStep:
    action: str
    max_attempts: int = 1
    backoff_seconds: float = 0
    verify_after: bool = True


@dataclass
class RecoveryContext:
    source_url: str
    crawler_name: str
    classification: FailureClassification
    subject: Any = None
    pause_source: Callable[[], None] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return (
            f"{self.source_url}|{self.crawler_name}|"
            f"{self.classification.failure_class.value}"
        )


@dataclass(frozen=True)
class RecoveryOutcome:
    recovered: bool
    exhausted: bool
    results: tuple[RecoveryActionResult, ...]
    value: Any = None
    last_error: BaseException | None = None


class RecoveryLedger:
    """Small persisted attempt ledger that bounds retries across restarts."""

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        max_attempts_per_failure: int = 3,
    ) -> None:
        if max_attempts_per_failure < 1:
            raise ValueError("max_attempts_per_failure must be at least 1")
        self.path = Path(path) if path is not None else None
        self.max_attempts_per_failure = max_attempts_per_failure
        self._lock = threading.RLock()
        self._attempts = self._load()

    def _load(self) -> dict[str, int]:
        if self.path is None or not self.path.exists():
            return {}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            str(key): int(count)
            for key, count in value.items()
            if isinstance(count, int) and count >= 0
        }

    def _persist(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self._attempts, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def exhausted(self, key: str) -> bool:
        with self._lock:
            return self._attempts.get(key, 0) >= self.max_attempts_per_failure

    def record(self, key: str) -> int:
        with self._lock:
            count = self._attempts.get(key, 0) + 1
            self._attempts[key] = count
            self._persist()
            return count

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)
            self._persist()

    def count(self, key: str) -> int:
        with self._lock:
            return self._attempts.get(key, 0)


Handler = Callable[[RecoveryContext, RecoveryStep], RecoveryActionResult]


DEFAULT_RECIPES: dict[FailureClass, tuple[RecoveryStep, ...]] = {
    FailureClass.NETWORK: (
        RecoveryStep("backoff_retry", max_attempts=2, backoff_seconds=1),
    ),
    FailureClass.TIMEOUT: (RecoveryStep("backoff_retry", backoff_seconds=2),),
    FailureClass.BROWSER_CRASH: (
        RecoveryStep("restart_browser"),
        RecoveryStep("backoff_retry", backoff_seconds=1),
    ),
    FailureClass.PARSE_ERROR: (RecoveryStep("backoff_retry", backoff_seconds=1),),
    FailureClass.CAPTCHA: (RecoveryStep("pause_source", verify_after=False),),
    FailureClass.RATE_LIMIT: (RecoveryStep("pause_source", verify_after=False),),
    FailureClass.UNKNOWN: (RecoveryStep("backoff_retry", backoff_seconds=1),),
    FailureClass.CONFIG_ERROR: (),
    FailureClass.NOTIFICATION_ERROR: (),
    FailureClass.FILTER_ERROR: (),
}


class RecoveryEngine:
    """Execute registered actions and independently verify subsequent success."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        recipes: dict[FailureClass, tuple[RecoveryStep, ...]] | None = None,
        ledger: RecoveryLedger | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.event_bus = event_bus
        self.recipes = recipes or DEFAULT_RECIPES
        self.ledger = ledger or RecoveryLedger()
        self.sleeper = sleeper
        self.handlers: dict[str, Handler] = {
            "backoff_retry": self._backoff_retry,
            "restart_browser": self._restart_browser,
            "pause_source": self._pause_source,
        }

    def register(self, name: str, handler: Handler) -> None:
        self.handlers[name] = handler

    def _backoff_retry(
        self,
        _context: RecoveryContext,
        step: RecoveryStep,
    ) -> RecoveryActionResult:
        self.sleeper(step.backoff_seconds)
        return RecoveryActionResult(
            RecoveryActionStatus.APPLIED,
            f"Waited {step.backoff_seconds:g}s before retry",
        )

    @staticmethod
    def _restart_browser(
        context: RecoveryContext,
        _step: RecoveryStep,
    ) -> RecoveryActionResult:
        for method_name in ("restart_browser", "reset_browser"):
            method = getattr(context.subject, method_name, None)
            if not callable(method):
                continue
            try:
                result = method()
            except Exception:
                return RecoveryActionResult(
                    RecoveryActionStatus.FAILED,
                    f"{method_name} raised an exception",
                )
            if result is False:
                return RecoveryActionResult(
                    RecoveryActionStatus.FAILED,
                    f"{method_name} reported failure",
                )
            return RecoveryActionResult(
                RecoveryActionStatus.APPLIED,
                f"{method_name} completed",
            )
        return RecoveryActionResult(
            RecoveryActionStatus.UNSUPPORTED,
            "Crawler exposes no browser restart hook",
        )

    @staticmethod
    def _pause_source(
        context: RecoveryContext,
        _step: RecoveryStep,
    ) -> RecoveryActionResult:
        if context.pause_source is None:
            return RecoveryActionResult(
                RecoveryActionStatus.UNSUPPORTED,
                "No source pause callback is registered",
            )
        try:
            context.pause_source()
        except Exception:
            return RecoveryActionResult(
                RecoveryActionStatus.FAILED,
                "Source pause callback raised an exception",
            )
        return RecoveryActionResult(
            RecoveryActionStatus.APPLIED,
            "Source circuit opened for policy escalation",
        )

    def recover(
        self,
        context: RecoveryContext,
        operation: Callable[[], Any],
    ) -> RecoveryOutcome:
        """Run a recipe; only a successful verification emits succeeded."""

        recipe = self.recipes.get(context.classification.failure_class, ())
        action_results: list[RecoveryActionResult] = []
        last_error: BaseException | None = None
        ledger_key = context.key

        if self.ledger.exhausted(ledger_key):
            return self._escalate(
                context,
                action_results,
                "Persisted recovery-attempt limit already exhausted",
            )

        for step in recipe:
            handler = self.handlers.get(step.action)
            if handler is None:
                action_results.append(
                    RecoveryActionResult(
                        RecoveryActionStatus.UNSUPPORTED,
                        f"No handler registered for {step.action}",
                    )
                )
                continue

            for step_attempt in range(1, step.max_attempts + 1):
                if self.ledger.exhausted(ledger_key):
                    return self._escalate(
                        context,
                        action_results,
                        "Persisted recovery-attempt limit exhausted",
                        last_error=last_error,
                    )

                result = handler(context, step)
                action_results.append(result)
                if result.status is not RecoveryActionStatus.APPLIED:
                    continue

                persisted_attempt = self.ledger.record(ledger_key)
                self.event_bus.emit(
                    BotEventName.RECOVERY_ATTEMPTED,
                    status=BotEventStatus.RECOVERING,
                    detail=f"{step.action}: {result.detail}",
                    data={
                        "source_url": context.source_url,
                        "crawler": context.crawler_name,
                        "failure_class": (context.classification.failure_class.value),
                        "action": step.action,
                        "step_attempt": step_attempt,
                        "persisted_attempt": persisted_attempt,
                    },
                )

                if not step.verify_after:
                    continue

                try:
                    value = operation()
                except Exception as error:
                    last_error = error
                    continue

                self.ledger.reset(ledger_key)
                self.event_bus.emit(
                    BotEventName.RECOVERY_SUCCEEDED,
                    status=BotEventStatus.COMPLETED,
                    detail=f"{step.action} verified by a successful crawl",
                    data={
                        "source_url": context.source_url,
                        "crawler": context.crawler_name,
                        "action": step.action,
                    },
                )
                return RecoveryOutcome(
                    recovered=True,
                    exhausted=False,
                    results=tuple(action_results),
                    value=value,
                )

        return self._escalate(
            context,
            action_results,
            "Recovery recipe exhausted or requires policy escalation",
            last_error=last_error,
        )

    def _escalate(
        self,
        context: RecoveryContext,
        results: list[RecoveryActionResult],
        detail: str,
        *,
        last_error: BaseException | None = None,
    ) -> RecoveryOutcome:
        self.event_bus.emit(
            BotEventName.RECOVERY_ESCALATED,
            status=BotEventStatus.FAILED,
            detail=detail,
            data={
                "source_url": context.source_url,
                "crawler": context.crawler_name,
                "failure_class": context.classification.failure_class.value,
                "attempts": self.ledger.count(context.key),
                "outcomes": [result.status.value for result in results],
            },
            failure_class=context.classification.failure_class,
        )
        return RecoveryOutcome(
            recovered=False,
            exhausted=True,
            results=tuple(results),
            last_error=last_error,
        )
