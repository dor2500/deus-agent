"""Routines: one phrase that runs several actions the user chose in advance."""

import json
import re

from tools import consent, registry
from tools.registry import tool

MAX_ACTIONS = 8
MAX_COUNT = 30
# Nothing here deletes, sends, types or clicks, because a routine may run with nobody watching.
ALLOWED = ("open_app", "open_website", "open_folder", "close_app", "play_song", "play_in_app", "set_volume",
           "media_control", "control_desktop", "set_reminder")
_NAME = re.compile(r"\bה?ד[אעהי]*ו+[אע]?ס\b")

_memory = None


def bind(memory) -> None:
    global _memory
    _memory = memory


def _clean(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", _NAME.sub(" ", text)).split())


@tool("save_routine", "Save a routine: when the user says exactly phrase, the actions run in order. Replaces a routine "
      "with the same phrase. actions_json is a JSON list such as "
      '[{"tool": "set_volume", "arguments": {"percent": 40}}], using only ' + ", ".join(ALLOWED) + ". question is what "
      "to answer aloud at the end, as the user would ask it, such as 'מה השעה ומה מזג האוויר בתל אביב', or empty.",
      {"phrase": {"type": "string"}, "actions_json": {"type": "string"}, "question": {"type": "string"}}, action=True)
def save_routine(phrase: str, actions_json: str, question: str) -> dict:
    phrase, question = _clean(phrase)[:60], " ".join(question.split())[:300]
    try:
        actions = [{"tool": a["tool"], "arguments": a["arguments"]} for a in json.loads(actions_json or "[]")]
    except (ValueError, KeyError, TypeError):
        return {"error": "actions_json must be a JSON list of objects with tool and arguments"}
    if len(phrase) < 2 or not (actions or question) or len(actions) > MAX_ACTIONS:
        return {"error": f"a phrase and one to {MAX_ACTIONS} actions are needed"}
    known = {t.name: t for t in registry.load_all()}
    for action in actions:
        name, arguments = action["tool"], action["arguments"]
        if name not in ALLOWED:
            return {"error": f"{name} cannot be part of a routine"}
        if not isinstance(arguments, dict) or set(arguments) != set(known[name].schema["properties"]):
            return {"error": f"wrong arguments for {name}", "expected": known[name].schema["properties"]}
    saved = _memory.routines()
    if len(saved) >= MAX_COUNT and all(r["phrase"] != phrase for r in saved):
        return {"error": "there are too many routines"}
    _memory.save_routine(phrase, actions, question)
    return {"saved": phrase}


@tool("list_routines", "The phrases of the user's saved routines.")
def list_routines() -> dict:
    return {"routines": [r["phrase"] for r in _memory.routines()] if _memory else []}


@tool("delete_routine", "Delete a saved routine by its exact phrase.", {"phrase": {"type": "string"}}, action=True)
def delete_routine(phrase: str) -> dict:
    found = find(phrase)
    if not found:
        return {"error": "no such routine", **list_routines()}
    _memory.delete_routine(found["id"])
    return {"done": True}


def find(text: str) -> dict | None:
    """The routine whose phrase is all that was said, with or without the name."""
    said = _clean(text)
    return next((r for r in _memory.routines() if r["phrase"] == said), None) if _memory and said else None


def run(routine: dict) -> tuple[str, str]:
    """Run the actions. Returns what to say, and a question that is still to be answered."""
    from tools import player

    failed = []
    for action in routine["actions"]:
        if action["tool"] == "play_song":  # The user chose YouTube when the routine was made.
            player.turned_back = action["arguments"]["song_and_artist"].strip()[:120]
        text, broken = registry.run(action["tool"], action["arguments"])
        if consent.question():
            return consent.question(), ""
        if broken or "error" in json.loads(text):
            failed.append(action["tool"])
    if failed:
        return "חלק מהשגרה לא הצליח.", routine["question"]
    return "" if routine["question"] else "בוצע.", routine["question"]
