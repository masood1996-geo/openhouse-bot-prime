import logging

from openhouse.bot_events import BotEventName, EventBus
from openhouse.logging import LoggerHandler
from openhouse.redaction import REDACTED, redact_text, redact_value


def test_redact_text_removes_common_secret_forms():
    original = (
        "https://alice:proxy-pass@example.com/path?"
        "api_key=super-secret&session_id=browser-session "
        "Authorization: Bearer abc.def.ghi "
        "telegram=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    )

    redacted = redact_text(original)

    for secret in (
        "alice",
        "proxy-pass",
        "super-secret",
        "browser-session",
        "abc.def.ghi",
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
    ):
        assert secret not in redacted
    assert REDACTED in redacted


def test_redact_value_uses_field_names_and_nested_values():
    value = {
        "api_key": "secret-value",
        "nested": {"cookies": ["private-cookie"]},
        "url": "https://example.test/?token=query-secret",
        "count": 2,
    }

    redacted = redact_value(value)

    assert redacted["api_key"] == REDACTED
    assert redacted["nested"]["cookies"] == REDACTED
    assert "query-secret" not in redacted["url"]
    assert redacted["count"] == 2


def test_event_bus_stores_only_redacted_event_values():
    events = EventBus()

    event = events.emit(
        BotEventName.CRAWL_URL_FAILED,
        detail="token=detail-secret",
        data={
            "session": "session-secret",
            "url": "https://example.test/?api_key=url-secret",
        },
    )

    serialized = event.to_json()
    assert "detail-secret" not in serialized
    assert "session-secret" not in serialized
    assert "url-secret" not in serialized


def test_logger_handler_redacts_rendered_exception_and_message():
    handler = LoggerHandler()
    record = logging.LogRecord(
        "test",
        logging.ERROR,
        __file__,
        1,
        "request failed: token=%s",
        ("log-secret",),
        None,
    )

    rendered = handler.format(record)

    assert "log-secret" not in rendered
    assert REDACTED in rendered
