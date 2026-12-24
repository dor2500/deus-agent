"""Application error type carrying a user-facing Hebrew message."""

import ipaddress
import re
from urllib.parse import urlsplit

import requests

_KEYS = re.compile(r"\b(?:sk-|AIza|Bearer )[\w.*-]{6,}")


class DeusError(Exception):
    """`str(error)` is safe to show to the user; `detail` goes to the log only."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        # Services sometimes repeat the key they refused.
        self.detail = _KEYS.sub("[key]", detail)


def error_for_status(status: int, detail: str = "") -> DeusError:
    if status in (401, 403):
        text = "הגישה נדחתה. בדוק את מפתח ה-API בהגדרות."
    elif status == 404:
        text = "המודל לא נמצא. בדוק את שם המודל בהגדרות."
    elif status == 429:
        text = "חרגת ממכסת השימוש. נסה שוב בעוד רגע."
    elif status >= 500:
        text = "השירות אינו זמין כרגע. נסה שוב בעוד רגע."
    else:
        text = "הבקשה נדחתה על ידי השירות."
    return DeusError(text, f"HTTP {status}: {detail[:500]}")


def _is_private(url: str) -> bool:
    """Whether what is sent to this address stays encrypted, on this computer or in the home network."""
    parts = urlsplit(url)
    if parts.scheme == "https" or parts.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(parts.hostname or "").is_private
    except ValueError:
        return False


def post(url: str, **kwargs) -> dict:
    """POST and return parsed JSON, translating every failure to DeusError."""
    if kwargs.get("headers") and not _is_private(url):
        raise DeusError("כתובת השרת לא מאובטחת, ולכן המפתח לא נשלח. השתמש בכתובת שמתחילה ב-https.", "plain http")
    kwargs.setdefault("timeout", (8, 90))
    try:
        response = requests.post(url, **kwargs)
    except requests.Timeout as exc:
        raise DeusError("השירות לא הגיב בזמן.", type(exc).__name__) from exc
    except requests.RequestException as exc:
        raise DeusError("אין חיבור לשירות. בדוק את הרשת.", type(exc).__name__) from exc
    if not response.ok:
        # Some services report a bad key as 400 rather than 401.
        if response.status_code == 400 and "api key" in response.text.lower():
            raise error_for_status(401, response.text)
        raise error_for_status(response.status_code, response.text)
    try:
        return response.json()
    except ValueError as exc:
        raise DeusError("התקבלה תשובה לא תקינה מהשירות.", response.text[:200]) from exc
