"""Loads, validates and saves config.json. Keys are encrypted at rest."""

import copy
import json
import logging
import os
import threading
from pathlib import Path

from native import secrets

log = logging.getLogger(__name__)

CLI_PROVIDERS = ("claude", "antigravity", "codex")
API_PROVIDERS = ("gemini", "openai", "anthropic")
PROVIDERS = ("auto", *CLI_PROVIDERS, "ollama", *API_PROVIDERS)
STT_PROVIDERS = ("auto", "local", "gemini", "openai")
SYSTEM_VOICE = "windows"
# The first is DEUS's own, built from two of the others (see audio/character.py).
OWN_VOICE = "deus"
LOCAL_VOICES = (OWN_VOICE, "david", "adam", "michael", "noa")
ONLINE_VOICES = ("he-IL-AvriNeural", "he-IL-HilaNeural")
VOICES = (*LOCAL_VOICES, *ONLINE_VOICES, SYSTEM_VOICE)

DEFAULTS = {
    "provider": "auto",
    "stt_provider": "auto",
    # An empty name means the tool's own default model.
    "models": {
        "claude": "sonnet",
        "antigravity": "",
        "codex": "",
        "gemini": "gemini-flash-latest",
        "openai": "gpt-6.2-sol",
        "anthropic": "claude-opus-5-6",
        "ollama": "",
    },
    "stt_models": {"gemini": "gemini-flash-latest", "openai": "gpt-transcribe"},
    "base_urls": {
        "openai": "https://api.openai.com/v1",
        "ollama": "http://localhost:11434/v1",
    },
    # Calendar, mail and home belong to the connections: a private calendar address, and the mail and
    # Tuya passwords. The voice is the user's voiceprint (see audio/speaker.py).
    "api_keys": {"gemini": "", "openai": "", "anthropic": "", "calendar": "", "mail": "", "home": "", "voice": ""},
    "only_me": False,  # Answer only to that voice.
    "mail_address": "",
    "mail_server": "",
    "home_id": "",
    # Named differently from version 1.2, so its saved voice does not hide the new one.
    "speaker": VOICES[0],
    "speech_rate": 0,
    "metallic": False,
    "volume": 0.85,
    "microphone": "",
    "wake_word": True,
    "interrupt": True,
    "camera": False,
    "user_name": "",
    "always_on_top": False,
    "fullscreen": False,
    # Privacy: nothing is written down, the microphone is off, everything is worked out on this computer.
    "private": False,
    "muted": False,
    "local_only": False,
    "phone_link": False,  # Whether the app on the user's phone may connect.
    "keep_days": 0,  # Zero keeps the conversation until it is deleted.
    # The date of the terms the user agreed to.
    "terms": "",
}

_RANGES = {"volume": (0, 1), "speech_rate": (-30, 30)}
KEEP_DAYS = (0, 1, 7, 30)
_CHOICES = {"keep_days": KEEP_DAYS, "provider": PROVIDERS, "stt_provider": STT_PROVIDERS, "speaker": VOICES}


def _merge(base: dict, changes: dict) -> dict:
    """Overlay known keys of the right type on base; ignore everything else."""
    result = copy.deepcopy(base)
    for key, value in changes.items():
        if key not in base:
            continue
        current = base[key]
        if isinstance(current, dict):
            if isinstance(value, dict):
                for name, text in value.items():
                    if name in current and isinstance(text, str):
                        result[key][name] = text.strip()
        elif key in _CHOICES:
            if type(value) is type(current) and value in _CHOICES[key]:
                result[key] = value
        elif isinstance(current, bool):
            if isinstance(value, bool):
                result[key] = value
        elif key in _RANGES:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                low, high = _RANGES[key]
                result[key] = type(current)(min(high, max(low, value)))
        elif isinstance(value, str):
            result[key] = value.strip()
    # An emptied model name or URL falls back to its default.
    for key in ("models", "stt_models", "base_urls"):
        for name, text in result[key].items():
            result[key][name] = text or DEFAULTS[key][name]
    return result


class Config:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data = copy.deepcopy(DEFAULTS)
        if path.exists():
            try:
                stored = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(stored, dict):
                    raise ValueError("config root is not an object")
            except (OSError, ValueError) as exc:
                log.error("config.json is unreadable, using defaults: %s", exc)
                # Keep the broken file so the user's edits are never lost.
                try:
                    path.replace(path.with_name("config.broken.json"))
                except OSError:
                    pass
                return
            keys = stored.get("api_keys")
            has_plain = isinstance(keys, dict) and any(
                isinstance(v, str) and v and not v.startswith(secrets.PREFIX)
                for v in keys.values()
            )
            self._data = _merge(self._data, stored)
            for name, value in self._data["api_keys"].items():
                self._data["api_keys"][name] = secrets.decrypt(value)
            # Version 1.0 always stored a provider, even before a key was entered.
            chosen = self._data["provider"]
            if chosen in API_PROVIDERS and not self.api_key(chosen):
                self._data["provider"] = "auto"
            if has_plain:
                self._save()

    def __getitem__(self, key: str):
        with self._lock:
            return copy.deepcopy(self._data[key])

    def api_key(self, provider: str) -> str:
        return self["api_keys"].get(provider) or os.environ.get(f"{provider.upper()}_API_KEY", "")

    def update(self, changes: dict) -> None:
        with self._lock:
            before = self._data["api_keys"]
            self._data = _merge(self._data, changes)
            for name, value in before.items():
                if value != self._data["api_keys"][name]:
                    secrets.delete(value)
            self._save()

    def reset(self) -> None:
        """Forget every setting, key and password."""
        with self._lock:
            for value in self._data["api_keys"].values():
                secrets.delete(value)
            self._data = copy.deepcopy(DEFAULTS)
            self._save()
        self.path.with_name("config.broken.json").unlink(missing_ok=True)

    def _save(self) -> None:
        stored = copy.deepcopy(self._data)
        stored["api_keys"] = {k: secrets.encrypt(v) for k, v in stored["api_keys"].items()}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def public(self) -> dict:
        """Settings for the UI. Key values never leave Python."""
        with self._lock:
            data = copy.deepcopy(self._data)
        data["has_key"] = {name: bool(self.api_key(name)) for name in data.pop("api_keys")}
        return data
