"""Reminders and timers. They are kept on this computer and spoken by src/clock.py when due."""

import time
from datetime import datetime, timedelta

from tools.registry import tool

MAX_TEXT = 150
MAX_COUNT = 50
_REPEATS = {"once": "", "daily": "daily", "workdays": "workdays", "weekly": "weekly"}
_WORKDAYS = (6, 0, 1, 2, 3)  # Sunday to Thursday.

_memory = None
changed = lambda: None  # noqa: E731  Wakes the clock.


def bind(memory) -> None:
    global _memory
    _memory = memory


def next_time(at: float, repeat: str, now: float) -> float | None:
    """The first repetition after now, at the same time of day. None when it does not repeat."""
    if not repeat:
        return None
    when = datetime.fromtimestamp(at)
    while True:
        # Local days, so a change of the clock does not move the hour.
        when += timedelta(days=7 if repeat == "weekly" else 1)
        if when.timestamp() > now and (repeat != "workdays" or when.weekday() in _WORKDAYS):
            return when.timestamp()


@tool("set_reminder", "Remind the user of something, or set a timer. For a timer or 'in ten minutes' give in_seconds and "
      "an empty at. For a time of day give at as local time, like 2026-03-05T17:00, and in_seconds 0; a time that has "
      "already passed today means tomorrow. text is what to say, in short Hebrew. To run a saved routine at a time, "
      "text is exactly the routine's phrase. workdays are Sunday to Thursday.",
      {"text": {"type": "string"}, "at": {"type": "string"}, "in_seconds": {"type": "integer"},
       "repeat": {"type": "string", "enum": list(_REPEATS)}}, action=True)
def set_reminder(text: str, at: str, in_seconds: int, repeat: str) -> dict:
    text, now = " ".join(text.split())[:MAX_TEXT], time.time()
    if not text or repeat not in _REPEATS:
        return {"error": "a text and a valid repeat are needed"}
    if len(_memory.reminders()) >= MAX_COUNT:
        return {"error": "there are too many reminders; the user can delete some in the settings"}
    if int(in_seconds) > 0:
        due = now + int(in_seconds)
    else:
        try:
            due = datetime.fromisoformat(at).timestamp()
        except (ValueError, OSError, OverflowError):
            return {"error": "at must be a local time such as 2026-03-05T17:00"}
    if due <= now:
        return {"error": "that time has passed", "now": datetime.now().isoformat(timespec="minutes")}
    _memory.add_reminder(text, due, _REPEATS[repeat])
    changed()
    return {"set_for": datetime.fromtimestamp(due).isoformat(timespec="seconds")}


@tool("list_reminders", "The user's waiting reminders and timers.")
def list_reminders() -> dict:
    return {"reminders": [
        {"id": r["id"], "text": r["text"], "at": datetime.fromtimestamp(r["at"]).isoformat(timespec="minutes"),
         "repeat": r["repeat"] or "once"} for r in _memory.reminders()]} if _memory else {"reminders": []}


@tool("cancel_reminder", "Cancel a reminder or a timer by its id from list_reminders.",
      {"id": {"type": "integer"}}, action=True)
def cancel_reminder(id: int) -> dict:
    if all(r["id"] != int(id) for r in _memory.reminders()):
        return {"error": "no such reminder", **list_reminders()}
    _memory.delete_reminder(int(id))
    changed()
    return {"done": True}
