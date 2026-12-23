import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import Config  # noqa: E402


@pytest.fixture
def config(tmp_path, monkeypatch):
    for name in ("GEMINI", "OPENAI", "ANTHROPIC"):
        monkeypatch.delenv(f"{name}_API_KEY", raising=False)
    return Config(tmp_path / "config.json")
