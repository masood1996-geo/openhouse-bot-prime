# ADR 0005: AI Scraper Prime is an opt-in fallback boundary

## Status

Accepted.

## Decision

OpenHouse keeps source-specific and local generic crawlers as its default path.
AI Scraper Prime is an optional package and is reached only through
`AIScraperPrimeCrawler` when explicitly enabled.

The adapter calls the public `AIScraper.scrape(...)` API, normalizes returned
records, and hands them back to OpenHouse's existing processing pipeline. Strategy
memory is disabled by default at this boundary.

## Consequences

- The relationship is a real, tested dependency without making either repository
  unusable on its own.
- Existing installations gain no new provider cost, storage, or browser behavior
  unless an operator opts in.
- AI Scraper failures continue through OpenHouse's classifier, circuit breaker,
  recovery, and escalation path.
- The adapter is a fallback, not evidence that AI Scraper powers native crawlers or
  guarantees compatibility with every source.
