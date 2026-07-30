"""Default OpenHouse implementation for the command line"""
import time
import re
import os
from pathlib import Path

from openhouse.logging import logger
from openhouse.config import YamlConfig
from openhouse.filter import Filter
from openhouse.processor import ProcessorChain
from openhouse.captcha.captcha_solver import CaptchaUnsolvableError
from openhouse.exceptions import (
    ConfigException,
    CrawlCycleBlocked,
    CrawlCycleFailed,
)
from openhouse.bot_events import (
    EventBus, BotEvent, BotEventName, BotEventStatus,
)
from openhouse.circuit_breaker import CircuitBreakerRegistry
from openhouse.failure_classification import classify_failure
from openhouse.recovery import RecoveryContext, RecoveryEngine, RecoveryLedger


def _build_poll_intervals():
    """Map each catalog URL to its configured ``poll_interval`` (seconds).

    URLs that aren't in the catalog (custom user URLs, anything from
    AI discovery) default to 0 — meaning "always crawl", which preserves
    the previous unconditional behavior.
    """
    try:
        from openhouse.source_catalog import BERLIN_SOURCES
    except Exception:
        return {}
    intervals = {}
    for source in BERLIN_SOURCES:
        if getattr(source, "poll_interval", 0):
            intervals[source.url] = source.poll_interval
    return intervals


class Hunter:
    """Basic methods for crawling and processing / filtering exposes"""

    # Process-local cache of {url: last_crawled_unix_ts}. Survives the
    # lifetime of the Hunter instance (i.e. as long as the loop runs)
    # but is intentionally not persisted — losing it just means an
    # extra crawl on the next process start.
    _last_crawled: dict = {}

    def __init__(
        self,
        config: YamlConfig,
        id_watch,
        event_bus: EventBus | None = None,
        circuit_registry: CircuitBreakerRegistry | None = None,
        recovery_engine: RecoveryEngine | None = None,
    ):
        self.config = config
        if not isinstance(self.config, YamlConfig):
            raise ConfigException(
                "Invalid config for hunter - should be a 'Config' object")
        self.id_watch = id_watch
        self.events = event_bus or EventBus()
        self._poll_intervals = _build_poll_intervals()
        state_dir = self._runtime_state_dir(id_watch)

        breaker_config = self.config.get("circuit_breaker", {}) or {}
        breaker_path = breaker_config.get("persistence_path")
        if breaker_path is None and state_dir is not None:
            breaker_path = state_dir / "openhouse_circuit_breakers.json"
        self.circuit_breakers = circuit_registry or CircuitBreakerRegistry(
            failure_threshold=int(
                breaker_config.get("failure_threshold", 3)
            ),
            cooldown_seconds=float(
                breaker_config.get("cooldown_seconds", 3600)
            ),
            half_open_probe_limit=int(
                breaker_config.get("half_open_probe_limit", 1)
            ),
            persistence_path=breaker_path,
            event_bus=self.events,
        )

        recovery_config = self.config.get("recovery", {}) or {}
        recovery_path = recovery_config.get("persistence_path")
        if recovery_path is None and state_dir is not None:
            recovery_path = state_dir / "openhouse_recovery_attempts.json"
        recovery_ledger = RecoveryLedger(
            recovery_path,
            max_attempts_per_failure=int(
                recovery_config.get("max_attempts_per_failure", 3)
            ),
        )
        self.recovery = recovery_engine or RecoveryEngine(
            self.events,
            ledger=recovery_ledger,
        )

    @staticmethod
    def _runtime_state_dir(id_watch):
        """Use the listing database directory for restart-safe control state."""

        db_name = getattr(id_watch, "db_name", None)
        if not db_name or db_name == ":memory:":
            return None
        return Path(db_name).expanduser().resolve().parent

    @staticmethod
    def _provider_for(searcher):
        name = type(searcher).__name__.lower()
        if "firecrawl" in name:
            return "firecrawl"
        if "zyte" in name:
            return "zyte"
        if "llm" in name or "smart" in name:
            return "llm"
        return None

    @staticmethod
    def _invoke_crawler(searcher, url, max_pages, force):
        if force and hasattr(searcher, "crawl_force"):
            return list(searcher.crawl_force(url, max_pages) or [])
        return list(searcher.crawl(url, max_pages) or [])

    def _should_skip_for_interval(self, url: str) -> bool:
        """Return True if this URL was crawled too recently to revisit.

        Only URLs with an explicit ``poll_interval`` in the catalog are
        considered. Custom URLs always run.
        """
        interval = self._poll_intervals.get(url, 0)
        if interval <= 0:
            return False
        last = self._last_crawled.get(url, 0)
        if (time.time() - last) >= interval:
            return False
        return True

    def crawl_for_exposes(self, max_pages=None):
        """Trigger a new crawl of the configured URLs"""
        urls = self.config.target_urls()
        self.events.emit_event(BotEvent.crawl_started(urls))
        cycle_stats = {
            "attempted": 0,
            "failed": 0,
            "recovered": 0,
            "skipped": 0,
        }

        # Reset Firecrawl credit counters at the start of each cycle
        for s in self.config.searchers():
            if hasattr(s, "reset_cycle_credits"):
                s.reset_cycle_credits()

        def try_crawl(searcher, url, max_pages, force=False):
            if not force and hasattr(searcher, "is_compatible"):
                try:
                    if not searcher.is_compatible(url):
                        return []
                except Exception:
                    return []
            if force and hasattr(searcher, "_is_firecrawl_enabled"):
                try:
                    if not searcher._is_firecrawl_enabled():
                        return []
                except Exception:
                    return []

            crawler_name = searcher.get_name()
            decision = self.circuit_breakers.allow_request(
                url,
                type(searcher).__name__,
                self._provider_for(searcher),
            )
            if not decision.allowed:
                cycle_stats["skipped"] += 1
                return []

            cycle_stats["attempted"] += 1
            self.events.emit(
                BotEventName.CRAWL_URL_FETCHING,
                detail=f"Fetching: {url}",
                data={"url": url, "crawler": crawler_name, "force": force},
            )
            try:
                results = self._invoke_crawler(
                    searcher,
                    url,
                    max_pages,
                    force,
                )
                self.circuit_breakers.record_success(decision)
                self.events.emit(
                    BotEventName.CRAWL_URL_COMPLETED,
                    status=BotEventStatus.COMPLETED,
                    detail=f"Fetched: {url}",
                    data={
                        "url": url,
                        "crawler": crawler_name,
                        "result_count": len(results),
                        "force": force,
                    },
                )
                return results
            except Exception as error:
                cycle_stats["failed"] += 1
                classification = classify_failure(error)
                self.circuit_breakers.record_failure(decision)
                event_name = (
                    BotEventName.CRAWL_CAPTCHA_FAILED
                    if isinstance(error, CaptchaUnsolvableError)
                    else BotEventName.CRAWL_URL_FAILED
                )
                self.events.emit(
                    event_name,
                    status=BotEventStatus.FAILED,
                    detail=f"{classification.failure_class.value}: {url}",
                    data={
                        "url": url,
                        "crawler": crawler_name,
                        **classification.metadata,
                    },
                    failure_class=classification.failure_class,
                )
                logger.warning(
                    "Crawler %s failed for %s (%s)",
                    crawler_name,
                    url,
                    classification.metadata["error_type"],
                )

                context = RecoveryContext(
                    source_url=url,
                    crawler_name=crawler_name,
                    classification=classification,
                    subject=searcher,
                    pause_source=lambda: self.circuit_breakers.force_open(
                        decision
                    ),
                )
                outcome = self.recovery.recover(
                    context,
                    lambda: self._invoke_crawler(
                        searcher,
                        url,
                        max_pages,
                        force,
                    ),
                )
                if not outcome.recovered:
                    return []

                cycle_stats["recovered"] += 1
                results = list(outcome.value or [])
                self.circuit_breakers.record_success(decision)
                self.events.emit(
                    BotEventName.CRAWL_URL_COMPLETED,
                    status=BotEventStatus.COMPLETED,
                    detail=f"Recovered and fetched: {url}",
                    data={
                        "url": url,
                        "crawler": crawler_name,
                        "result_count": len(results),
                        "force": force,
                        "recovered": True,
                    },
                )
                return results

        searchers = list(self.config.searchers())
        fallback_searchers = []
        for searcher in searchers:
            if not (
                getattr(searcher, "IS_FALLBACK", False)
                or hasattr(searcher, "crawl_force")
            ):
                continue
            if hasattr(searcher, "_is_firecrawl_enabled"):
                try:
                    if not searcher._is_firecrawl_enabled():
                        continue
                except Exception:
                    continue
            fallback_searchers.append(searcher)
        native_searchers = [
            s for s in searchers if s not in fallback_searchers
        ]
        free_fallback_searchers = [
            s for s in fallback_searchers if not hasattr(s, "crawl_force")
        ]
        paid_fallback_searchers = [
            s for s in fallback_searchers if hasattr(s, "crawl_force")
        ]

        def try_fallbacks(candidates, url):
            for searcher in candidates:
                logger.info("Trying fallback %s for %s", searcher.get_name(), url)
                results = try_crawl(searcher, url, max_pages, force=True)
                if results:
                    return results
            return []

        all_results = []
        unclaimed_urls = []  # URLs not matched by any native crawler

        for url in urls:
            # Tiered polling: cooperatives and other low-volume sources
            # are crawled less often than the big portals.
            if self._should_skip_for_interval(url):
                logger.debug(
                    "Hunter: skipping %s (poll interval %ds not yet elapsed)",
                    url,
                    self._poll_intervals.get(url, 0),
                )
                continue
            self._last_crawled[url] = time.time()

            matched_native = [
                s for s in native_searchers
                if hasattr(s, "URL_PATTERN") and re.search(s.URL_PATTERN, url)
            ]
            url_results = []

            for searcher in matched_native:
                url_results.extend(try_crawl(searcher, url, max_pages))

            if not matched_native:
                # Try free parsers before spending paid API credits.
                url_results = try_fallbacks(free_fallback_searchers, url)
                if not url_results:
                    unclaimed_urls.append(url)
            elif not url_results:
                url_results = try_fallbacks(fallback_searchers, url)

            all_results.extend(url_results)

        # Batch scrape unclaimed URLs via Firecrawl (if enabled and ≥3 URLs)
        if unclaimed_urls:
            batch_results = self._batch_scrape_unclaimed(unclaimed_urls)
            remaining_urls = []

            for url in unclaimed_urls:
                batch_listings = batch_results.get(url, [])
                if batch_listings:
                    all_results.extend(batch_listings)
                else:
                    remaining_urls.append(url)

            # Fallback: individual crawl for URLs the batch missed
            for url in remaining_urls:
                url_results = try_fallbacks(paid_fallback_searchers, url)
                all_results.extend(url_results)

        successful_attempts = (
            cycle_stats["attempted"]
            - cycle_stats["failed"]
            + cycle_stats["recovered"]
        )
        if cycle_stats["attempted"] and successful_attempts == 0:
            raise CrawlCycleFailed(
                f"All {cycle_stats['attempted']} crawl attempts failed"
            )
        if not cycle_stats["attempted"] and cycle_stats["skipped"]:
            raise CrawlCycleBlocked(
                f"All {cycle_stats['skipped']} crawl attempts were circuit-blocked"
            )

        return all_results

    def _batch_scrape_unclaimed(self, urls):
        """Attempt batch scrape of unclaimed URLs via Firecrawl.

        Returns a dict mapping URL → list of listing dicts.
        Returns empty dicts for all URLs if Firecrawl is not available.
        """
        if os.environ.get("OPENHOUSE_FIRECRAWL_DISABLED_THIS_RUN", "").lower() in ("true", "1", "yes", "on"):
            return {url: [] for url in urls}

        if hasattr(self.config, "firecrawl_enabled"):
            try:
                if not self.config.firecrawl_enabled():
                    return {url: [] for url in urls}
            except Exception:
                return {url: [] for url in urls}

        # Check if Firecrawl is configured
        api_key = None
        if hasattr(self.config, "firecrawl_api_key"):
            api_key = self.config.firecrawl_api_key()
        if not api_key:
            api_key = os.environ.get("FIRECRAWL_API_KEY") or os.environ.get("OPENHOUSE_FIRECRAWL_API_KEY")

        if not api_key:
            return {url: [] for url in urls}

        # Only batch if there are enough URLs to justify it
        MIN_BATCH_SIZE = 3
        if len(urls) < MIN_BATCH_SIZE:
            return {url: [] for url in urls}

        max_credits = 100
        if hasattr(self.config, "firecrawl_max_credits_per_cycle"):
            try:
                max_credits = self.config.firecrawl_max_credits_per_cycle()
            except Exception:
                pass
        max_credits = min(len(urls), max_credits)

        for searcher in self.config.searchers():
            if not hasattr(searcher, "reserve_credits"):
                continue
            try:
                max_credits = searcher.reserve_credits(max_credits)
            except Exception as exc:
                logger.warning(
                    "Hunter: Could not reserve Firecrawl credits (%s)",
                    type(exc).__name__,
                )
                return {url: [] for url in urls}
            break

        if max_credits <= 0:
            return {url: [] for url in urls}

        decision = self.circuit_breakers.allow_keys(
            ("crawler:FirecrawlBatch", "provider:firecrawl"),
        )
        if not decision.allowed:
            return {url: [] for url in urls}

        try:
            from openhouse.firecrawl_batch import batch_scrape_listings
            logger.info("Hunter: Batch scraping %d unclaimed URLs via Firecrawl", len(urls))
            results = batch_scrape_listings(
                api_key=api_key,
                urls=urls,
                max_credits=max_credits,
            )
            self.circuit_breakers.record_success(decision)
            return results
        except ImportError:
            self.circuit_breakers.record_failure(decision)
            logger.warning("Hunter: firecrawl_batch module not available")
            return {url: [] for url in urls}
        except Exception as e:
            classification = classify_failure(e)
            self.circuit_breakers.record_failure(decision)
            logger.warning(
                "Hunter: Batch scrape failed (%s)",
                classification.metadata["error_type"],
            )
            return {url: [] for url in urls}

    def hunt_flats(self, max_pages: None|int = None):
        """Crawl, process and filter exposes"""
        start_time = time.time()

        filter_set = Filter.builder() \
                           .read_config(self.config) \
                           .filter_already_seen(self.id_watch) \
                           .build()

        processor_chain = ProcessorChain.builder(self.config) \
                                        .save_all_exposes(self.id_watch) \
                                        .apply_filter(filter_set) \
                                        .resolve_addresses() \
                                        .calculate_durations() \
                                        .send_messages() \
                                        .build()

        result = []
        total_found = 0
        # We need to iterate over this list to force the evaluation of the pipeline
        for expose in processor_chain.process(self.crawl_for_exposes(max_pages)):
            total_found += 1
            safe_title = str(expose.get('title', '')).encode('ascii', 'replace').decode('ascii')
            logger.info('New offer: %s', safe_title)
            self.events.emit_event(BotEvent.listing_found(expose))
            result.append(expose)

        duration = time.time() - start_time
        self.events.emit_event(
            BotEvent.crawl_completed(
                found=total_found,
                new=len(result),
                filtered=total_found - len(result),
                duration=duration,
            )
        )

        return result
