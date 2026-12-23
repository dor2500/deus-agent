"""Chat providers. Each module exposes reply(config, history, tools) -> str."""

import importlib

from src.config import Config
from src.errors import DeusError
from tools import registry

MAX_TOOL_ROUNDS = 5


def think(config: Config, history: list[dict]) -> str:
    """history is a list of {"role", "content"} that ends with the new user message."""
    if not config.ready():
        raise DeusError("נדרש מפתח API. פתח את ההגדרות והזן מפתח.")
    provider = config["provider"]
    # Imported on demand: the Anthropic SDK alone adds noticeable startup time.
    name = "openai_compat" if provider in ("openai", "ollama") else provider
    module = importlib.import_module(f"src.brain.{name}")
    text = module.reply(config, history, registry.load_all()).strip()
    if not text:
        raise DeusError("לא התקבלה תשובה מהמודל.")
    return text
