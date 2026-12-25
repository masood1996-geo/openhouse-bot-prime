"""Smart Crawler — AI-powered web agent using browser-use + OpenRouter API.

Uses an LLM (liquid/lfm-2.5-1.2b-thinking:free via OpenRouter) to autonomously
navigate complex websites: click dropdowns, fill forms, and extract apartment
listings from sites that can't be scraped with simple HTML parsing.

Features:
- Self-learning via LearningMemory (strategy caching with scoring)
- Deep crawling: follows subpage links to discover listing pages
- Expanded site list from Berlin makler/agents/providers directory
"""
import asyncio
import json
import os
import re
import traceback
from typing import Dict, List, Optional
from datetime import datetime
from urllib.parse import urlparse, urljoin

from dotenv import load_dotenv
from openhouse.logging import logger
from openhouse.learning_memory import LearningMemory

load_dotenv()

# ─── Configuration ───────────────────────────────────────────────────
BLACKBOX_API_KEY = os.getenv("BLACKBOX_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
KILOCODE_API_KEY = os.getenv("KILOCODE_API_KEY", "")
FIRECRAWL_DISABLED_ENV = "OPENHOUSE_FIRECRAWL_DISABLED_THIS_RUN"
PAYMENT_REQUIRED_PATTERN = re.compile(
    r"payment required|insufficient credits|not enough credits|quota",
    re.IGNORECASE,
)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in ("true", "1", "yes", "on")


def _normalize_model(model: str) -> str:
    return str(model or "").strip()


def _smart_ai_settings():
    provider = (os.getenv("OPENHOUSE_AI_PROVIDER", "") or "").lower().strip()
    model = _normalize_model(os.getenv("OPENHOUSE_AI_MODEL", ""))
    configured_key = os.getenv("OPENHOUSE_AI_API_KEY", "")

    providers = {
        "blackbox": {
            "key": configured_key or BLACKBOX_API_KEY,
            "base_url": "https://api.blackbox.ai",
            "model": model or _normalize_model(os.getenv("BLACKBOX_MODEL", "")),
        },
        "openrouter": {
            "key": configured_key or OPENROUTER_API_KEY,
            "base_url": "https://openrouter.ai/api/v1",
            "model": model or os.getenv("OPENROUTER_MODEL", ""),
        },
        "kilo": {
            "key": configured_key or KILOCODE_API_KEY,
            "base_url": "https://api.kilo.ai/api/gateway",
            "model": model or os.getenv("KILOCODE_MODEL", ""),
        },
        "kilocode": {
            "key": configured_key or KILOCODE_API_KEY,
            "base_url": "https://api.kilo.ai/api/gateway",
            "model": model or os.getenv("KILOCODE_MODEL", ""),
        },
    }

    order = [provider] if provider else []
    order.extend(["blackbox", "openrouter", "kilo"])
    for candidate in order:
        settings = providers.get(candidate)
        if settings and settings["key"] and settings["model"]:
            return candidate, settings["key"], settings["base_url"], settings["model"]
    return "", "", "", ""


def _firecrawl_enabled() -> bool:
    if _env_bool(FIRECRAWL_DISABLED_ENV, default=False):
        return False
    value = os.getenv("OPENHOUSE_FIRECRAWL_ENABLED", os.getenv("FIRECRAWL_ENABLED"))
    if value is not None:
        return value.lower() in ("true", "1", "yes", "on")
    return bool(os.getenv("FIRECRAWL_API_KEY") or os.getenv("OPENHOUSE_FIRECRAWL_API_KEY"))

# ─── Smart Crawl Sites ──────────────────────────────────────────────
# The previous version of this file hard-coded an out-of-date list of
# URLs (Covivio's German rental search 404s, ``bgp.de`` is the wrong
# domain for Beamten-Wohnungs-Verein Köpenick, etc.).  We now derive the
# smart-crawl target list from :mod:`openhouse.source_catalog` so the
# catalog is the single source of truth.
#
# We pull sources where the catalog explicitly marked ``mode="browser"``
# (these need JS execution and a real agent) and a handful of high-value
# corporate landlords that benefit from agent-style navigation.
_DEFAULT_TASK = (
    "Find all apartment rental listings visible on this Berlin search "
    "page. Use any filters or dropdowns required to surface Berlin "
    "rentals. For each listing return title, address, rooms, size, "
    "price, URL."
)

_BROWSER_CATEGORIES = {"furnished", "corporate", "shared", "student", "agent"}


def _build_smart_sites():
    """Derive the smart-crawl site list from the curated catalog.

    Falls back to a small built-in list if the import fails (unit tests,
    bundling, etc.) so this module always has *some* sites to crawl.
    """
    try:
        from openhouse.source_catalog import BERLIN_SOURCES  # local import
    except Exception:
        return _FALLBACK_SITES

    sites = []
    seen = set()
    for source in BERLIN_SOURCES:
        # Only target sources that the catalog flagged as needing a
        # browser, or high-value corporate/furnished pages where JS
        # rendering tends to be required.
        if source.mode != "browser" and source.category not in _BROWSER_CATEGORIES:
            continue
        if source.url in seen:
            continue
        seen.add(source.url)
        sites.append(
            {
                "key": _slugify(source.name),
                "url": source.url,
                "task": _DEFAULT_TASK,
                "deep_crawl": source.priority in ("core", "high"),
            }
        )
    return sites or _FALLBACK_SITES


def _slugify(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "_", name or "").strip("_").lower()
    return text or "site"


_FALLBACK_SITES = [
    {
        "key": "wunderflats",
        "url": "https://www.wunderflats.com/en/furnished-apartments/berlin",
        "task": _DEFAULT_TASK,
        "deep_crawl": False,
    },
    {
        "key": "housinganywhere",
        "url": "https://www.housinganywhere.com/s/Berlin--Germany",
        "task": _DEFAULT_TASK,
        "deep_crawl": False,
    },
]


SMART_CRAWL_SITES = _build_smart_sites()

# Per-site timeout in seconds
SMART_CRAWL_TIMEOUT = 120

# Circuit breaker: skip sites with this many consecutive failures
CIRCUIT_BREAKER_THRESHOLD = 3
CIRCUIT_BREAKER_COOLDOWN = 6 * 3600  # 6 hours

# Maximum concurrent site crawls
MAX_CONCURRENT_CRAWLS = 3

# ─── Learning Memory ─────────────────────────────────────────────────
memory = LearningMemory()


def _extract_listings_from_text(text: str) -> List[Dict]:
    """Extract structured listing data from LLM agent output text."""
    listings = []

    # Try to find JSON arrays in the text
    json_patterns = [
        r'```json\s*\n?([\s\S]*?)\n?\s*```',  # JSON in code fences
        r'\[[\s\S]*?\]',  # Any JSON array
    ]

    for pattern in json_patterns:
        matches = re.findall(pattern, text)
        for match in matches:
            try:
                data = json.loads(match)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            listing = _normalize_listing(item)
                            if listing:
                                listings.append(listing)
                    if listings:
                        return listings
            except json.JSONDecodeError:
                continue

    # Fallback: try to parse individual JSON objects
    obj_pattern = r'\{[^{}]*(?:"title"|"address"|"price"|"url")[^{}]*\}'
    for match in re.findall(obj_pattern, text):
        try:
            item = json.loads(match)
            listing = _normalize_listing(item)
            if listing:
                listings.append(listing)
        except json.JSONDecodeError:
            continue

    return listings


def _normalize_listing(item: dict) -> Optional[Dict]:
    """Normalize a raw listing dict into our standard format."""
    if not isinstance(item, dict):
        return None

    title = (item.get('title') or item.get('name') or
             item.get('heading') or item.get('description') or 'Unknown')
    address = (item.get('address') or item.get('location') or
               item.get('street') or 'N/A')
    rooms = item.get('rooms') or item.get('num_rooms') or item.get('zimmer') or 'N/A'
    size = item.get('size') or item.get('area') or item.get('sqm') or 'N/A'
    price = (item.get('price') or item.get('rent') or
             item.get('monthly_rent') or item.get('miete') or 'N/A')
    url = item.get('url') or item.get('link') or item.get('href') or ''

    if title == 'Unknown' and not url:
        return None

    return {
        'title': str(title),
        'address': str(address),
        'rooms': str(rooms),
        'size': str(size),
        'price': str(price),
        'url': str(url),
        'crawler': 'SmartAgent',
    }


def _extract_subpage_urls(text: str, base_url: str) -> List[str]:
    """Extract discovered subpage URLs from agent output for deep crawling."""
    urls = []
    # Find URLs in the text
    url_pattern = r'https?://[^\s<>"\')\]]+(?:/[^\s<>"\')\]]*)*'
    found = re.findall(url_pattern, text)
    base_domain = urlparse(base_url).netloc

    for u in found:
        parsed = urlparse(u)
        # Only keep URLs from the same domain
        if parsed.netloc == base_domain and u != base_url:
            # Filter for likely listing/apartment pages
            path_lower = parsed.path.lower()
            listing_keywords = [
                'wohnung', 'apartment', 'listing', 'expose',
                'mieten', 'rental', 'angebot', 'objekt',
                'immobilie', 'detail', 'offer', 'property',
            ]
            if any(kw in path_lower for kw in listing_keywords):
                urls.append(u)

    return list(set(urls))[:20]  # Cap at 20 subpages


async def smart_crawl_site(site_config: dict) -> List[Dict]:
    """Crawl a single site using Firecrawl agent (preferred) or browser-use fallback.

    Firecrawl agent path:
    - Sends the URL + task description to Firecrawl's /agent endpoint
    - Uses Pydantic schema for structured JSON output
    - No local browser instance needed
    - Built-in proxy rotation and anti-bot bypass

    Browser-use fallback (when Firecrawl unavailable):
    - Original browser-use + OpenRouter LLM agent
    - Requires local ChromeDriver and free LLM API
    """
    site_key = site_config['key']
    url = site_config['url']
    task = site_config['task']
    deep_crawl = site_config.get('deep_crawl', False)

    logger.info("SmartCrawl: Starting '%s' at %s (deep=%s)",
                site_key, url[:80], deep_crawl)

    # ── Try Firecrawl Agent first ─────────────────────────────────────
    firecrawl_key = os.getenv("FIRECRAWL_API_KEY") or os.getenv("OPENHOUSE_FIRECRAWL_API_KEY")
    if firecrawl_key and _firecrawl_enabled():
        try:
            listings = await _smart_crawl_firecrawl(site_config, firecrawl_key)
            if listings:
                return listings
            logger.info("SmartCrawl: Firecrawl agent returned no results for '%s', "
                        "trying browser-use fallback", site_key)
        except Exception as e:
            logger.warning("SmartCrawl: Firecrawl agent failed for '%s': %s, "
                           "trying browser-use fallback",
                           site_key, str(e)[:200])

    # ── Fallback: browser-use + LLM ──────────────────────────────────
    return await _smart_crawl_browser_use(site_config)


async def _smart_crawl_firecrawl(site_config: dict, api_key: str) -> List[Dict]:
    """Crawl a site using Firecrawl's /agent endpoint with structured output."""
    from openhouse.crawler.firecrawl_crawler import ListingsPage

    site_key = site_config['key']
    url = site_config['url']
    task = site_config['task']

    logger.info("SmartCrawl/Firecrawl: Agent crawl for '%s'", site_key)

    try:
        from firecrawl import Firecrawl
    except ImportError:
        logger.error("SmartCrawl/Firecrawl: firecrawl-py not installed")
        raise

    app = Firecrawl(api_key=api_key)

    # Build the prompt for the agent
    prompt = (
        f"{task}\n\n"
        f"Extract ALL apartment rental listings visible on the page. "
        f"For each listing, get: title, rooms, size, price, address, url, image. "
        f"Prefer warm rent (Warmmiete) over cold rent (Kaltmiete). "
        f"Return absolute URLs for listing detail pages."
    )

    # Check for learned strategy hints
    replay_hint = memory.generate_replay_prompt(site_key)
    failure_hint = memory.generate_failure_prompt(site_key)
    if replay_hint:
        prompt += f"\n\nHINT from previous successful extraction:\n{replay_hint}"
    if failure_hint:
        prompt += f"\n\nHINT from previous failures:\n{failure_hint}"

    # Call Firecrawl agent
    try:
        result = app.agent(
            urls=[url],
            prompt=prompt,
            schema=ListingsPage,
            model=os.getenv("FIRECRAWL_AGENT_MODEL", "spark-1-mini"),
            max_credits=50,
        )
    except Exception as exc:
        if PAYMENT_REQUIRED_PATTERN.search(str(exc)):
            os.environ[FIRECRAWL_DISABLED_ENV] = "true"
            memory.record_failure(
                site_key,
                url=url,
                crawler="SmartAgent_Firecrawl",
                error=exc,
                failure_class="api_error",
            )
        raise

    # Parse results
    listings = []
    data = None

    if hasattr(result, "data"):
        data = result.data
    elif isinstance(result, dict):
        data = result.get("data")

    if isinstance(data, dict):
        raw_listings = data.get("listings", [])
    elif isinstance(data, list):
        raw_listings = data
    else:
        raw_listings = []

    for item in raw_listings:
        if not isinstance(item, dict):
            continue
        listing = _normalize_listing(item)
        if listing:
            listing["crawler"] = "SmartAgent_Firecrawl"
            listings.append(listing)

    # Save discovered URLs for deep crawl
    if listings:
        discovered_urls = [l.get("url", "") for l in listings if l.get("url")]
        if discovered_urls:
            memory.save_discovered_urls(site_key, discovered_urls)

        logger.info("SmartCrawl/Firecrawl: Found %d listings from '%s'",
                     len(listings), site_key)
        memory.save_strategy(
            site_key=site_key,
            task_description=task,
            extraction_prompt="Firecrawl /agent with Pydantic schema",
            results_count=len(listings),
            url=url,
            crawler="SmartAgent_Firecrawl",
        )
    else:
        logger.warning("SmartCrawl/Firecrawl: No listings from '%s'", site_key)
        memory.record_failure(
            site_key,
            url=url,
            crawler="SmartAgent_Firecrawl",
            error="No listings extracted",
            failure_class="empty_result",
        )

    return listings


async def _smart_crawl_browser_use(site_config: dict) -> List[Dict]:
    """Original browser-use + LLM agent crawl (fallback when Firecrawl unavailable).

    Supports deep crawling: if the agent finds subpage links,
    it can follow them to extract more listing details.
    """
    site_key = site_config['key']
    url = site_config['url']
    task = site_config['task']
    deep_crawl = site_config.get('deep_crawl', False)

    try:
        from langchain_openai import ChatOpenAI
        from browser_use import Agent

        # Initialize LLM
        provider, api_key, base_url, model = _smart_ai_settings()
        if not api_key or not model:
            logger.warning("SmartCrawler: no configured AI provider/model available")
            return []

        extra_headers = {}
        if provider == "openrouter":
            extra_headers = {
                "HTTP-Referer": "https://github.com/masood1996-geo/openhouse-bot-prime",
                "X-Title": "OpenHouse Bot",
            }

        llm = ChatOpenAI(
            model=model,
            base_url=base_url,
            api_key=api_key,
            temperature=0.1,
            max_tokens=4096,
            default_headers=extra_headers if extra_headers else None,
        )

        # Check for learned strategy
        replay_hint = memory.generate_replay_prompt(site_key)
        failure_hint = memory.generate_failure_prompt(site_key)

        # Build task prompt
        full_task = f"Go to {url}\n\n{task}\n\n"
        if replay_hint:
            full_task += f"HINT from previous successful visit:\n{replay_hint}\n\n"
        if failure_hint:
            full_task += f"HINT from previous failed visits:\n{failure_hint}\n\n"

        if deep_crawl:
            full_task += (
                "DEEP CRAWL MODE: Also look for links to individual listing pages "
                "or additional search result pages. If you find pagination or "
                "'next page' buttons, try to get listings from multiple pages. "
                "Include the full URLs of any listing detail pages you find.\n\n"
            )

        full_task += (
            "IMPORTANT: Return ONLY a JSON array of objects with these keys: "
            "title, address, rooms, size, price, url. "
            "Do not include any other text before or after the JSON."
        )

        # Run agent
        agent = Agent(
            task=full_task,
            llm=llm,
            use_vision=False,
            max_actions_per_step=5,
        )

        result = await agent.run(max_steps=15)

        # Extract result text
        result_text = ""
        if hasattr(result, 'final_result') and result.final_result:
            result_text = str(result.final_result)
        elif hasattr(result, 'history') and result.history:
            for msg in reversed(result.history):
                if hasattr(msg, 'result') and msg.result:
                    result_text = str(msg.result)
                    break

        if not result_text:
            result_text = str(result)

        logger.info("SmartCrawl: Result for '%s': %d chars", site_key, len(result_text))

        # Parse listings
        listings = _extract_listings_from_text(result_text)

        # Deep crawl: extract and save discovered subpage URLs
        if deep_crawl and result_text:
            subpage_urls = _extract_subpage_urls(result_text, url)
            if subpage_urls:
                logger.info("SmartCrawl: Deep crawl found %d subpage URLs for '%s'",
                           len(subpage_urls), site_key)
                # Save discovered URLs in the strategy for future 1-shot searching
                memory.save_discovered_urls(site_key, subpage_urls)

        if listings:
            logger.info("SmartCrawl: Found %d listings from '%s'",
                       len(listings), site_key)
            memory.save_strategy(
                site_key=site_key,
                task_description=task,
                extraction_prompt=full_task,
                results_count=len(listings),
                url=url,
                crawler="SmartAgent",
            )
        else:
            logger.warning("SmartCrawl: No listings from '%s'", site_key)
            memory.record_failure(
                site_key,
                url=url,
                crawler="SmartAgent",
                error="No listings extracted",
                failure_class="empty_result",
            )

        return listings

    except ImportError as e:
        logger.error("SmartCrawl: Missing dependency: %s", e)
        memory.record_failure(
            site_key,
            url=url,
            crawler="SmartAgent",
            error=e,
            failure_class="missing_dependency",
        )
        return []
    except Exception as e:
        logger.error("SmartCrawl: Error on '%s': %s\n%s",
                    site_key, str(e)[:200], traceback.format_exc())
        memory.record_failure(
            site_key,
            url=url,
            crawler="SmartAgent",
            error=e,
            failure_class="agent_error",
        )
        return []


def _should_skip_site(site_key: str) -> bool:
    """Check circuit breaker: skip sites with too many consecutive failures."""
    strategy = memory.strategies.get(site_key, {})
    consecutive = strategy.get('consecutive_failures', 0)
    if consecutive < CIRCUIT_BREAKER_THRESHOLD:
        return False
    last_failure = strategy.get('last_failure_time', 0)
    import time as _time
    elapsed = _time.time() - last_failure
    if elapsed < CIRCUIT_BREAKER_COOLDOWN:
        logger.info(
            "SmartCrawl: Skipping '%s' (circuit breaker: %d consecutive failures, "
            "cooldown %d/%d sec)",
            site_key, consecutive, int(elapsed), CIRCUIT_BREAKER_COOLDOWN
        )
        return True
    # Cooldown expired, reset and retry
    logger.info("SmartCrawl: Circuit breaker cooldown expired for '%s', retrying", site_key)
    return False


async def smart_crawl_all() -> List[Dict]:
    """Crawl all configured smart sites with concurrency, timeouts, and circuit breakers."""
    all_listings = []
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_CRAWLS)

    async def _crawl_with_guards(site):
        site_key = site.get('key', '?')

        # Circuit breaker check
        if _should_skip_site(site_key):
            return []

        async with semaphore:
            try:
                return await asyncio.wait_for(
                    smart_crawl_site(site),
                    timeout=SMART_CRAWL_TIMEOUT,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "SmartCrawl: Site '%s' timed out after %ds",
                    site_key, SMART_CRAWL_TIMEOUT,
                )
                memory.record_failure(
                    site_key,
                    url=site.get('url'),
                    crawler="SmartAgent",
                    error=f"Timed out after {SMART_CRAWL_TIMEOUT}s",
                    failure_class="timeout",
                )
                return []
            except Exception as e:
                logger.error(
                    "SmartCrawl: Site '%s' crashed: %s",
                    site_key, str(e)[:200],
                )
                memory.record_failure(
                    site_key,
                    url=site.get('url'),
                    crawler="SmartAgent",
                    error=e,
                    failure_class="agent_crash",
                )
                return []

    # Run all sites concurrently (bounded by semaphore)
    tasks = [_crawl_with_guards(site) for site in SMART_CRAWL_SITES]
    results = await asyncio.gather(*tasks)
    for listings in results:
        all_listings.extend(listings)

    logger.info("SmartCrawl: Total %d listings from %d sites",
               len(all_listings), len(SMART_CRAWL_SITES))
    return all_listings


async def smart_crawl_url(url: str, custom_task: str = None, deep: bool = True) -> List[Dict]:
    """Crawl an arbitrary URL using the AI agent.
    Called by /smartsearch Telegram command.
    """
    domain = urlparse(url).netloc.replace('www.', '').replace('.', '_')
    site_key = f"custom_{domain}"

    task = custom_task or (
        "Find all apartment/housing listings on this page. "
        "For each listing, extract: title, address, number of rooms, "
        "size in square meters, monthly rent price, and the link/URL. "
        "If there are filter dropdowns or search forms, try to filter for "
        "Berlin apartments under 500 euros. "
        "Return the results as a JSON array."
    )

    site_config = {
        'key': site_key,
        'url': url,
        'task': task,
        'deep_crawl': deep,
    }

    return await smart_crawl_site(site_config)


def run_smart_crawl_sync() -> List[Dict]:
    """Synchronous wrapper for smart_crawl_all()."""
    try:
        return asyncio.run(smart_crawl_all())
    except RuntimeError:
        try:
            import nest_asyncio
            nest_asyncio.apply()
            return asyncio.run(smart_crawl_all())
        except ImportError:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(lambda: asyncio.run(smart_crawl_all()))
                return future.result(timeout=300)
    except Exception as e:
        logger.error("SmartCrawl sync error: %s", str(e)[:200])
        return []


if __name__ == "__main__":
    import sys
    import logging
    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) > 1 and sys.argv[1].startswith("http"):
        url = sys.argv[1]
        print(f"Smart crawling: {url}")
        results = asyncio.run(smart_crawl_url(url))
    else:
        print("Smart crawling all configured sites...")
        results = asyncio.run(smart_crawl_all())

    print(f"\n{'='*60}")
    print(f"Found {len(results)} listings:")
    for r in results:
        print(f"  - {r.get('title', '?')} | {r.get('price', '?')} | {r.get('url', '?')[:60]}")
    print(f"{'='*60}")
    print(f"\nLearning Memory: {memory.get_stats()}")
