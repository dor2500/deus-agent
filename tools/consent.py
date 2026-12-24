"""Spoken approval for actions that are hard to undo.

The code decides what needs approval and what counts as a yes; the AI cannot
grant it. A question is valid only for the user's next words, for a short time.
"""

import re
import time
from typing import Callable

_SECONDS = 60
_YES = {"כן", "כן כן", "מאשר", "מאשרת", "אני מאשר", "אני מאשרת", "כן מאשר", "כן אני מאשר", "אישור",
        "כן בבקשה", "כן תעשה", "כן תעשה את זה", "תעשה את זה", "קדימה", "כן קדימה", "בצע", "כן בצע"}
_NO = {"לא", "לא לא", "בטל", "תבטל", "עזוב", "לא תודה", "ביטול", "לא מאשר", "עצור", "אל תעשה את זה"}

DONE = "בוצע."
BY_HAND = "פעולה כזאת מאשרים רק בכתב: כתוב כן בשורה שבחלון של דאוס."

_pending: tuple[str, Callable[[], dict], float] | None = None
unfinished = False  # Whether the task goes on after the approved action.
_by_hand = False  # A voice in a video could say yes, so commands need a written one.


def ask(question: str, action: Callable[[], dict], by_hand: bool = False) -> dict:
    global _pending, _by_hand, unfinished
    _by_hand, unfinished = by_hand, False
    _pending = (question, action, time.monotonic() + _SECONDS)
    return {"waiting_for_user": "the user is being asked to approve"}


def question() -> str | None:
    if not _pending:
        return None
    return f"{_pending[0]} {BY_HAND if _by_hand else 'אמור כן כדי לאשר.'}"


def answer(text: str, spoken: bool = False) -> str | None:
    """Handle the user's next words. Anything but a plain yes drops the action."""
    global _pending, unfinished
    waiting, _pending = _pending, None
    words = " ".join(re.sub(r"[^\w\s]", " ", text).split()).removesuffix(" דאוס")
    if not waiting or time.monotonic() > waiting[2]:
        return None
    if words in _YES and spoken and _by_hand:
        _pending = waiting
        return BY_HAND
    if words in _YES:
        going_on = unfinished
        failed = "error" in waiting[1]()
        if question():  # The action may need an approval of its own.
            unfinished = going_on
            return question()
        unfinished = going_on and not failed
        return "לא הצלחתי. החלון השתנה בינתיים." if failed else DONE
    unfinished = False
    return "ביטלתי." if words in _NO else None
