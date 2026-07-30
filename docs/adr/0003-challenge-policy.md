# ADR 0003: Challenge detection, configured providers, and escalation

Status: Accepted

## Context

The inherited code contains multiple CAPTCHA-provider and browser-session paths with
different capability levels. Code presence does not establish universal support,
source permission, provider availability, or successful unattended operation.

## Decision

Retain existing integrations, describe each as provider-specific, classify failures
as typed challenge outcomes where available, and bound retries through recovery and
circuit-breaker policy. Missing or unsupported handlers must escalate or pause the
source and cannot report success.

Operators remain responsible for terms, robots directives, rate limits, applicable
law, and provider contracts. Documentation must not claim universal Cloudflare,
reCAPTCHA, Geetest, or WAF bypass.
