"""Native crawler for Berlin housing cooperatives (Genossenschaften).

Most cooperative websites share three traits:
  - low traffic volume (a handful of free units, rarely-updated pages),
  - a single ``Wohnungsangebote`` / ``Aktuelle Angebote`` HTML page that
    lists vacancies as repeated cards/tables/list items, and
  - either ``application/ld+json`` Schema.org markup (from modern CMS
    plugins) or a very predictable card layout.

Instead of one custom crawler per cooperative, this one targets every
cooperative domain in :mod:`openhouse.source_catalog`. The extraction
order is:

  1. ``extract_jsonld_listings`` (most accurate when present),
  2. ``extract_next_data_listings`` (covers React/Next/Nuxt CMSes),
  3. a heuristic listing-card scan (catches plain WordPress lists).

When nothing native works the URL still falls through to the existing
Firecrawl / LLM fallback layer — this crawler is purely additive.
"""
from __future__ import annotations

import hashlib
import re
from typing import Iterable, List, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from openhouse.abstract_crawler import Crawler
from openhouse.json_helpers import (
    extract_jsonld_listings,
    extract_next_data_listings,
)
from openhouse.logging import logger
from openhouse.source_catalog import BERLIN_SOURCES


_LISTING_PATTERN = re.compile(
    r"angebot|wohnung|expose|miet|frei|vermiet|objekt|"
    r"listing|apartment|estate|immo",
    re.IGNORECASE,
)
_PRICE_TEXT = re.compile(r"([\d.,]+)\s*(?:€|EUR)", re.IGNORECASE)
_SIZE_TEXT = re.compile(r"([\d.,]+)\s*(?:m²|m2|qm)", re.IGNORECASE)
_ROOMS_TEXT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:zimmer|zi\.?|raum)", re.IGNORECASE)


def _cooperative_domains() -> List[str]:
    """Pull every cooperative/municipal-style domain from the catalog.

    Native crawlers (Gewobag, HOWOGE, WBM, …) live in their own files and
    register their own ``URL_PATTERN`` — they will still win because the
    Hunter walks crawlers in registration order. This pattern is the
    safety net for everyone else.
    """
    domains: List[str] = []
    seen = set()
    for source in BERLIN_SOURCES:
        if source.category not in ("cooperative", "corporate", "wbs", "accessible"):
            continue
        host = urlparse(source.url).netloc.replace("www.", "")
        if not host or host in seen:
            continue
        seen.add(host)
        domains.append(re.escape(host))
    return domains


def _build_pattern() -> re.Pattern:
    domains = _cooperative_domains()
    if not domains:
        # Fall back to a never-matching pattern so the crawler is inert.
        return re.compile(r"$^")
    return re.compile(r"https?://(?:www\.)?(?:" + "|".join(domains) + ")", re.IGNORECASE)


class CooperativeCrawler(Crawler):
    """Generic native crawler for Berlin cooperative & corporate landlord sites."""

    URL_PATTERN = _build_pattern()
    # Marks this as a catch-all fallback so other fallbacks (the generic
    # last-resort crawler) don't treat it as "claiming" a URL.
    IS_FALLBACK = True

    def __init__(self, config):
        super().__init__(config)
        self.config = config

    def _is_claimed_by_native(self, url: str) -> bool:
        """Defer to any *specific* native crawler that already claims this URL.

        Several catalog entries (Vonovia, Deutsche Wohnen, …) are in the
        ``corporate``/``cooperative`` categories *and* have their own dedicated
        crawler. Without this check the Hunter would run both crawlers on the
        same URL and fetch it twice. Other fallback crawlers (``IS_FALLBACK``)
        are ignored so two catch-alls never defer to each other.
        """
        try:
            for searcher in self.config.searchers():
                if searcher is self:
                    continue
                if getattr(searcher, "IS_FALLBACK", False):
                    continue
                pattern = getattr(searcher, "URL_PATTERN", None)
                if pattern is None:
                    continue
                if pattern.pattern in ("$^", ".*"):
                    continue
                if pattern.search(url):
                    return True
        except Exception:
            return False
        return False

    # The Hunter calls crawl() with URL_PATTERN already matched, so we
    # can keep get_results() simple here.
    def get_results(self, search_url, max_pages=None):
        if self._is_claimed_by_native(search_url):
            return []
        try:
            soup = self.get_page(search_url)
        except Exception as exc:
            logger.warning(
                "CooperativeCrawler: fetch failed for %s (%s)",
                search_url,
                type(exc).__name__,
            )
            raise
        entries = self.extract_data(soup, base_url=search_url)
        if entries:
            logger.info("CooperativeCrawler: %d listings from %s", len(entries), search_url[:80])
        return entries

    def crawl(self, url, max_pages=None):
        """Override Crawler.crawl() so we honor _is_claimed_by_native at the
        very entry-point too — this matters because the Hunter currently
        runs *every* matching native crawler in sequence, so we want the
        fast path here as well.
        """
        if self._is_claimed_by_native(url):
            return []
        return super().crawl(url, max_pages)

    # Accept the abstract signature (raw_data only) so the parent's
    # default crawl() also works, but tolerate a base_url kwarg.
    def extract_data(self, raw_data: BeautifulSoup, base_url: str = ""):
        if raw_data is None:
            return []

        # 1. Schema.org JSON-LD — the most reliable signal when present.
        entries = extract_jsonld_listings(raw_data, base_url=base_url)
        if entries:
            return self._finalize(entries, base_url=base_url)

        # 2. Next.js / Nuxt / window.__INITIAL_STATE__ blobs.
        entries = extract_next_data_listings(raw_data, base_url=base_url)
        if entries:
            return self._finalize(entries, base_url=base_url)

        # 3. Heuristic listing-card scan, then a PDF-vacancy-list fallback
        #    (many small cooperatives only publish a linked PDF).
        cards = self._scan_cards(raw_data, base_url=base_url)
        if not cards:
            cards = self._scan_pdf_links(raw_data, base_url=base_url)
        return self._finalize(cards, base_url=base_url)

    def _scan_pdf_links(self, soup: BeautifulSoup, base_url: str = "") -> List[dict]:
        """Last resort: surface linked PDF vacancy lists as a single listing.

        Many Genossenschaften publish their free flats as a downloadable
        ``Wohnungsangebote.pdf``. We can't parse rents out of the PDF here,
        but pointing the user straight at the current list is still useful.
        """
        entries: List[dict] = []
        seen = set()
        for link in soup.find_all("a", href=True):
            href = str(link.get("href", "")).strip()
            if not href.lower().endswith(".pdf"):
                continue
            text = link.get_text(" ", strip=True)
            haystack = f"{href} {text}".lower()
            if not re.search(r"angebot|wohnung|miet|frei|vermiet", haystack):
                continue
            url = urljoin(base_url, href) if base_url else href
            if url in seen:
                continue
            seen.add(url)
            entries.append(
                {
                    "id": int(hashlib.sha256(url.encode("utf-8")).hexdigest(), 16) % 10**16,
                    "title": (text or "Aktuelle Wohnungsangebote (PDF)")[:160],
                    "rooms": "",
                    "size": "",
                    "price": "",
                    "address": "",
                    "url": url,
                    "image": None,
                    "crawler": self.get_name(),
                }
            )
        return entries

    # ------------------------------------------------------------------
    # Heuristic fallback
    # ------------------------------------------------------------------

    def _scan_cards(self, soup: BeautifulSoup, base_url: str = "") -> List[dict]:
        entries: List[dict] = []
        seen_urls = set()

        candidates: Iterable[Tag] = (
            soup.find_all(
                ["article", "li", "div"],
                class_=re.compile(_LISTING_PATTERN.pattern, re.IGNORECASE),
            )
            or soup.find_all("article")
            # Many cooperatives render vacancies as table rows.
            or soup.find_all("tr")
            or soup.find_all("a", href=_LISTING_PATTERN)
        )

        for card in candidates:
            if not isinstance(card, Tag):
                continue
            text = card.get_text(" ", strip=True)
            if len(text) < 25 or len(text) > 4000:
                continue

            link = card if card.name == "a" else card.find("a", href=True)
            if not isinstance(link, Tag):
                continue
            href = str(link.get("href", "")).strip()
            if not href or href.startswith(("mailto:", "tel:", "javascript:")):
                continue
            url = urljoin(base_url, href) if base_url else href
            if url in seen_urls:
                continue

            price_match = _PRICE_TEXT.search(text)
            size_match = _SIZE_TEXT.search(text)
            rooms_match = _ROOMS_TEXT.search(text)
            # Require a real listing link plus at least one concrete signal
            # (price, size, or rooms). The previous "need 2 signals" rule
            # dropped many valid cooperative cards that only show size+rooms
            # or just a price. Downstream filters (city/price/quality/dedup)
            # remove anything that slips through.
            if not (price_match or size_match or rooms_match):
                continue

            seen_urls.add(url)
            title = self._pick_title(card, fallback=text)
            address = self._pick_address(card)
            image = self._pick_image(card, base_url=base_url)
            entries.append(
                {
                    "id": int(
                        hashlib.sha256(url.encode("utf-8")).hexdigest(), 16
                    )
                    % 10**16,
                    "title": title,
                    "rooms": rooms_match.group(1) if rooms_match else "",
                    "size": (size_match.group(0).strip() if size_match else ""),
                    "price": (price_match.group(0).strip() if price_match else ""),
                    "address": address,
                    "url": url,
                    "image": image,
                    "crawler": self.get_name(),
                }
            )
        return entries

    @staticmethod
    def _pick_title(card: Tag, fallback: str = "") -> str:
        for level in ("h2", "h3", "h4", "h5"):
            heading = card.find(level)
            if isinstance(heading, Tag):
                text = heading.get_text(" ", strip=True)
                if len(text) >= 5:
                    return text[:160]
        link = card if card.name == "a" else card.find("a")
        if isinstance(link, Tag):
            text = link.get_text(" ", strip=True)
            if len(text) >= 5:
                return text[:160]
        return (fallback or "Cooperative Listing")[:160]

    @staticmethod
    def _pick_address(card: Tag) -> str:
        addr = card.find(class_=re.compile(r"address|strasse|street|location", re.IGNORECASE))
        if isinstance(addr, Tag):
            return addr.get_text(" ", strip=True)[:200]
        # Look for an inline 5-digit zip "10115 Berlin" pattern in text.
        match = re.search(
            r"(\d{5}\s+(?:Berlin|[\wäöüß-]+))",
            card.get_text(" ", strip=True),
        )
        return match.group(1) if match else ""

    @staticmethod
    def _pick_image(card: Tag, base_url: str = "") -> Optional[str]:
        img = card.find("img")
        if not isinstance(img, Tag):
            return None
        src = img.get("src") or img.get("data-src") or img.get("data-original")
        if not src:
            return None
        return urljoin(base_url, str(src)) if base_url else str(src)

    # ------------------------------------------------------------------
    # Post-processing
    # ------------------------------------------------------------------

    def _finalize(self, entries: List[dict], base_url: str = "") -> List[dict]:
        cleaned: List[dict] = []
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            url = entry.get("url") or entry.get("title") or ""
            if url in seen:
                continue
            seen.add(url)
            # JSON-LD / JSON blobs marked themselves; rewrite to a stable name
            # (CooperativeCrawler, or the subclass name for the generic fallback).
            entry["crawler"] = self.get_name()
            cleaned.append(entry)
        return cleaned
