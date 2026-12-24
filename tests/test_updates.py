import subprocess
import sys

import pytest

from native import MAC, window
from src import updates
from src.bridge import Api
from src.errors import DeusError
from src.memory import Memory

DIGEST = "a" * 64


def release(tag="v99.0.0", **changes):
    asset = {"name": window.SETUP, "size": 200, "digest": "sha256:" + DIGEST,
             "browser_download_url": f"https://github.com/dor2500/deus-agent/releases/download/{tag}/{window.SETUP}"}
    return {"tag_name": tag, "assets": [{"name": "DEUS.exe"}, asset | changes]}


@pytest.fixture
def published(monkeypatch):
    def publish(answer):
        class Response:
            raise_for_status = staticmethod(lambda: None)
            json = staticmethod(lambda: answer)

        def get(*_args, **_kwargs):
            if isinstance(answer, Exception):
                raise answer
            return Response

        monkeypatch.setattr(updates.requests, "get", get)
    return publish


def test_newer_release_is_found(published):
    published(release())
    found = updates.find()
    assert (found.version, found.size, found.sha256) == ("99.0.0", 200, DIGEST)


@pytest.mark.parametrize("here, there, newer", [
    ("1.4.1", "v1.4.1", False), ("1.4", "v1.4.0", False), ("1.4.9", "v1.4.10", True), ("1.5", "v1.4.9", False)])
def test_versions_are_compared_as_numbers(published, monkeypatch, here, there, newer):
    monkeypatch.setattr(updates, "current", lambda: here)
    published(release(there))
    assert bool(updates.find()) is newer


@pytest.mark.parametrize("answer", [
    updates.requests.ConnectionError(), {"tag_name": "v99.0", "assets": []}, {"message": "rate limit"},
    release(digest=None), release("v٩٩.0"),
    release(browser_download_url=updates._FILES + "../../../../evil/r/releases/download/v1/" + window.SETUP),
    release(browser_download_url="https://example.com/DEUS-setup.exe"), release("nightly")])
def test_bad_answers_are_explained(published, answer):
    published(answer)
    with pytest.raises(DeusError):
        updates.find()


@pytest.mark.skipif(MAC, reason="Windows installer")
def test_installer_does_not_inherit_the_unpacked_copy(monkeypatch, tmp_path):
    started = []
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    monkeypatch.setattr(subprocess, "Popen", lambda command, **options: started.append((command, options)))
    setup = tmp_path / "setup.exe"
    setup.write_bytes(b"checked")
    checked = updates.downloads.digest(setup)
    updates.start_installer(setup, checked)
    command, options = started[0]
    assert command[1:] == ["/SILENT", "/NORESTART", "/UPDATE=1"]
    setup.write_bytes(b"swapped")
    with pytest.raises(DeusError):
        updates.start_installer(setup, checked)
    assert len(started) == 1
    assert "_PYI_ARCHIVE_FILE" not in options["env"] and "PATH" in {name.upper() for name in options["env"]}


class Bus:
    def __init__(self):
        self.events = []

    def emit(self, name, **payload):
        self.events.append(payload)


@pytest.fixture
def api(config, tmp_path, monkeypatch, published):
    published(release())
    api = Api(config, Memory(tmp_path / "h.db"), Bus())
    closed = []
    monkeypatch.setattr(api, "close", lambda: closed.append(True))
    return api, api._bus.events, closed


def test_update_downloads_installs_and_closes(api, monkeypatch, tmp_path):
    api, events, closed = api
    ran = []
    monkeypatch.setattr(updates, "is_installed", lambda: True)
    monkeypatch.setattr(updates.downloads, "fetch", lambda _u, _t, size, _d, report: [report(size // 2), report(size)])
    monkeypatch.setattr(updates, "start_installer", lambda setup, _sha256: ran.append(setup))
    api._install_update()
    assert [e["percent"] for e in events] == [0, 50, 99, 100]
    assert ran[0].name == f"99.0.0-{window.SETUP}" and closed


def test_failed_update_keeps_deus_open(api, monkeypatch):
    api, events, closed = api

    def fail(*_):
        raise updates.requests.ConnectionError

    monkeypatch.setattr(updates, "is_installed", lambda: True)
    monkeypatch.setattr(updates.downloads, "fetch", fail)
    api._install_update()
    assert "error" in events[-1] and not closed


def test_portable_copy_opens_the_release_page(api, bare_computer):
    api, events, closed = api
    assert not getattr(sys, "frozen", False)
    api._install_update()
    assert bare_computer == [("open", updates.PAGE)]
    assert events[-1]["opened"] and not closed
