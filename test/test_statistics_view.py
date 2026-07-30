import pytest
import tempfile
from pathlib import Path
import yaml
import json
import requests_mock

from flask import session

from openhouse.web import app
from openhouse.web_hunter import WebHunter
from openhouse.idmaintainer import IdMaintainer

from test.dummy_crawler import DummyCrawler
from test.utils.config import StringConfig

DUMMY_CONFIG = """
telegram:
  bot_token: 1234xxx.12345

message: "{title}"

urls:
  - https://www.example.com/liste/berlin/wohnungen/mieten?roomi=2&prima=1500&wflmi=70&sort=createdate%2Bdesc
    """

@pytest.fixture
def hunt_client():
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

def test_statistics_view(hunt_client):
    rv = hunt_client.get('/stats')
    assert b'<a class="navbar-brand" href="/">OpenHouse</a>' in rv.data
