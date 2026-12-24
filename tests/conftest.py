import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import brain  # noqa: E402
from src.audio import local_whisper  # noqa: E402
from src.brain import claude_session, local_cli, ollama  # noqa: E402
from src.config import Config  # noqa: E402
from tools import computer, consent, pointer, screen  # noqa: E402

class OneShot:
    """Stands in for a running Claude: each message is one call of subprocess.run, which tests replace."""

    def __init__(self, command, folder, environment):
        self.options = {"cwd": folder, "env": environment}
        self.command = command

    def ask(self, content, _seconds, _on_text=None):
        done = subprocess.run(self.command, input=content[-1]["text"], **self.options)
        if done.returncode or not done.stdout.strip():
            raise claude_session.SessionError(f"{done.stdout} {done.stderr}")
        return done.stdout

    def close(self):
        pass


START_MENU = [
    {"Name": "Google Chrome", "AppID": "Chrome"},
    {"Name": "מחשבון", "AppID": "Microsoft.WindowsCalculator!App"},
    {"Name": "Uninstall Google Chrome", "AppID": "x\\y.exe"},
    {"Name": "Cleaner", "AppID": "C:\\app\\unins000.exe"},
    {"Name": "Script", "AppID": "C:\\app\\run.cmd"},
]


@pytest.fixture(autouse=True)
def bare_computer(tmp_path, monkeypatch):
    """No AI tools, speech model or remembered failures, whatever this machine has."""
    monkeypatch.setenv("DEUS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(local_cli, "find", lambda _provider: None)
    monkeypatch.setattr(claude_session, "take", OneShot)
    monkeypatch.setattr(claude_session, "warm", lambda *_: None)
    monkeypatch.setattr(ollama, "is_installed", lambda: False)
    monkeypatch.setattr(local_whisper, "find", lambda *_: None)
    # No test may ever act on the real computer.
    acts = []
    monkeypatch.setattr(computer, "_open", lambda target: acts.append(("open", target)))
    monkeypatch.setattr(computer, "_media", lambda command: acts.append(("media", command)))
    monkeypatch.setattr(computer, "_set_volume", lambda percent: acts.append(("volume", percent)))
    monkeypatch.setattr(computer, "_windows", lambda: [])
    monkeypatch.setattr(computer, "_closable", lambda: [])
    monkeypatch.setattr(computer, "opened_at", 0.0)
    monkeypatch.setattr(pointer.hands, "blocked", lambda: None)
    monkeypatch.setattr(pointer.hands, "wheel", lambda up: acts.append(("wheel", up)))
    monkeypatch.setattr(pointer, "_focus", lambda _w: False)
    monkeypatch.setattr(screen.eyes, "blocked", lambda: None)
    monkeypatch.setattr(screen, "_without_deus", nullcontext)
    monkeypatch.setattr(pointer, "_top_window", lambda: None)
    monkeypatch.setattr(pointer, "_real_pixels", nullcontext)
    monkeypatch.setattr(consent, "_pending", None)
    monkeypatch.setattr(screen, "_outside", False)
    monkeypatch.setattr(local_cli, "_new_code", lambda: "c0de")
    monkeypatch.setattr(computer, "_read_start_menu", lambda: START_MENU)
    monkeypatch.setattr(computer, "_apps", {})
    monkeypatch.setattr(brain, "_failed_at", {})
    return acts


@pytest.fixture
def config(tmp_path, monkeypatch):
    for name in ("GEMINI", "OPENAI", "ANTHROPIC"):
        monkeypatch.delenv(f"{name}_API_KEY", raising=False)
    return Config(tmp_path / "config.json")
