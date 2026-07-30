from openhouse.abstract_processor import Processor
from openhouse.bot_events import BotEventName, BotEventStatus, EventBus
from openhouse.crawler_runner import _safe_hunt
from openhouse.filter import Filter as FilterSet
from openhouse.processor import ProcessorChain


def test_processor_chain_keeps_listing_when_processor_fails():
    class FailingProcessor(Processor):
        def process_expose(self, expose):
            if expose["id"] == 2:
                raise RuntimeError("boom")
            expose["processed"] = True
            return expose

    chain = ProcessorChain([FailingProcessor()])
    exposes = list(chain.process([
        {"id": 1, "title": "Good listing"},
        {"id": 2, "title": "Problem listing"},
    ]))

    assert len(exposes) == 2
    assert exposes[0]["processed"] is True
    assert exposes[1]["title"] == "Problem listing"


def test_filter_error_rejects_bad_listing_without_crashing():
    class FailingFilter:
        def is_interesting(self, expose):
            raise RuntimeError("bad filter")

    filter_set = FilterSet([FailingFilter()])

    exposes = list(filter_set.filter([
        {"id": 1, "title": "Will not crash"},
    ]))

    assert exposes == []


def test_safe_hunt_reports_failure_without_raising():
    class FailingHunter:
        def hunt_flats(self):
            raise RuntimeError("crawl broke")

    event_bus = EventBus()

    assert _safe_hunt(FailingHunter(), event_bus) is False
    last_event = event_bus.history(limit=1)[0]
    assert last_event.event == BotEventName.BOT_ERROR
    assert last_event.status == BotEventStatus.FAILED
