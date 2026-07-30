from test.utils.config import StringConfig

import ai_telegram_bot


def test_run_crawl_uses_hunter_routing(monkeypatch, tmp_path):
    listing = {
        "id": 1,
        "title": "Fallback apartment",
        "rooms": "2",
        "size": "55 m2",
        "price": "900 EUR",
        "address": "Berlin",
        "url": "https://example.com/listing/1",
        "crawler": "FallbackCrawler",
    }
    config = StringConfig(string="urls: []\n")
    config.set_searchers([])

    class MemoryIdWatch:
        def __init__(self, _db_path):
            self.processed = set()

        def is_processed(self, expose_id):
            return expose_id in self.processed

        def mark_processed(self, expose_id):
            self.processed.add(expose_id)

        def save_expose(self, _expose):
            return None

    class RoutedHunter:
        def __init__(self, _config, _id_watch):
            pass

        def crawl_for_exposes(self):
            return [listing]

    monkeypatch.setattr(ai_telegram_bot, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(ai_telegram_bot, "get_config", lambda _chat_id: config)
    monkeypatch.setattr(ai_telegram_bot, "IdMaintainer", MemoryIdWatch)
    monkeypatch.setattr(ai_telegram_bot, "Hunter", RoutedHunter)

    assert ai_telegram_bot.run_crawl(123) == [listing]
