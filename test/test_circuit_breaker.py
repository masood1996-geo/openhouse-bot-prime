from openhouse.bot_events import BotEventName, EventBus
from openhouse.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerRegistry,
    CircuitState,
)


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value


def test_closed_open_half_open_and_success_reset():
    clock = Clock()
    breaker = CircuitBreaker(
        "source:test",
        failure_threshold=2,
        cooldown_seconds=10,
        half_open_probe_limit=1,
        clock=clock,
    )

    assert breaker.before_call()
    breaker.record_failure()
    assert breaker.state is CircuitState.CLOSED
    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN
    assert not breaker.before_call()

    clock.value += 11
    assert breaker.before_call()
    assert breaker.state is CircuitState.HALF_OPEN
    assert not breaker.before_call()

    breaker.record_success()
    assert breaker.state is CircuitState.CLOSED
    assert breaker.consecutive_failures == 0


def test_registry_persists_open_state_across_restart(tmp_path):
    path = tmp_path / "breakers.json"
    clock = Clock()
    first = CircuitBreakerRegistry(
        failure_threshold=1,
        cooldown_seconds=60,
        persistence_path=path,
        clock=clock,
    )
    decision = first.allow_request("https://example.com/a", "Crawler")
    first.record_failure(decision)

    restarted = CircuitBreakerRegistry(
        failure_threshold=1,
        cooldown_seconds=60,
        persistence_path=path,
        clock=clock,
    )
    blocked = restarted.allow_request("https://example.com/a", "Crawler")

    assert not blocked.allowed
    assert blocked.blocked_key == "source:https://example.com/a"


def test_registry_emits_transitions_metrics_and_manual_reset():
    events = EventBus()
    registry = CircuitBreakerRegistry(
        failure_threshold=1,
        cooldown_seconds=60,
        event_bus=events,
    )
    decision = registry.allow_request("https://example.com", "Crawler", "provider")
    registry.record_failure(decision)
    registry.reset("crawler:Crawler")

    names = [event.event for event in events.history(limit=20)]
    assert BotEventName.CIRCUIT_OPENED in names
    assert BotEventName.CIRCUIT_RESET in names
    assert registry.metrics()["crawler:Crawler"]["metrics"]["resets"] == 1


def test_blocked_scope_releases_an_earlier_half_open_probe():
    clock = Clock()
    registry = CircuitBreakerRegistry(
        failure_threshold=1,
        cooldown_seconds=10,
        clock=clock,
    )
    first = registry.allow_keys(("scope:first",))
    registry.record_failure(first)

    clock.value += 5
    second = registry.allow_keys(("scope:second",))
    registry.record_failure(second)

    clock.value += 6
    blocked = registry.allow_keys(("scope:first", "scope:second"))

    assert not blocked.allowed
    assert blocked.blocked_key == "scope:second"
    assert registry.allow_keys(("scope:first",)).allowed
