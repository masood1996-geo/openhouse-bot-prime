# OpenHouse Bot Prime implementation status

## Safe one-sentence description

OpenHouse Bot Prime is a configurable Berlin-focused property-listing workflow that
combines source-specific crawlers, generic and optional managed extraction,
filtering, SQLite deduplication, notifications, failure classification, scoped
circuit breakers, bounded recovery, and structured process-local events.

## Fully implemented

- Sequential configuration, crawl, filter, process, deduplicate, and notify path.
- Source-specific and generic crawler routing.
- Berlin source catalog with explicit scope, priority, category, friction, mode,
  and optional polling interval.
- SQLite listing persistence and cross-run deduplication.
- Typed operational events with in-memory history and counters.
- Central failure classification consumed by the crawler recovery path.
- Circuit breakers scoped by source URL, domain, crawler, and managed provider.
- Source-count reporting and documentation/license consistency tests.
- Central log/event redaction and in-memory generated runtime configuration.

## Partial

- Recovery is intentionally bounded to safe retries, configured restart hooks,
  source pause, and escalation. It is not a universal self-healing engine.
- Managed/LLM crawlers require credentials and external availability. CI mocks
  their boundaries.
- Challenge support varies by configured provider. Unsupported or failed challenge
  handling is escalated.
- Generic extraction is heuristic and cannot guarantee portal compatibility.
- Type and formatting gates cover new reliability modules first; the older crawler
  surface is not yet fully typed or uniformly formatted.

## Experimental

- Free/community proxy discovery, which is disabled by default and health-scored
  when explicitly enabled.
- Dynamically discovered non-Berlin sources.
- LLM extraction and adaptive strategy memory.
- AI Scraper Prime fallback through the opt-in `AIScraperPrimeCrawler` adapter.

## Standalone

- The browser-session helper in `openhouse/captcha_solver.py` is separate from the
  older synchronous provider interface under `openhouse/captcha/`.
- AI Scraper Prime is a separate, independently usable repository. OpenHouse has
  a tested optional dependency and adapter; it is not part of the default install
  or default crawler path.

## Planned

- Durable workflow instances with explicit state transitions, idempotent commands,
  replay, restart/resume tests, and operator inspection.
- Durable append-only event storage. The current `EventBus` is telemetry, not event
  sourcing.
- Broader schema-specific listing validation and monitored deployment SLOs.

## Known limitations

- No repository test can prove continuous deployment uptime.
- Live portal behavior changes independently of this code.
- A successful crawl may legitimately return zero listings; success means the
  operation completed, not that inventory exists.
- External providers can fail, rate-limit, change pricing, or reject requests.
- Existing challenge-related implementations are retained, but their presence is
  not a claim of universal support or source permission.

## Test evidence

The repository contains focused tests for circuit state transitions, persisted
restart semantics, top-level skip behavior, typed classification, recovery event
ordering, exhaustion/escalation, fallback routing, concurrent SQLite claims, proxy
health, and documentation claims. The CI workflow runs these tests without paid or
live services.

## Claim-to-code matrix

| Claim | Code | Reachable path | Effect consumed | Tests | Status |
| --- | --- | --- | --- | --- | --- |
| Sequential workflow | `openhouse/crawler_runner.py`, `openhouse/hunter.py` | CLI `run_bot` | Results enter processors/notifiers | hunter/resilience tests | Implemented |
| Typed events | `openhouse/bot_events.py` | runner and hunter | history, counters, subscribers | event/recovery tests | Implemented |
| Durable state machine | none | none | none | none | Planned |
| Event sourcing | none | none | none | none | Unsupported |
| Failure classification | `openhouse/failure_classification.py` | propagated crawl and provider failures | recovery recipe selection | classification tests | Implemented |
| Scoped circuit breaker | `openhouse/circuit_breaker.py` | `Hunter.crawl_for_exposes` | requests skipped during cooldown | breaker/integration tests | Implemented |
| Recovery recipes | `openhouse/recovery.py` | failed crawl attempt | verified retry or escalation | recovery tests | Partial |
| Persistent deduplication | `openhouse/idmaintainer.py` | filter pipeline | duplicate notification suppressed | ID/concurrency tests | Implemented |
| Berlin catalog | `openhouse/source_catalog.py` | discovery/config | selected URLs reach hunter | source-report tests | Implemented |
| Non-Berlin coverage | `openhouse/ai_discovery.py` | setup discovery | fallback candidates generated | limited discovery tests | Experimental |
| AI Scraper Prime fallback | `openhouse/crawler/ai_scraper_prime.py` | opt-in fallback routing | normalized records enter normal OpenHouse processing | adapter contract tests | Experimental |
| Universal challenge bypass | none | none | none | none | Unsupported |
| Designed for repeated operation | runner loop | `run_bot` | scheduled cycles | resilience tests | Implemented |
| Proven 24/7 uptime | external deployment evidence required | none in repository | none | none | Unsupported |
