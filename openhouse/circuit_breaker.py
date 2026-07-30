"""Reusable closed/open/half-open circuit breakers for crawl dependencies."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

from openhouse.bot_events import BotEventName, BotEventStatus, EventBus


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitMetrics:
    successes: int = 0
    failures: int = 0
    rejected: int = 0
    opened: int = 0
    half_open_probes: int = 0
    resets: int = 0


@dataclass(frozen=True)
class CircuitDecision:
    allowed: bool
    keys: tuple[str, ...]
    blocked_key: str | None = None


class CircuitBreaker:
    """One thread-safe circuit with bounded half-open probes."""

    def __init__(
        self,
        key: str,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 3600,
        half_open_probe_limit: int = 1,
        clock: Callable[[], float] = time.time,
        on_transition: Callable[[str, CircuitState, CircuitState], None] | None = None,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds cannot be negative")
        if half_open_probe_limit < 1:
            raise ValueError("half_open_probe_limit must be at least 1")

        self.key = key
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.half_open_probe_limit = half_open_probe_limit
        self._clock = clock
        self._on_transition = on_transition
        self._lock = threading.RLock()
        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.opened_at: float | None = None
        self.half_open_probes = 0
        self.metrics = CircuitMetrics()

    def _transition(self, state: CircuitState) -> None:
        previous = self.state
        self.state = state
        if previous != state and self._on_transition is not None:
            self._on_transition(self.key, previous, state)

    def before_call(self) -> bool:
        """Return whether a request may run, consuming a half-open probe."""

        with self._lock:
            if self.state == CircuitState.OPEN:
                opened_at = self.opened_at or self._clock()
                if self._clock() - opened_at < self.cooldown_seconds:
                    self.metrics.rejected += 1
                    return False
                self.half_open_probes = 0
                self._transition(CircuitState.HALF_OPEN)

            if self.state == CircuitState.HALF_OPEN:
                if self.half_open_probes >= self.half_open_probe_limit:
                    self.metrics.rejected += 1
                    return False
                self.half_open_probes += 1
                self.metrics.half_open_probes += 1

            return True

    def record_success(self) -> None:
        with self._lock:
            self.metrics.successes += 1
            self.consecutive_failures = 0
            self.opened_at = None
            self.half_open_probes = 0
            self._transition(CircuitState.CLOSED)

    def record_failure(self) -> None:
        with self._lock:
            self.metrics.failures += 1
            self.consecutive_failures += 1
            if (
                self.state == CircuitState.HALF_OPEN
                or self.consecutive_failures >= self.failure_threshold
            ):
                self.opened_at = self._clock()
                self.half_open_probes = 0
                self.metrics.opened += 1
                self._transition(CircuitState.OPEN)

    def cancel_probe(self) -> None:
        """Release a reserved half-open probe when another scope blocks a call."""

        with self._lock:
            if self.state == CircuitState.HALF_OPEN and self.half_open_probes:
                self.half_open_probes -= 1

    def force_open(self) -> None:
        with self._lock:
            self.opened_at = self._clock()
            self.half_open_probes = 0
            self.consecutive_failures = max(
                self.consecutive_failures,
                self.failure_threshold,
            )
            self.metrics.opened += 1
            self._transition(CircuitState.OPEN)

    def reset(self) -> None:
        with self._lock:
            self.consecutive_failures = 0
            self.opened_at = None
            self.half_open_probes = 0
            self.metrics.resets += 1
            self._transition(CircuitState.CLOSED)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self.state.value,
                "consecutive_failures": self.consecutive_failures,
                "opened_at": self.opened_at,
                "half_open_probes": self.half_open_probes,
                "metrics": asdict(self.metrics),
            }

    def restore(self, snapshot: dict[str, object]) -> None:
        with self._lock:
            try:
                self.state = CircuitState(str(snapshot.get("state", "closed")))
            except ValueError:
                self.state = CircuitState.CLOSED
            failures = snapshot.get("consecutive_failures", 0)
            self.consecutive_failures = (
                int(failures) if isinstance(failures, (int, float, str)) else 0
            )
            opened_at = snapshot.get("opened_at")
            self.opened_at = (
                float(opened_at) if isinstance(opened_at, (int, float)) else None
            )
            probes = snapshot.get("half_open_probes", 0)
            self.half_open_probes = (
                int(probes) if isinstance(probes, (int, float, str)) else 0
            )
            metric_values = snapshot.get("metrics")
            if isinstance(metric_values, dict):
                allowed = {
                    field: int(metric_values.get(field, 0))
                    for field in CircuitMetrics.__dataclass_fields__
                }
                self.metrics = CircuitMetrics(**allowed)


class CircuitBreakerRegistry:
    """Create and persist breakers for source/domain/crawler/provider scopes."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 3600,
        half_open_probe_limit: int = 1,
        persistence_path: str | Path | None = None,
        event_bus: EventBus | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.half_open_probe_limit = half_open_probe_limit
        self.persistence_path = (
            Path(persistence_path) if persistence_path is not None else None
        )
        self.event_bus = event_bus
        self.clock = clock
        self._lock = threading.RLock()
        self._breakers: dict[str, CircuitBreaker] = {}
        self._saved: dict[str, dict[str, object]] = self._load()

    def _load(self) -> dict[str, dict[str, object]]:
        path = self.persistence_path
        if path is None or not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            str(key): snapshot
            for key, snapshot in value.items()
            if isinstance(snapshot, dict)
        }

    def _persist(self) -> None:
        path = self.persistence_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {key: breaker.snapshot() for key, breaker in self._breakers.items()}
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temporary.replace(path)

    def _transition(
        self,
        key: str,
        previous: CircuitState,
        current: CircuitState,
    ) -> None:
        if self.event_bus is not None:
            names = {
                CircuitState.OPEN: BotEventName.CIRCUIT_OPENED,
                CircuitState.HALF_OPEN: BotEventName.CIRCUIT_HALF_OPEN,
                CircuitState.CLOSED: BotEventName.CIRCUIT_CLOSED,
            }
            self.event_bus.emit(
                names[current],
                status=(
                    BotEventStatus.FAILED
                    if current == CircuitState.OPEN
                    else BotEventStatus.RUNNING
                ),
                detail=f"Circuit {key}: {previous.value} -> {current.value}",
                data={
                    "circuit_key": key,
                    "previous_state": previous.value,
                    "state": current.value,
                },
            )

    def _get(self, key: str) -> CircuitBreaker:
        with self._lock:
            breaker = self._breakers.get(key)
            if breaker is None:
                breaker = CircuitBreaker(
                    key,
                    failure_threshold=self.failure_threshold,
                    cooldown_seconds=self.cooldown_seconds,
                    half_open_probe_limit=self.half_open_probe_limit,
                    clock=self.clock,
                    on_transition=self._transition,
                )
                snapshot = self._saved.get(key)
                if snapshot is not None:
                    breaker.restore(snapshot)
                self._breakers[key] = breaker
            return breaker

    @staticmethod
    def keys_for(
        source_url: str,
        crawler_type: str,
        provider: str | None = None,
    ) -> tuple[str, ...]:
        domain = (urlparse(source_url).hostname or "unknown").lower()
        keys = [
            f"source:{source_url}",
            f"domain:{domain}",
            f"crawler:{crawler_type}",
        ]
        if provider:
            keys.append(f"provider:{provider}")
        return tuple(keys)

    def allow_request(
        self,
        source_url: str,
        crawler_type: str,
        provider: str | None = None,
    ) -> CircuitDecision:
        keys = self.keys_for(source_url, crawler_type, provider)
        return self.allow_keys(keys, source_url=source_url)

    def allow_keys(
        self,
        keys: Iterable[str],
        *,
        source_url: str | None = None,
    ) -> CircuitDecision:
        """Reserve all requested scopes or release partial probe reservations."""

        keys = tuple(keys)
        reserved: list[CircuitBreaker] = []
        for key in keys:
            breaker = self._get(key)
            if not breaker.before_call():
                for prior in reserved:
                    prior.cancel_probe()
                if self.event_bus is not None:
                    self.event_bus.emit(
                        BotEventName.CIRCUIT_SKIPPED,
                        status=BotEventStatus.BLOCKED,
                        detail=f"Request skipped by {key}",
                        data={
                            "circuit_key": key,
                            "source_url": source_url,
                        },
                    )
                self._persist()
                return CircuitDecision(False, keys, key)
            reserved.append(breaker)
        self._persist()
        return CircuitDecision(True, keys)

    def record_success(self, decision: CircuitDecision) -> None:
        self._apply(decision.keys, "record_success")

    def record_failure(self, decision: CircuitDecision) -> None:
        self._apply(decision.keys, "record_failure")

    def _apply(self, keys: Iterable[str], method: str) -> None:
        with self._lock:
            for key in keys:
                getattr(self._get(key), method)()
            self._persist()

    def force_open(self, decision: CircuitDecision) -> None:
        self._apply(decision.keys, "force_open")

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            targets = [self._get(key)] if key else list(self._breakers.values())
            for breaker in targets:
                breaker.reset()
            if self.event_bus is not None:
                self.event_bus.emit(
                    BotEventName.CIRCUIT_RESET,
                    status=BotEventStatus.COMPLETED,
                    detail=f"Reset circuit {key or 'all'}",
                    data={"circuit_key": key},
                )
            self._persist()

    def metrics(self) -> dict[str, dict[str, object]]:
        with self._lock:
            return {key: breaker.snapshot() for key, breaker in self._breakers.items()}
