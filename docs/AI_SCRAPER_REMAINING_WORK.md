# AI Scraper Prime integration status

The earlier audit recorded that AI Scraper was unavailable and therefore could not
be verified. That remaining-work plan is now complete in the separate
`masood1996-geo/ai-scraper-prime` repository.

OpenHouse now has one deliberately narrow relationship with AI Scraper Prime:

- `openhouse/crawler/ai_scraper_prime.py` imports the optional package lazily.
- The `ai-scraper` package extra declares the GitHub dependency.
- The fallback is disabled unless `ai_scraper.enabled` or
  `OPENHOUSE_AI_SCRAPER_ENABLED` is true.
- Adapter tests prove `AIScraper.scrape(...)` output is normalized and returned to
  OpenHouse's existing filter, deduplication, and notification pipeline.
- AI Scraper strategy memory defaults to disabled at this boundary so OpenHouse
  does not silently create a second persistent data store.

The repositories remain independently usable. The adapter does not mean AI Scraper
is the engine underneath native OpenHouse crawlers, and it does not prove live
provider availability or universal portal compatibility.
