import pytest

from scripts import make_terms
from src import bridge, terms
from src.memory import Memory
from src.paths import resource_root


@pytest.fixture
def started(monkeypatch):
    """What DEUS began doing, without doing it."""
    began = []

    class Thread:
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            began.append(self.target.__name__)

    monkeypatch.setattr(bridge.threading, "Thread", Thread)
    monkeypatch.setattr(bridge.stt, "preload", lambda _config: began.append("stt"))
    monkeypatch.setattr(bridge.local_voice, "preload", lambda: began.append("voice"))
    monkeypatch.setattr(bridge.Agent, "update_wake_listener", lambda _self: began.append("wake"))
    monkeypatch.setattr(bridge.Clock, "start", lambda _self: began.append("clock"))
    return began


def make_api(config, tmp_path, began):
    api = bridge.Api(config, Memory(tmp_path / "history.db"), bridge.EventBus())
    began.clear()  # Workers that only wait for something to do.
    return api


def test_nothing_starts_before_the_user_agrees(config, tmp_path, started):
    api = make_api(config, tmp_path, started)
    assert api.ready()["settings"]["terms_accepted"] is False
    assert started == []

    api.accept_terms()
    assert {"wake", "clock", "stt", "voice", "_watch_network", "_watch_updates"} <= set(started)
    count = len(started)
    api.accept_terms()
    assert len(started) == count, "agreeing twice must not start everything twice"


def test_the_answer_is_remembered(config, tmp_path, started):
    make_api(config, tmp_path, started).accept_terms()
    again = make_api(type(config)(config.path), tmp_path, started)
    assert again.ready()["settings"]["terms_accepted"] is True
    assert "wake" in started


def test_new_terms_are_asked_again(config, tmp_path, started):
    config.update({"terms": "2020-01-01"})
    assert make_api(config, tmp_path, started).ready()["settings"]["terms_accepted"] is False
    assert started == []


def test_the_bundled_text_matches_the_documents():
    raw = (resource_root() / "assets" / "terms.txt").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "the installer needs the byte order mark"
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    assert text == make_terms.build(), "run scripts/make_terms.py"
    assert "**" not in text and "](" not in text and "<div" not in text
    assert terms.version() in text
