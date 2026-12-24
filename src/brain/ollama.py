"""Local models through Ollama's OpenAI-compatible endpoint."""

import shutil

import requests

from native import apps
from src.brain import openai_compat
from src.config import Config
from src.errors import DeusError
from tools import screen


def is_installed() -> bool:
    return bool(shutil.which("ollama")) or apps.has_ollama()


def _models(config: Config) -> list[dict]:
    root = config["base_urls"]["ollama"].rstrip("/").removesuffix("/v1")
    try:
        response = requests.get(root + "/api/tags", timeout=3)
        response.raise_for_status()
        models = response.json()["models"]
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise DeusError("Ollama לא פועל. הפעל אותו ונסה שוב.", f"ollama: {exc!r}") from exc
    if config["local_only"]:
        # Ollama lists models that run on its own servers next to the ones on this computer.
        models = [m for m in models if not m.get("remote_host") and not m["name"].endswith(("cloud", ":cloud"))]
    return [m for m in models if "completion" in m.get("capabilities", ["completion"])]


def choose(models: list[dict], wanted: str) -> dict:
    """Use the configured model, else the best installed match for Hebrew chat."""
    for model in models:
        if wanted and model["name"] in (wanted, f"{wanted}:latest"):
            return model
    if wanted or not models:
        raise DeusError("המודל לא מותקן ב-Ollama. בדוק את שם המודל בהגדרות.", f"ollama: {wanted}")

    def rank(model: dict) -> tuple:
        name = model["name"].lower()
        return ("cod" in name, "gemma" not in name, -model.get("size", 0))

    return min(models, key=rank)


def reply(config: Config, history: list[dict], tools: list) -> str:
    model = choose(_models(config), config["models"]["ollama"])
    usable = tools if "tools" in model.get("capabilities", ["tools"]) else []
    if "vision" not in model.get("capabilities", ["vision"]):
        if screen.current():
            raise DeusError("המודל שב-Ollama לא יודע לראות תמונות. בחר מודל אחר בהגדרות.", "ollama: no vision")
        usable = [t for t in usable if t.name not in ("look_at_screen", "look_through_camera")]
    return openai_compat.reply(config, history, usable, "ollama", model["name"])
