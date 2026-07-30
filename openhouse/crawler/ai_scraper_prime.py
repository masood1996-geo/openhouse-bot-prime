"""Optional AI Scraper Prime fallback for otherwise unresolved listing pages."""

from __future__ import annotations

import hashlib
import importlib
import re
from collections.abc import Callable
from typing import Any

from openhouse.logging import logger

LISTING_SCHEMA = {
    "title": "Listing title",
    "price": "Monthly rent with currency",
    "rooms": "Number of rooms",
    "size": "Floor area",
    "address": "Address or neighborhood",
    "url": "Canonical listing URL",
    "image_url": "Primary image URL",
    "available_from": "Availability date",
}


class AIScraperPrimeCrawler:
    """Adapt AI Scraper's public API to OpenHouse listing dictionaries."""

    URL_PATTERN = re.compile(r".*", re.IGNORECASE)
    IS_FALLBACK = True

    def __init__(
        self,
        config,
        *,
        scraper_factory: Callable[..., Any] | None = None,
    ):
        self.config = config
        self._scraper_factory = scraper_factory
        self._scraper = None

    def get_name(self) -> str:
        return type(self).__name__

    def is_compatible(self, url: str) -> bool:
        return bool(self.config.ai_scraper_enabled())

    def _factory(self) -> Callable[..., Any]:
        if self._scraper_factory is not None:
            return self._scraper_factory
        try:
            module = importlib.import_module("ai_scraper")
        except ImportError as error:
            raise RuntimeError(
                "AI Scraper Prime fallback is enabled but the optional "
                "ai-scraper-prime package is not installed"
            ) from error
        return module.AIScraper

    def _get_scraper(self):
        if self._scraper is None:
            self._scraper = self._factory()(
                provider=self.config.ai_scraper_provider(),
                api_key=self.config.ai_scraper_api_key() or "",
                model=self.config.ai_scraper_model(),
                fallback_model=self.config.ai_scraper_fallback_model(),
                learning=self.config.ai_scraper_learning_enabled(),
                memory_path=self.config.ai_scraper_memory_path(),
            )
        return self._scraper

    def crawl(self, url: str, max_pages=None) -> list[dict]:
        return self.crawl_force(url, max_pages=max_pages)

    def crawl_force(self, url: str, max_pages=None) -> list[dict]:
        """Run the configured scraper and return consumed OpenHouse records."""

        if not self.is_compatible(url):
            return []
        results = self._get_scraper().scrape(
            url,
            LISTING_SCHEMA,
            instructions=(
                "Extract only genuine property listings. Preserve canonical "
                "listing URLs and do not infer missing values."
            ),
        )
        listings = self._normalize(results)
        logger.info(
            "AIScraperPrimeCrawler: normalized %d listings",
            len(listings),
        )
        return listings

    def _normalize(self, results: list[dict]) -> list[dict]:
        listings = []
        seen = set()
        for item in results:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            if not url or not title or url in seen:
                continue
            seen.add(url)
            listings.append(
                {
                    "id": int(
                        hashlib.sha256(url.encode("utf-8")).hexdigest(),
                        16,
                    )
                    % 10**16,
                    "title": title,
                    "price": item.get("price") or "",
                    "rooms": item.get("rooms") or "",
                    "size": item.get("size") or "",
                    "address": item.get("address") or "",
                    "url": url,
                    "image": item.get("image_url") or None,
                    "available_from": item.get("available_from") or "",
                    "crawler": self.get_name(),
                }
            )
        return listings

    def close(self) -> None:
        if self._scraper is not None:
            self._scraper.close()
            self._scraper = None
