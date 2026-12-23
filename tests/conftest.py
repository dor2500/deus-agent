import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import brain  # noqa: E402
from src.audio import local_whisper  # noqa: E402
from src.brain import local_cli, ollama  # noqa: E402
from src.config import Config  # noqa: E402


@pytest.fixture(autouse=True)
def bare_computer(tmp_path, monkeypatch):
    """No AI tools, speech model or remembered failures, whatever this machine has."""
    monkeypatch.setenv("DEUS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(local_cli, "find", lambda _provider: None)
    monkeypatch.setattr(ollama, "is_installed", lambda: False)
    monkeypatch.setattr(local_whisper, "find", lambda: None)
    monkeypatch.setattr(brain, "_failed_at", {})


@pytest.fixture
def config(tmp_path, monkeypatch):
    for name in ("GEMINI", "OPENAI", "ANTHROPIC"):
        monkeypatch.delenv(f"{name}_API_KEY", raising=False)
    return Config(tmp_path / "config.json")
