"""Tests for the dead-URL backoff registry on the base Crawler."""
import unittest

from openhouse.crawler.gewobag import Gewobag
from openhouse.abstract_crawler import Crawler
from test.utils.config import StringConfig


class DeadUrlBackoffTest(unittest.TestCase):

    URL = "https://example.test/dead-page"

    def setUp(self):
        # The registry is process-wide on the base class; start clean.
        Crawler._dead_urls.clear()
        self.crawler = Gewobag(StringConfig(string="urls: []"))

    def tearDown(self):
        Crawler._dead_urls.clear()

    def test_not_dead_initially(self):
        self.assertFalse(self.crawler._is_url_dead(self.URL))

    def test_marked_dead_after_threshold(self):
        for _ in range(Crawler._DEAD_THRESHOLD):
            self.crawler._record_url_failure(self.URL)
        self.assertTrue(self.crawler._is_url_dead(self.URL))

    def test_below_threshold_not_dead(self):
        for _ in range(Crawler._DEAD_THRESHOLD - 1):
            self.crawler._record_url_failure(self.URL)
        self.assertFalse(self.crawler._is_url_dead(self.URL))

    def test_clear_resets(self):
        for _ in range(Crawler._DEAD_THRESHOLD):
            self.crawler._record_url_failure(self.URL)
        self.crawler._clear_url_failure(self.URL)
        self.assertFalse(self.crawler._is_url_dead(self.URL))

    def test_registry_is_shared_across_crawlers(self):
        for _ in range(Crawler._DEAD_THRESHOLD):
            self.crawler._record_url_failure(self.URL)
        # A different crawler instance should see the same dead URL.
        other = Gewobag(StringConfig(string="urls: []"))
        self.assertTrue(other._is_url_dead(self.URL))


if __name__ == "__main__":
    unittest.main()
