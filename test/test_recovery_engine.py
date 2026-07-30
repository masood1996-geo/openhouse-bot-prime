import requests

from openhouse.bot_events import BotEventName, EventBus, FailureClass
from openhouse.failure_classification import classify_failure
from openhouse.recovery import (
    RecoveryContext,
    RecoveryEngine,
    RecoveryLedger,
    RecoveryStep,
)


def _context(error=None):
    error = error or requests.exceptions.ConnectionError("offline")
    return RecoveryContext(
        source_url="https://example.com/listings",
        crawler_name="ExampleCrawler",
        classification=classify_failure(error),
    )


def test_recovery_success_requires_subsequent_operation():
    events = EventBus()
    engine = RecoveryEngine(
        events,
        recipes={
            FailureClass.NETWORK: (RecoveryStep("backoff_retry", backoff_seconds=1),)
        },
        sleeper=lambda seconds: None,
    )

    outcome = engine.recover(_context(), lambda: [{"id": 1}])

    assert outcome.recovered
    assert outcome.value == [{"id": 1}]
    assert [event.event for event in events.history()] == [
        BotEventName.RECOVERY_ATTEMPTED,
        BotEventName.RECOVERY_SUCCEEDED,
    ]


def test_failed_verification_escalates_and_never_emits_success():
    events = EventBus()
    engine = RecoveryEngine(
        events,
        recipes={FailureClass.NETWORK: (RecoveryStep("backoff_retry"),)},
        sleeper=lambda seconds: None,
    )

    outcome = engine.recover(
        _context(),
        lambda: (_ for _ in ()).throw(
            requests.exceptions.ConnectionError("still offline")
        ),
    )

    assert not outcome.recovered
    assert [event.event for event in events.history()] == [
        BotEventName.RECOVERY_ATTEMPTED,
        BotEventName.RECOVERY_ESCALATED,
    ]


def test_missing_handler_is_unsupported_not_success():
    events = EventBus()
    engine = RecoveryEngine(
        events,
        recipes={FailureClass.NETWORK: (RecoveryStep("missing_handler"),)},
    )

    outcome = engine.recover(_context(), lambda: [])

    assert not outcome.recovered
    assert [event.event for event in events.history()] == [
        BotEventName.RECOVERY_ESCALATED
    ]
    assert outcome.results[0].status.value == "unsupported"


def test_persisted_attempts_prevent_restart_loop(tmp_path):
    path = tmp_path / "recovery.json"
    first_events = EventBus()
    first = RecoveryEngine(
        first_events,
        recipes={FailureClass.NETWORK: (RecoveryStep("backoff_retry"),)},
        ledger=RecoveryLedger(path, max_attempts_per_failure=1),
        sleeper=lambda seconds: None,
    )
    first.recover(
        _context(),
        lambda: (_ for _ in ()).throw(RuntimeError("failed")),
    )

    calls = []
    restarted_events = EventBus()
    restarted = RecoveryEngine(
        restarted_events,
        recipes={FailureClass.NETWORK: (RecoveryStep("backoff_retry"),)},
        ledger=RecoveryLedger(path, max_attempts_per_failure=1),
        sleeper=lambda seconds: None,
    )
    outcome = restarted.recover(_context(), lambda: calls.append(True))

    assert not outcome.recovered
    assert calls == []
    assert [event.event for event in restarted_events.history()] == [
        BotEventName.RECOVERY_ESCALATED
    ]
