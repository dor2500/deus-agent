import json
from pathlib import Path

import pytest

from native import MAC, apps, hands
from src import brain, shortcuts
from tools import computer, consent, pointer, registry

BOX = (0, 0, 100, 40)


@pytest.fixture
def screen(monkeypatch):
    """A window with a few controls, and a record of what was done to it."""
    done = []
    window = [(7, "Shop", "firefox")]
    controls = [pointer.Control(name, "", BOX) for name in ("Play", "Delete all", "שליחה", "Next")]
    monkeypatch.setattr(pointer, "_top_window", lambda: window[0])
    monkeypatch.setattr(pointer, "_controls", lambda *_a, **_k: controls)
    monkeypatch.setattr(pointer, "_mouse", lambda _w, control, how="left": done.append((how, control.name)))
    monkeypatch.setattr(pointer, "_focus", lambda _w: True)
    monkeypatch.setattr(pointer, "_focused_field", lambda: (False, "message"))
    monkeypatch.setattr(pointer, "_write", lambda _w, text: done.append(("text", text)) or True)
    monkeypatch.setattr(pointer, "_strike", lambda names: done.append(("keys", "+".join(names))))
    monkeypatch.setattr(consent, "_pending", None)
    monkeypatch.setattr(pointer.time, "sleep", lambda _s: None)
    registry.load_all()
    done.clear()
    return done, window, controls


def test_spoken_click(screen):
    assert shortcuts.run("תלחץ על play") == "לחצתי."
    assert screen[0] == [("left", "Play")]


@pytest.mark.parametrize("label", ["Delete all", "שליחה"])
def test_risky_click_waits_for_a_yes(screen, label):
    pointer.click_on(label)
    assert screen[0] == [] and label in consent.question()
    text, failed = registry.run("press_keys", {"keys": "esc"})
    assert failed and "approves" in text
    assert consent.answer("כן.") == "בוצע."
    assert screen[0] == [("left", label)]
    assert consent.answer("כן") is None


@pytest.mark.parametrize("reply, said", [("לא", "ביטלתי."), ("כן אבל לא עכשיו", None), ("מה השעה", None)])
def test_anything_but_yes_drops_the_action(screen, reply, said):
    pointer.click_on("Delete all")
    assert consent.answer(reply) == said
    assert consent.question() is None and screen[0] == []


def test_approval_expires(screen, monkeypatch):
    pointer.click_on("Delete all")
    question, action, _ = consent._pending
    monkeypatch.setattr(consent, "_pending", (question, action, 0))
    assert consent.answer("כן") is None and screen[0] == []


def test_typing_never_presses_enter(screen):
    pointer.type_text("שלום\nעולם")
    assert screen[0] == [("text", "שלום עולם")]


def test_password_fields_are_left_alone(screen, monkeypatch):
    monkeypatch.setattr(pointer, "_focused_field", lambda: (True, "code"))
    assert "error" in pointer.type_text("abc") and screen[0] == []


def test_command_windows_need_approval(screen):
    screen[1][0] = (7, "shell", "Terminal" if MAC else "WindowsTerminal")
    pointer.type_text("del x")
    assert screen[0] == [] and "del x" in consent.question()


@pytest.mark.parametrize("keys, at_once", [
    ("esc", True), ("enter", False), ("delete", False), *([
        ("Cmd+C", True), ("shift+cmd+t", True), ("command+v", True), ("cmd+q", False), ("cmd+enter", False),
        ("cmd+backspace", False),
    ] if MAC else [
        ("Ctrl+C", True), ("shift+ctrl+t", True), ("f5", True), ("win+r", False), ("alt+f4", False),
        ("ctrl+enter", False)])])
def test_keys(screen, keys, at_once):
    pointer.press_keys(keys)
    assert bool(screen[0]) is at_once and bool(consent.question()) is not at_once


def test_enter_runs_a_search(screen, monkeypatch):
    monkeypatch.setattr(pointer, "_focused_field", lambda: (False, "חיפוש"))
    pointer.press_keys("enter")
    assert screen[0] == [("keys", "enter")]


def test_song_skips_adverts(screen, bare_computer, monkeypatch):
    done, window, controls = screen
    window[0] = (7, "Yesterday Beatles - YouTube", "firefox")
    window.insert(0, (5, "Yesterday Beatles - YouTube", "firefox"))
    monkeypatch.setattr(computer, "_windows", lambda: [(3, "Mail", "outlook"), *window])
    monkeypatch.setattr(pointer, "_shows", lambda handle, song: handle == 7 and song == "Yesterday Beatles")
    controls[:] = [
        pointer.Control("Advert", "https://www.googleadservices.com/watch?v=1", BOX),
        pointer.Control("Channel", "https://www.youtube.com/@beatles", BOX),
        pointer.Control("Yesterday", "https://www.youtube.com/watch?v=2", BOX)]
    assert "error" not in pointer.play_song("Yesterday Beatles")
    assert done == [("left", "Yesterday")]
    assert bare_computer[0][1].startswith("https://www.youtube.com/results?")


def test_question_replaces_what_the_ai_said(screen, config, monkeypatch):
    from src.brain import local_cli
    monkeypatch.setattr(local_cli, "find", lambda p: "x" if p == "claude" else None)
    monkeypatch.setattr(local_cli._Talk, "ask", lambda *_: json.dumps({"code": "c0de", "actions": [
        {"tool": "press_keys", "arguments": {"keys": "enter"}},
        {"tool": "press_keys", "arguments": {"keys": "esc"}}], "say": "שלחתי."}))
    assert "לאשר" in brain.think(config, [{"role": "user", "content": "שלח"}])
    assert screen[0] == []


@pytest.mark.skipif(MAC, reason="Zen's small window is handled on Windows")
@pytest.mark.parametrize("name, tab, plain", [
    ("zen.exe", True, []), ("zen.exe", False, ["https://example.com"]), ("chrome.exe", True, ["https://example.com"])])
def test_links_open_in_the_default_browser(monkeypatch, name, tab, plain):
    opened, tabs = [], []
    monkeypatch.setattr(apps, "_default_browser", lambda: Path(name))
    monkeypatch.setattr(hands, "open_zen_tab", lambda url: tabs.append(url) or tab)
    monkeypatch.setattr(apps.os, "startfile", opened.append, raising=False)
    apps.start("https://example.com")
    apps.start("shell:Desktop")
    assert opened == [*plain, "shell:Desktop"]
    assert tabs == (["https://example.com"] if name == "zen.exe" else [])


@pytest.mark.parametrize("address, found", [
    ("https://www.youtube.com/results?search_query=%D7%99%D7%A8%D7%97+a", True),
    ("https://www.youtube.com/results?search_query=other", False),
    ("https://www.youtube.com/watch?v=1", False),
    ("https://example.com/results?search_query=%D7%99%D7%A8%D7%97+a", False)])
def test_search_page_is_known_by_its_address(address, found):
    assert pointer._is_search(address, "ירח a") is found
