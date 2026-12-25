"""The real mouse and keyboard.

Controls are found by name through the accessibility service of the system (native/*/hands.py). What is on the screen
is only compared here and is never returned to the AI (looking is in screen.py). Anything that may delete,
pay, send or run something waits for the user's spoken approval (see consent.py).
"""

import logging
import random
import re
import time
from functools import wraps
from urllib.parse import parse_qs, quote_plus, urlsplit

from native import hands
from native.control import ENTER_FIELD, Control
from tools import computer, consent
from tools.registry import tool

log = logging.getLogger(__name__)

_RISKY = re.compile(
    r"\b(delete|remove|erase|format|uninstall|install|buy|purchase|pay|order|checkout|subscribe now|donate|"
    r"send|submit|publish|post|transfer|confirm|accept|agree|allow|approve|authori[sz]e|grant|yes|ok|sign out|log out|shut ?down|restart|"
    r"run|run anyway|keep|download|turn off|disable|reset|empty)\b"
    r"|מחק|מחיק|הסר|התקנ|התקן|קני|קנה|רכוש|רכיש|של[םמ]|תשלום|הזמ[ןנ]|תרומ|תרום|שלח|שליח|הגש|פרסם|פרסום|העבר"
    r"|אשר|אישור|מסכי[םמ]|אפשר גישה|^כן$|התנתק|כיבוי|הפעלה מחדש|הפעל בכל זאת|הורד(?!ות)|השבת|איפוס|אפס|רוקן|ריקון", re.I)
# After looking at a screen, these ask first too.
_RISKY_OUTSIDE = re.compile(r"\b(open|continue|sign in|log ?in)\b|פתח|המשך|התחבר|כבה", re.I)
_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

_STYLES = ("רוק ישראלי", "פופ ישראלי", "מזרחית", "שירי ארץ ישראל", "רוק", "פופ", "סול ו-R&B", "ג'אז",
           "אלקטרוני", "היפ הופ", "פולק", "דיסקו", "אינדי", "לטיני")
_PERIODS = ("שנות השישים והשבעים", "שנות השמונים", "שנות התשעים", "שנות האלפיים", "העשור האחרון")
_LOAD_SECONDS = 15
# Versions to avoid unless the user asked for one.
_VERSIONS = re.compile(r"\b(?:re)?mix\b|\bcover\b|karaoke|instrumental|nightcore|slowed|sped up|\b8d\b|reaction|tutorial|קאבר|קריוקי|רמיקס")
_WINDOW_SECONDS = 8

_real_pixels = hands.real_pixels
_controls = hands.controls
_top_window = hands.top_window
_focus = hands.focus
_glide = hands.glide
_mouse = hands.mouse
_write = hands.write
_strike = hands.strike
_focused_field = hands.focused_field


def _outside() -> bool:
    from tools import screen

    return screen.outside()


def _is_risky(name: str) -> bool:
    return bool(_RISKY.search(name) or (_outside() and _RISKY_OUTSIDE.search(name)))


def is_command_window(window: tuple[int, str, str]) -> bool:
    """A window made for commands. Windows hides direction marks in its Hebrew titles."""
    return window[2].casefold() in hands.COMMAND_WINDOWS or _MARKS.sub("", window[1]).strip() in ("Run", "הפעלה")


def runs_commands(window: tuple[int, str, str]) -> bool:
    """Whether text typed in this window may run as a command."""
    return is_command_window(window) or window[2].casefold() in hands.LAUNCHERS


def _needs_hands(function):
    """Explain a missing system permission instead of failing silently."""
    @wraps(function)
    def checked(*args, **kwargs):
        problem = hands.blocked()
        return {"error": problem} if problem else function(*args, **kwargs)
    return checked


def _front_window() -> tuple[int, str, str] | None:
    """The top window. Right after DEUS opened something, wait for it to appear."""
    deadline = computer.opened_at + _WINDOW_SECONDS
    window = _top_window()
    if time.monotonic() < deadline:
        while time.monotonic() < deadline and window and window[:2] == computer.top_before_open:
            time.sleep(0.2)
            window = _top_window()
        time.sleep(0.7)
        computer.opened_at = 0.0
        window = _top_window()
    return window


@tool("click_on", "Use the mouse on a button, link, tab or menu item in the window in front, found by the "
      "words written on it. how: left, right or double click, or move to only point at it. Labels may be in "
      "English, so if the Hebrew words fail, try the usual English label.",
      {"label": {"type": "string"}, "how": {"type": "string", "enum": ["left", "right", "double", "move"]}},
      action=True)
@_needs_hands
def click_on(label: str, how: str = "left") -> dict:
    if len(label.strip()) < 2 or how not in ("left", "right", "double", "move"):
        return {"error": "a label and a valid way to click are needed"}
    window = _front_window()
    if not window:
        return {"error": "no window is open"}

    def find() -> Control | None:
        # Browsers start describing a page only after the first question about it.
        for _ in range(5):
            named = {control.name: control for control in reversed(_controls(window[0])) if control.name}
            match = computer._match(label, list(named))
            if match:
                return named[match]
            time.sleep(0.4)
        return None

    with _real_pixels():
        control = find()
        if not control:
            return {"error": "nothing with that label is visible in the window in front"}
        # Long names are page content, such as a headline, and not a command button.
        risky = _is_risky(label) or ((len(control.name) < 40 or control.button) and _is_risky(control.name))
        if not risky or how in ("right", "move"):
            return _mouse(window[0], control, how) or {"done": label}

    def approved() -> dict:
        with _real_pixels():
            again = find()
            if not again or again.name != control.name:
                return {"error": "it is gone"}
            return _mouse(window[0], again, how) or {"done": label}

    return consent.ask(f'ללחוץ על "{control.name[:60]}"?', approved)


@tool("scroll", "Scroll the window in front. pages is how many screens to move, from 1 to 10.",
      {"direction": {"type": "string", "enum": ["up", "down"]}, "pages": {"type": "integer"}}, action=True)
@_needs_hands
def scroll(direction: str, pages: int) -> dict:
    window = _front_window()
    if not window or not _focus(window[0]):
        return {"error": "no window to scroll"}
    with _real_pixels():
        if not _glide(*hands.middle(window[0])):
            return {"error": "stopped, because the user moved the mouse"}
        for _ in range(min(10, max(1, int(pages))) * 6):
            hands.wheel(direction == "up")
            time.sleep(0.03)
    return {"scrolled": direction}


def _type(window: int, text: str) -> dict:
    if not _focus(window):
        return {"error": "the window could not be brought to the front"}
    if _focused_field()[0]:
        return {"error": "passwords are left to the user"}
    if not _write(window, text):
        return {"error": "stopped, because another window became active"}
    return {"typed": True}


@tool("type_text", "Type text with the keyboard into the field that is active in the window in front. It does "
      "not press Enter. Use click_on first if a field has to be chosen. Never for passwords or card numbers.",
      {"text": {"type": "string"}}, action=True)
@_needs_hands
def type_text(text: str) -> dict:
    # A line break could send a message or run a command.
    text = " ".join(text.split())[:2000]
    window = _front_window()
    if not text or not window:
        return {"error": "no text, or no window is open"}
    if runs_commands(window):
        shown = text if len(text) <= 120 else f"{text[:80]} ... {text[-40:]}"
        return consent.ask(f"להקליד בחלון שיכול להפעיל פקודות: {shown}?", lambda: _type(window[0], text), by_hand=True)
    return _type(window[0], text)


def _press_in(window: int, names: list[str]) -> dict:
    if not _focus(window):
        return {"error": "the window could not be brought to the front"}
    _strike(names)
    return {"pressed": "+".join(names)}


@tool("press_keys", "Press one key or a keyboard shortcut in the window in front, such as "
      + hands.EXAMPLES + ".", {"keys": {"type": "string"}}, action=True)
@_needs_hands
def press_keys(keys: str) -> dict:
    names = [name.strip() for name in keys.casefold().split("+") if name.strip()]
    names = [hands.ALIASES.get(name, name) for name in names]
    names = [name for name in hands.MODIFIERS if name in names] + [n for n in names if n not in hands.MODIFIERS]
    if not names or len(names) > 4 or any(name not in hands.KEYS for name in names):
        return {"error": "unknown key", "keys": list(hands.KEYS)}
    combo = "+".join(names)
    window = _front_window()
    if not window:
        return {"error": "no window is open"}
    safe = combo in hands.SAFE_COMBOS or combo in hands.SAFE_PLAIN
    commands = runs_commands(window)
    if is_command_window(window):
        safe = combo in ("esc", "up", "down", "left", "right")
    elif combo == "enter":
        # Enter searches in a search or address field. Elsewhere it may send or approve.
        safe = not commands and _focus(window[0]) and bool(ENTER_FIELD.search(_focused_field()[1]))
    elif combo in hands.PASTE:
        # What was copied may be a command, or something private on its way to a page.
        safe = not commands and not _outside()
    elif combo == "space":
        # Space presses the active button.
        safe = _focus(window[0]) and not _is_risky(_focused_field()[1])
    if safe:
        return _press_in(window[0], names)
    return consent.ask(f"ללחוץ על {combo.replace('+', ' ')} בחלון הקדמי?", lambda: _press_in(window[0], names),
                       by_hand=commands or combo == "win+r")


def _shows(window: int, song: str) -> bool:
    """Whether a browser window is on the YouTube search for this song."""
    return any(_is_search(address, song) for address in hands.addresses(window))


def _is_search(address: str, song: str) -> bool:
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    return (parts.hostname == "www.youtube.com" and parts.path == "/results"
            and parse_qs(parts.query).get("search_query") == [song])


@tool("song_idea", "A random direction, for use only when the user wants a song without saying which.")
def song_idea() -> dict:
    return {"style": random.choice(_STYLES), "period": random.choice(_PERIODS)}


def _is_video(link: str) -> bool:
    parts = urlsplit(link)
    host = parts.hostname or ""
    return (host == "youtube.com" or host.endswith(".youtube.com")) and parts.path == "/watch"


def _videos(window: int) -> list[Control]:
    return [c for c in _controls(window, links_only=True) if _is_video(c.link) and c.name]


def _best(videos: list[Control], song: str) -> Control:
    """The top result, unless one just below it matches the requested name better."""
    words = re.findall(r"\w{2,}", song.casefold())
    asked = song.casefold()

    def score(video: Control) -> int:
        name = video.name.casefold()
        other_version = {word for word in _VERSIONS.findall(name) if word not in asked}
        return sum(word in name for word in words) - 2 * bool(other_version)

    return max(videos[:8], key=score)


@tool("play_song", "Play one song or video on YouTube in the browser. Only when the user asked for YouTube, or named no "
      "other program or site and no music program is open; for a program such as Spotify or VLC use play_in_app. Give the original song name and artist, not a "
      "translation. When the user asks for a random song or for your choice, pick a real, well-known one yourself "
      "that fits song_idea, different from songs already played in the conversation.",
      {"song_and_artist": {"type": "string"}}, action=True)
def play_song(song_and_artist: str) -> dict:
    song = song_and_artist.strip()[:120]
    if not song:
        return {"error": "a song name is needed"}
    from tools import player

    there = player.elsewhere(song)
    if there:
        return there
    computer._open("https://www.youtube.com/results?search_query=" + quote_plus(song))
    if hands.blocked():
        return {"error": f"the YouTube search is open, but cannot be clicked. {hands.blocked()}"}
    deadline = time.monotonic() + _LOAD_SECONDS
    while time.monotonic() < deadline:
        time.sleep(0.4)
        # The address tells the search from older tabs that play the same song.
        # The browser may open it behind another window.
        window = next((w for w in computer._windows()
                       if "youtube" in w[1].casefold() and _shows(w[0], song)), None)
        if not window or not _focus(window[0]):
            continue
        with _real_pixels():
            if not _videos(window[0]):
                continue
            time.sleep(0.6)  # Results shift while thumbnails load, so look again.
            videos = _videos(window[0])
            error = _mouse(window[0], _best(videos, song)) if videos else None
        if videos and not error:
            return {"clicked_result_for": song}
        if error and "user" in error["error"]:
            return error
    return {"error": "YouTube search is open, but no result could be clicked"}
