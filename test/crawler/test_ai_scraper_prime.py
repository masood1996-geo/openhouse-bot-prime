"""Contract tests for the optional AI Scraper Prime fallback."""

from openhouse.crawler.ai_scraper_prime import AIScraperPrimeCrawler
from test.utils.config import StringConfig


class FakeScraper:
    def __init__(self, **settings):
        self.settings = settings
        self.calls = []
        self.closed = False

    def scrape(self, url, schema, instructions=""):
        self.calls.append((url, schema, instructions))
        return [
            {
                "title": "Bright apartment",
                "price": "1200 EUR",
                "rooms": "2",
                "size": "55 m2",
                "address": "Berlin",
                "url": "https://example.com/listing/1",
                "image_url": "https://example.com/image.jpg",
            },
            {
                "title": "Duplicate",
                "url": "https://example.com/listing/1",
            },
            {"title": "Missing URL"},
        ]

    def close(self):
        self.closed = True


def config(enabled=True):
    return StringConfig(
        string=f"""
urls: []
ai_scraper:
  enabled: {str(enabled).lower()}
  provider: kilo
  api_key: test-key
  model: kilo-auto/free
  fallback_model: another-model
  learning: false
"""
    )


def test_fallback_is_disabled_by_default():
    crawler = AIScraperPrimeCrawler(
        config(False),
        scraper_factory=FakeScraper,
    )
    assert not crawler.is_compatible("https://example.com")
    assert crawler.crawl_force("https://example.com") == []


def test_real_adapter_consumes_scraper_output():
    crawler = AIScraperPrimeCrawler(
        config(),
        scraper_factory=FakeScraper,
    )
    listings = crawler.crawl_force("https://example.com/apartments")

    assert len(listings) == 1
    assert listings[0]["title"] == "Bright apartment"
    assert listings[0]["image"] == "https://example.com/image.jpg"
    assert listings[0]["crawler"] == "AIScraperPrimeCrawler"
    assert crawler._scraper.settings["provider"] == "kilo"
    assert crawler._scraper.settings["learning"] is False
    assert crawler._scraper.calls[0][0] == "https://example.com/apartments"


def test_enabled_config_registers_the_fallback():
    configured = config()
    configured.init_searchers()
    assert any(
        isinstance(searcher, AIScraperPrimeCrawler)
        for searcher in configured.searchers()
    )
