# OpenHouse Bot Prime

OpenHouse Bot Prime is a configurable property-listing workflow for Berlin-focused
source discovery, crawling, filtering, persistent deduplication, and notifications.
It combines source-specific crawlers with generic and optional managed fallbacks.

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

This repository is the audited successor to `openhouse-bot`. It favors claims that
can be traced to runtime code and tests. It is designed for repeated operation, but
this repository does not claim independently measured 24/7 uptime or production
readiness.

## Verified scope

The source catalog is Berlin-specific:

<!-- source-report:start -->
- Catalogued Berlin sources: **139**
- Default `priority` scope: **86** entries / **81** crawlable URLs
- Source-specific crawler matches: **18** catalogued / **17** enabled
- Crawlable sources requiring generic or configured fallback: **116**
- Intake-only catalog entries: **6**
- Priority tiers: community=8, core=16, high=18, low=45, medium=52
- City/region catalog: Berlin only
<!-- source-report:end -->

- Discovery code also contains country-aware portal seeds. Those are dynamically
  discoverable candidates, not proof that every city, country, or portal is actively
  monitored.

Run `python scripts/source_report.py --check` to verify the generated counts used by
the documentation.

## Implementation status

| Capability | Implemented | Partial | Planned | Notes |
| --- | ---: | ---: | ---: | --- |
| Sequential crawl/filter/notify workflow | Yes |  |  | The CLI reaches the real crawler, processor, deduplication, and notifier path. |
| Typed operational events | Yes |  |  | `EventBus` history is process-local telemetry, not event sourcing. |
| Durable workflow state machine |  |  | Yes | No persisted transition model or replay engine is claimed. |
| Berlin source catalog | Yes |  |  | Catalogued sources are not all enabled or source-specific. |
| Source-specific crawlers | Yes |  |  | Coverage is measured by `scripts/source_report.py`. |
| Generic crawler fallback | Yes |  |  | Heuristic HTML extraction; results still pass filters. |
| LLM and managed fallbacks |  | Yes |  | Optional, credential-dependent, and not exercised against paid services in CI. |
| Persistent listing deduplication | Yes |  |  | SQLite-backed across runs. |
| Failure classification | Yes |  |  | Central typed classifier is consumed by recovery routing. |
| Circuit breakers | Yes |  |  | Source, domain, crawler, and provider scopes; optional persisted state. |
| Recovery recipes |  | Yes |  | Bounded safe retries/restarts are implemented; unsupported actions escalate. |
| Challenge detection and configured solvers |  | Yes |  | Provider-specific support varies; no universal bypass claim is made. |
| Proxy support |  | Yes |  | Disabled by default; free/community proxies are experimental. |
| Continuous scheduling | Yes |  |  | Designed for repeated cycles; operational uptime is deployment-dependent. |

Status labels are defined in [docs/CLAIM_STATUS.md](docs/CLAIM_STATUS.md). Detailed
evidence and limitations are in
[docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Execution flow

```text
configuration and discovery
          |
          v
source-specific crawlers -> generic parser -> optional AI Scraper/managed fallback
          |
          v
failure classifier -> circuit breakers -> bounded recovery or escalation
          |
          v
quality/city/swap/preference filters -> SQLite deduplication
          |
          v
configured notifications and structured operational events
```

This is a sequential pipeline with typed events. See
[ADR 0001](docs/adr/0001-sequential-pipeline.md) for why it is not described as a
durable state machine or event-sourced system.

## Quick start

Prerequisites:

- Python 3.10 or newer
- Google Chrome for browser-backed crawlers
- Credentials only for the notification, AI, CAPTCHA, or managed providers you
  explicitly enable

```bash
git clone https://github.com/masood1996-geo/openhouse-bot-prime.git
cd openhouse-bot-prime
python -m pip install -e .
python -m openhouse.cli
```

For development:

```bash
python -m pip install -e ".[dev]"
pytest test/ --ignore=test/test_chrome_wrapper.py
python scripts/source_report.py --check
```

The setup wizard records a city, source URLs, notification configuration, and
filters. Berlin is the only curated catalog. Other cities depend on discovery seeds
and fallback compatibility and should be validated before unattended use.

## Configuration

Prefer environment variables for secrets. Do not commit API keys, bot tokens,
cookies, proxy credentials, generated runtime configuration, or SQLite databases.
The interactive runner keeps generated configuration in memory; operational logs
and event payloads apply central credential/session redaction.

```yaml
database_location: .
target_city: Berlin

urls:
  - https://inberlinwohnen.de/wohnungsfinder/
  - https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/wohnung/

filters:
  max_price: 900
  min_rooms: 2
  exclude_swaps: true

loop:
  active: true
  sleeping_time: 600
  random_jitter: true

notifiers:
  - telegram

telegram:
  # Prefer OPENHOUSE_TELEGRAM_BOT_TOKEN.
  bot_token: ""
  receiver_ids:
    - 123456789

circuit_breaker:
  failure_threshold: 3
  cooldown_seconds: 3600
  half_open_probe_limit: 1

recovery:
  max_attempts_per_failure: 3

proxy:
  enabled: false
```

Optional Zyte and Firecrawl fallbacks require explicit enablement and credentials.
They are external services with their own terms, availability, rate limits, and
costs. CI mocks those integrations.

AI Scraper Prime is a separate MIT-licensed package exposed through an opt-in
OpenHouse adapter. Install the optional dependency and enable it explicitly:

```bash
python -m pip install -e ".[ai-scraper]"
```

```yaml
ai_scraper:
  enabled: true
  provider: kilo
  # Prefer OPENHOUSE_AI_SCRAPER_API_KEY.
  api_key: ""
  model: kilo-auto/free
  fallback_model: ""
  learning: false
```

The adapter calls `AIScraper.scrape(...)`, converts verified output into OpenHouse
listing dictionaries, and feeds those records through the normal filter,
deduplication, and notification path. It is disabled by default; provider cost,
availability, and source permission remain operator responsibilities.

## Crawlers and source states

The catalog and crawler inventory intentionally use different terms:

- **Catalogued**: present in `openhouse/source_catalog.py`.
- **Enabled**: selected by the configured source scope and not intake-only.
- **Source-specific**: matched by a crawler written for that portal or API shape.
- **Generic**: handled by the cooperative/general HTML parser.
- **Managed/AI fallback**: attempted only when configured with required credentials.
- **Intake-only**: retained as a housing resource but not crawled as a vacancy list.

The default `priority` scope is not evidence that a deployment is actively
monitoring every selected URL. Runtime configuration and successful crawl events are
the evidence for active monitoring.

## Failure, recovery, and events

Failures are classified from typed exceptions, HTTP status, browser state, and
provider response metadata. The classifier falls back to `unknown` without logging
exception messages or secrets.

Circuit breakers stop repeated requests at source URL, domain, crawler, and managed
provider scopes. They support closed, open, and half-open states, bounded probes,
manual reset, metrics, and optional JSON persistence.

Recovery events have strict meanings:

- `recovery.attempted`: a registered handler performed a real action.
- `recovery.succeeded`: the subsequent crawl completed without an exception.
- `recovery.escalated`: attempts were exhausted, a handler was unavailable, or
  policy requires a human/configuration decision.

An absent or unsupported handler is never reported as successful.

## Challenges and access controls

The repository retains its existing challenge-related integrations. Their presence
does not mean every challenge type or provider is supported. Detection or provider
failure is classified and routed through bounded recovery; unsupported cases are
paused or escalated rather than retried indefinitely.

Operators are responsible for source terms, robots directives, rate limits,
applicable law, and provider contracts. See
[ADR 0003](docs/adr/0003-challenge-policy.md).

## Tests and quality gates

CI uses mocked/local dependencies and does not call browsers, LLMs, Telegram,
Firecrawl, Zyte, proxy providers, or CAPTCHA providers as paid/live services.
Current gates cover supported Python versions, unit and mocked integration tests,
focused lint/type/format checks, generated claims, package build, CLI smoke, and
dependency scanning. The live-browser test remains separately excluded.

## Attribution

OpenHouse derives from the AGPL-3.0-licensed
[Flathunter](https://github.com/flathunters/flathunter) project and contains
additional crawler, discovery, filtering, notification, and operational-event work.
The typed event naming was adapted from the `claw-code-parity` pattern, as recorded
in source comments. See [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md).

OpenHouse Bot Prime and AI Scraper Prime remain independently usable repositories.
When the `ai-scraper` extra and `ai_scraper.enabled` are selected, OpenHouse uses
the tested `AIScraperPrimeCrawler` adapter as an optional fallback. AI Scraper does
not replace OpenHouse's native crawlers, filtering, deduplication, or notifications.

## License

GNU Affero General Public License v3.0. See [LICENSE](LICENSE).
