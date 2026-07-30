import sys
from types import SimpleNamespace

from openhouse.firecrawl_batch import batch_scrape_listings


def test_batch_uses_wait_timeout_for_overall_polling_limit(monkeypatch):
    calls = []

    class FakeFirecrawl:
        def __init__(self, api_key):
            assert api_key == "test-key"

        def batch_scrape(self, urls, **kwargs):
            calls.append((urls, kwargs))
            return {"data": []}

    monkeypatch.setitem(
        sys.modules,
        "firecrawl",
        SimpleNamespace(Firecrawl=FakeFirecrawl),
    )

    batch_scrape_listings(
        api_key="test-key",
        urls=["https://example.com/search"],
        timeout=123,
    )

    _, kwargs = calls[0]
    assert kwargs["wait_timeout"] == 123
    assert "timeout" not in kwargs
