import base64
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup

from openhouse.abstract_crawler import Crawler
from openhouse.crawler_runner import _generate_openhouse_config
from openhouse.zyte_client import ZyteClient
from test.utils.config import StringConfig


class DummyResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text
        self.content = text.encode("utf-8")
        self.encoding = "utf-8"

    def json(self):
        return self._payload


def test_zyte_client_requests_browser_html_with_basic_auth():
    response = DummyResponse(payload={"browserHtml": "<html><h1>OK</h1></html>"})

    with patch("openhouse.zyte_client.requests.post", return_value=response) as post:
        soup = ZyteClient(
            api_key="dummy-key",
            browser_html=True,
            geolocation="DE",
            ip_type="residential",
            javascript=True,
        ).fetch_soup("https://example.com")

    assert soup.find("h1").get_text() == "OK"
    kwargs = post.call_args.kwargs
    assert kwargs["auth"] == ("dummy-key", "")
    assert kwargs["json"]["url"] == "https://example.com"
    assert kwargs["json"]["browserHtml"] is True
    assert kwargs["json"]["geolocation"] == "DE"
    assert kwargs["json"]["ipType"] == "residential"
    assert kwargs["json"]["javascript"] is True


def test_zyte_client_decodes_http_response_body():
    html = "<html><title>Raw</title></html>"
    encoded = base64.b64encode(html.encode("utf-8")).decode("ascii")
    response = DummyResponse(payload={"httpResponseBody": encoded})

    with patch("openhouse.zyte_client.requests.post", return_value=response):
        soup = ZyteClient(api_key="dummy-key", browser_html=False).fetch_soup(
            "https://example.com"
        )

    assert soup.find("title").get_text() == "Raw"


def test_crawler_falls_back_to_zyte_when_direct_fetch_is_blocked():
    config = StringConfig(
        string="""
urls:
  - https://example.com
zyte:
  enabled: true
  api_key: dummy-key
"""
    )
    crawler = Crawler(config)
    blocked = DummyResponse(status_code=403, text="Access denied")
    zyte_soup = BeautifulSoup("<html><h2>Zyte page</h2></html>", "lxml")

    with patch("openhouse.abstract_crawler.requests.get", return_value=blocked):
        with patch.object(ZyteClient, "fetch_soup", return_value=zyte_soup) as fetch_soup:
            soup = crawler.get_soup_from_url("https://example.com")

    assert soup.find("h2").get_text() == "Zyte page"
    fetch_soup.assert_called_once_with("https://example.com")


def test_crawler_can_force_zyte_for_direct_fetches():
    config = StringConfig(
        string="""
urls:
  - https://example.com
zyte:
  enabled: true
  api_key: dummy-key
  fallback_only: false
"""
    )
    crawler = Crawler(config)
    zyte_soup = BeautifulSoup("<html><h2>Forced Zyte</h2></html>", "lxml")

    with patch("openhouse.abstract_crawler.requests.get") as direct_get:
        with patch.object(ZyteClient, "fetch_soup", return_value=zyte_soup):
            soup = crawler.get_soup_from_url("https://example.com")

    assert soup.find("h2").get_text() == "Forced Zyte"
    direct_get.assert_not_called()


def test_zyte_config_reads_yaml_settings():
    config = StringConfig(
        string="""
urls:
  - https://example.com
zyte:
  enabled: true
  api_key: dummy-key
  browser_html: false
  fallback_only: false
  geolocation: DE
  ip_type: residential
  timeout: 12
  javascript: true
"""
    )

    assert config.zyte_enabled() is True
    assert config.zyte_api_key() == "dummy-key"
    assert config.zyte_browser_html() is False
    assert config.zyte_fallback_only() is False
    assert config.zyte_geolocation() == "DE"
    assert config.zyte_ip_type() == "residential"
    assert config.zyte_timeout() == 12
    assert config.zyte_javascript() is True


def test_runtime_config_preserves_zyte_settings_from_user_prefs():
    config = _generate_openhouse_config(
        {
            "notification_method": "telegram",
            "city": "Berlin",
            "price_max": 1000,
            "rooms_min": 1,
            "zyte": {
                "enabled": True,
                "api_key": "dummy-key",
                "fallback_only": False,
            },
        },
        ["https://example.com"],
    )

    assert config["zyte"]["enabled"] is True
    assert config["zyte"]["api_key"] == "dummy-key"
    assert config["zyte"]["fallback_only"] is False
