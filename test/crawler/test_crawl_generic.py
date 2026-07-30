"""Tests for the generic last-resort crawler and its routing/claim logic."""
import unittest

from bs4 import BeautifulSoup

from openhouse.crawler.generic import GenericListingCrawler
from openhouse.crawler.cooperative import CooperativeCrawler
from openhouse.crawler.firecrawl_crawler import FirecrawlCrawler
from openhouse.crawler.immowelt import Immowelt
from openhouse.crawler.llm_crawler import LlmUniversalCrawler
from test.utils.config import StringConfig


JSONLD_PAGE = """
<html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Apartment",
  "name": "Helle 2-Zimmer-Wohnung in Berlin",
  "url": "https://furnished.example/listing/1",
  "numberOfRooms": 2,
  "floorSize": {"@type": "QuantitativeValue", "value": 55, "unitText": "m²"},
  "offers": {"@type": "Offer", "price": "850", "priceCurrency": "EUR"},
  "address": {"@type": "PostalAddress", "streetAddress": "Beispielstr. 1",
              "postalCode": "10115", "addressLocality": "Berlin"}
}
</script></head><body></body></html>
"""


class GenericListingCrawlerTest(unittest.TestCase):

    def _config_with_searchers(self):
        config = StringConfig(string="urls: []")
        config.set_searchers([
            Immowelt(config),
            CooperativeCrawler(config),
            GenericListingCrawler(config),
        ])
        return config

    def test_extracts_jsonld(self):
        config = StringConfig(string="urls: []")
        crawler = GenericListingCrawler(config)
        soup = BeautifulSoup(JSONLD_PAGE, "lxml")
        entries = crawler.extract_data(soup, base_url="https://furnished.example/")
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertIn("Berlin", entry["title"])
        self.assertEqual(entry["url"], "https://furnished.example/listing/1")
        self.assertEqual(entry["crawler"], "GenericListingCrawler")

    def test_defers_to_specific_crawler(self):
        config = self._config_with_searchers()
        generic = config.searchers()[-1]
        self.assertTrue(
            generic._is_claimed_by_native("https://www.immowelt.de/liste/berlin/wohnungen/mieten"),
            "Generic must defer to the specific Immowelt crawler",
        )

    def test_defers_to_cooperative_crawler(self):
        config = self._config_with_searchers()
        generic = config.searchers()[-1]
        # 1892.de is a "cooperative" catalog entry, matched by CooperativeCrawler.
        self.assertTrue(
            generic._is_claimed_by_native("https://www.1892.de/wohnen/wohnungsangebote/"),
            "Generic must defer to the cooperative catch-all",
        )

    def test_runs_on_unclaimed_url(self):
        config = self._config_with_searchers()
        generic = config.searchers()[-1]
        self.assertFalse(
            generic._is_claimed_by_native("https://furnished.example/berlin"),
            "Generic should handle URLs no other crawler claims",
        )

    def test_firecrawl_ignores_free_catch_all_when_checking_compatibility(self):
        config = StringConfig(
            string="""
urls: []
firecrawl:
  enabled: true
  api_key: test-key
"""
        )
        generic = GenericListingCrawler(config)
        firecrawl = FirecrawlCrawler(config)
        config.set_searchers([generic, firecrawl])

        self.assertTrue(
            firecrawl.is_compatible("https://furnished.example/berlin"),
            "A free catch-all must not make the paid fallback unreachable",
        )

    def test_generic_does_not_defer_to_paid_match_all_fallback(self):
        config = StringConfig(
            string="""
urls: []
firecrawl:
  enabled: true
  api_key: test-key
"""
        )
        generic = GenericListingCrawler(config)
        firecrawl = FirecrawlCrawler(config)
        config.set_searchers([generic, firecrawl])

        self.assertFalse(
            generic._is_claimed_by_native("https://furnished.example/berlin"),
            "Generic should run before a paid match-all fallback",
        )

    def test_llm_ignores_free_catch_all_when_checking_compatibility(self):
        config = StringConfig(string="urls: []")
        generic = GenericListingCrawler(config)
        llm = LlmUniversalCrawler.__new__(LlmUniversalCrawler)
        llm.config = config
        llm.api_key = "test-key"
        llm.llm_ready = True
        config.set_searchers([generic, llm])

        self.assertTrue(
            llm.is_compatible("https://furnished.example/berlin"),
            "A free catch-all must not make the LLM fallback unreachable",
        )

    def test_firecrawl_credit_reservations_share_one_cycle_cap(self):
        config = StringConfig(
            string="""
urls: []
firecrawl:
  enabled: true
  api_key: test-key
  max_credits_per_cycle: 4
"""
        )
        firecrawl = FirecrawlCrawler(config)

        self.assertEqual(3, firecrawl.reserve_credits(3))
        self.assertEqual(1, firecrawl.reserve_credits(3))
        self.assertEqual(
            {"used": 4, "max": 4, "remaining": 0},
            firecrawl.get_credit_usage(),
        )


if __name__ == "__main__":
    unittest.main()
