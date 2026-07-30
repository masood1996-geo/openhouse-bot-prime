import time
import threading
import logging

from openhouse.config import YamlConfig
from openhouse.heartbeat import Heartbeat
from openhouse.idmaintainer import IdMaintainer
from openhouse.hunter import Hunter
from openhouse.time_utils import get_random_time_jitter
from openhouse.bot_events import (
    EventBus, BotEvent, BotEventName, BotEventStatus,
)
from openhouse.failure_classification import classify_failure
from openhouse.redaction import redact_text

logger = logging.getLogger(__name__)


def _normalize_ai_model(model):
    if not model:
        return model
    return str(model).strip()


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "y", "on")


def _safe_hunt(hunter, event_bus, cycle=None):
    """Run one hunt cycle without allowing an exception to stop the bot."""
    try:
        hunter.hunt_flats()
        return True
    except Exception as exc:
        classification = classify_failure(exc)
        detail = (
            f"Cycle {cycle} failed ({classification.metadata['error_type']})"
            if cycle is not None else
            "Initial crawl failed "
            f"({classification.metadata['error_type']})"
        )
        logger.error("%s", detail)
        if cycle is None:
            event_bus.emit(
                BotEventName.BOT_ERROR,
                status=BotEventStatus.FAILED,
                detail=detail,
                data=classification.metadata,
                failure_class=classification.failure_class,
            )
        else:
            event_bus.emit(
                BotEventName.LOOP_CYCLE_END,
                status=BotEventStatus.FAILED,
                detail=detail,
                data={"cycle": cycle, **classification.metadata},
                failure_class=classification.failure_class,
            )
        return False


def _warm_processed_ids(hunter, config, id_watch):
    """Populate the seen-listing DB without sending notifications."""
    from openhouse.filter import Filter as FlatFilter
    from openhouse.processor import ProcessorChain

    filter_set = FlatFilter.builder() \
                           .read_config(config) \
                           .filter_already_seen(id_watch) \
                           .build()

    processor_chain = ProcessorChain.builder(config) \
                                    .save_all_exposes(id_watch) \
                                    .apply_filter(filter_set) \
                                    .build()

    warmed = 0
    for _ in processor_chain.process(hunter.crawl_for_exposes()):
        warmed += 1
    logger.info("Initial DB warm-up marked %d current listings as seen", warmed)
    return warmed

def _generate_openhouse_config(user_prefs, ai_urls):
    """
    Generate a dynamic OpenHouse config dictionary from user preferences
    and the AI discovered URLs.
    """
    config = {
        "database_location": ".",
        "notifiers": [user_prefs.get("notification_method", "telegram")],
        "urls": ai_urls,
        "target_city": user_prefs.get("city", ""),
        "ai_provider": user_prefs.get("ai_provider", ""),
        "ai_api_key": user_prefs.get("ai_api_key", ""),
        "ai_model": _normalize_ai_model(user_prefs.get("ai_model", "")),
        "loop": {
            "active": True,
            "sleeping_time": 600,
            "random_jitter": True,
        },
        "circuit_breaker": user_prefs.get("circuit_breaker", {}),
        "recovery": user_prefs.get("recovery", {}),
        "llm_fallback": {
            "enabled": _as_bool(user_prefs.get("llm_fallback_enabled", False), False),
        },
        "filters": {
            "max_price": int(user_prefs.get("price_max", 0)) or None,
            "min_rooms": int(user_prefs.get("rooms_min", 0)) or None,
            "exclude_swaps": _as_bool(user_prefs.get("exclude_swaps", True), True),
        }
    }

    zyte_config = user_prefs.get("zyte")
    if isinstance(zyte_config, dict):
        config["zyte"] = zyte_config
    elif user_prefs.get("zyte_api_key") or user_prefs.get("zyte_enabled"):
        config["zyte"] = {
            "enabled": user_prefs.get("zyte_enabled", True),
            "api_key": user_prefs.get("zyte_api_key", ""),
            "browser_html": user_prefs.get("zyte_browser_html", True),
            "fallback_only": user_prefs.get("zyte_fallback_only", True),
            "geolocation": user_prefs.get("zyte_geolocation", None),
            "ip_type": user_prefs.get("zyte_ip_type", None),
        }

    firecrawl_config = user_prefs.get("firecrawl")
    if isinstance(firecrawl_config, dict):
        config["firecrawl"] = firecrawl_config
    elif user_prefs.get("firecrawl_enabled") is not None or user_prefs.get("firecrawl_api_key"):
        config["firecrawl"] = {
            "enabled": _as_bool(user_prefs.get("firecrawl_enabled", False), False),
            "api_key": user_prefs.get("firecrawl_api_key", ""),
            "max_credits_per_cycle": int(user_prefs.get("firecrawl_max_credits_per_cycle", 100) or 100),
        }
    
    if user_prefs.get("notification_method") == "telegram":
        config["telegram"] = {
            "bot_token": user_prefs.get("telegram_bot_token", ""),
            "receiver_ids": [int(user_prefs.get("telegram_chat_id", 0))]
        }
    elif user_prefs.get("notification_method") == "whatsapp":
        config["whatsapp"] = {
            "number": user_prefs.get("whatsapp_number", "")
        }
        
    return config

def run_bot(user_prefs, ai_urls):
    """
    Initializes the bot with dynamic configuration, runs the first crawl synchronously,
    then detaches to a background thread to crawl continuously.
    """
    print("[*] Configuring openhouse background crawler...")
    
    # Generate the yaml structure for OpenHouse Config
    dynamic_config = _generate_openhouse_config(user_prefs, ai_urls)

    # Set provider API key as env var so AIBrain and other modules pick it up
    _provider = user_prefs.get("ai_provider", "")
    _api_key = user_prefs.get("ai_api_key", "")
    _model = _normalize_ai_model(user_prefs.get("ai_model", ""))
    _env_key_map = {
        "blackbox": "BLACKBOX_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "openai": "OPENAI_API_KEY",
        "kilo": "KILOCODE_API_KEY",
    }
    _env_var = _env_key_map.get(_provider)
    if _env_var and _api_key:
        import os as _os
        _os.environ[_env_var] = _api_key
        _os.environ["OPENHOUSE_AI_PROVIDER"] = _provider
        _os.environ["OPENHOUSE_AI_API_KEY"] = _api_key
        if _model:
            _os.environ["OPENHOUSE_AI_MODEL"] = _model
            if _provider == "blackbox":
                _os.environ["BLACKBOX_MODEL"] = _model
        logger.info("Set %s from config (provider: %s)", _env_var, _provider)
    
    # Keep generated credentials in memory instead of creating a plaintext
    # runtime configuration file in the working directory.
    config = YamlConfig(dynamic_config)
    config.init_searchers()

    # Initialize shared event bus
    event_bus = EventBus()
    event_bus.emit_event(BotEvent.started(detail="OpenHouse Bot initializing"))

    # Diagnostics: show what was loaded
    target_urls = config.target_urls()
    print(f"\n[*] Loaded {len(target_urls)} target URLs:")
    for u in target_urls:
        print(f"    -> {redact_text(u)}")
    notifiers_list = config.notifiers()
    print(f"[*] Active notifiers: {notifiers_list}")
    if 'telegram' in notifiers_list:
        print(
            "    -> Telegram bot token configured: "
            f"{bool(config.telegram_bot_token())}"
        )
        print(
            "    -> Telegram receivers configured: "
            f"{len(config.telegram_receiver_ids())}"
        )

    event_bus.emit(
        BotEventName.CONFIG_LOADED,
        status=BotEventStatus.COMPLETED,
        detail=f"Loaded config with {len(target_urls)} URLs",
        data={"urls": target_urls, "notifiers": notifiers_list},
    )

    # Preserve the seen-listing DB on normal restarts. Clearing it causes a
    # duplicate-notification flood.
    import os
    db_dir = config.database_location()
    db_path = f'{db_dir}/processed_ids.db'
    db_existed = os.path.exists(db_path)
    if _as_bool(user_prefs.get("reset_processed_db", False), False) and os.path.exists(db_path):
        print("[*] Clearing old listing DB because reset_processed_db is enabled...")
        os.remove(db_path)
        db_existed = False
    
    # 1. Run the initial crawl logic inline
    print("\n[*] Starting initial crawl...")
    id_watch = IdMaintainer(f'{db_dir}/processed_ids.db')
    hunter = Hunter(config, id_watch, event_bus=event_bus)
    event_bus.emit(BotEventName.BOT_READY, status=BotEventStatus.READY, detail="Bot ready")
    if not db_existed and _as_bool(user_prefs.get("suppress_initial_notifications", True), True):
        print("[*] No listing DB found; warming seen-listing DB without sending initial notifications...")
        try:
            _warm_processed_ids(hunter, config, id_watch)
        except Exception as exc:
            classification = classify_failure(exc)
            logger.error(
                "Initial DB warm-up failed (%s)",
                classification.metadata["error_type"],
            )
            print(
                "[!] Initial DB warm-up failed; the scheduled loop will "
                "continue under its recovery and circuit policies."
            )
    elif not _safe_hunt(hunter, event_bus):
        print(
            "[!] Initial crawl failed; the scheduled loop will continue under "
            "its recovery and circuit policies."
        )
    
    # 2. Launch background monitoring
    def _background_loop():
        print("[*] Crawler running in background...")
        heartbeat = Heartbeat(config, 3600)
        counter = 1
        cycle = 0
        consecutive_failures = 0
        max_consecutive_failures = 10  # Log a warning after this many

        while config.loop_is_active():
            counter += 1
            cycle += 1
            try:
                counter = heartbeat.send_heartbeat(counter)
            except Exception as e:
                logger.warning(
                    "Heartbeat failed (non-fatal, %s)",
                    type(e).__name__,
                )

            sleep_period = config.loop_period_seconds()
            if config.random_jitter_enabled():
                sleep_period = get_random_time_jitter(sleep_period)

            event_bus.emit(
                BotEventName.LOOP_SLEEPING,
                status=BotEventStatus.IDLE,
                detail=f"Sleeping {sleep_period}s before cycle {cycle + 1}",
                data={"sleep_seconds": sleep_period, "cycle": cycle},
            )
            time.sleep(sleep_period)

            event_bus.emit(
                BotEventName.LOOP_CYCLE_START,
                detail=f"Starting crawl cycle {cycle + 1}",
                data={"cycle": cycle + 1},
            )
            try:
                if not _safe_hunt(hunter, event_bus, cycle=cycle + 1):
                    consecutive_failures += 1
                    if consecutive_failures >= max_consecutive_failures:
                        logger.warning(
                            "%d consecutive crawl failures — bot may be stuck. "
                            "Circuit and recovery policies remain active.",
                            consecutive_failures,
                        )
                    continue
                consecutive_failures = 0
                event_bus.emit(
                    BotEventName.LOOP_CYCLE_END,
                    status=BotEventStatus.COMPLETED,
                    detail=f"Cycle {cycle + 1} complete",
                    data={"cycle": cycle + 1},
                )
            except Exception as e:
                consecutive_failures += 1
                classification = classify_failure(e)
                logger.error(
                    "Crawl cycle %d failed (failure #%d, %s)",
                    cycle + 1,
                    consecutive_failures,
                    classification.metadata["error_type"],
                )
                event_bus.emit(
                    BotEventName.LOOP_CYCLE_END,
                    status=BotEventStatus.FAILED,
                    detail=(
                        f"Cycle {cycle + 1} failed "
                        f"({classification.metadata['error_type']})"
                    ),
                    data={"cycle": cycle + 1, **classification.metadata},
                    failure_class=classification.failure_class,
                )
                if consecutive_failures >= max_consecutive_failures:
                    logger.warning(
                        "%d consecutive crawl failures — bot may be stuck. "
                        "Circuit and recovery policies remain active.",
                        consecutive_failures,
                    )

        logger.info("Background loop exited: loop_is_active() is False")

    bg_thread = threading.Thread(target=_background_loop, daemon=True)
    bg_thread.start()
    
    print("\n" + "="*60)
    print("OpenHouse Bot is now active and hunting properties in the background.")
    print("You can close this window if it's a server, or leave it open to keep the thread alive.")
    print("="*60)
    
    # Keep the main process alive since python exit kills daemon threads.
    # Also monitor the background thread — if it dies, restart it.
    try:
        while True:
            time.sleep(5)
            if not bg_thread.is_alive() and config.loop_is_active():
                logger.warning("Background crawl thread died! Restarting...")
                event_bus.emit(
                    BotEventName.LOOP_CYCLE_START,
                    detail="Restarting dead background thread",
                )
                bg_thread = threading.Thread(target=_background_loop, daemon=True)
                bg_thread.start()
    except KeyboardInterrupt:
        event_bus.emit(
            BotEventName.BOT_STOPPED,
            status=BotEventStatus.COMPLETED,
            detail="Bot stopped by user",
        )
        print("\nStopping OpenHouse Bot...")
