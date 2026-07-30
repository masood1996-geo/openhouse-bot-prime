"""Opt-in proxy providers with rotation health and credential redaction."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urlsplit, urlunsplit

import requests
from lxml.html import fromstring


def redact_proxy(proxy: str) -> str:
    """Return a proxy URL safe for logs."""

    candidate = proxy if "://" in proxy else f"http://{proxy}"
    parsed = urlsplit(candidate)
    hostname = parsed.hostname or "unknown"
    port = f":{parsed.port}" if parsed.port else ""
    return urlunsplit((parsed.scheme or "http", f"{hostname}{port}", "", "", ""))


class ProxyProvider(ABC):
    """Source of proxy endpoints."""

    @abstractmethod
    def list_proxies(self) -> list[str]:
        """Return currently available proxy endpoints."""


class NoProxyProvider(ProxyProvider):
    def list_proxies(self) -> list[str]:
        return []


class StaticProxyProvider(ProxyProvider):
    def __init__(self, proxies: Iterable[str]) -> None:
        self._proxies = list(dict.fromkeys(str(proxy) for proxy in proxies))

    def list_proxies(self) -> list[str]:
        return list(self._proxies)


class FreeProxyProvider(ProxyProvider):
    """Community proxy-list adapter. Disabled unless explicitly enabled."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        source_url: str = "https://free-proxy-list.net/",
        timeout: float = 30,
        session: requests.Session | None = None,
    ) -> None:
        self.enabled = enabled
        self.source_url = source_url
        self.timeout = timeout
        self.session = session or requests.Session()

    def list_proxies(self) -> list[str]:
        if not self.enabled:
            return []
        response = self.session.get(self.source_url, timeout=self.timeout)
        response.raise_for_status()
        parser = fromstring(response.text)
        proxies: list[str] = []
        for row in parser.xpath("//tbody/tr")[:250]:
            if not row.xpath('.//td[7][contains(text(),"yes")]'):
                continue
            host = row.xpath(".//td[1]/text()")
            port = row.xpath(".//td[2]/text()")
            if host and port:
                proxies.append(f"http://{host[0]}:{port[0]}")
        return list(dict.fromkeys(proxies))


@dataclass
class ProxyHealth:
    failures: int = 0
    successes: int = 0
    healthy: bool = True


class ProxyPool:
    """Round-robin proxy pool that removes repeatedly unhealthy endpoints."""

    def __init__(
        self,
        provider: ProxyProvider,
        *,
        failure_threshold: int = 2,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        self.provider = provider
        self.failure_threshold = failure_threshold
        self._lock = threading.RLock()
        self._health: dict[str, ProxyHealth] = {}
        self._cursor = 0
        self.refresh()

    def refresh(self) -> None:
        with self._lock:
            for proxy in self.provider.list_proxies():
                self._health.setdefault(proxy, ProxyHealth())

    def next_proxy(self) -> str | None:
        with self._lock:
            healthy = [
                proxy for proxy, state in self._health.items() if state.healthy
            ]
            if not healthy:
                return None
            proxy = healthy[self._cursor % len(healthy)]
            self._cursor += 1
            return proxy

    def record_success(self, proxy: str) -> None:
        with self._lock:
            state = self._health.setdefault(proxy, ProxyHealth())
            state.successes += 1
            state.failures = 0
            state.healthy = True

    def record_failure(self, proxy: str) -> None:
        with self._lock:
            state = self._health.setdefault(proxy, ProxyHealth())
            state.failures += 1
            if state.failures >= self.failure_threshold:
                state.healthy = False

    def health(self) -> dict[str, ProxyHealth]:
        with self._lock:
            return {
                proxy: ProxyHealth(**vars(state))
                for proxy, state in self._health.items()
            }


def get_proxies(enabled: bool = False) -> set[str]:
    """Backward-compatible free-proxy lookup, disabled by default."""

    return set(FreeProxyProvider(enabled=enabled).list_proxies())
