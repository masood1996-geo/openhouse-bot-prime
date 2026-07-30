import re

from bs4 import BeautifulSoup

from openhouse.ai_discovery import _build_search_urls
from openhouse.crawler.llm_crawler import LlmUniversalCrawler
from openhouse.hunter import Hunter
from openhouse.idmaintainer import IdMaintainer
from openhouse.learning_memory import LearningMemory
from openhouse.source_catalog import berlin_source_urls, source_stats
from test.utils.config import StringConfig


def test_learning_memory_keeps_failure_evidence(tmp_path):
    memory = LearningMemory(str(tmp_path / "memory.json"))

    for index in range(5):
        memory.record_failure(
            "example.com",
            url=f"https://example.com/search?page={index}",
            crawler="LLM_Crawler",
            error="No listing cards found",
            failure_class="empty_result",
        )

    strategy = memory.strategies["example.com"]
    assert strategy["score"] == -3
    assert strategy["stale_strategy"] is True
    assert len(strategy["recent_failures"]) == 5

    prompt = memory.generate_failure_prompt("example.com")
    assert "No listing cards found" in prompt
    assert "https://example.com/search?page=4" in prompt


def test_llm_html_context_keeps_absolute_links_and_embedded_data():
    crawler = LlmUniversalCrawler.__new__(LlmUniversalCrawler)
    soup = BeautifulSoup(
        """
        <html>
          <body>
            <script id="__NEXT_DATA__">
              {"props": {"rent": "700", "address": "Berlin"}}
            </script>
            <a href="/apartments/123">Nice apartment</a>
            <img src="/images/123.jpg" alt="Living room">
            <form><input placeholder="City"><button>Search</button></form>
          </body>
        </html>
        """,
        "lxml",
    )

    text = crawler._strip_html(soup, base_url="https://example.com/search")

    assert "Embedded data" in text
    assert "https://example.com/apartments/123" in text
    assert "Image: Living room https://example.com/images/123.jpg" in text
    assert "Form control: input City" in text


def test_llm_heuristic_extracts_static_listing_card_without_llm():
    crawler = LlmUniversalCrawler.__new__(LlmUniversalCrawler)
    soup = BeautifulSoup(
        """
        <html>
          <body>
            <article class="wohnungsangebot">
              <h2><a href="/wohnungsangebote/abc">2 Zimmer Wohnung in Wedding</a></h2>
              <p>Warmmiete 812 EUR</p>
              <p>55 m2 Wohnflaeche</p>
              <p>2 Zimmer</p>
              <p>Utrechter Str. 12, 13347 Berlin</p>
              <img src="/images/abc.jpg" alt="Wohnzimmer">
            </article>
          </body>
        </html>
        """,
        "lxml",
    )

    entries = crawler._extract_heuristic_entries(soup, base_url="https://example.org/suche")

    assert len(entries) == 1
    assert entries[0]["title"] == "2 Zimmer Wohnung in Wedding"
    assert entries[0]["price"] == "Warmmiete 812 EUR"
    assert entries[0]["size"] == "55 m2"
    assert entries[0]["rooms"] == "2 Zimmer"
    assert entries[0]["url"] == "https://example.org/wohnungsangebote/abc"
    assert entries[0]["image"] == "https://example.org/images/abc.jpg"
    assert entries[0]["crawler"] == "LLM_Crawler"


def test_llm_heuristic_preserves_wbs_tier_for_filtering():
    crawler = LlmUniversalCrawler.__new__(LlmUniversalCrawler)
    soup = BeautifulSoup(
        """
        <article class="angebot">
          <h2><a href="/mariendorf/wbs-140">Freie 2-Zimmer Wohnung in Mariendorf</a></h2>
          <p>WBS 140 erforderlich</p>
          <p>61 qm</p>
          <p>Warmmiete 690 EUR</p>
        </article>
        """,
        "lxml",
    )

    entries = crawler._extract_heuristic_entries(soup, base_url="https://example.org")

    assert len(entries) == 1
    assert "[WBS 140]" in entries[0]["title"]


def test_berlin_source_catalog_adds_research_sources_without_social_feeds():
    urls = berlin_source_urls("priority")

    assert any("wohnungsboerse.net" in url for url in urls)
    assert any("gsg-berlin.de" in url for url in urls)
    assert any("spotahome.com" in url for url in urls)
    assert any("rentola.de" in url for url in urls)
    assert any("immosuchmaschine.de" in url for url in urls)
    assert any("thehomelike.com" in url for url in urls)
    assert any("wbg-amtsfeld.de" in url for url in urls)
    assert any("neonwood.com" in url for url in urls)
    assert not any("facebook.com" in url or "telegram" in url for url in urls)
    assert source_stats("priority")["total"] > source_stats("core")["total"]


def test_berlin_community_scope_is_explicit_opt_in():
    priority_urls = berlin_source_urls("priority")
    expanded_urls = berlin_source_urls("expanded")
    community_urls = berlin_source_urls("community")

    assert not any("tauschwohnung.com" in url for url in priority_urls)
    assert not any("tauschwohnung.com" in url for url in expanded_urls)
    assert any("tauschwohnung.com" in url for url in community_urls)
    assert any("t.me/s/immomessengerberlin" in url for url in community_urls)
    assert not any("facebook.com" in url or "nebenan.de" in url for url in community_urls)


def test_discovery_builds_curated_berlin_search_urls_by_scope():
    urls = _build_search_urls("Berlin", [], source_scope="priority")

    assert "https://www.meinestadt.de/de/immobilien/10178-berlin/mietwohnungen" in urls
    assert "https://www.wohnungsboerse.net/berlin/mietwohnungen" in urls
    assert "https://rentola.de/mieten/wohnung/berlin" in urls
    assert any("neues-berlin.de/wohnen/wohnungsangebote" in url for url in urls)
    assert not any("facebook.com" in url or "telegram" in url for url in urls)


def test_hunter_tries_fallback_when_native_crawler_returns_nothing():
    class EmptyNativeCrawler:
        URL_PATTERN = re.compile(r"https://www\.example\.com")

        def get_name(self):
            return "EmptyNativeCrawler"

        def crawl(self, url, max_pages=None):
            return []

    class FallbackCrawler:
        URL_PATTERN = re.compile(r".*")

        def __init__(self):
            self.forced = False

        def get_name(self):
            return "FallbackCrawler"

        def crawl_force(self, url, max_pages=None):
            self.forced = True
            return [{"id": 1, "url": url, "title": "Fallback listing"}]

    config = StringConfig(
        string="""
urls:
  - https://www.example.com/search
"""
    )
    fallback = FallbackCrawler()
    config.set_searchers([EmptyNativeCrawler(), fallback])

    hunter = Hunter(config, IdMaintainer(":memory:"))

    assert hunter.crawl_for_exposes() == [
        {"id": 1, "url": "https://www.example.com/search", "title": "Fallback listing"}
    ]
    assert fallback.forced is True


def test_hunter_stops_after_first_successful_fallback():
    class EmptyNativeCrawler:
        URL_PATTERN = re.compile(r"https://www\.example\.com")

        def get_name(self):
            return "EmptyNativeCrawler"

        def crawl(self, url, max_pages=None):
            return []

    class FallbackCrawler:
        URL_PATTERN = re.compile(r".*")

        def __init__(self, name, results):
            self.name = name
            self.results = results
            self.calls = 0

        def get_name(self):
            return self.name

        def crawl_force(self, url, max_pages=None):
            self.calls += 1
            return self.results

    config = StringConfig(string="urls:\n  - https://www.example.com/search\n")
    first = FallbackCrawler(
        "FirstFallback",
        [{"id": 1, "url": "https://www.example.com/search", "title": "Found"}],
    )
    second = FallbackCrawler("SecondFallback", [{"id": 2, "title": "Should not run"}])
    config.set_searchers([EmptyNativeCrawler(), first, second])

    results = Hunter(config, IdMaintainer(":memory:")).crawl_for_exposes()

    assert [result["id"] for result in results] == [1]
    assert first.calls == 1
    assert second.calls == 0


def test_hunter_batches_urls_claimed_only_by_catch_all_fallback(monkeypatch):
    class CatchAllFallback:
        URL_PATTERN = re.compile(r"https?://")
        IS_FALLBACK = True

        def get_name(self):
            return "CatchAllFallback"

        def crawl(self, url, max_pages=None):
            return []

    urls = [
        "https://one.example/search",
        "https://two.example/search",
        "https://three.example/search",
    ]
    config = StringConfig(string="urls:\n" + "".join(f"  - {url}\n" for url in urls))
    config.set_searchers([CatchAllFallback()])
    hunter = Hunter(config, IdMaintainer(":memory:"))
    batch_calls = []

    def fake_batch(batch_urls):
        batch_calls.append(list(batch_urls))
        return {
            url: [{"id": index, "url": url, "title": f"Listing {index}"}]
            for index, url in enumerate(batch_urls, start=1)
        }

    monkeypatch.setattr(hunter, "_batch_scrape_unclaimed", fake_batch)

    results = hunter.crawl_for_exposes()

    assert batch_calls == [urls]
    assert [result["id"] for result in results] == [1, 2, 3]


def test_batch_and_individual_firecrawl_share_cycle_credit_budget(monkeypatch):
    class FreeFallback:
        URL_PATTERN = re.compile(r"https?://")
        IS_FALLBACK = True

        def get_name(self):
            return "FreeFallback"

        def crawl(self, url, max_pages=None):
            return []

    class BudgetedFirecrawl:
        URL_PATTERN = re.compile(r".*")

        def __init__(self):
            self.used = 0
            self.maximum = 4
            self.api_calls = 0

        def get_name(self):
            return "FirecrawlCrawler"

        def _is_firecrawl_enabled(self):
            return True

        def reserve_credits(self, requested):
            reserved = min(requested, self.maximum - self.used)
            self.used += reserved
            return reserved

        def crawl_force(self, url, max_pages=None):
            if self.used >= self.maximum:
                return []
            self.used += 1
            self.api_calls += 1
            return []

    urls = [
        "https://one.example/search",
        "https://two.example/search",
        "https://three.example/search",
    ]
    config = StringConfig(
        string=(
            "urls:\n"
            + "".join(f"  - {url}\n" for url in urls)
            + "firecrawl:\n"
            + "  enabled: true\n"
            + "  api_key: test-key\n"
            + "  max_credits_per_cycle: 4\n"
        )
    )
    firecrawl = BudgetedFirecrawl()
    config.set_searchers([FreeFallback(), firecrawl])
    batch_budgets = []

    def fake_batch_scrape_listings(**kwargs):
        batch_budgets.append(kwargs["max_credits"])
        return {url: [] for url in kwargs["urls"]}

    monkeypatch.setattr(
        "openhouse.firecrawl_batch.batch_scrape_listings",
        fake_batch_scrape_listings,
    )

    Hunter(config, IdMaintainer(":memory:")).crawl_for_exposes()

    assert batch_budgets == [3]
    assert firecrawl.used == 4
    assert firecrawl.api_calls == 1
