"""Wrap configuration options as an object"""
import os
from typing import Optional, Dict, Any, List, Protocol

import json
import yaml
from dotenv import load_dotenv

from openhouse.captcha.captcha_solver import CaptchaSolver
from openhouse.captcha.imagetyperz_solver import ImageTyperzSolver
from openhouse.captcha.twocaptcha_solver import TwoCaptchaSolver
from openhouse.captcha.capmonster_solver import CapmonsterSolver
from openhouse.crawler.kleinanzeigen import Kleinanzeigen
from openhouse.crawler.idealista import Idealista
from openhouse.crawler.immobiliare import Immobiliare
from openhouse.crawler.immobilienscout import Immobilienscout
from openhouse.crawler.immowelt import Immowelt
from openhouse.crawler.wggesucht import WgGesucht
from openhouse.crawler.vrmimmo import VrmImmo
from openhouse.crawler.subito import Subito
from openhouse.crawler.degewo import Degewo
from openhouse.crawler.gewobag import Gewobag
from openhouse.crawler.howoge import Howoge
from openhouse.crawler.gesobau import Gesobau
from openhouse.crawler.wbm import WBM
from openhouse.crawler.stadtundland import StadtUndLand
from openhouse.crawler.llm_crawler import LlmUniversalCrawler
from openhouse.crawler.firecrawl_crawler import FirecrawlCrawler
from openhouse.crawler.inberlinwohnen import InBerlinWohnen
from openhouse.crawler.wgli import WGLi
from openhouse.crawler.bbg import BBG
from openhouse.crawler.vonovia import Vonovia
from openhouse.crawler.deutsche_wohnen import DeutscheWohnen
from openhouse.crawler.cooperative import CooperativeCrawler
from openhouse.crawler.generic import GenericListingCrawler
from openhouse.crawler.ai_scraper_prime import AIScraperPrimeCrawler
from openhouse.crawler.json_api import (
    Immobilo,
    Immosuchmaschine,
    Meinestadt,
    Rentola,
    Wohnungsboerse,
    WohnungsboerseAPI,
)
from openhouse.filter import Filter
from openhouse.logging import logger
from openhouse.exceptions import ConfigException

load_dotenv()

class Readenv(Protocol):
    """Type information for the read_env callback"""
    @staticmethod
    def __call__() -> Optional[str]: ...

def _read_env(key: str, fallback: Optional[str] = None) -> Readenv:
    """ read the given key from environment"""
    return lambda: os.environ.get(key, fallback)

def _to_bool(value: Any) -> bool:
    """Cast config parameters to booleans"""
    if isinstance(value, bool):
        return value
    value = str(value).strip().lower()
    if value in ("true", "1", "on", "yes", "y"):
        return True
    if value in ("false", "0", "off", "no", "n"):
        return False
    error_msg = f"Cannot convert config parameter '{value}' to boolean"
    logger.error(error_msg)
    raise ValueError(error_msg)

class Env:
    """Reads data from the environment"""

    # Captcha setup
    OPENHOUSE_2CAPTCHA_KEY = _read_env("OPENHOUSE_2CAPTCHA_KEY")
    OPENHOUSE_IMAGETYPERZ_TOKEN = _read_env("OPENHOUSE_IMAGETYPERZ_TOKEN")
    OPENHOUSE_CAPMONSTER_KEY = _read_env("OPENHOUSE_CAPMONSTER_KEY")
    OPENHOUSE_HEADLESS_BROWSER = _read_env("OPENHOUSE_HEADLESS_BROWSER")
    OPENHOUSE_IS24_COOKIE = _read_env("OPENHOUSE_IS24_COOKIE")

    # Generic Config
    OPENHOUSE_TARGET_URLS = _read_env("OPENHOUSE_TARGET_URLS")
    OPENHOUSE_DATABASE_LOCATION = _read_env("OPENHOUSE_DATABASE_LOCATION")
    OPENHOUSE_GOOGLE_CLOUD_PROJECT_ID = _read_env(
        "OPENHOUSE_GOOGLE_CLOUD_PROJECT_ID")
    OPENHOUSE_VERBOSE_LOG = _read_env("OPENHOUSE_VERBOSE_LOG")
    OPENHOUSE_LOOP_PERIOD_SECONDS = _read_env(
        "OPENHOUSE_LOOP_PERIOD_SECONDS")
    OPENHOUSE_RANDOM_JITTER_ENABLED = _read_env("OPENHOUSE_RANDOM_JITTER_ENABLED")
    OPENHOUSE_LOOP_PAUSE_FROM = _read_env("OPENHOUSE_LOOP_PAUSE_FROM")
    OPENHOUSE_LOOP_PAUSE_TILL = _read_env("OPENHOUSE_LOOP_PAUSE_TILL")
    OPENHOUSE_MESSAGE_FORMAT = _read_env("OPENHOUSE_MESSAGE_FORMAT")
    OPENHOUSE_BERLIN_SOURCE_SCOPE = _read_env("OPENHOUSE_BERLIN_SOURCE_SCOPE")
    OPENHOUSE_ZYTE_API_KEY = _read_env("OPENHOUSE_ZYTE_API_KEY")
    OPENHOUSE_ZYTE_ENABLED = _read_env("OPENHOUSE_ZYTE_ENABLED")
    OPENHOUSE_ZYTE_BROWSER_HTML = _read_env("OPENHOUSE_ZYTE_BROWSER_HTML")
    OPENHOUSE_ZYTE_FALLBACK_ONLY = _read_env("OPENHOUSE_ZYTE_FALLBACK_ONLY")
    OPENHOUSE_ZYTE_GEOLOCATION = _read_env("OPENHOUSE_ZYTE_GEOLOCATION")
    OPENHOUSE_ZYTE_IP_TYPE = _read_env("OPENHOUSE_ZYTE_IP_TYPE")
    OPENHOUSE_ZYTE_TIMEOUT = _read_env("OPENHOUSE_ZYTE_TIMEOUT")
    OPENHOUSE_ZYTE_JAVASCRIPT = _read_env("OPENHOUSE_ZYTE_JAVASCRIPT")

    # Firecrawl setup
    OPENHOUSE_FIRECRAWL_API_KEY = _read_env("OPENHOUSE_FIRECRAWL_API_KEY",
                                             _read_env("FIRECRAWL_API_KEY")())
    OPENHOUSE_FIRECRAWL_ENABLED = _read_env("OPENHOUSE_FIRECRAWL_ENABLED")
    OPENHOUSE_FIRECRAWL_MAX_CREDITS = _read_env("OPENHOUSE_FIRECRAWL_MAX_CREDITS")
    OPENHOUSE_LLM_FALLBACK_ENABLED = _read_env("OPENHOUSE_LLM_FALLBACK_ENABLED")
    OPENHOUSE_AI_SCRAPER_ENABLED = _read_env("OPENHOUSE_AI_SCRAPER_ENABLED")
    OPENHOUSE_AI_SCRAPER_PROVIDER = _read_env(
        "OPENHOUSE_AI_SCRAPER_PROVIDER"
    )
    OPENHOUSE_AI_SCRAPER_API_KEY = _read_env("OPENHOUSE_AI_SCRAPER_API_KEY")
    OPENHOUSE_AI_SCRAPER_MODEL = _read_env("OPENHOUSE_AI_SCRAPER_MODEL")
    OPENHOUSE_AI_SCRAPER_FALLBACK_MODEL = _read_env(
        "OPENHOUSE_AI_SCRAPER_FALLBACK_MODEL"
    )
    OPENHOUSE_AI_SCRAPER_LEARNING = _read_env(
        "OPENHOUSE_AI_SCRAPER_LEARNING"
    )
    OPENHOUSE_AI_SCRAPER_MEMORY_PATH = _read_env(
        "OPENHOUSE_AI_SCRAPER_MEMORY_PATH"
    )

    # Website setup
    OPENHOUSE_WEBSITE_SESSION_KEY = _read_env(
        "OPENHOUSE_WEBSITE_SESSION_KEY")
    OPENHOUSE_WEBSITE_DOMAIN = _read_env("OPENHOUSE_WEBSITE_DOMAIN")
    OPENHOUSE_WEBSITE_BOT_NAME = _read_env("OPENHOUSE_WEBSITE_BOT_NAME")

    # Notification setup
    OPENHOUSE_NOTIFIERS = _read_env("OPENHOUSE_NOTIFIERS")
    OPENHOUSE_TELEGRAM_BOT_TOKEN = _read_env("OPENHOUSE_TELEGRAM_BOT_TOKEN")
    OPENHOUSE_TELEGRAM_BOT_NOTIFY_WITH_IMAGES = \
        _read_env("OPENHOUSE_TELEGRAM_BOT_NOTIFY_WITH_IMAGES")
    OPENHOUSE_TELEGRAM_RECEIVER_IDS = _read_env(
        "OPENHOUSE_TELEGRAM_RECEIVER_IDS")
    OPENHOUSE_MATTERMOST_WEBHOOK_URL = _read_env(
        "OPENHOUSE_MATTERMOST_WEBHOOK_URL")
    OPENHOUSE_SLACK_WEBHOOK_URL = _read_env("OPENHOUSE_SLACK_WEBHOOK_URL")
    OPENHOUSE_APPRISE_NOTIFY_WITH_IMAGES = _read_env(
        "OPENHOUSE_APPRISE_NOTIFY_WITH_IMAGES")
    OPENHOUSE_APPRISE_IMAGE_LIMIT = _read_env(
        "OPENHOUSE_APPRISE_IMAGE_LIMIT")

    # Filters
    OPENHOUSE_FILTER_EXCLUDED_TITLES = _read_env(
        "OPENHOUSE_FILTER_EXCLUDED_TITLES")
    OPENHOUSE_FILTER_MIN_PRICE = _read_env("OPENHOUSE_FILTER_MIN_PRICE")
    OPENHOUSE_FILTER_MAX_PRICE = _read_env("OPENHOUSE_FILTER_MAX_PRICE")
    OPENHOUSE_FILTER_MIN_SIZE = _read_env("OPENHOUSE_FILTER_MIN_SIZE")
    OPENHOUSE_FILTER_MAX_SIZE = _read_env("OPENHOUSE_FILTER_MAX_SIZE")
    OPENHOUSE_FILTER_MIN_ROOMS = _read_env("OPENHOUSE_FILTER_MIN_ROOMS")
    OPENHOUSE_FILTER_MAX_ROOMS = _read_env("OPENHOUSE_FILTER_MAX_ROOMS")
    OPENHOUSE_FILTER_MAX_PRICE_PER_SQUARE = _read_env(
        "OPENHOUSE_FILTER_MAX_PRICE_PER_SQUARE")

def elide(string):
    """Obfuscate the value of a string for debug purposes"""
    if string is None or len(string) == 0:
        return None
    if len(string) < 6:
        return "x" * len(string)
    blanks = "x" * (len(string)-6)
    return f"{string[0:3]}{blanks}{string[-3:]}"


class YamlConfig:  # pylint: disable=too-many-public-methods
    """Generic config object constructed from nested dictionaries"""

    DEFAULT_MESSAGE_FORMAT = """{title}
Zimmer: {rooms}
Größe: {size}
Preis: {price}

{url}"""

    def __init__(self, config=None):
        if config is None:
            config = {}
        self.config = config
        self.__searchers__ = []
        self.check_deprecated()

    def __iter__(self):
        """Emulate dictionary"""
        return self.config.__iter__()

    def __getitem__(self, value):
        """Emulate dictionary"""
        return self.config[value]

    def init_searchers(self):
        """Initialize search plugins.

        Order matters: the Hunter walks crawlers and routes each URL to
        the first one whose ``URL_PATTERN`` matches. Site-specific native
        crawlers come first, then JSON-portal crawlers (cover several
        portals with one parser each), then the generic
        :class:`CooperativeCrawler` which catches every cooperative or
        corporate domain in the catalog. Firecrawl and the LLM
        universal crawler remain at the end as catch-all fallbacks.
        """
        searchers = [
            Immobilienscout(self),
            WgGesucht(self),
            Kleinanzeigen(self),
            Immowelt(self),
            Subito(self),
            Immobiliare(self),
            Idealista(self),
            VrmImmo(self),
            InBerlinWohnen(self),
            Degewo(self),
            Gewobag(self),
            Howoge(self),
            Gesobau(self),
            WBM(self),
            StadtUndLand(self),
            WGLi(self),
            BBG(self),
            Vonovia(self),
            DeutscheWohnen(self),
            # JSON-only / JSON-first portals
            Immobilo(self),
            Wohnungsboerse(self),
            Rentola(self),
            Immosuchmaschine(self),
            Meinestadt(self),
            WohnungsboerseAPI(self),
            # Generic cooperative / corporate landlord parser
            CooperativeCrawler(self),
            # Last-resort native parser for any otherwise-unclaimed URL.
            # Must stay last so it defers to every specific crawler above.
            GenericListingCrawler(self),
        ]
        if self.ai_scraper_enabled():
            searchers.append(AIScraperPrimeCrawler(self))
        if self.firecrawl_enabled() and self.firecrawl_api_key():
            searchers.append(FirecrawlCrawler(self))
        if self.llm_fallback_enabled():
            searchers.append(LlmUniversalCrawler(self))
        self.__searchers__ = searchers

    def check_deprecated(self):
        """Notifies user of deprecated config items"""
        captcha_config = self.config.get("captcha")
        if captcha_config is not None:
            if captcha_config.get("imagetypers") is not None:
                logger.warning(
                    'Captcha configuration for "imagetypers" (captcha/imagetypers) has been '
                    'renamed to "imagetyperz". '
                    'We found an outdated entry, which has to be renamed accordingly, in order '
                    'to be detected again.'
                )
            if captcha_config.get("driver_path") is not None:
                logger.warning(
                    'Captcha configuration for "driver_path" (captcha/driver_path) is no longer '
                    'required, as driver setup has been automated.'
                )

    def get(self, key, value=None):
        """Emulate dictionary"""
        return self.config.get(key, value)

    def _read_yaml_path(self, path, default_value):
        """Resolve a dotted variable path in nested dictionaries"""
        config = self.config
        parts = path.split('.')
        while len(parts) > 1 and config is not None:
            config = config.get(parts[0], {})
            parts = parts[1:]
        if config is None:
            return default_value
        res = config.get(parts[0], default_value)
        if res is None:
            return default_value
        return res

    def set_searchers(self, searchers):
        """Update the active search plugins"""
        self.__searchers__ = searchers

    def searchers(self):
        """Get the list of search plugins"""
        return self.__searchers__

    def get_filter(self):
        """Read the configured filter"""
        builder = Filter.builder()
        builder.read_config(self)
        return builder.build()

    def captcha_enabled(self):
        """Check if captcha is configured"""
        return self._get_captcha_solver() is not None

    def get_captcha_checkbox(self) -> bool:
        """Check if captcha checkbox support is needed"""
        return self._read_yaml_path('captcha.checkbox', False)

    def get_captcha_afterlogin_string(self):
        """Check if afterlogin string should be presented"""
        return self._read_yaml_path('captcha.afterlogin_string', '')

    def database_location(self):
        """Return the location of the database folder"""
        config_database_location = self._read_yaml_path('database_location', None)
        if config_database_location is not None:
            return config_database_location
        return os.path.abspath(os.path.dirname(os.path.abspath(__file__)) + "/..")

    def target_urls(self) -> List[str]:
        """List of target URLs for crawling"""
        return self._read_yaml_path('urls', [])

    def verbose_logging(self):
        """Return true if logging should be verbose"""
        return self._read_yaml_path('verbose', None) is not None

    def loop_is_active(self):
        """Return true if OpenHouse should be crawling in a loop"""
        return self._read_yaml_path('loop.active', False)

    def loop_period_seconds(self):
        """Number of seconds to wait between crawls when looping"""
        return self._read_yaml_path('loop.sleeping_time', 60 * 10)

    def random_jitter_enabled(self):
        """Whether a random delay should be added to loop sleeping time, defaults to true"""
        return self._read_yaml_path('loop.random_jitter', True)

    def loop_pause_from(self):
        """Start time of loop pause"""
        return self._read_yaml_path('loop.pause.from', "00:00")

    def loop_pause_till(self):
        """End time of loop pause"""
        return self._read_yaml_path('loop.pause.till', "00:00")

    def has_website_config(self):
        """True if the OpenHouse website configuration is present"""
        return 'website' in self.config

    def website_session_key(self):
        """Secret session key for the OpenHouse website"""
        return self._read_yaml_path('website.session_key', None)

    def website_domain(self):
        """Domain that the OpenHouse website is hosted at"""
        return self._read_yaml_path('website.domain', None)

    def website_bot_name(self):
        """Name of the telegram bot used by the OpenHouse website to send messages"""
        return self._read_yaml_path('website.bot_name', None)

    def google_cloud_project_id(self):
        """Google Cloud project ID for App Engine / Cloud Run deployments"""
        return self._read_yaml_path('google_cloud_project_id', None)

    def message_format(self):
        """Format of the message to send in user notifications"""
        config_format = self._read_yaml_path('message', None)
        if config_format is not None:
            return config_format
        return self.DEFAULT_MESSAGE_FORMAT

    def notifiers(self) -> List[str]:
        """List of currently-active notifiers"""
        return self._read_yaml_path('notifiers', [])

    def telegram_bot_token(self) -> Optional[str]:
        """API Token to authenticate to the Telegram bot"""
        return self._read_yaml_path('telegram.bot_token', None)

    def telegram_notify_with_images(self) -> bool:
        """True if images should be sent along with notifications"""
        flag = str(self._read_yaml_path(
            "telegram.notify_with_images", 'false'))
        return flag.lower() == 'true'

    def telegram_receiver_ids(self):
        """Static list of receiver IDs for notification messages"""
        return self._read_yaml_path('telegram.receiver_ids', [])

    def mattermost_webhook_url(self):
        """Webhook for sending Mattermost messages"""
        return self._read_yaml_path('mattermost.webhook_url', None)

    def slack_webhook_url(self):
        """Webhook for sending Slack messages"""
        return self._read_yaml_path('slack.webhook_url', "")

    def apprise_urls(self) -> List[str]:
        """Notification URLs for Apprise"""
        return self._read_yaml_path('apprise', [])

    def apprise_notify_with_images(self) -> bool:
        """True if images should be sent along with notifications"""
        flag = str(self._read_yaml_path(
            "apprise_notify_with_images", 'false'))
        return flag.lower() == 'true'

    def apprise_image_limit(self) -> Optional[int]:
        """How many images should be sent along with Apprise notifications"""
        return self._read_yaml_path('apprise_image_limit', None)

    def _get_imagetyperz_token(self):
        """API Token for Imagetyperz"""
        return self._read_yaml_path("captcha.imagetyperz.token", "")

    def get_twocaptcha_key(self) -> str:
        """API Token for 2captcha"""
        return self._read_yaml_path("captcha.2captcha.api_key", "")

    def get_capmonster_key(self) -> str:
        """API Token for Capmonster"""
        return self._read_yaml_path("captcha.capmonster.api_key", "")

    def _get_captcha_solver(self) -> Optional[CaptchaSolver]:
        """Get configured captcha solver"""
        imagetyperz_token = self._get_imagetyperz_token()
        if imagetyperz_token:
            return ImageTyperzSolver(imagetyperz_token)

        twocaptcha_api_key = self.get_twocaptcha_key()
        if twocaptcha_api_key:
            return TwoCaptchaSolver(twocaptcha_api_key)

        capmonster_api_key = self.get_capmonster_key()
        if capmonster_api_key:
            return CapmonsterSolver(capmonster_api_key)

        return None

    def get_captcha_solver(self) -> CaptchaSolver:
        """Return the configured captcha solver (or raise exception)"""
        solver = self._get_captcha_solver()
        if solver is not None:
            return solver
        raise ConfigException("No captcha solver configured properly.")

    def captcha_driver_arguments(self):
        """The list of driver arguments for Selenium / Webdriver"""
        return self._read_yaml_path('captcha.driver_arguments', [])

    def use_proxy(self):
        """Check if proxy is configured"""
        return "use_proxy_list" in self.config and self.config["use_proxy_list"]

    def set_keys(self, dict_keys: Dict[str, Any]):
        """Update the config keys based on the content of the dictionary passed"""
        self.config.update(dict_keys)

    def _get_filter_config(self, key: str) -> Optional[Any]:
        return (self.config.get("filters", {}) or {}).get(key, None)

    def excluded_titles(self):
        """Return the configured list of titles to exclude"""
        if "excluded_titles" in self.config:
            return self.config["excluded_titles"]
        return self._get_filter_config("excluded_titles") or []

    def min_price(self):
        """Return the configured minimum price"""
        return self._get_filter_config("min_price")

    def max_price(self):
        """Return the configured maximum price"""
        return self._get_filter_config("max_price")

    def min_size(self):
        """Return the configured minimum size"""
        return self._get_filter_config("min_size")

    def max_size(self):
        """Return the configured maximum size"""
        return self._get_filter_config("max_size")

    def min_rooms(self):
        """Return the configured minimum number of rooms"""
        return self._get_filter_config("min_rooms")

    def max_rooms(self):
        """Return the configured maximum number of rooms"""
        return self._get_filter_config("max_rooms")

    def max_price_per_square(self):
        """Return the configured maximum price per square meter"""
        return self._get_filter_config("max_price_per_square")

    def exclude_swaps(self):
        """Return true if swap apartments should be excluded"""
        configured = self._get_filter_config("exclude_swaps")
        if configured is None:
            return False
        return _to_bool(configured)

    def target_city(self):
        """Return the target city for filtering"""
        return self._read_yaml_path('target_city', None)

    def berlin_source_scope(self):
        """Return the Berlin discovery source scope."""
        return self._read_yaml_path(
            'berlin_source_scope',
            self._read_yaml_path('source_scope', 'priority')
        )

    def ai_provider(self):
        return self._read_yaml_path('ai_provider', None)

    def ai_api_key(self):
        return self._read_yaml_path('ai_api_key', None)

    def ai_model(self):
        model = self._read_yaml_path('ai_model', None)
        if model:
            return str(model).strip()
        return model

    def llm_fallback_enabled(self):
        configured = self._read_yaml_path('llm_fallback.enabled', None)
        if configured is None:
            configured = self._read_yaml_path('llm_fallback_enabled', False)
        return _to_bool(configured)

    def ai_scraper_enabled(self):
        configured = self._read_yaml_path("ai_scraper.enabled", False)
        return _to_bool(configured)

    def ai_scraper_provider(self):
        return self._read_yaml_path("ai_scraper.provider", "openrouter")

    def ai_scraper_api_key(self):
        return self._read_yaml_path("ai_scraper.api_key", None)

    def ai_scraper_model(self):
        return self._read_yaml_path("ai_scraper.model", None)

    def ai_scraper_fallback_model(self):
        return self._read_yaml_path("ai_scraper.fallback_model", None)

    def ai_scraper_learning_enabled(self):
        configured = self._read_yaml_path("ai_scraper.learning", False)
        return _to_bool(configured)

    def ai_scraper_memory_path(self):
        return self._read_yaml_path("ai_scraper.memory_path", None)

    def zyte_api_key(self):
        return self._read_yaml_path(
            'zyte.api_key',
            self._read_yaml_path('zyte_api_key', None)
        )

    def zyte_enabled(self):
        configured = self._read_yaml_path('zyte.enabled', None)
        if configured is not None:
            return _to_bool(configured)
        return bool(self.zyte_api_key())

    def zyte_browser_html(self):
        return _to_bool(self._read_yaml_path('zyte.browser_html', True))

    def zyte_fallback_only(self):
        return _to_bool(self._read_yaml_path('zyte.fallback_only', True))

    def zyte_geolocation(self):
        return self._read_yaml_path('zyte.geolocation', None)

    def zyte_ip_type(self):
        return self._read_yaml_path('zyte.ip_type', None)

    def zyte_timeout(self):
        return int(self._read_yaml_path('zyte.timeout', 60))

    def zyte_javascript(self):
        configured = self._read_yaml_path('zyte.javascript', None)
        if configured is None:
            return None
        return _to_bool(configured)

    def firecrawl_api_key(self):
        """Return the Firecrawl API key"""
        return self._read_yaml_path(
            'firecrawl.api_key',
            self._read_yaml_path('firecrawl_api_key', None)
        )

    def firecrawl_enabled(self):
        """Check if Firecrawl scraping is enabled"""
        configured = self._read_yaml_path('firecrawl.enabled', None)
        if configured is not None:
            return _to_bool(configured)
        return bool(self.firecrawl_api_key())

    def firecrawl_max_credits_per_cycle(self):
        """Maximum Firecrawl credits to spend per crawl cycle"""
        return int(self._read_yaml_path('firecrawl.max_credits_per_cycle', 100))

    def immoscout_cookie(self):
        """Return the precalculated immoscout cookie"""
        return self._read_yaml_path('immoscout_cookie', None)

    def __repr__(self):
        return json.dumps({
            "captcha_enabled": self.captcha_enabled(),
            "captcha_driver_arguments": self.captcha_driver_arguments(),
            "captcha_solver": type(self._get_captcha_solver()).__name__,
            "imagetyperz_token": elide(self._get_imagetyperz_token()),
            "twocaptcha_key": elide(self.get_twocaptcha_key()),
            "capmonster_key": elide(self.get_capmonster_key()),
            "mattermost_webhook_url": elide(self.mattermost_webhook_url()),
            "notifiers": self.notifiers(),
            "slack_webhook_url": elide(self.slack_webhook_url()),
            "telegram_receiver_ids": self.telegram_receiver_ids(),
            "telegram_bot_token": elide(self.telegram_bot_token()),
            "target_urls": self.target_urls(),
            "use_proxy": self.use_proxy(),
            "zyte_enabled": self.zyte_enabled(),
        })


class CaptchaEnvironmentConfig(YamlConfig):
    """Mixin to add environment-variable captcha support to config object"""

    def _get_imagetyperz_token(self):
        return Env.OPENHOUSE_IMAGETYPERZ_TOKEN() or super()._get_imagetyperz_token()  # pylint: disable=no-member

    def get_twocaptcha_key(self) -> str:
        """Return the currently configured 2captcha API key"""
        return Env.OPENHOUSE_2CAPTCHA_KEY() or super().get_twocaptcha_key()  # pylint: disable=no-member

    def get_capmonster_key(self) -> str:
        """Return the currently configured Capmonster API key"""
        return Env.OPENHOUSE_CAPMONSTER_KEY() or super().get_capmonster_key()

    def captcha_driver_arguments(self):
        """The list of driver arguments for Selenium / Webdriver"""
        if Env.OPENHOUSE_HEADLESS_BROWSER() is not None:
            return [
                "--no-sandbox",
                "--headless",
                "--disable-gpu",
                "--remote-debugging-port=9222",
                "--disable-dev-shm-usage",
                "--window-size=1024,768"
            ]
        return super().captcha_driver_arguments()  # pylint: disable=no-member


class Config(CaptchaEnvironmentConfig):  # pylint: disable=too-many-public-methods
    """Class to represent OpenHouse configuration, built from a file, supporting
    environment variable overrides
    """

    def __init__(self, filename=None):
        if filename is None and Env.OPENHOUSE_TARGET_URLS() is None:
            raise ConfigException(
                "Config file loaction must be specified, or OPENHOUSE_TARGET_URLS must be set")
        if filename is not None:
            logger.info("Using config path %s", filename)
            if not os.path.exists(filename):
                raise ConfigException("No config file found at location %s")
            with open(filename, encoding="utf-8") as file:
                config = yaml.safe_load(file)
        else:
            config = {}
        super().__init__(config)

    def database_location(self):
        """Return the location of the database folder"""
        return Env.OPENHOUSE_DATABASE_LOCATION() or super().database_location()

    def target_urls(self):
        env_urls = Env.OPENHOUSE_TARGET_URLS()
        if env_urls is not None:
            return env_urls.split(';')
        return super().target_urls()

    def verbose_logging(self):
        if Env.OPENHOUSE_VERBOSE_LOG() is not None:
            return True
        return super().verbose_logging()

    def loop_is_active(self):
        if Env.OPENHOUSE_LOOP_PERIOD_SECONDS() is not None:
            return True
        return super().loop_is_active()

    def loop_period_seconds(self):
        env_seconds = Env.OPENHOUSE_LOOP_PERIOD_SECONDS()
        if env_seconds is not None:
            return int(env_seconds)
        return super().loop_period_seconds()

    def random_jitter_enabled(self):
        env_jitter = Env.OPENHOUSE_RANDOM_JITTER_ENABLED()
        if env_jitter is not None:
            return _to_bool(env_jitter)
        return _to_bool(super().random_jitter_enabled())

    def loop_pause_from(self):
        env_pause = Env.OPENHOUSE_LOOP_PAUSE_FROM()
        if env_pause is not None:
            return str(env_pause)
        return super().loop_pause_from()

    def loop_pause_till(self):
        env_until = Env.OPENHOUSE_LOOP_PAUSE_TILL()
        if env_until is not None:
            return str(env_until)
        return super().loop_pause_till()

    def has_website_config(self):
        if Env.OPENHOUSE_WEBSITE_SESSION_KEY() is not None:
            return True
        return super().has_website_config()

    def website_session_key(self):
        return Env.OPENHOUSE_WEBSITE_SESSION_KEY() or super().website_session_key()

    def website_domain(self):
        return Env.OPENHOUSE_WEBSITE_DOMAIN() or super().website_domain()

    def website_bot_name(self):
        return Env.OPENHOUSE_WEBSITE_BOT_NAME() or super().website_bot_name()

    def google_cloud_project_id(self):
        return Env.OPENHOUSE_GOOGLE_CLOUD_PROJECT_ID() or super().google_cloud_project_id()

    def message_format(self):
        env_message_format = Env.OPENHOUSE_MESSAGE_FORMAT()
        if env_message_format is not None:
            return '\n'.join(env_message_format.split('#CR#'))
        return super().message_format()

    def notifiers(self):
        env_notifiers = Env.OPENHOUSE_NOTIFIERS()
        if env_notifiers is not None:
            return env_notifiers.split(",")
        return super().notifiers()

    def telegram_bot_token(self) -> Optional[str]:
        return Env.OPENHOUSE_TELEGRAM_BOT_TOKEN() or super().telegram_bot_token()

    def telegram_notify_with_images(self) -> bool:
        env_bot_images = Env.OPENHOUSE_TELEGRAM_BOT_NOTIFY_WITH_IMAGES()
        if env_bot_images is not None:
            return str(env_bot_images) == 'true'
        return super().telegram_notify_with_images()

    def telegram_receiver_ids(self):
        env_receiver_ids = Env.OPENHOUSE_TELEGRAM_RECEIVER_IDS()
        if env_receiver_ids is not None:
            return [int(x) for x in env_receiver_ids.split(",")]
        return super().telegram_receiver_ids()

    def mattermost_webhook_url(self):
        return Env.OPENHOUSE_MATTERMOST_WEBHOOK_URL() or super().mattermost_webhook_url()

    def slack_webhook_url(self):
        if Env.OPENHOUSE_SLACK_WEBHOOK_URL() is not None:
            return Env.OPENHOUSE_SLACK_WEBHOOK_URL()
        return super().slack_webhook_url()

    def apprise_notify_with_images(self) -> bool:
        if Env.OPENHOUSE_APPRISE_NOTIFY_WITH_IMAGES() is not None:
            return str(Env.OPENHOUSE_APPRISE_NOTIFY_WITH_IMAGES()) == 'true'
        return super().apprise_notify_with_images()

    def apprise_image_limit(self) -> Optional[int]:
        env_limit = Env.OPENHOUSE_APPRISE_IMAGE_LIMIT()
        if env_limit is not None:
            return int(env_limit)
        return super().apprise_image_limit()

    def excluded_titles(self):
        env_filter = Env.OPENHOUSE_FILTER_EXCLUDED_TITLES()
        if env_filter is not None:
            return env_filter.split(";")
        return super().excluded_titles()

    def min_price(self):
        env_price = Env.OPENHOUSE_FILTER_MIN_PRICE()
        if env_price is not None:
            return int(env_price)
        return super().min_price()

    def max_price(self):
        env_price = Env.OPENHOUSE_FILTER_MAX_PRICE()
        if env_price is not None:
            return int(env_price)
        return super().max_price()

    def min_size(self):
        env_size = Env.OPENHOUSE_FILTER_MIN_SIZE()
        if env_size is not None:
            return int(env_size)
        return super().min_size()

    def max_size(self):
        env_size = Env.OPENHOUSE_FILTER_MAX_SIZE()
        if env_size is not None:
            return int(env_size)
        return super().max_size()

    def min_rooms(self):
        env_rooms = Env.OPENHOUSE_FILTER_MIN_ROOMS()
        if env_rooms is not None:
            return int(env_rooms)
        return super().min_rooms()

    def max_rooms(self):
        env_rooms = Env.OPENHOUSE_FILTER_MAX_ROOMS()
        if env_rooms is not None:
            return int(env_rooms)
        return super().max_rooms()

    def max_price_per_square(self):
        env_price = Env.OPENHOUSE_FILTER_MAX_PRICE_PER_SQUARE()
        if env_price is not None:
            return float(env_price)
        return super().max_price_per_square()

    def berlin_source_scope(self):
        env_scope = Env.OPENHOUSE_BERLIN_SOURCE_SCOPE()
        if env_scope is not None:
            return env_scope
        return super().berlin_source_scope()

    def zyte_api_key(self):
        return Env.OPENHOUSE_ZYTE_API_KEY() or super().zyte_api_key()

    def zyte_enabled(self):
        env_enabled = Env.OPENHOUSE_ZYTE_ENABLED()
        if env_enabled is not None:
            return _to_bool(env_enabled)
        return super().zyte_enabled()

    def zyte_browser_html(self):
        env_browser_html = Env.OPENHOUSE_ZYTE_BROWSER_HTML()
        if env_browser_html is not None:
            return _to_bool(env_browser_html)
        return super().zyte_browser_html()

    def zyte_fallback_only(self):
        env_fallback_only = Env.OPENHOUSE_ZYTE_FALLBACK_ONLY()
        if env_fallback_only is not None:
            return _to_bool(env_fallback_only)
        return super().zyte_fallback_only()

    def zyte_geolocation(self):
        return Env.OPENHOUSE_ZYTE_GEOLOCATION() or super().zyte_geolocation()

    def zyte_ip_type(self):
        return Env.OPENHOUSE_ZYTE_IP_TYPE() or super().zyte_ip_type()

    def zyte_timeout(self):
        env_timeout = Env.OPENHOUSE_ZYTE_TIMEOUT()
        if env_timeout is not None:
            return int(env_timeout)
        return super().zyte_timeout()

    def zyte_javascript(self):
        env_javascript = Env.OPENHOUSE_ZYTE_JAVASCRIPT()
        if env_javascript is not None:
            return _to_bool(env_javascript)
        return super().zyte_javascript()

    def firecrawl_api_key(self):
        return Env.OPENHOUSE_FIRECRAWL_API_KEY() or super().firecrawl_api_key()

    def firecrawl_enabled(self):
        env_enabled = Env.OPENHOUSE_FIRECRAWL_ENABLED()
        if env_enabled is not None:
            return _to_bool(env_enabled)
        return super().firecrawl_enabled()

    def firecrawl_max_credits_per_cycle(self):
        env_credits = Env.OPENHOUSE_FIRECRAWL_MAX_CREDITS()
        if env_credits is not None:
            return int(env_credits)
        return super().firecrawl_max_credits_per_cycle()

    def llm_fallback_enabled(self):
        env_enabled = Env.OPENHOUSE_LLM_FALLBACK_ENABLED()
        if env_enabled is not None:
            return _to_bool(env_enabled)
        return super().llm_fallback_enabled()

    def ai_scraper_enabled(self):
        env_enabled = Env.OPENHOUSE_AI_SCRAPER_ENABLED()
        if env_enabled is not None:
            return _to_bool(env_enabled)
        return super().ai_scraper_enabled()

    def ai_scraper_provider(self):
        return (
            Env.OPENHOUSE_AI_SCRAPER_PROVIDER()
            or super().ai_scraper_provider()
        )

    def ai_scraper_api_key(self):
        return (
            Env.OPENHOUSE_AI_SCRAPER_API_KEY()
            or super().ai_scraper_api_key()
        )

    def ai_scraper_model(self):
        return Env.OPENHOUSE_AI_SCRAPER_MODEL() or super().ai_scraper_model()

    def ai_scraper_fallback_model(self):
        return (
            Env.OPENHOUSE_AI_SCRAPER_FALLBACK_MODEL()
            or super().ai_scraper_fallback_model()
        )

    def ai_scraper_learning_enabled(self):
        env_learning = Env.OPENHOUSE_AI_SCRAPER_LEARNING()
        if env_learning is not None:
            return _to_bool(env_learning)
        return super().ai_scraper_learning_enabled()

    def ai_scraper_memory_path(self):
        return (
            Env.OPENHOUSE_AI_SCRAPER_MEMORY_PATH()
            or super().ai_scraper_memory_path()
        )

    def immoscout_cookie(self):
        return Env.OPENHOUSE_IS24_COOKIE() or super().immoscout_cookie()
