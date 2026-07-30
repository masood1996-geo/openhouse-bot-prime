import re

import pytest
import requests

from openhouse.bot_events import BotEventName, EventBus, FailureClass
from openhouse.abstract_crawler import Crawler
from openhouse.circuit_breaker import CircuitBreakerRegistry
from openhouse.exceptions import CrawlCycleBlocked, CrawlCycleFailed
from openhouse.hunter import Hunter
from openhouse.idmaintainer import IdMaintainer
from openhouse.recovery import RecoveryEngine
from test.utils.config import StringConfig


class AlwaysFailCrawler:
    URL_PATTERN = re.compile(r"example\.com")

    def __init__(self):
        self.calls = 0

    def get_name(self):
        return "AlwaysFail"

    def crawl(self, _url, _max_pages=None):
        self.calls += 1
        raise requests.exceptions.ConnectionError("offline")


class BaseTransportFailCrawler(Crawler):
    URL_PATTERN = re.compile(r"example\.com")

    def get_results(self, _search_url, max_pages=None):
        raise requests.exceptions.ConnectionError("offline")


def test_base_crawler_propagates_transport_failure_to_hunter():
    crawler = BaseTransportFailCrawler(StringConfig(string="urls: []"))

    with pytest.raises(requests.exceptions.ConnectionError):
        crawler.crawl("https://example.com/listings")


def test_main_hunter_breaker_stops_hammering_failed_source():
    config = StringConfig(
        string="""
urls:
  - https://example.com/listings
"""
    )
    crawler = AlwaysFailCrawler()
    config.set_searchers([crawler])
    events = EventBus()
    breakers = CircuitBreakerRegistry(
        failure_threshold=2,
        cooldown_seconds=3600,
        event_bus=events,
    )
    recovery = RecoveryEngine(
        events,
        recipes={FailureClass.NETWORK: ()},
    )
    hunter = Hunter(
        config,
        IdMaintainer(":memory:"),
        event_bus=events,
        circuit_registry=breakers,
        recovery_engine=recovery,
    )

    with pytest.raises(CrawlCycleFailed):
        hunter.crawl_for_exposes()
    with pytest.raises(CrawlCycleFailed):
        hunter.crawl_for_exposes()
    with pytest.raises(CrawlCycleBlocked):
        hunter.crawl_for_exposes()

    assert crawler.calls == 2
    names = [event.event for event in events.history(limit=100)]
    assert BotEventName.CIRCUIT_OPENED in names
    assert BotEventName.CIRCUIT_SKIPPED in names
    assert names[-1] == BotEventName.CIRCUIT_SKIPPED


def test_firecrawl_batch_uses_managed_provider_breaker(monkeypatch):
    config = StringConfig(
        string="""
urls: []
firecrawl:
  enabled: true
  api_key: test-key
"""
    )
    config.set_searchers([])
    events = EventBus()
    breakers = CircuitBreakerRegistry(
        failure_threshold=1,
        cooldown_seconds=3600,
        event_bus=events,
    )
    hunter = Hunter(
        config,
        IdMaintainer(":memory:"),
        event_bus=events,
        circuit_registry=breakers,
    )
    calls = []

    def fail_batch(**_kwargs):
        calls.append(True)
        raise requests.exceptions.ConnectionError("offline")

    monkeypatch.setattr(
        "openhouse.firecrawl_batch.batch_scrape_listings",
        fail_batch,
    )
    urls = [
        "https://one.example/listings",
        "https://two.example/listings",
        "https://three.example/listings",
    ]

    assert hunter._batch_scrape_unclaimed(urls) == {url: [] for url in urls}
    assert hunter._batch_scrape_unclaimed(urls) == {url: [] for url in urls}

    assert len(calls) == 1
    assert breakers.metrics()["provider:firecrawl"]["state"] == "open"
