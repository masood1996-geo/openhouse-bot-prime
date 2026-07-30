"""Small Zyte API client used as a resilient fetch fallback."""
import base64
from typing import Optional

import requests
from bs4 import BeautifulSoup

from openhouse.logging import logger


ZYTE_EXTRACT_URL = "https://api.zyte.com/v1/extract"


class ZyteAPIError(Exception):
    """Raised when Zyte API cannot return usable page content."""


class ZyteClient:
    """Fetch HTML through Zyte API without requiring an extra package."""

    def __init__(
            self,
            api_key: str,
            browser_html: bool = True,
            timeout: int = 60,
            geolocation: Optional[str] = None,
            ip_type: Optional[str] = None,
            javascript: Optional[bool] = None):
        self.api_key = api_key
        self.browser_html = browser_html
        self.timeout = timeout
        self.geolocation = geolocation
        self.ip_type = ip_type
        self.javascript = javascript

    def _payload(self, url: str) -> dict:
        payload = {"url": url}
        if self.browser_html:
            payload["browserHtml"] = True
        else:
            payload["httpResponseBody"] = True
        if self.geolocation:
            payload["geolocation"] = self.geolocation
        if self.ip_type:
            payload["ipType"] = self.ip_type
        if self.javascript is not None:
            payload["javascript"] = self.javascript
        return payload

    def fetch_html(self, url: str) -> str:
        """Return HTML for the requested URL using Zyte API."""
        response = requests.post(
            ZYTE_EXTRACT_URL,
            auth=(self.api_key, ""),
            json=self._payload(url),
            timeout=self.timeout,
        )
        if response.status_code != 200:
            detail = response.text[:500]
            try:
                payload = response.json()
                detail = payload.get("detail") or payload.get("title") or detail
            except ValueError:
                pass
            raise ZyteAPIError(
                f"Zyte API returned HTTP {response.status_code}: {detail}"
            )

        data = response.json()
        if "browserHtml" in data:
            return data["browserHtml"]
        if "httpResponseBody" in data:
            body = base64.b64decode(data["httpResponseBody"])
            encoding = data.get("httpResponseBodyEncoding") or response.encoding or "utf-8"
            return body.decode(encoding, errors="replace")

        raise ZyteAPIError("Zyte API response did not include HTML content")

    def fetch_soup(self, url: str) -> BeautifulSoup:
        """Return parsed HTML for the requested URL using Zyte API."""
        logger.info(
            "Fetching %s through Zyte API (%s)",
            url,
            "browserHtml" if self.browser_html else "httpResponseBody",
        )
        return BeautifulSoup(self.fetch_html(url), "lxml")
