"""Firecrawl batch scrape for parallel URL processing.

Groups URLs that aren't claimed by native crawlers and sends them
to Firecrawl's batch_scrape() endpoint in a single API call,
rather than scraping them one-by-one.

Benefits:
- Firecrawl parallelizes fetches internally → 3-5× faster than serial
- Single API call overhead vs. N individual requests
- Shared proxy/anti-bot session → better success rate on same domain
"""
import hashlib
import os
import re
from typing import Dict, List, Optional
from urllib.parse import urlparse

from openhouse.logging import logger

# Import the shared Pydantic schema
from openhouse.crawler.firecrawl_crawler import ListingsPage

FIRECRAWL_DISABLED_ENV = "OPENHOUSE_FIRECRAWL_DISABLED_THIS_RUN"
PAYMENT_REQUIRED_PATTERN = re.compile(
    r"payment required|insufficient credits|not enough credits|quota",
    re.IGNORECASE,
)


def batch_scrape_listings(
    api_key: str,
    urls: List[str],
    max_credits: int = 100,
    timeout: int = 120,
    poll_interval: int = 2,
) -> Dict[str, List[dict]]:
    """Scrape multiple URLs in parallel using Firecrawl batch_scrape.

    Args:
        api_key: Firecrawl API key
        urls: List of URLs to scrape
        max_credits: Maximum credits to spend (1 credit per URL)
        timeout: Max seconds to wait for the batch job to finish
        poll_interval: Seconds between status polls

    Returns:
        Dict mapping source URL → list of normalized listing dicts.
        Failed URLs will have an empty list.
    """
    if not urls:
        return {}
    if os.environ.get(FIRECRAWL_DISABLED_ENV, "").lower() in ("true", "1", "yes", "on"):
        return {url: [] for url in urls}

    # Budget guard
    if len(urls) > max_credits:
        logger.warning(
            "Firecrawl batch: Truncating %d URLs to credit limit %d",
            len(urls), max_credits,
        )
        urls = urls[:max_credits]

    try:
        from firecrawl import Firecrawl
    except ImportError:
        logger.error("firecrawl-py not installed. Run: pip install firecrawl-py")
        return {url: [] for url in urls}

    app = Firecrawl(api_key=api_key)

    logger.info("Firecrawl batch: Submitting %d URLs for parallel scrape", len(urls))

    try:
        job = app.batch_scrape(
            urls,
            formats=[
                {"type": "json", "schema": ListingsPage.model_json_schema()},
                "markdown",
            ],
            poll_interval=poll_interval,
            wait_timeout=timeout,
        )
    except Exception as e:
        logger.error("Firecrawl batch_scrape failed: %s", str(e)[:300])
        if PAYMENT_REQUIRED_PATTERN.search(str(e)):
            os.environ[FIRECRAWL_DISABLED_ENV] = "true"
            logger.warning("Firecrawl batch: disabling Firecrawl for this process because the API has no usable credits")
        return {url: [] for url in urls}

    # Process results
    results: Dict[str, List[dict]] = {url: [] for url in urls}
    total_listings = 0

    # job.data contains the list of scraped documents
    data_items = []
    if hasattr(job, "data") and job.data:
        data_items = job.data
    elif isinstance(job, dict) and "data" in job:
        data_items = job["data"]

    for item in data_items:
        # Determine which source URL this result belongs to
        source_url = _extract_source_url(item)
        if not source_url or source_url not in results:
            continue

        # Extract listings from structured JSON
        listings = _extract_listings_from_item(item, source_url)
        if listings:
            results[source_url] = listings
            total_listings += len(listings)

    logger.info(
        "Firecrawl batch: Completed — %d URLs → %d total listings",
        len(urls), total_listings,
    )

    return results


def _extract_source_url(item) -> Optional[str]:
    """Get the source URL from a batch scrape result item."""
    if isinstance(item, dict):
        metadata = item.get("metadata", {})
        return metadata.get("sourceURL") or metadata.get("source_url")
    if hasattr(item, "metadata"):
        meta = item.metadata
        if hasattr(meta, "source_url"):
            return meta.source_url
        if isinstance(meta, dict):
            return meta.get("sourceURL") or meta.get("source_url")
    return None


def _extract_listings_from_item(item, source_url: str) -> List[dict]:
    """Extract and normalize listings from a single batch result item."""
    json_data = None
    if isinstance(item, dict):
        json_data = item.get("json")
    elif hasattr(item, "json"):
        json_data = item.json

    raw_listings = []
    if isinstance(json_data, dict):
        raw_listings = json_data.get("listings", [])
    elif isinstance(json_data, list):
        raw_listings = json_data

    # Normalize
    seen = set()
    normalized = []
    for entry in raw_listings:
        if not isinstance(entry, dict):
            continue
        title = entry.get("title", "")
        url = entry.get("url", "")
        if not title and not url:
            continue

        dedup_key = url or title
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        ad_id = url or title
        processed_id = int(
            hashlib.sha256(ad_id.encode("utf-8")).hexdigest(), 16
        ) % 10**16

        normalized.append({
            "id": processed_id,
            "title": str(title),
            "rooms": str(entry.get("rooms", "")),
            "size": str(entry.get("size", "")),
            "price": str(entry.get("price", "")),
            "address": str(entry.get("address", "")),
            "url": str(url),
            "image": entry.get("image"),
            "crawler": "Firecrawl_Batch",
        })

    return normalized
