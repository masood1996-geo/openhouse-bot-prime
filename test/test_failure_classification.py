import json

import pytest
import requests
from selenium.common.exceptions import InvalidSessionIdException

from openhouse.bot_events import FailureClass
from openhouse.captcha.captcha_solver import CaptchaUnsolvableError
from openhouse.exceptions import ConfigException, SourceCooldownError
from openhouse.failure_classification import classify_failure


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (requests.exceptions.ConnectionError("network"), FailureClass.NETWORK),
        (SourceCooldownError(), FailureClass.NETWORK),
        (requests.exceptions.Timeout("slow"), FailureClass.TIMEOUT),
        (InvalidSessionIdException("gone"), FailureClass.BROWSER_CRASH),
        (CaptchaUnsolvableError("challenge"), FailureClass.CAPTCHA),
        (ConfigException("bad config"), FailureClass.CONFIG_ERROR),
        (json.JSONDecodeError("bad", "x", 0), FailureClass.PARSE_ERROR),
        (RuntimeError("ambiguous"), FailureClass.UNKNOWN),
    ],
)
def test_typed_failure_mapping(error, expected):
    assert classify_failure(error).failure_class is expected


def test_protocol_metadata_precedes_ambiguous_error_messages():
    classification = classify_failure(
        RuntimeError("this English message says timeout but is ambiguous"),
        http_status=429,
    )

    assert classification.failure_class is FailureClass.RATE_LIMIT
    assert classification.metadata["http_status"] == 429


def test_manual_override_is_explicit_and_secret_message_is_not_metadata():
    classification = classify_failure(
        RuntimeError("token=super-secret"),
        override=FailureClass.NOTIFICATION_ERROR,
    )

    assert classification.failure_class is FailureClass.NOTIFICATION_ERROR
    assert classification.metadata["manual_override"] is True
    assert "super-secret" not in repr(classification.metadata)
