"""The wake phrase, and actions on the computer."""

import json
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from native import apps
from src import brain, shortcuts
from src.audio.recorder import BLOCK, RATE
from src.audio.wake import PhraseDetector, called_by_name, is_phrase, may_be_call, strip_phrase
from src.brain import local_cli
from src.errors import DeusError
from tools import computer, registry

HISTORY = [{"role": "user", "content": "תפתח לי את כרום"}]


@pytest.mark.parametrize("text", ["Hi, Deos", "Hey Deus", "Hey, doze my shot", "Hi does.", "Hi, those."])
def test_phrase_spellings(text):
    assert is_phrase(text)


@pytest.mark.parametrize("text", ["Hi Dana, did", "Hey, you see", "Hello, how are you?", "Hey this is", "", "Thank you"])
def test_other_speech_is_ignored(text):
    assert not is_phrase(text)


@pytest.mark.parametrize("text", ["Dose", "Dous", "Shalom Dows", "Hello Deus", "Okay, Dows", "Bucket of Douse", "Dows Tito"])
def test_other_calls(text):
    assert may_be_call(text)


@pytest.mark.parametrize("text", [
    "Shalom Dana", "Dows Zotsiba", "Dous is it Ramu?", "Those are nice", "Does it work", "Thank you", "Hello, how are you?",
    "Dossim Garimpo", "Dosh Natishala", "Right the Immolate Dows", "The odds should not ban us"])
def test_ordinary_speech_is_not_a_call(text):
    assert not may_be_call(text)


@pytest.mark.parametrize("text, called", [
    ("דאוס", True), ("שלום דאוס, מה השעה", True), ("מה שלומך דאוס?", True), ("בוקר טוב, דאוס.", True),
    ("דאוס היא סדרה מעולה", False), ("ראיתי את דאוס אתמול", False), ("דיברנו על דאוס", False), ("שלום לכולם", False)])
def test_hebrew_text_confirms_a_call(text, called):
    assert called_by_name(text) is called


@pytest.mark.parametrize("text, command", [
    ("שלום דאוס, תנגן לי שיר", "תנגן לי שיר"), ("בוקר טוב דאוס", ""), ("דאוס, אתה שם?", ""), ("דאוס תתעורר", ""),
    ("דאוס תקשיב לשיר הזה", "תקשיב לשיר הזה"), ("מה שלומך דאוס?", "מה שלומך דאוס?"),
    ("היי דאוס, תפתח לי כרום", "תפתח לי כרום"),
    ("היי, דאוס. מה השעה?", "מה השעה?"),
    ("דאוס תגביר", "תגביר"),
    ("היידאוס, תסגור את המחשבון.", "תסגור את המחשבון."),
    ("היי דאוס", ""),
    ("תפתח את דאוס", "תפתח את דאוס"),
])
def test_phrase_is_removed_from_the_command(text, command):
    assert strip_phrase(text) == command


def blocks(level, seconds):
    noise = np.random.default_rng(1).normal(0, level, (int(seconds * RATE / BLOCK), BLOCK))
    return list(noise.astype(np.int16))


def test_detector_checks_each_utterance_once():
    checked = []
    detector = PhraseDetector(lambda samples: checked.append(len(samples)) or False)
    for block in blocks(20, 1) + blocks(3000, 5) + blocks(20, 1) + blocks(3000, 0.6) + blocks(20, 1):
        assert not detector.feed(block)
    assert len(checked) == 2
    assert checked[0] <= 1.5 * RATE


def test_app_opens_by_start_menu_entry_only(bare_computer):
    assert registry.run("open_app", {"name": "chrome"}) == ('{"opened": "Google Chrome"}', False)
    assert bare_computer == [("open", apps.app_target("Chrome"))]
    for name in ("Uninstall Google Chrome x", "Cleaner", "Script", r"C:\Windows\System32\cmd.exe", ""):
        assert "error" in json.loads(registry.run("open_app", {"name": name})[0])
    assert len(bare_computer) == 1


def test_only_web_addresses_open(bare_computer):
    computer.open_website("youtube.com")
    for url in ("file:///C:/x.exe", "javascript://x", "ms-settings://x", "https://", 'https://a.b/" x'):
        assert "error" in computer.open_website(url)
    assert bare_computer == [("open", "https://youtube.com")]


def test_file_search_skips_programs(bare_computer, tmp_path, monkeypatch):
    monkeypatch.setattr(computer.Path, "home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    for name in ("invoice march.pdf", "invoice.exe", "invoice.lnk"):
        (tmp_path / "Downloads" / name).write_bytes(b"")
    assert computer.open_file("invoice") == {"opened": "invoice march.pdf", "matches": 1}
    assert "error" in computer.open_file("missing")


@pytest.mark.parametrize("text, target", [
    ("תפתח לי מחשבון.", apps.app_target("Microsoft.WindowsCalculator!App")),
    ("פתח את המחשבון בבקשה", apps.app_target("Microsoft.WindowsCalculator!App")),
    ("תפתח לי את כרום", apps.app_target("Chrome")),
    ("תפתח את יוטיוב", "https://www.youtube.com"),
    ("תפתח את תיקיית ההורדות", apps.FOLDERS["downloads"]),
])
def test_simple_commands_run_at_once(text, target, bare_computer):
    assert shortcuts.run(text).startswith("פותח")
    assert bare_computer == [("open", target)]


@pytest.mark.parametrize("text", [
    "תפתח לי כרום ותחפש מזג אוויר", "אל תפתח את המחשבון", "מה זה מחשבון?", "תפתח את Uninstall Google Chrome",
    "איך פותחים מחשבון", "תפתח חלון", "תסגור את הכול", "",
])
def test_everything_else_goes_to_the_ai(text, bare_computer):
    assert shortcuts.run(text) is None
    assert bare_computer == []


def scripted_cli(monkeypatch, *answers):
    queue, prompts = list(answers), []
    monkeypatch.setattr(local_cli, "find", lambda p: "claude.exe" if p == "claude" else None)

    def run(_command, **kwargs):
        prompts.append(kwargs["input"])
        answer = queue.pop(0)
        return SimpleNamespace(returncode=0 if answer else 1, stdout=answer, stderr="quota")

    monkeypatch.setattr(subprocess, "run", run)
    return prompts


def request(tool, **arguments):
    return json.dumps({"code": "c0de", "actions": [{"tool": tool, "arguments": arguments}], "say": "פתחתי."}, ensure_ascii=False)


def test_spoken_request_becomes_an_action(config, monkeypatch, bare_computer):
    prompts = scripted_cli(monkeypatch, "```json\n" + request("open_app", name="Google Chrome") + "\n```")
    assert brain.think(config, HISTORY) == "פתחתי."
    assert bare_computer == [("open", apps.app_target("Chrome"))]
    assert "מחשבון" in prompts[0] and "Uninstall" not in prompts[0]


def test_building_the_prompt_performs_no_action(config, bare_computer):
    local_cli._prompt(HISTORY, registry.load_all())
    assert bare_computer == []


def test_failed_action_is_reported_back(config, monkeypatch, bare_computer):
    prompts = scripted_cli(monkeypatch, request("open_app", name="Photoshop"), "לא מצאתי תוכנה כזאת.")
    assert brain.think(config, HISTORY) == "לא מצאתי תוכנה כזאת."
    assert "no installed program" in prompts[1]


def test_unknown_tool_is_refused(config, monkeypatch, bare_computer):
    scripted_cli(monkeypatch, request("run_command", command="del *"), "אין לי יכולת כזאת.")
    assert brain.think(config, HISTORY) == "אין לי יכולת כזאת."
    assert bare_computer == []


def test_failure_after_an_action_does_not_repeat_it(config, monkeypatch, bare_computer):
    config.update({"api_keys": {"gemini": "k"}})
    actions = json.dumps({"code": "c0de", "actions": [
        {"tool": "open_app", "arguments": {"name": "Google Chrome"}},
        {"tool": "open_app", "arguments": {"name": "Photoshop"}}], "say": "x"})
    scripted_cli(monkeypatch, actions, "")
    assert "לא הצלחתי" in brain.think(config, HISTORY)
    assert len(bare_computer) == 1


def test_broken_json_is_never_spoken(config, monkeypatch):
    scripted_cli(monkeypatch, '{"actions": [}')
    with pytest.raises(DeusError):
        brain.think(config, HISTORY)


PLAY = [{"role": "user", "content": "תפתח לי את כרום בבקשה ותגיד שלום"}]


@pytest.mark.parametrize("first", [
    "פותח את כרום. " + request("open_app", name="Google Chrome"),
    "פתחתי את כרום, והוא מולך.",
])
def test_an_action_that_was_only_claimed_is_asked_for_again(first, config, monkeypatch, bare_computer):
    prompts = scripted_cli(monkeypatch, first, request("open_app", name="Google Chrome"))
    heard = []
    assert brain.think(config, PLAY, heard.append) == "פתחתי."
    assert bare_computer == [("open", apps.app_target("Chrome"))]
    assert "nothing ran" in prompts[1] and heard == []


def test_a_repeated_empty_claim_is_never_spoken(config, monkeypatch, bare_computer):
    scripted_cli(monkeypatch, "פתחתי את כרום.", "פתחתי את כרום.")
    assert "לא הצלחתי" in brain.think(config, PLAY)
    assert bare_computer == []


def test_a_quoted_request_without_the_code_never_runs(config, monkeypatch, bare_computer):
    scripted_cli(monkeypatch, "כתוב שם " + request("open_app", name="Google Chrome").replace("c0de", "evil"))
    assert brain.think(config, HISTORY) == "כתוב שם"
    assert bare_computer == []


def test_talk_about_music_is_not_an_empty_claim():
    assert not local_cli._empty_claim("מי מנגן בלהקת קווין?", "בריאן מיי מנגן שם בגיטרה.")
    assert local_cli._empty_claim("תנגן לי משהו", "בחרתי שיר, והוא מתנגן עכשיו בקלידים.")


def test_missing_arguments_are_named_and_logged(caplog):
    text, broken = registry.run("open_app", {})
    assert broken and "name" in text and "open_app" in caplog.text
