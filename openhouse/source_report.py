"""Generate traceable source-catalog metrics for documentation and CI."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from openhouse.config import YamlConfig
from openhouse.source_catalog import (
    BERLIN_SOURCES,
    _NON_LISTING_MODES,
    berlin_source_urls,
    berlin_sources,
)


START_MARKER = "<!-- source-report:start -->"
END_MARKER = "<!-- source-report:end -->"
DEFAULT_SCOPE = "priority"
NON_SPECIFIC_CRAWLERS = {
    "CooperativeCrawler",
    "GenericListingCrawler",
    "FirecrawlCrawler",
    "LlmUniversalCrawler",
}


def _specific_searchers() -> list[Any]:
    config = YamlConfig({"urls": []})
    config.init_searchers()
    return [
        searcher
        for searcher in config.searchers()
        if type(searcher).__name__ not in NON_SPECIFIC_CRAWLERS
    ]


def _has_specific_crawler(source: Any, searchers: list[Any]) -> bool:
    for searcher in searchers:
        pattern = getattr(searcher, "URL_PATTERN", None)
        if pattern is not None and re.search(pattern, source.url):
            return True
    return False


def source_report_data() -> dict[str, Any]:
    """Return deterministic catalog, enabled, crawler, and grouping counts."""

    searchers = _specific_searchers()
    native_catalogued = [
        source for source in BERLIN_SOURCES if _has_specific_crawler(source, searchers)
    ]
    default_entries = berlin_sources(DEFAULT_SCOPE)
    default_crawlable = [
        source for source in default_entries if source.mode not in _NON_LISTING_MODES
    ]
    native_enabled = [
        source
        for source in default_crawlable
        if _has_specific_crawler(source, searchers)
    ]
    all_crawlable = [
        source for source in BERLIN_SOURCES if source.mode not in _NON_LISTING_MODES
    ]
    native_crawlable = [
        source for source in all_crawlable if _has_specific_crawler(source, searchers)
    ]

    return {
        "catalogued": len(BERLIN_SOURCES),
        "default_scope": DEFAULT_SCOPE,
        "enabled_entries": len(default_entries),
        "enabled_crawlable_urls": len(berlin_source_urls(DEFAULT_SCOPE)),
        "native_catalogued": len(native_catalogued),
        "native_enabled": len(native_enabled),
        "generic_or_fallback": len(all_crawlable) - len(native_crawlable),
        "intake_only": sum(
            source.mode in _NON_LISTING_MODES for source in BERLIN_SOURCES
        ),
        "by_city_or_region": {"Berlin": len(BERLIN_SOURCES)},
        "by_priority": dict(
            sorted(Counter(source.priority for source in BERLIN_SOURCES).items())
        ),
        "by_category": dict(
            sorted(Counter(source.category for source in BERLIN_SOURCES).items())
        ),
        "by_scope": {
            scope: {
                "entries": len(berlin_sources(scope)),
                "crawlable_urls": len(berlin_source_urls(scope)),
            }
            for scope in ("core", "priority", "expanded", "community")
        },
    }


def render_markdown(data: dict[str, Any] | None = None) -> str:
    """Render the README-owned metrics block."""

    data = data or source_report_data()
    priorities = ", ".join(
        f"{name}={count}" for name, count in data["by_priority"].items()
    )
    return "\n".join(
        [
            START_MARKER,
            f"- Catalogued Berlin sources: **{data['catalogued']}**",
            (
                f"- Default `{data['default_scope']}` scope: "
                f"**{data['enabled_entries']}** entries / "
                f"**{data['enabled_crawlable_urls']}** crawlable URLs"
            ),
            (
                "- Source-specific crawler matches: "
                f"**{data['native_catalogued']}** catalogued / "
                f"**{data['native_enabled']}** enabled"
            ),
            (
                "- Crawlable sources requiring generic or configured fallback: "
                f"**{data['generic_or_fallback']}**"
            ),
            f"- Intake-only catalog entries: **{data['intake_only']}**",
            f"- Priority tiers: {priorities}",
            "- City/region catalog: Berlin only",
            END_MARKER,
        ]
    )


def replace_markdown_block(document: str, block: str) -> str:
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        re.DOTALL,
    )
    if not pattern.search(document):
        raise ValueError("README source-report markers are missing")
    return pattern.sub(block, document, count=1)


def check_readme(readme_path: str | Path) -> bool:
    path = Path(readme_path)
    current = path.read_text(encoding="utf-8")
    return replace_markdown_block(current, render_markdown()) == current


def write_readme(readme_path: str | Path) -> None:
    path = Path(readme_path)
    current = path.read_text(encoding="utf-8")
    path.write_text(
        replace_markdown_block(current, render_markdown()),
        encoding="utf-8",
    )


def as_json() -> str:
    return json.dumps(source_report_data(), indent=2, sort_keys=True)
