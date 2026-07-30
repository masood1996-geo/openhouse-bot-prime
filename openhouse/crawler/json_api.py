"""Crawlers for portals that serve their listing data as JSON.

These sites either expose an unofficial JSON endpoint that the front-end
SPA queries, or inline a complete JSON state blob on the search page.
Either way we can skip HTML scraping and read the structured payload
directly, which is faster and far more robust than CSS selectors.

The crawlers here all share the same shape:

  - ``URL_PATTERN`` claims the host so the Hunter routes the URL to us;
  - ``get_results`` tries (in order) a JSON endpoint → JSON-LD →
    ``__NEXT_DATA__`` → ``window.__INITIAL_STATE__`` → returns ``[]``.

If everything fails the URL is simply not claimed and the existing
Firecrawl / LLM fallback layer picks it up. Nothing else in the
pipeline changes.
"""
from __future__ import annotations

import json
import re
from typing import List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from openhouse.abstract_crawler import Crawler
from openhouse.json_helpers import (
    extract_jsonld_listings,
    extract_next_data_listings,
    normalize_api_listings,
)
from openhouse.logging import logger


def _safe_get_json(url: str, headers: dict, timeout: int = 25) -> Optional[dict]:
    """Fetch a URL and decode JSON; return None on any failure."""
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        logger.debug(
            "JSON API fetch failed for %s (%s)",
            url,
            type(exc).__name__,
        )
        return None
    if resp.status_code != 200:
        return None
    content_type = (resp.headers.get("content-type") or "").lower()
    if "json" not in content_type:
        # Some servers misreport; try to parse anyway.
        try:
            return resp.json()
        except ValueError:
            return None
    try:
        return resp.json()
    except ValueError:
        return None


def _walk_for_listings(payload, base_url: str = "") -> List[dict]:
    """Try every JSON-blob-style extractor on an arbitrary payload."""
    from openhouse.json_helpers import _walk_dicts, _maybe_listing_from_blob

    if payload is None:
        return []
    entries: List[dict] = []
    seen = set()
    for node in _walk_dicts(payload):
        entry = _maybe_listing_from_blob(node, base_url=base_url)
        if not entry:
            continue
        key = entry.get("url") or entry.get("title")
        if key in seen:
            continue
        seen.add(key)
        entries.append(entry)
    return entries


class _JsonPortalCrawler(Crawler):
    """Shared scaffolding for portal crawlers that prefer JSON over HTML."""

    URL_PATTERN: re.Pattern = re.compile(r"$^")
    BASE_URL: str = ""
    NAME: str = "JsonPortal"

    def __init__(self, config):
        super().__init__(config)
        self.config = config

    def get_name(self):  # noqa: D401 - keep API identical to other crawlers
        return self.NAME

    def get_results(self, search_url, max_pages=None):
        # Strategy 1: site-specific JSON endpoint (overridable).
        try:
            entries = self._fetch_json_api(search_url)
        except Exception as exc:
            logger.debug(
                "%s: JSON API path failed (%s)",
                self.NAME,
                type(exc).__name__,
            )
            entries = []
        if entries:
            for entry in entries:
                entry["crawler"] = self.NAME
            return entries

        # Strategy 2: parse HTML and look for JSON-LD / inline state.
        try:
            soup = self.get_page(search_url)
        except Exception as exc:
            logger.warning(
                "%s: page fetch failed for %s (%s)",
                self.NAME,
                search_url,
                type(exc).__name__,
            )
            raise
        entries = extract_jsonld_listings(soup, base_url=search_url)
        if not entries:
            entries = extract_next_data_listings(soup, base_url=search_url)
        if not entries:
            entries = self._html_fallback(soup, base_url=search_url)
        for entry in entries:
            entry["crawler"] = self.NAME
        return entries

    # Override per-site as needed.
    def _fetch_json_api(self, search_url: str) -> List[dict]:
        return []

    def extract_data(self, raw_data):
        # Maintain the abstract contract — used for tests and the
        # default crawl() path.
        return extract_jsonld_listings(raw_data) or extract_next_data_listings(raw_data)

    def _html_fallback(self, soup: BeautifulSoup, base_url: str = "") -> List[dict]:
        # As a final attempt, scan inline <script> tags for any JSON
        # that looks like listings (covers sites that don't use NEXT_DATA
        # but still inline JSON in a script tag).
        for script in soup.find_all("script"):
            text = script.string or script.get_text(strip=True) or ""
            if not text or len(text) < 50:
                continue
            # Look for an array of objects that contains rooms+price hints.
            for match in re.finditer(r"\[\s*\{.*?\}\s*\]", text, flags=re.DOTALL):
                candidate = match.group(0)
                if len(candidate) > 200_000:
                    continue
                if "Zimmer" not in candidate and "rooms" not in candidate and "miete" not in candidate.lower():
                    continue
                try:
                    payload = json.loads(candidate)
                except json.JSONDecodeError:
                    continue
                entries = _walk_for_listings(payload, base_url=base_url)
                if entries:
                    return entries
        return []


class Immobilo(_JsonPortalCrawler):
    """Crawler for immobilo.de — Next.js portal with inlined state."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?immobilo\.de")
    BASE_URL = "https://www.immobilo.de"
    NAME = "Immobilo"


class Wohnungsboerse(_JsonPortalCrawler):
    """Crawler for wohnungsboerse.net — has JSON-LD on every search page."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?wohnungsboerse\.net")
    BASE_URL = "https://www.wohnungsboerse.net"
    NAME = "Wohnungsboerse"


class Rentola(_JsonPortalCrawler):
    """Crawler for rentola.de — Next.js, listings in __NEXT_DATA__."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?rentola\.de")
    BASE_URL = "https://rentola.de"
    NAME = "Rentola"


class Immosuchmaschine(_JsonPortalCrawler):
    """Crawler for immosuchmaschine.de — sends JSON-LD on result pages."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?immosuchmaschine\.de")
    BASE_URL = "https://www.immosuchmaschine.de"
    NAME = "Immosuchmaschine"


class Meinestadt(_JsonPortalCrawler):
    """Crawler for meinestadt.de real-estate listings (JSON-LD present)."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?meinestadt\.de/[^/]+/immobilien")
    BASE_URL = "https://www.meinestadt.de"
    NAME = "Meinestadt"


class WohnungsboerseAPI(_JsonPortalCrawler):
    """Optional: targets wohnungsmarkt24.de which serves JSON-LD too."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?wohnungsmarkt24\.de")
    BASE_URL = "https://www.wohnungsmarkt24.de"
    NAME = "Wohnungsmarkt24"
