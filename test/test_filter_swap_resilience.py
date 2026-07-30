from openhouse.config import YamlConfig
from openhouse.filter import ExposeHelper, Filter


def test_missing_price_does_not_fail_filter():
    config = YamlConfig({
        "filters": {"max_price": 1000, "exclude_swaps": True},
        "target_city": "Berlin",
    })
    filter_set = Filter.builder().read_config(config).build()

    assert filter_set.is_interesting_expose({
        "id": 1,
        "title": "Moebliertes Apartment mit grossem Suedbalkon",
        "rooms": "1",
        "size": "42 m2",
        "address": "Berlin",
        "url": "https://example.com/1",
        "crawler": "test",
    })


def test_exclude_swaps_blocks_exchange_listings():
    config = YamlConfig({
        "filters": {"max_price": 1000, "exclude_swaps": True},
        "target_city": "Berlin",
    })
    filter_set = Filter.builder().read_config(config).build()

    assert not filter_set.is_interesting_expose({
        "id": 2,
        "title": "TAUSCHWOHNUNG 2 Zimmer in Berlin",
        "rooms": "2",
        "size": "55 m2",
        "price": "700 EUR",
        "address": "Berlin",
        "url": "https://example.com/2",
        "crawler": "test",
    })


def test_exclude_swaps_string_false_does_not_enable_filter():
    config = YamlConfig({
        "filters": {"exclude_swaps": "false"},
        "target_city": "Berlin",
    })
    filter_set = Filter.builder().read_config(config).build()

    assert filter_set.is_interesting_expose({
        "id": 3,
        "title": "TAUSCHWOHNUNG 2 Zimmer in Berlin",
        "rooms": "2",
        "size": "55 m2",
        "price": "700 EUR",
        "address": "Berlin",
        "url": "https://example.com/3",
        "crawler": "test",
    })


def test_decimal_rooms_and_size_keep_the_decimal_point():
    expose = {
        "rooms": "2.5 rooms",
        "size": "42.5 m2",
    }

    assert ExposeHelper.get_rooms(expose) == 2.5
    assert ExposeHelper.get_size(expose) == 42.5


def test_content_dedup_does_not_persist_rejected_duplicate_ids():
    class MemoryIdWatch:
        def __init__(self):
            self.processed = set()

        def is_processed(self, expose_id):
            return expose_id in self.processed

        def mark_processed(self, expose_id):
            self.processed.add(expose_id)

    id_watch = MemoryIdWatch()
    filter_set = Filter.builder().filter_already_seen(id_watch).build()
    exposes = [
        {
            "id": 101,
            "title": "Sunny apartment near the park",
            "rooms": "2",
            "size": "55 m2",
            "price": "900 EUR",
            "address": "",
            "url": "https://portal-a.example/101",
        },
        {
            "id": 202,
            "title": "Quiet apartment near the canal",
            "rooms": "2",
            "size": "55 m2",
            "price": "900 EUR",
            "address": "",
            "url": "https://portal-a.example/202",
        },
        {
            "id": 303,
            "title": "Sunny apartment near the park",
            "rooms": "2",
            "size": "55 m2",
            "price": "900 EUR",
            "address": "",
            "url": "https://portal-b.example/303",
        },
    ]

    kept = list(filter_set.filter(exposes))

    assert [expose["id"] for expose in kept] == [101, 202]
    assert id_watch.processed == {101, 202}
