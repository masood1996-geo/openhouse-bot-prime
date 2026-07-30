# ADR 0004: Persistence and managed-provider boundaries

Status: Accepted

## Decision

- SQLite stores listings, processed IDs, user settings, and execution timestamps.
- JSON state beside a file-backed SQLite database stores circuit and recovery
  control state.
- EventBus history remains in memory and is lost on restart.
- Learning-memory JSON is adaptive strategy evidence, not model training.
- Zyte, Firecrawl, LLM, proxy, notification, and CAPTCHA providers are external
  dependencies enabled through explicit configuration.

External services are mocked in CI. A passing test proves local integration logic,
not account configuration, live compatibility, cost, uptime, or permission to access
a source.
