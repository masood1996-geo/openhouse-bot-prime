from openhouse.bot_events import FailureClass
from openhouse.challenges import (
    ChallengeDisposition,
    ChallengeType,
    UnsupportedChallengeError,
    detect_challenge,
)
from openhouse.failure_classification import classify_failure


def test_challenge_detection_is_typed():
    outcome = detect_challenge(
        '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js">'
    )

    assert outcome.challenge_type is ChallengeType.CLOUDFLARE
    assert outcome.disposition is ChallengeDisposition.MANUAL_REVIEW


def test_unsupported_challenge_routes_as_captcha_failure():
    outcome = detect_challenge('<div class="h-captcha"></div>')
    classification = classify_failure(UnsupportedChallengeError(outcome))

    assert classification.failure_class is FailureClass.CAPTCHA
