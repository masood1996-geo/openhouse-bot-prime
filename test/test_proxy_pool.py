from openhouse.proxies import (
    FreeProxyProvider,
    NoProxyProvider,
    ProxyPool,
    StaticProxyProvider,
    redact_proxy,
)


def test_no_proxy_and_free_proxy_disabled_by_default():
    assert NoProxyProvider().list_proxies() == []
    assert FreeProxyProvider().list_proxies() == []


def test_healthy_proxy_remains_and_unhealthy_proxy_leaves_rotation():
    bad = "http://user:secret@bad.example:8080"
    good = "http://good.example:8080"
    pool = ProxyPool(
        StaticProxyProvider([bad, good]),
        failure_threshold=1,
    )

    assert pool.next_proxy() == bad
    pool.record_failure(bad)
    assert pool.next_proxy() == good
    pool.record_success(good)
    assert pool.next_proxy() == good
    assert not pool.health()[bad].healthy
    assert pool.health()[good].healthy


def test_proxy_credentials_are_redacted():
    redacted = redact_proxy("http://user:secret@proxy.example:8080")

    assert redacted == "http://proxy.example:8080"
    assert "user" not in redacted
    assert "secret" not in redacted
