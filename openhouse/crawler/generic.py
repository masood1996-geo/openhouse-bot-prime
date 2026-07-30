"""Generic last-resort native crawler.

When the LLM and Firecrawl fallbacks are disabled (the default for this
deployment), any URL that no specific crawler claims would otherwise be
silently dropped by the Hunter. This crawler closes that gap: it matches
*every* URL and runs the same domain-agnostic extraction pipeline as
:class:`~openhouse.crawler.cooperative.CooperativeCrawler`
(JSON-LD → ``__NEXT_DATA__`` / state blobs → heuristic card/table scan),
so portals like wunderflats, spotahome, habyt, markt.de, … that publish
Schema.org data get parsed natively, with no AI or paid API involved.

It is registered last and defers to *every* other crawler (specific
crawlers and the cooperative catch-all), so it only ever does work for URLs
that nothing else handles.
"""
from __future__ import annotations

import re

from openhouse.crawler.cooperative import CooperativeCrawler


class GenericListingCrawler(CooperativeCrawler):
    """Best-effort native parser for any otherwise-unclaimed URL."""

    # Match anything http(s). Routing/precedence is handled by the claim check.
    URL_PATTERN = re.compile(r"https?://")
    IS_FALLBACK = True

    def _is_claimed_by_native(self, url: str) -> bool:
        """Defer to any other crawler whose pattern matches this URL.

        Unlike :class:`CooperativeCrawler`, this also defers to the cooperative
        catch-all — the generic crawler is the lowest-priority handler. Only
        another match-all fallback (i.e. itself) is ignored.
        """
        try:
            for searcher in self.config.searchers():
                if searcher is self:
                    continue
                pattern = getattr(searcher, "URL_PATTERN", None)
                if pattern is None:
                    continue
                if pattern.pattern in ("$^", ".*"):
                    continue
                # Skip any other match-all crawler so two generic fallbacks
                # never both defer to each other.
                if pattern.pattern == self.URL_PATTERN.pattern:
                    continue
                if pattern.search(url):
                    return True
        except Exception:
            return False
        return False
