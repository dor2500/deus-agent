import sys

import pytest
import requests

from src import errors, server
from src.brain import local_cli
from src.errors import DeusError


def test_page_server_answers_only_to_its_own_name(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui" / "index.html").write_text("page")
    (tmp_path / "secret.txt").write_text("secret")
    address = server.serve(tmp_path)
    page = requests.get(address + "/ui/index.html")
    assert page.text == "page" and "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert requests.get(address + "/ui/index.html", headers={"Host": "evil.example"}).status_code == 403
    for path in ("/secret.txt", "/ui/%2e%2e/secret.txt", "/ui/..%5csecret.txt", "/ui/"):
        assert "secret" not in requests.get(address + path).text


@pytest.mark.parametrize("url, sent", [
    ("https://api.openai.com/v1", True), ("http://localhost:1234/v1", True), ("http://127.0.0.1:1/v1", True),
    ("http://192.168.1.5/v1", True), ("http://example.com/v1", False), ("http://8.8.8.8/v1", False),
    ("http://localhost.evil.example/v1", False)])
def test_a_key_is_never_sent_in_the_open(monkeypatch, url, sent):
    calls = []

    def post(*_args, **_kwargs):
        calls.append(1)
        raise requests.ConnectionError

    monkeypatch.setattr(errors.requests, "post", post)
    with pytest.raises(DeusError):
        errors.post(url, headers={"Authorization": "Bearer x"}, json={})
    assert bool(calls) is sent


def test_keys_do_not_reach_the_log():
    assert "abcdef123" not in errors.error_for_status(401, "Incorrect key sk-proj-abcdef123456").detail


def test_each_ai_tool_gets_only_its_own_key(monkeypatch):
    for name in ("OPENAI", "GEMINI", "ANTHROPIC"):
        monkeypatch.setenv(f"{name}_API_KEY", name)
    passed = local_cli._environment("claude")
    assert "OPENAI_API_KEY" not in passed and "GEMINI_API_KEY" not in passed
    assert passed["ANTHROPIC_API_KEY"] == "ANTHROPIC"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows window")
def test_only_the_own_page_is_trusted():
    from native.windows.window import is_own

    own = "http://127.0.0.1:5000"
    assert is_own(own + "/ui/index.html", own)
    for url in ("http://127.0.0.1:50001/", "http://127.0.0.1:5000.evil.example/", "file:///C:/a.html", "https://a.b"):
        assert not is_own(url, own)
