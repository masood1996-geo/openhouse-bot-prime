"""Central, secret-safe failure classification for crawl and recovery routing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

import requests
from selenium.common.exceptions import (
    InvalidSessionIdException,
    SessionNotCreatedException,
    TimeoutException as SeleniumTimeout,
    WebDriverException,
)

from openhouse.bot_events import FailureClass
from openhouse.captcha.captcha_solver import (
    CaptchaBalanceEmpty,
    CaptchaUnsolvableError,
)
from openhouse.challenges import UnsupportedChallengeError
from openhouse.exceptions import ConfigException, SourceCooldownError


@dataclass(frozen=True)
class FailureClassification:
    """Stable recovery category plus metadata that is safe to log."""

    failure_class: FailureClass
    metadata: dict[str, Any]


def _status_from_exception(error: BaseException) -> int | None:
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    return status if isinstance(status, int) else None


def _provider_code(provider_response: Mapping[str, Any] | None) -> str | None:
    if not provider_response:
        return None
    for key in ("code", "error_code", "status", "type"):
        value = provider_response.get(key)
        if isinstance(value, (str, int)):
            return str(value)[:80]
    return None


def classify_failure(
    error: BaseException,
    *,
    http_status: int | None = None,
    browser_state: str | None = None,
    provider_response: Mapping[str, Any] | None = None,
    override: FailureClass | None = None,
) -> FailureClassification:
    """Classify a failure without exposing its message, request, or credentials.

    Typed exception and explicit protocol metadata take priority. A small provider
    code mapping is used only after structured fields have been extracted; English
    exception-message substring matching is intentionally not a primary signal.
    """

    status = http_status if http_status is not None else _status_from_exception(error)
    normalized_browser_state = (browser_state or "").strip().lower()
    provider_code = _provider_code(provider_response)
    normalized_provider_code = (provider_code or "").strip().lower()

    metadata: dict[str, Any] = {
        "error_type": type(error).__name__,
        "error_module": type(error).__module__,
    }
    if status is not None:
        metadata["http_status"] = status
    if normalized_browser_state:
        metadata["browser_state"] = normalized_browser_state[:80]
    if provider_code:
        metadata["provider_code"] = provider_code

    if override is not None:
        metadata["manual_override"] = True
        return FailureClassification(override, metadata)

    if isinstance(
        error,
        (
            CaptchaUnsolvableError,
            CaptchaBalanceEmpty,
            UnsupportedChallengeError,
        ),
    ):
        category = FailureClass.CAPTCHA
    elif status == 429 or normalized_provider_code in {
        "429",
        "rate_limit",
        "rate_limited",
        "quota_exceeded",
    }:
        category = FailureClass.RATE_LIMIT
    elif status == 408:
        category = FailureClass.TIMEOUT
    elif normalized_browser_state in {
        "crashed",
        "disconnected",
        "invalid_session",
        "session_lost",
    }:
        category = FailureClass.BROWSER_CRASH
    elif isinstance(
        error,
        (SessionNotCreatedException, InvalidSessionIdException),
    ):
        category = FailureClass.BROWSER_CRASH
    elif isinstance(
        error,
        (requests.exceptions.Timeout, SeleniumTimeout, TimeoutError),
    ):
        category = FailureClass.TIMEOUT
    elif isinstance(
        error,
        (
            requests.exceptions.ConnectionError,
            requests.exceptions.ProxyError,
            SourceCooldownError,
        ),
    ):
        category = FailureClass.NETWORK
    elif isinstance(error, requests.exceptions.HTTPError):
        if status is not None and 500 <= status <= 599:
            category = FailureClass.NETWORK
        elif status in {401, 403}:
            category = FailureClass.CONFIG_ERROR
        else:
            category = FailureClass.NETWORK
    elif isinstance(error, ConfigException):
        category = FailureClass.CONFIG_ERROR
    elif isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        category = FailureClass.PARSE_ERROR
    elif isinstance(error, WebDriverException):
        category = FailureClass.BROWSER_CRASH
    else:
        category = FailureClass.UNKNOWN

    return FailureClassification(category, metadata)
