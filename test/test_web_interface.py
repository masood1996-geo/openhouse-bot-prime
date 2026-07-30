import pytest
import tempfile
from pathlib import Path
import yaml
import json
import time
import os
import requests_mock

from flask import session

from openhouse.web import app
from openhouse.web_hunter import WebHunter
from openhouse.idmaintainer import IdMaintainer

from test.dummy_crawler import DummyCrawler
from test.utils.config import StringConfig

DUMMY_CONFIG = """
notifiers:
  - telegram

telegram:
  bot_token: 1234xxx.12345

message: "{title}"

urls:
  - https://www.example.com/liste/berlin/wohnungen/mieten?roomi=2&prima=1500&wflmi=70&sort=createdate%2Bdesc
    """

TEST_HUNT_SECRET = "test-trigger-secret-12345"


@pytest.fixture
def hunt_client(monkeypatch):
    monkeypatch.setenv("OPENHOUSE_HUNT_TRIGGER_SECRET", TEST_HUNT_SECRET)
    monkeypatch.setenv("OPENHOUSE_DEV_MODE", "true")
    # Reload the module-level constants
    import openhouse.web.views as views_module
    monkeypatch.setattr(views_module, "HUNT_TRIGGER_SECRET", TEST_HUNT_SECRET)
    monkeypatch.setattr(views_module, "DEV_MODE", True)
    monkeypatch.setattr(views_module, "TELEGRAM_LOGIN_MAX_AGE", 300)

    app.config['TESTING'] = True
    with tempfile.TemporaryDirectory() as temp_dir:
        config = StringConfig(string=DUMMY_CONFIG)
        config.set_searchers([DummyCrawler()])
        app.config['HUNTER'] = WebHunter(
            config,
            IdMaintainer(str(Path(temp_dir) / "openhouse-test.db")),
        )
        app.config['BOT_TOKEN'] = "1234xxx.12345"
        app.secret_key = b'test_session_key'

        try:
            with app.test_client() as hunt_client:
                yield hunt_client
        finally:
            app.config['HUNTER'].id_watch.close()


def _current_auth_date():
    """Return a current auth_date for valid login tests."""
    return int(time.time())


def _make_login_url(auth_date=None):
    """Build a valid login URL with current auth_date."""
    from openhouse.web.views import sign_hash
    if auth_date is None:
        auth_date = _current_auth_date()
    params = {
        'username': 'mattdamon',
        'id': 1234,
        'first_name': 'Jason',
        'last_name': 'Bourne',
        'photo_url': 'https://i.example.com/profile.jpg',
        'auth_date': auth_date,
    }
    signed = sign_hash(params, "1234xxx.12345")
    from urllib.parse import urlencode
    return '/login_with_telegram?' + urlencode(signed)


def test_get_index(hunt_client):
    rv = hunt_client.get('/')
    assert b'<a class="navbar-brand" href="/">OpenHouse</a>' in rv.data

def test_get_about(hunt_client):
    rv = hunt_client.get('/about')
    assert b'<a class="navbar-brand" href="/">OpenHouse</a>' in rv.data

def test_get_resources(hunt_client):
    rv = hunt_client.get('/resources')
    assert b'<a class="navbar-brand" href="/">OpenHouse</a>' in rv.data

def test_get_index_with_exposes(hunt_client):
    app.config['HUNTER'].hunt_flats()
    rv = hunt_client.get('/')
    assert b'<div class="expose' in rv.data


# ─── /hunt Security Tests ────────────────────────────────────────────

def test_hunt_get_rejected(hunt_client):
    """GET /hunt should no longer work (POST only)"""
    rv = hunt_client.get('/hunt')
    assert rv.status_code == 405  # Method Not Allowed

def test_hunt_post_without_secret_rejected(hunt_client):
    """POST /hunt without trigger secret should be rejected"""
    rv = hunt_client.post('/hunt')
    assert rv.status_code == 403
    data = json.loads(rv.data)
    assert data['status'] == 'Unauthorized'

def test_hunt_post_with_wrong_secret_rejected(hunt_client):
    """POST /hunt with wrong secret should be rejected"""
    rv = hunt_client.post('/hunt',
                          headers={"X-OpenHouse-Trigger-Secret": "wrong-secret"})
    assert rv.status_code == 403

@requests_mock.Mocker(kw='m')
def test_hunt_post_with_correct_secret(hunt_client, **kwargs):
    """POST /hunt with correct trigger secret should work"""
    m = kwargs['m']
    mock_response = '{"ok":true,"result":{"message_id":456,"from":{"id":1,"is_bot":true,"first_name":"Wohnbot","username":"wohnung_search_bot"},"chat":{"id":5,"first_name":"Arthur","last_name":"Taylor","type":"private"},"date":1589813130,"text":"hello arthur"}}'
    for title in [ 'wg', 'ruhig', 'gruen', 'tausch', 'flat' ]:
        m.post('https://api.telegram.org/bot1234xxx.12345/sendMessage', text=mock_response)

    app.config['HUNTER'].set_filters_for_user(1234, {})
    rv = hunt_client.post('/hunt',
                          headers={"X-OpenHouse-Trigger-Secret": TEST_HUNT_SECRET})
    assert rv.status_code == 201
    assert '<div class="expose' in json.loads(rv.data)['body']


# ─── Telegram Login Tests ────────────────────────────────────────────

def test_login_with_fresh_auth_date(hunt_client):
    """Login with a fresh auth_date should work"""
    url = _make_login_url(auth_date=_current_auth_date())
    with hunt_client.session_transaction() as sess:
        sess.clear()
    rv = hunt_client.get(url)
    assert rv.status_code == 302
    assert rv.headers['location'] == '/'
    with hunt_client.session_transaction() as sess:
        assert 'user' in sess
        assert sess['user']['first_name'] == 'Jason'

def test_login_with_stale_auth_date_rejected(hunt_client):
    """Login with an auth_date older than max age should be rejected"""
    stale_date = int(time.time()) - 600  # 10 minutes ago (max is 300s)
    url = _make_login_url(auth_date=stale_date)
    rv = hunt_client.get(url)
    assert rv.status_code == 302
    assert rv.headers['location'] == '/'
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess

def test_login_with_invalid_url(hunt_client):
    rv = hunt_client.get('/login_with_telegram?username=mattdamon&id=1234&first_name=Jason&last_name=Bourne&photo_url=https%3A%2F%2Fi.example.com%2Fprofile.jpg&auth_date=123455678')
    assert rv.status_code == 302
    assert rv.headers['location'] == '/'
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess

def test_login_with_missing_params(hunt_client):
    rv = hunt_client.get('/login_with_telegram?ad=1234&hash=51d737e1a3ba0821359955a36d3671f2957b5a8f1f32f9a133ce95836c44a9a9')
    assert rv.status_code == 302
    assert rv.headers['location'] == '/'
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess

def test_login_with_invalid_hash(hunt_client):
    rv = hunt_client.get('/login_with_telegram?id=1234&first_name=Jason&last_name=Bourne&username=mattdamon&photo_url=https%3A%2F%2Fi.example.com%2Fprofile.jpg&auth_date=123455678&hash=0091a55de4e28b341ccd0b793d4ca17f09f6c87b28f8a893621df81475c25900')
    assert rv.status_code == 302
    assert rv.headers['location'] == '/'
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess


# ─── Notification and Filter Tests ───────────────────────────────────

def test_toggle_notification_status_when_logged_out_fails(hunt_client):
    rv = hunt_client.post('/toggle_notifications')
    assert rv.status_code == 404

def test_toggle_notification_status(hunt_client):
    app.config['HUNTER'].set_filters_for_user(1234, {})
    url = _make_login_url()
    rv = hunt_client.get(url)
    assert rv.status_code == 302
    with hunt_client.session_transaction() as sess:
        assert 'user' in sess
    rv = hunt_client.post('/toggle_notifications')
    assert rv.status_code == 201
    assert not json.loads(rv.data)['notifications_enabled']
    rv = hunt_client.post('/toggle_notifications')
    assert rv.status_code == 201
    assert json.loads(rv.data)['notifications_enabled']

def test_update_filters(hunt_client):
    url = _make_login_url()
    rv = hunt_client.get(url)
    assert rv.status_code == 302
    with hunt_client.session_transaction() as sess:
        assert 'user' in sess
    rv = hunt_client.post('/filter', data = { 'b': '3' })
    assert app.config['HUNTER'].get_filters_for_user(1234) == { 'b': 3.0 }

def test_update_filters_not_logged_in(hunt_client):
    rv = hunt_client.post('/filter', data = { 'b': '3' })
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess
    assert app.config['HUNTER'].get_filters_for_user(1234) is None

def test_logout(hunt_client):
    url = _make_login_url()
    rv = hunt_client.get(url)
    assert rv.status_code == 302
    with hunt_client.session_transaction() as sess:
        assert 'user' in sess
    rv = hunt_client.get('/logout')
    with hunt_client.session_transaction() as sess:
        assert 'user' not in sess


# ─── Config Secret Redaction Tests ───────────────────────────────────

def test_config_repr_redacts_secrets():
    """Config repr should not contain full webhook URLs or bot tokens"""
    config = StringConfig(string="""
telegram:
  bot_token: "1234567890:ABCDEFsupersecretokenhere"

mattermost:
  webhook_url: "https://mattermost.example.com/hooks/secret-webhook-id"

slack:
  webhook_url: "https://hooks.slack.com/services/T00/B00/verySecretWebhookId"
    """)
    repr_str = repr(config)
    # Full secrets must not appear
    assert "ABCDEFsupersecretokenhere" not in repr_str
    assert "secret-webhook-id" not in repr_str
    assert "verySecretWebhookId" not in repr_str
    # But repr should still be valid JSON
    parsed = json.loads(repr_str)
    assert parsed is not None
