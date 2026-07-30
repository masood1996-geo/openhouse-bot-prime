"""Typed outcomes for access challenges without changing provider integrations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ChallengeType(str, Enum):
    AWS_WAF = "aws_waf"
    RECAPTCHA = "recaptcha"
    GEETEST = "geetest"
    CLOUDFLARE = "cloudflare"
    HCAPTCHA = "hcaptcha"
    UNKNOWN = "unknown"


class ChallengeDisposition(str, Enum):
    CONFIGURED_PROVIDER = "configured_provider"
    MANUAL_REVIEW = "manual_review"
    PAUSE_SOURCE = "pause_source"


@dataclass(frozen=True)
class ChallengeOutcome:
    challenge_type: ChallengeType
    disposition: ChallengeDisposition


class UnsupportedChallengeError(Exception):
    """Controlled failure for a detected challenge without a usable handler."""

    def __init__(self, outcome: ChallengeOutcome):
        self.outcome = outcome
        super().__init__(f"Unsupported challenge: {outcome.challenge_type.value}")


def detect_challenge(page_source: str) -> ChallengeOutcome | None:
    content = (page_source or "").lower()
    if "initgeetest" in content:
        return ChallengeOutcome(
            ChallengeType.GEETEST,
            ChallengeDisposition.CONFIGURED_PROVIDER,
        )
    if "awswaf-captcha" in content:
        return ChallengeOutcome(
            ChallengeType.AWS_WAF,
            ChallengeDisposition.CONFIGURED_PROVIDER,
        )
    if "g-recaptcha" in content or "recaptcha/api.js" in content:
        return ChallengeOutcome(
            ChallengeType.RECAPTCHA,
            ChallengeDisposition.CONFIGURED_PROVIDER,
        )
    if "cf-turnstile" in content or "challenges.cloudflare.com" in content:
        return ChallengeOutcome(
            ChallengeType.CLOUDFLARE,
            ChallengeDisposition.MANUAL_REVIEW,
        )
    if "h-captcha" in content or "hcaptcha.com" in content:
        return ChallengeOutcome(
            ChallengeType.HCAPTCHA,
            ChallengeDisposition.MANUAL_REVIEW,
        )
    return None
