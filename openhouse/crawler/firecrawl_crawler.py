"""Firecrawl-powered universal crawler.

Uses the Firecrawl cloud API (https://firecrawl.dev) for:
- JS-rendered page fetching (no local ChromeDriver needed)
- Built-in proxy rotation and anti-bot bypass
- Structured JSON extraction via Pydantic schema
- German geolocation targeting for housing sites

Falls back gracefully when:
- Firecrawl API key is not configured → skips entirely
- Firecrawl API call fails → delegates to LlmUniversalCrawler
- JSON extraction returns nothing → retries with markdown + LLM parsing
"""
import hashlib
import os
import re
import traceback
from typing import Dict, List, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from openhouse.logging import logger
from openhouse.learning_memory import LearningMemory

FIRECRAWL_DISABLED_ENV = "OPENHOUSE_FIRECRAWL_DISABLED_THIS_RUN"
PAYMENT_REQUIRED_PATTERN = re.compile(
    r"payment required|insufficient credits|not enough credits|quota",
    re.IGNORECASE,
)


def _is_payment_required_error(error) -> bool:
    return bool(PAYMENT_REQUIRED_PATTERN.search(str(error)))


# ---------------------------------------------------------------------------
# Pydantic schemas for structured extraction
# ---------------------------------------------------------------------------

class ApartmentListing(BaseModel):
    """Schema for a single apartment listing extracted from a page."""
    title: str = Field(description="Listing title or short description of the apartment")
    rooms: Optional[str] = Field(None, description="Number of rooms, e.g. '2' or '3.5'")
    size: Optional[str] = Field(None, description="Apartment size in square meters, e.g. '55 m²'")
    price: Optional[str] = Field(None, description="Monthly rent price in EUR including Warmmiete if shown, e.g. '650 €'")
    address: Optional[str] = Field(None, description="Street address or neighborhood, e.g. 'Bergmannstraße 42, 10961 Berlin'")
    url: str = Field(description="Absolute URL to the listing detail page")
    image: Optional[str] = Field(None, description="Absolute URL to the primary listing image")


class ListingsPage(BaseModel):
    """Schema for all apartment listings found on a single page."""
    listings: List[ApartmentListing] = Field(
        default_factory=list,
        description="All apartment rental listings visible on the page"
    )


# ---------------------------------------------------------------------------
# Known site-specific action sequences (Phase 5 scaffold)
# ---------------------------------------------------------------------------

SITE_ACTIONS: Dict[str, list] = {
    # Sites that need form interaction before listings are visible.
    # Each value is a list of Firecrawl action dicts.
    # Example:
    # "deutsche-wohnen.com": [
    #     {"type": "click", "selector": "#city-select"},
    #     {"type": "write", "text": "Berlin"},
    #     {"type": "click", "selector": ".search-button"},
    #     {"type": "wait", "milliseconds": 2000},
    # ],
}


# ---------------------------------------------------------------------------
# FirecrawlCrawler
# ---------------------------------------------------------------------------

class FirecrawlCrawler:
    """Universal crawler powered by the Firecrawl cloud API.

    Positioned in the searcher pipeline *after* all native crawlers but
    *before* the LlmUniversalCrawler fallback.  Only activates when:
    1. A Firecrawl API key is configured, AND
    2. No native crawler has claimed the URL.
    """

    # Matches everything — guarded by is_compatible()
    URL_PATTERN = re.compile(r'.*')

    def __init__(self, config):
        self.config = config
        self._api_key = self._resolve_api_key()
        self._credits_used_this_cycle = 0
        self._max_credits_per_cycle = self._resolve_max_credits()
        self.memory = LearningMemory.from_config(config)
        self._client = None  # Lazy-initialized

        if not self._is_firecrawl_enabled():
            logger.info("FirecrawlCrawler: Disabled by config/environment")
        elif self._api_key:
            logger.info("FirecrawlCrawler: Enabled")
        else:
            logger.info("FirecrawlCrawler: No API key configured - will be inactive")

    # -- Config helpers -----------------------------------------------------

    def _resolve_api_key(self) -> Optional[str]:
        """Resolve the Firecrawl API key from config or environment."""
        # Config method first
        if hasattr(self.config, 'firecrawl_api_key'):
            key = self.config.firecrawl_api_key()
            if key:
                return key
        # Environment fallback
        return os.environ.get("FIRECRAWL_API_KEY") or os.environ.get("OPENHOUSE_FIRECRAWL_API_KEY")

    def _resolve_max_credits(self) -> int:
        """Max credits to spend in a single crawl cycle."""
        if hasattr(self.config, 'firecrawl_max_credits_per_cycle'):
            try:
                return self.config.firecrawl_max_credits_per_cycle()
            except Exception:
                pass
        return int(os.environ.get("FIRECRAWL_MAX_CREDITS_PER_CYCLE", "100"))

    def _is_firecrawl_enabled(self) -> bool:
        """Check if Firecrawl is explicitly enabled in config."""
        if os.environ.get(FIRECRAWL_DISABLED_ENV, "").lower() in ("true", "1", "yes", "on"):
            return False
        if hasattr(self.config, 'firecrawl_enabled'):
            try:
                return self.config.firecrawl_enabled()
            except Exception:
                pass
        env_val = os.environ.get("FIRECRAWL_ENABLED", os.environ.get("OPENHOUSE_FIRECRAWL_ENABLED"))
        if env_val is not None:
            return env_val.lower() in ("true", "1", "yes", "on")
        # Default: enabled if API key is present
        return bool(self._api_key)

    @property
    def client(self):
        """Lazy Firecrawl client initialization."""
        if self._client is None:
            try:
                from firecrawl import Firecrawl
                self._client = Firecrawl(api_key=self._api_key)
            except ImportError:
                logger.error("FirecrawlCrawler: 'firecrawl-py' package not installed. "
                             "Run: pip install firecrawl-py")
                raise
        return self._client

    # -- Pipeline interface -------------------------------------------------

    def get_name(self) -> str:
        return "FirecrawlCrawler"

    @staticmethod
    def _site_key(url: str) -> str:
        parsed = urlparse(url)
        return (parsed.netloc or parsed.path or url).replace("www.", "").lower()

    def is_compatible(self, url: str) -> bool:
        """Return True if this crawler should handle the URL."""
        if not self._api_key or not self._is_firecrawl_enabled():
            return False

        # Credit budget guard
        if self._credits_used_this_cycle >= self._max_credits_per_cycle:
            logger.info("FirecrawlCrawler: Credit budget exhausted (%d/%d), skipping %s",
                        self._credits_used_this_cycle, self._max_credits_per_cycle, url)
            return False

        # Don't compete with native crawlers
        for searcher in self.config.searchers():
            if searcher is self:
                continue
            if getattr(searcher, "IS_FALLBACK", False):
                continue
            # Skip other catch-all crawlers (LlmUniversalCrawler, etc.)
            if hasattr(searcher, 'URL_PATTERN') and searcher.URL_PATTERN.pattern == '.*':
                continue
            if hasattr(searcher, 'URL_PATTERN') and re.search(searcher.URL_PATTERN, url):
                return False

        return True

    def crawl(self, url: str, max_pages=None) -> list:
        """Main entry point for the crawl pipeline."""
        if not self.is_compatible(url):
            return []
        try:
            return self.get_results(url, max_pages)
        except ImportError:
            logger.error("FirecrawlCrawler: firecrawl-py not installed")
            return []
        except Exception as e:
            logger.warning("FirecrawlCrawler: Error on %s: %s\n%s",
                           url, str(e)[:200], traceback.format_exc())
            self.memory.record_failure(
                self._site_key(url),
                url=url,
                crawler=self.get_name(),
                error=e,
                failure_class="firecrawl_error",
            )
            return []

    def crawl_force(self, url: str, max_pages=None) -> list:
        """Run even when a native crawler claimed the URL."""
        if not self._api_key or not self._is_firecrawl_enabled():
            return []
        if self._credits_used_this_cycle >= self._max_credits_per_cycle:
            return []
        try:
            return self.get_results(url, max_pages)
        except Exception as e:
            logger.warning("FirecrawlCrawler: Force crawl failed on %s: %s", url, str(e)[:200])
            return []

    # -- Core extraction ----------------------------------------------------

    def get_results(self, url: str, max_pages=None) -> list:
        """Scrape a URL via Firecrawl and extract structured listings."""
        site_key = self._site_key(url)
        domain = urlparse(url).netloc.replace("www.", "")

        logger.info("FirecrawlCrawler: Scraping %s", url[:100])

        # Build scrape options
        scrape_kwargs = {
            "url": url,
            "formats": [
                {"type": "json", "schema": ListingsPage.model_json_schema()},
                "markdown",
            ],
            "location": {"country": "DE", "languages": ["de", "en"]},
            "timeout": 60000,
        }

        # Add site-specific actions if configured
        actions = SITE_ACTIONS.get(domain)
        if actions:
            scrape_kwargs["actions"] = actions
            logger.info("FirecrawlCrawler: Using %d pre-scrape actions for %s",
                        len(actions), domain)

        # Call Firecrawl API
        try:
            result = self.client.scrape(**scrape_kwargs)
            self._credits_used_this_cycle += 1
        except Exception as e:
            logger.warning("FirecrawlCrawler: API call failed for %s: %s", url, str(e)[:200])
            if _is_payment_required_error(e):
                os.environ[FIRECRAWL_DISABLED_ENV] = "true"
                logger.warning(
                    "FirecrawlCrawler: disabling Firecrawl for this process because the API has no usable credits"
                )
            self.memory.record_failure(
                site_key, url=url, crawler=self.get_name(),
                error=e, failure_class="api_error",
            )
            return []

        # Parse structured JSON response
        listings = self._extract_from_json(result, url)

        # Fallback: parse markdown with heuristic extraction
        if not listings:
            listings = self._extract_from_markdown(result, url)

        # Normalize and dedupe
        entries = self._normalize_entries(listings, base_url=url)

        if entries:
            logger.info("FirecrawlCrawler: Found %d listings from %s", len(entries), url[:80])
            self.memory.save_strategy(
                site_key=site_key,
                task_description="Firecrawl structured extraction",
                extraction_prompt="Pydantic schema JSON extraction",
                results_count=len(entries),
                url=url,
                crawler=self.get_name(),
            )
        else:
            logger.warning("FirecrawlCrawler: No listings from %s", url[:80])
            self.memory.record_failure(
                site_key, url=url, crawler=self.get_name(),
                error="No listings extracted", failure_class="empty_result",
            )

        return entries

    def _extract_from_json(self, result, url: str) -> List[dict]:
        """Extract listings from Firecrawl's structured JSON response."""
        json_data = None

        # Handle various response shapes from firecrawl-py
        if isinstance(result, dict):
            json_data = result.get("json") or result.get("data", {}).get("json")
        elif hasattr(result, "json"):
            json_data = result.json
        elif hasattr(result, "data") and hasattr(result.data, "json"):
            json_data = result.data.json

        if not json_data:
            return []

        # Parse the schema response
        if isinstance(json_data, dict):
            raw_listings = json_data.get("listings", [])
        elif isinstance(json_data, list):
            raw_listings = json_data
        else:
            return []

        listings = []
        for item in raw_listings:
            if isinstance(item, dict):
                title = item.get("title", "")
                listing_url = item.get("url", "")
                if title or listing_url:
                    listings.append(item)

        if listings:
            logger.info("FirecrawlCrawler: JSON extraction yielded %d listings", len(listings))

        return listings

    def _extract_from_markdown(self, result, url: str) -> List[dict]:
        """Fallback: extract listings from markdown using heuristic patterns."""
        markdown = None

        if isinstance(result, dict):
            markdown = result.get("markdown") or result.get("data", {}).get("markdown")
        elif hasattr(result, "markdown"):
            markdown = result.markdown
        elif hasattr(result, "data") and hasattr(result.data, "markdown"):
            markdown = result.data.markdown

        if not markdown or len(markdown) < 50:
            return []

        logger.info("FirecrawlCrawler: Falling back to markdown extraction (%d chars)", len(markdown))

        # Simple heuristic: look for listing-like patterns in markdown
        listings = []
        lines = markdown.split("\n")
        current_listing = {}

        import re as _re

        price_pattern = _re.compile(
            r'(\d[\d.,\s]{1,12}\s*(?:€|EUR|Euro))|(?:(?:€|EUR|Euro)\s*\d[\d.,\s]{1,12})',
            _re.IGNORECASE,
        )
        size_pattern = _re.compile(r'\d{1,4}(?:[,.]\d{1,2})?\s*(?:m²|m2|qm)', _re.IGNORECASE)
        rooms_pattern = _re.compile(r'\d+(?:[,.]\d+)?\s*(?:Zimmer|Zi\.?|rooms?)', _re.IGNORECASE)
        url_pattern = _re.compile(r'\[([^\]]+)\]\(([^)]+)\)')

        for line in lines:
            line = line.strip()
            if not line:
                if current_listing and (current_listing.get("title") or current_listing.get("url")):
                    listings.append(current_listing)
                    current_listing = {}
                continue

            # Headings become titles
            if line.startswith("#"):
                if current_listing and (current_listing.get("title") or current_listing.get("url")):
                    listings.append(current_listing)
                current_listing = {"title": line.lstrip("#").strip()}
                continue

            # Extract data fields
            price_match = price_pattern.search(line)
            if price_match and "price" not in current_listing:
                current_listing["price"] = price_match.group(0).strip()

            size_match = size_pattern.search(line)
            if size_match and "size" not in current_listing:
                current_listing["size"] = size_match.group(0).strip()

            rooms_match = rooms_pattern.search(line)
            if rooms_match and "rooms" not in current_listing:
                current_listing["rooms"] = rooms_match.group(0).strip()

            url_match = url_pattern.search(line)
            if url_match and "url" not in current_listing:
                link_url = url_match.group(2)
                if link_url.startswith("http"):
                    current_listing["url"] = link_url
                    if "title" not in current_listing:
                        current_listing["title"] = url_match.group(1)

        # Don't forget the last listing
        if current_listing and (current_listing.get("title") or current_listing.get("url")):
            listings.append(current_listing)

        # Filter: require at least price or size + url to be a real listing
        real_listings = []
        for listing in listings:
            has_data = bool(listing.get("price") or listing.get("size"))
            has_identity = bool(listing.get("url") or listing.get("title"))
            if has_data and has_identity:
                real_listings.append(listing)

        if real_listings:
            logger.info("FirecrawlCrawler: Markdown heuristic found %d listings", len(real_listings))

        return real_listings

    # -- Normalization ------------------------------------------------------

    def _normalize_entries(self, entries: list, base_url: str = "") -> list:
        """Normalize raw listing dicts to the pipeline schema."""
        seen_urls = set()
        valid = []

        for e in entries:
            if not isinstance(e, dict):
                continue

            title = e.get("title", "")
            url = e.get("url", "")

            if not title and not url:
                continue

            # Deduplicate by URL
            dedup_key = url or title
            if dedup_key in seen_urls:
                continue
            seen_urls.add(dedup_key)

            # Generate a stable ID
            ad_id = url or title
            processed_id = int(
                hashlib.sha256(ad_id.encode("utf-8")).hexdigest(), 16
            ) % 10**16

            valid.append({
                "id": processed_id,
                "title": str(title),
                "rooms": str(e.get("rooms", "")),
                "size": str(e.get("size", "")),
                "price": str(e.get("price", "")),
                "address": str(e.get("address", "")),
                "url": str(url),
                "image": e.get("image"),
                "crawler": "Firecrawl",
            })

        return valid

    def reset_cycle_credits(self):
        """Reset the per-cycle credit counter. Called at the start of each crawl cycle."""
        self._credits_used_this_cycle = 0

    def reserve_credits(self, requested: int) -> int:
        """Reserve credits for batch work performed outside this crawler."""
        remaining = max(
            0,
            self._max_credits_per_cycle - self._credits_used_this_cycle,
        )
        reserved = min(max(0, int(requested)), remaining)
        self._credits_used_this_cycle += reserved
        return reserved

    def get_credit_usage(self) -> dict:
        """Return credit usage info for monitoring."""
        return {
            "used": self._credits_used_this_cycle,
            "max": self._max_credits_per_cycle,
            "remaining": max(0, self._max_credits_per_cycle - self._credits_used_this_cycle),
        }
