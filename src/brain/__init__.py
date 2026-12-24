"""Chat providers, and the automatic choice between them."""

import importlib
import logging
import time
from urllib.parse import urlsplit
from typing import Callable

from src.config import API_PROVIDERS, CLI_PROVIDERS, Config
from src.errors import DeusError
from tools import consent, registry, screen

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 8
RETRY_SECONDS = 600
# An answer about a picture may repeat words from it. It stays for the next questions, while
# sensitive actions ask first, and is then left out.
OUTSIDE_MESSAGES = 6
_LEFT_OUT = "(תיארתי מה שראיתי בתמונה.)"
_failed_at: dict[str, float] = {}


KEEPS_HISTORY = ("antigravity",)
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def stays_here(config: Config) -> bool:
    """Whether Ollama itself runs on this computer."""
    return urlsplit(config["base_urls"]["ollama"]).hostname in _LOCAL_HOSTS


def installed() -> dict[str, bool]:
    from src.brain import local_cli, ollama

    found = {name: bool(local_cli.find(name)) for name in CLI_PROVIDERS}
    return found | {"ollama": ollama.is_installed()}


def candidates(config: Config) -> list[str]:
    """Providers for automatic mode: installed tools first, then saved keys."""
    if config["local_only"]:
        return ["ollama"] if installed()["ollama"] and stays_here(config) else []
    # Antigravity always keeps its own copy of a conversation, so private mode passes over it.
    names = [name for name, found in installed().items() if found and not (config["private"] and name in KEEPS_HISTORY)]
    return names + [name for name in API_PROVIDERS if config.api_key(name)]


def ready(config: Config) -> bool:
    provider = config["provider"]
    if provider == "auto" or config["local_only"] or (config["private"] and provider in KEEPS_HISTORY):
        return bool(candidates(config))
    return bool(config.api_key(provider)) if provider in API_PROVIDERS else installed()[provider]


def warm(config: Config) -> None:
    """Get ready for a question that is on its way. Never fails."""
    from src.brain import local_cli

    if not config["local_only"]:
        local_cli.warm(config)


def _ask(provider: str, config: Config, history: list[dict], on_text: Callable[[str], None] | None) -> str:
    tools = registry.load_all()
    # Imported on demand: the Anthropic SDK alone adds noticeable startup time.
    if provider in CLI_PROVIDERS:
        from src.brain import local_cli
        text = local_cli.reply(config, history, tools, provider, on_text)
    else:
        name = "openai_compat" if provider == "openai" else provider
        text = importlib.import_module(f"src.brain.{name}").reply(config, history, tools)
    if not text.strip():
        raise DeusError("לא התקבלה תשובה מהמודל.")
    # The approval question is asked in fixed words, whatever the AI wrote.
    return consent.question() or text.strip()


def think(config: Config, history: list[dict], on_text: Callable[[str], None] | None = None) -> str:
    """history is a list of {"role", "content"} that ends with the new user message.

    on_text may get the beginning of the answer while the rest is still being written.
    """
    recent = len(history) - 1 - OUTSIDE_MESSAGES
    outside = any(m.get("outside") for m in history[max(recent, 0):])
    history = [{"role": m["role"],
                "content": _LEFT_OUT if m.get("outside") and index < recent else m["content"]}
               for index, m in enumerate(history)]
    screen.begin(history[-1]["content"], outside)
    try:
        return _think(config, history, on_text)
    finally:
        screen.forget()


def _think(config: Config, history: list[dict], on_text: Callable[[str], None] | None) -> str:
    started = False

    def heard(text: str) -> None:
        nonlocal started
        started = True
        on_text(text)

    listener = heard if on_text else None
    if config["local_only"]:
        if not candidates(config):
            raise DeusError("\"הכול במחשב\" פועל, ולכן צריך Ollama שמותקן במחשב הזה. אפשר לכבות את זה במסך הפרטיות.")
        return _ask("ollama", config, history, listener)
    provider = config["provider"]
    if provider != "auto" and not (config["private"] and provider in KEEPS_HISTORY):
        if provider in API_PROVIDERS and not config.api_key(provider):
            raise DeusError("לספק שנבחר נדרש מפתח API. אפשר לבחור \"אוטומטי\" בהגדרות.")
        return _ask(provider, config, history, listener)

    names = candidates(config)
    if not names:
        if config["private"]:
            raise DeusError("Antigravity שומר לעצמו את השיחות, ולכן הוא לא עונה במצב פרטי. בחר בינה אחרת או כבה את המצב הפרטי.")
        raise DeusError("לא נמצאה בינה במחשב. התקן Claude Code, Antigravity, Codex או Ollama.")
    # A tool that just failed goes last, so its error does not delay every turn.
    now = time.monotonic()
    names.sort(key=lambda name: now - _failed_at.get(name, -RETRY_SECONDS) < RETRY_SECONDS)
    first_error = None
    for name in names:
        try:
            text = _ask(name, config, history, listener)
        except DeusError as exc:
            if started:  # Another provider would start the answer again.
                raise
            # The detail may quote the conversation.
            log.warning("%s could not answer: %s", name, "private mode" if config["private"] else exc.detail or exc)
            _failed_at[name] = time.monotonic()
            first_error = first_error or exc
            continue
        _failed_at.pop(name, None)
        log.info("Answered by %s", name)
        return text
    raise first_error
