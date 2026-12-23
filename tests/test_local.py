"""Behaviour that depends on what is installed on the computer."""

import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from src import brain
from native import status, voice
from src import downloads
from src.audio import local_voice, local_whisper, models, stt, tts
from src.brain import local_cli, ollama
from src.config import Config
from src.errors import DeusError

HISTORY = [
    {"role": "user", "content": "שלום"},
    {"role": "assistant", "content": "אני כאן."},
    {"role": "user", "content": 'מה השעה? "ציטוט" & %PATH%'},
]


@pytest.fixture
def tools(monkeypatch):
    """Pretend Claude and Codex are installed and record how they are run."""
    replies, runs = {}, []
    # macOS reads these numbers through command-line programs too.
    monkeypatch.setattr(status, "read", lambda: {"memory_total_gb": 16})
    monkeypatch.setattr(local_cli, "find", lambda p: f"{p}.exe" if p in ("claude", "codex") else None)

    def run(command, **kwargs):
        name = command[0].removesuffix(".exe")
        runs.append((name, command, kwargs))
        code, out, err = replies[name]
        return SimpleNamespace(returncode=code, stdout=out, stderr=err)

    monkeypatch.setattr(subprocess, "run", run)
    return replies, runs


def test_automatic_mode_needs_no_key(config, tools):
    replies, runs = tools
    replies["claude"] = (0, " חמש בדיוק.\n", "")
    assert brain.ready(config)
    assert brain.think(config, HISTORY) == "חמש בדיוק."
    _, command, options = runs[0]
    assert command[command.index("--tools") + 1] == ""
    # The conversation goes through stdin, never through the command line.
    assert not any("ציטוט" in part for part in command)
    assert "ציטוט" in options["input"] and "אני כאן." in options["input"]
    assert "get_current_time" in options["input"]


def test_automatic_mode_moves_on_and_remembers(config, tools):
    replies, runs = tools
    replies["claude"] = (1, "", "You've hit your usage limit")
    replies["codex"] = (0, "כעת.", "")
    assert brain.think(config, HISTORY) == "כעת."
    assert brain.think(config, HISTORY) == "כעת."
    assert [name for name, *_ in runs] == ["claude", "codex", "codex"]


def test_all_tools_failing_reports_the_first(config, tools):
    replies, _ = tools
    replies["claude"] = (1, "", "You've hit your usage limit")
    replies["codex"] = (1, "", "please log in")
    with pytest.raises(DeusError, match="מכסת השימוש של Claude"):
        brain.think(config, HISTORY)


def test_chosen_tool_is_not_replaced(config, tools):
    replies, runs = tools
    replies["codex"] = (1, "", "Not logged in")
    config.update({"provider": "codex"})
    with pytest.raises(DeusError, match="Codex לא מחובר"):
        brain.think(config, HISTORY)
    assert len(runs) == 1


def test_long_conversation_fits_a_command_line():
    history = [{"role": "user", "content": "א" * 8000}] * 24
    assert len(local_cli._prompt(history, [])) < 26000


def test_ollama_prefers_a_chat_model():
    models = [{"name": "coder:32b", "size": 9}, {"name": "llama3:latest", "size": 5}, {"name": "gemma2:latest", "size": 5}]
    assert ollama.choose(models, "")["name"] == "gemma2:latest"
    assert ollama.choose(models, "llama3")["name"] == "llama3:latest"
    with pytest.raises(DeusError):
        ollama.choose(models, "missing")


def test_old_config_without_a_key_becomes_automatic(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"provider": "gemini"}), encoding="utf-8")
    assert Config(path)["provider"] == "auto"
    path.write_text(json.dumps({"provider": "gemini", "api_keys": {"gemini": "k"}}), encoding="utf-8")
    assert Config(path)["provider"] == "gemini"


def test_local_speech_is_preferred_over_a_key(config, monkeypatch):
    config.update({"api_keys": {"gemini": "k"}})
    monkeypatch.setattr(local_whisper, "find", lambda: "folder")
    monkeypatch.setattr(local_whisper, "transcribe", lambda _wav: "שלום")
    assert stt.transcribe(config, b"wav") == "שלום"


def test_missing_speech_model_is_reported_before_recording(config):
    with pytest.raises(DeusError, match="להוריד"):
        stt.check(config)


def test_system_voice_takes_over_for_a_while(config, monkeypatch):
    calls = []

    async def broken(*_args):
        calls.append(1)
        raise OSError("offline")

    monkeypatch.setattr(tts, "_online_again_at", 0.0)
    monkeypatch.setattr(tts, "_hedged", broken)
    monkeypatch.setattr(voice, "synthesize", lambda _text, _rate: b"wav")
    assert tts.synthesize(config, "שלום") == b"wav"
    assert tts.synthesize(config, "שלום") == b"wav"
    assert len(calls) == 1


class FakeDownload:
    def __init__(self, data, start):
        self.content, self.status_code = data[start:], 206 if start else 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, _size):
        yield self.content


def test_download_resumes_and_verifies(monkeypatch, tmp_path):
    data = b"0123456789"
    digest = hashlib.sha256(data).hexdigest()
    starts = []

    def get(_url, headers=None, **_):
        starts.append(int((headers or {}).get("Range", "bytes=0-")[6:-1]))
        return FakeDownload(data, starts[-1])

    monkeypatch.setattr(downloads.requests, "get", get)
    target = tmp_path / "new" / "model.bin"
    target.parent.mkdir()
    partial = target.with_name("model.bin.part")
    partial.write_bytes(data[:4])
    downloads.fetch("u", target, len(data), digest, lambda _have: None)
    assert starts == [4] and target.read_bytes() == data
    partial.write_bytes(b"xxxx")
    with pytest.raises(DeusError, match="פגום"):
        downloads.fetch("u", target, len(data), digest, lambda _have: None)
    assert not partial.exists()


def test_only_missing_parts_are_downloaded(monkeypatch):
    fetched, shown = [], []
    monkeypatch.setattr(local_whisper, "find", lambda *_: "folder")

    def fetch(url, target, size, _sha, on_bytes):
        fetched.append(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as file:
            file.truncate(size)
        on_bytes(size)

    monkeypatch.setattr(downloads, "fetch", fetch)
    monkeypatch.setattr(local_voice, "_FILES", (("a.bin", 30, ""), ("b/c.bin", 70, "")))
    models.download(shown.append)
    assert len(fetched) == 2 and shown == [30, 99]
    assert models.missing_mb() == 0 and local_voice.installed()
    models.download(shown.append)
    assert len(fetched) == 2


def test_voices_fall_back_in_order(config, monkeypatch):
    used = []

    async def online(_text, voice, *_):
        used.append(voice)
        return b"online"

    monkeypatch.setattr(tts, "_online_again_at", 0.0)
    monkeypatch.setattr(tts, "_hedged", online)
    monkeypatch.setattr(local_voice, "synthesize", lambda *_: b"local")
    assert tts.synthesize(config, "שלום") == b"online"
    assert used == ["he-IL-AvriNeural"]
    monkeypatch.setattr(local_voice, "installed", lambda: True)
    assert tts.synthesize(config, "שלום") == b"local"
