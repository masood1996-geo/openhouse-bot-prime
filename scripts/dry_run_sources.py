"""Dry-run every configured source once and report per-source listing counts.

This is a SAFE diagnostic: it never writes to the processed-IDs DB and never
sends a Telegram (or any) notification. It simply routes each configured URL to
the native crawler(s) whose ``URL_PATTERN`` matches (exactly like
``Hunter.crawl_for_exposes`` / ``ai_telegram_bot.run_crawl``) and prints how many
listings each one returns.

Usage (from the repo root, with the project venv):

    .venv/Scripts/python scripts/dry_run_sources.py            # requests-only sources
    .venv/Scripts/python scripts/dry_run_sources.py --all      # include Selenium ones
    .venv/Scripts/python scripts/dry_run_sources.py --only wgli.de,markt.de
    .venv/Scripts/python scripts/dry_run_sources.py --config bot_runtime_config.yaml

Exit code is 0 always; this is a report, not a gate.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openhouse.config import Config  # noqa: E402

# Crawlers that spin up headless Chrome. Skipped by default to keep the dry-run
# fast and side-effect free; pass --all to include them.
SELENIUM_CRAWLERS = {
    "Immobilienscout",
    "Kleinanzeigen",
    "DeutscheWohnen",
    "Vonovia",
    "Idealista",
}


def _matching_searchers(searchers, url):
    matched = []
    for s in searchers:
        pattern = getattr(s, "URL_PATTERN", None)
        if pattern is None:
            continue
        try:
            if re.search(pattern, url):
                matched.append(s)
        except re.error:
            continue
    return matched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="bot_runtime_config.yaml",
                        help="Config file to read the searchers/urls from")
    parser.add_argument("--catalog", action="store_true",
                        help="Build the URL list from the live catalog+discovery "
                             "(post-fix set the running bot will actually crawl) "
                             "instead of the urls in --config")
    parser.add_argument("--all", action="store_true",
                        help="Include Selenium/Chrome crawlers (slower)")
    parser.add_argument("--only", default="",
                        help="Comma-separated substrings; only crawl matching URLs")
    parser.add_argument("--limit", type=int, default=0,
                        help="Only crawl the first N URLs (0 = no limit)")
    args = parser.parse_args()

    config = Config(args.config)
    config.init_searchers()
    searchers = list(config.searchers())
    if args.catalog:
        # Deterministic version of what discover_providers() feeds the live bot:
        # injected core DE portals + curated Berlin catalog (no DDG network call).
        from openhouse.ai_discovery import _build_search_urls
        urls = _build_search_urls("Berlin", [], source_scope=config.berlin_source_scope())
    else:
        urls = list(config.target_urls())

    if args.only:
        needles = [n.strip().lower() for n in args.only.split(",") if n.strip()]
        urls = [u for u in urls if any(n in u.lower() for n in needles)]
    if args.limit:
        urls = urls[: args.limit]

    print(f"Config:    {args.config}")
    print(f"Searchers: {len(searchers)}  ({'incl.' if args.all else 'excl.'} Selenium)")
    print(f"URLs:      {len(urls)}")
    print("=" * 78)

    rows = []
    unclaimed = 0
    total_listings = 0

    for url in urls:
        matched = _matching_searchers(searchers, url)
        if not matched:
            unclaimed += 1
            rows.append((url, "-- UNCLAIMED --", None, 0.0))
            print(f"[UNCLAIMED] {url[:80]}")
            continue

        for s in matched:
            name = s.get_name()
            if name in SELENIUM_CRAWLERS and not args.all:
                rows.append((url, name, "skipped", 0.0))
                print(f"[skip-sel ] {name:22} {url[:60]}")
                continue
            t0 = time.time()
            try:
                results = list(s.crawl(url) or [])
                dt = time.time() - t0
                count = len(results)
                total_listings += count
                rows.append((url, name, count, dt))
                flag = " " if count else "!"
                print(f"[{flag}{count:>5}   ] {name:22} {dt:5.1f}s  {url[:55]}")
            except Exception as exc:  # noqa: BLE001 - report, never crash
                dt = time.time() - t0
                rows.append((url, name, "ERROR", dt))
                print(f"[ ERROR   ] {name:22} {dt:5.1f}s  {url[:45]}  ->  {str(exc)[:60]}")

    # ---- summary ----
    crawled = [r for r in rows if isinstance(r[2], int)]
    with_results = [r for r in crawled if r[2] > 0]
    zero_results = [r for r in crawled if r[2] == 0]
    errors = [r for r in rows if r[2] == "ERROR"]
    skipped = [r for r in rows if r[2] == "skipped"]

    print("=" * 78)
    print(f"URLs total:           {len(urls)}")
    print(f"Unclaimed (no crawler): {unclaimed}")
    print(f"Crawled attempts:     {len(crawled)}  "
          f"(with results: {len(with_results)}, zero: {len(zero_results)})")
    print(f"Errors:               {len(errors)}")
    print(f"Skipped (Selenium):   {len(skipped)}")
    print(f"Total listings found: {total_listings}")

    if zero_results:
        print("\nZero-result sources:")
        for url, name, _count, _dt in sorted(zero_results, key=lambda r: r[1]):
            print(f"   {name:22} {url[:70]}")
    if errors:
        print("\nErrored sources:")
        for url, name, _count, _dt in errors:
            print(f"   {name:22} {url[:70]}")


if __name__ == "__main__":
    main()
