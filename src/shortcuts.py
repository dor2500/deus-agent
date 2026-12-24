"""Runs simple spoken commands at once, without waiting for an AI reply.

Only a whole request that matches exactly is handled here. Anything else,
including a request with two parts, goes to the AI.
"""

import json
import re

from native import MAC
from tools import computer, consent, registry, screen

_OPEN = re.compile(r"^(?:בבקשה )?(?:ת?פתחי?|ת?פעילי?|הפעל|הפעילי?|תריץ|הרץ)(?: לי)?(?: בבקשה)?(?: את)? (.+?)(?: בבקשה)?$")
_CLICK = re.compile(r"^(?:בבקשה )?(?:ת?לח(?:ץ|צי)|תקליקי?)(?: לי)?(?: עם העכבר)? על (?:ה?כפתור |ה?קישור )?(.+?)(?: בבקשה)?$")
_SCROLLS = {"תגלול למטה": "down", "גלול למטה": "down", "תגלול למעלה": "up", "גלול למעלה": "up"}
_CLOSE = re.compile(r"^(?:בבקשה )?(?:ת?סגור|סגרי)(?: לי)?(?: בבקשה)?(?: את)? (.+?)(?: בבקשה)?$")

# Spoken Hebrew names to names of installed programs.
_APPS = {
    "כרום": "Google Chrome", "גוגל כרום": "Google Chrome", "אדג'": "Microsoft Edge",
    "פיירפוקס": "Firefox", "וורד": "Word", "אקסל": "Excel", "פאוורפוינט": "PowerPoint",
    "אאוטלוק": "Outlook", "ספוטיפיי": "Spotify", "דיסקורד": "Discord", "סטים": "Steam",
    "טלגרם": "Telegram", "וואטסאפ": "WhatsApp", "ווטסאפ": "WhatsApp",
    "צייר": "Paint", "סייר הקבצים": "File Explorer",
}
if MAC:
    _APPS |= {
        "וורד": "Microsoft Word", "אקסל": "Microsoft Excel", "פאוורפוינט": "Microsoft PowerPoint",
        "אאוטלוק": "Microsoft Outlook", "ספארי": "Safari", "מחשבון": "Calculator", "פתקים": "Notes",
        "לוח שנה": "Calendar", "מפות": "Maps", "הגדרות": "System Settings", "פיינדר": "Finder",
    }
_SITES = {
    "יוטיוב": "https://www.youtube.com", "גוגל": "https://www.google.com",
    "ג'ימייל": "https://mail.google.com", "פייסבוק": "https://www.facebook.com",
    "אינסטגרם": "https://www.instagram.com", "נטפליקס": "https://www.netflix.com",
    "ויקיפדיה": "https://he.wikipedia.org",
}
_FOLDERS = {
    "הורדות": "downloads", "מסמכים": "documents", "תמונות": "pictures", "מוזיקה": "music",
    "סרטונים": "videos", "סל המיחזור": "recycle_bin", "סל מיחזור": "recycle_bin", "המחשב שלי": "this_pc",
}
_PHRASES = {
    ("תגביר", "הגבר", "תגביר את הווליום", "תגביר את עוצמת הקול"): ("up", "הגברתי."),
    ("תנמיך", "הנמך", "תנמיך את הווליום", "תנמיך את עוצמת הקול"): ("down", "הנמכתי."),
    ("תשתיק", "השתק", "תשתיק את המחשב"): ("mute", "בוצע."),
    ("השיר הבא", "תעביר שיר", "תעבור לשיר הבא"): ("next", "עברתי הלאה."),
    ("השיר הקודם", "תחזור לשיר הקודם"): ("previous", "חזרתי אחורה."),
}
_COMMANDS = {phrase: action for phrases, action in _PHRASES.items() for phrase in phrases}


def _clean(text: str) -> str:
    text = re.sub(r"[^\w\s'+#.-]", " ", text.replace("׳", "'").replace("’", "'"))
    return " ".join(text.split()).strip(" .")


def _exact_app(name: str) -> str | None:
    """Start menu name for a spoken name, with or without the Hebrew article."""
    installed = {app.casefold(): app for app in computer.apps()}
    for spoken in (name, name.removeprefix("ה")):
        for candidate in (_APPS.get(spoken, spoken), spoken):
            if candidate.casefold() in installed:
                return installed[candidate.casefold()]
    return None


def _run(tool: str, arguments: dict, said: str) -> str | None:
    text, failed = registry.run(tool, arguments)
    if failed or "error" in json.loads(text):
        return None
    return consent.question() or said


def run(text: str) -> str | None:
    """Carry out a simple command and return what to say, or None if it is not one."""
    screen.forget()  # These are the user's own words.
    text = _clean(text)
    if text in _COMMANDS:
        command, said = _COMMANDS[text]
        return _run("media_control", {"command": command}, said)

    if text in _SCROLLS:
        return _run("scroll", {"direction": _SCROLLS[text], "pages": 1}, "בוצע.")
    clicking = _CLICK.match(text)
    if clicking:
        # If no such words are on the screen, the AI may know the English label.
        return _run("click_on", {"label": clicking[1], "how": "left"}, "לחצתי.")

    opening = _OPEN.match(text)
    if opening:
        name = opening[1]
        app = _exact_app(name)
        if app:
            return _run("open_app", {"name": app}, f"פותח את {name}.")
        if name in _SITES:
            return _run("open_website", {"url": _SITES[name]}, f"פותח את {name}.")
        folder = _FOLDERS.get(name.removeprefix("תיקיית ").removeprefix("ה")) or _FOLDERS.get(name)
        if folder:
            return _run("open_folder", {"folder": folder}, f"פותח את {name}.")
        return None

    closing = _CLOSE.match(text)
    app = _exact_app(closing[1]) if closing else None
    return _run("close_app", {"name": app}, f"סוגר את {closing[1]}.") if app else None
