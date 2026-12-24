import base64
import json

import pytest

from src import brain
from src.brain import local_cli, openai_compat
from tools import computer, consent, pointer, registry, screen

PICTURE = screen.Picture(b"pixels", "image/png")


@pytest.fixture
def eyes(monkeypatch):
    looks = []
    monkeypatch.setattr(screen, "_monitors", lambda _w: ("front", ["second"]))
    monkeypatch.setattr(screen, "_capture", lambda box: looks.append(box) or (PICTURE.data, PICTURE.mime))
    monkeypatch.setattr(screen, "_picture", None)
    monkeypatch.setattr(screen, "on_look", lambda: None)
    registry.load_all()
    return looks


@pytest.mark.parametrize("text, seen", [
    ("מה אתה רואה?", ["front"]), ("מה כתוב לי על המסך", ["front"]), ("תסתכל", ["front"]),
    ("מה יש במסך השני", ["second"]), ("תנעל את המסך", []), ("מה השעה", []), ("תצלם את המסך", []),
    ("תראה לי סרטונים", []), ("תפתח מסך מלא", []), ("תחזור למסך הבית", [])])
def test_looks_at_once_only_when_asked(eyes, text, seen):
    screen.begin(text)
    assert eyes == seen


def test_picture_is_forgotten_after_the_request(eyes, config, monkeypatch):
    during = []
    monkeypatch.setattr(brain, "_think", lambda *_: during.append(screen.current()) or "ok")
    brain.think(config, [{"role": "user", "content": "מה אתה רואה"}])
    assert during == [PICTURE] and screen.current() is None


def test_ai_may_look_and_then_answers(eyes, config, monkeypatch):
    answers = [json.dumps({"code": "c0de", "actions": [{"tool": "look_at_screen", "arguments": {"monitor": "front"}}], "say": "מסתכל"}),
               "יש שם שגיאה."]
    pictures = []
    monkeypatch.setattr(local_cli, "find", lambda p: "x" if p == "claude" else None)
    monkeypatch.setattr(local_cli, "_run", lambda *_: pictures.append(screen.current()) or answers.pop(0))
    assert brain.think(config, [{"role": "user", "content": "למה זה לא עובד לי"}]) == "יש שם שגיאה."
    assert pictures == [None, PICTURE]


def test_claude_gets_the_picture_as_a_message(eyes, tmp_path):
    screen.look_at_screen("front")
    command, text = local_cli._command("claude", "claude", "", "שאלה", tmp_path, tmp_path / "screen.png")
    content = json.loads(text)["message"]["content"]
    assert base64.b64decode(content[0]["source"]["data"]) == b"pixels" and content[1]["text"] == "שאלה"
    assert "stream-json" in command and command[command.index("--tools") + 1] == ""
    assert local_cli._result('{"type":"system"}\n{"type":"result","result":"רואה","is_error":false}\n') == "רואה"


def test_picture_file_does_not_stay(eyes, config, monkeypatch):
    screen.look_at_screen("front")
    found = []

    class Done:
        returncode, stdout, stderr = 0, "ok", ""

    def run(command, cwd, **_):
        found.append((cwd / "screen.png").read_bytes())
        return Done

    monkeypatch.setattr(local_cli.subprocess, "run", run)
    local_cli._run("codex", "codex", "", "שאלה")
    assert found == [b"pixels"]
    assert not list(local_cli.data_dir().rglob("screen.*"))


def test_openai_gets_the_picture_after_the_tool_result(eyes, config, monkeypatch):
    sent = []
    call = {"id": "1", "function": {"name": "look_at_screen", "arguments": '{"monitor": "front"}'}}
    replies = [{"tool_calls": [call]}, {"content": "רואה"}]
    monkeypatch.setattr(openai_compat, "post", lambda _u, headers, json: sent.append(list(json["messages"])) or {
        "choices": [{"message": replies.pop(0)}]})
    assert openai_compat.reply(config, [{"role": "user", "content": "עזור לי"}], registry.load_all()) == "רואה"
    assert sent[1][-2]["role"] == "tool"
    assert sent[1][-1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_actions_after_looking_wait_for_approval(eyes, monkeypatch):
    opened = []
    monkeypatch.setattr(computer, "_open", opened.append)
    screen.look_at_screen("front")
    registry.run("open_website", {"url": "https://example.com"})
    assert opened == [] and "https://example.com" in consent.question()
    assert consent.answer("כן") == "בוצע." and opened == ["https://example.com"]


def test_best_song_result():
    videos = [pointer.Control(name, "", ()) for name in ("Top hits", "Eiffel 65 - Blue (Da Ba Dee)", "Blue")]
    assert pointer._best(videos, "Blue (Da Ba Dee) Eiffel 65").name.startswith("Eiffel")
    assert pointer._best(videos, "משהו אחר") is videos[0]
    videos.insert(0, pointer.Control("Eiffel 65 - Blue (Da Ba Dee) [Ice Pop Mix]", "", ()))
    assert pointer._best(videos, "Blue (Da Ba Dee) Eiffel 65") is videos[2]
    assert pointer._best(videos, "Blue (Da Ba Dee) Eiffel 65 mix") is videos[0]
