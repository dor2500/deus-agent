"""The real mouse and keyboard.

Controls are found by name through Windows UI Automation. What is on the screen
is only compared here and is never returned to the AI (looking is in screen.py). Anything that may delete,
pay, send or run something waits for the user's spoken approval (see consent.py).
"""

import ctypes
import logging
import random
import re
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from urllib.parse import parse_qs, quote_plus, urlsplit

from tools import computer, consent
from tools.registry import tool

log = logging.getLogger(__name__)

_RISKY = re.compile(
    r"\b(delete|remove|erase|format|uninstall|install|buy|purchase|pay|order|checkout|subscribe now|donate|"
    r"send|submit|publish|post|transfer|confirm|accept|agree|allow|approve|yes|ok|sign out|log out|shut ?down|restart)\b"
    r"|מחק|מחיק|הסר|התקנ|התקן|קני|קנה|רכוש|רכיש|של[םמ]|תשלום|הזמ[ןנ]|תרומ|תרום|שלח|שליח|הגש|פרסם|פרסום|העבר"
    r"|אשר|אישור|מסכי[םמ]|אפשר גישה|^כן$|התנתק|כיבוי|הפעלה מחדש", re.I)

# UI Automation identifiers.
_NAME, _BOX, _TYPE, _VALUE = 30005, 30001, 30003, 30045
_OFFSCREEN, _ENABLED = 30022, 30010
_CLICKABLE = {
    50000, 50002, 50003, 50005, 50007, 50011, 50013, 50019, 50024, 50029, 50031,
}  # Button, check box, combo box, link, list item, menu item, radio button, tab, tree item, data item, split button
_LINK, _DOCUMENT = 50005, 50030
_DESCENDANTS = 4
_LIMIT = 4000
_STYLES = ("רוק ישראלי", "פופ ישראלי", "מזרחית", "שירי ארץ ישראל", "רוק", "פופ", "סול ו-R&B", "ג'אז",
           "אלקטרוני", "היפ הופ", "פולק", "דיסקו", "אינדי", "לטיני")
_PERIODS = ("שנות השישים והשבעים", "שנות השמונים", "שנות התשעים", "שנות האלפיים", "העשור האחרון")
_LOAD_SECONDS = 15
# Versions to avoid unless the user asked for one.
_VERSIONS = re.compile(r"\b(?:re)?mix\b|\bcover\b|karaoke|instrumental|nightcore|slowed|sped up|\b8d\b|reaction|tutorial|קאבר|קריוקי|רמיקס")
_WINDOW_SECONDS = 8

_USER = ctypes.WinDLL("user32")
_USER.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_USER.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
_USER.WindowFromPoint.argtypes = [wintypes.POINT]
_USER.WindowFromPoint.restype = wintypes.HWND
_USER.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_USER.GetAncestor.restype = wintypes.HWND
_USER.GetForegroundWindow.restype = wintypes.HWND

# Windows where typed text can run as a command.
_COMMAND_WINDOWS = {
    "windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "wsl", "ubuntu", "bash",
    "mintty", "putty", "regedit", "alacritty", "wezterm-gui", "powershell_ise",
}
_KEYS = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "printscreen": 0x2C, "plus": 0xBB, "minus": 0xBD,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
_MODIFIERS = ("ctrl", "shift", "alt", "win")
_EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2E, 0x5B, 0x2C}
# Keys that work at once. Everything else waits for approval.
_SAFE_PLAIN = {
    "tab", "esc", "space", "backspace", "up", "down", "left", "right", "home", "end", "pageup",
    "pagedown", "printscreen", "f2", "f3", "f5", "f11",
}
_SAFE_COMBOS = {
    "ctrl+a", "ctrl+c", "ctrl+x", "ctrl+v", "ctrl+z", "ctrl+y", "ctrl+s", "ctrl+f", "ctrl+t", "ctrl+n",
    "ctrl+l", "ctrl+r", "ctrl+b", "ctrl+i", "ctrl+u", "ctrl+w", "ctrl+plus", "ctrl+minus", "ctrl+0", "ctrl+tab",
    "ctrl+shift+tab", "ctrl+shift+t", "ctrl+home", "ctrl+end", "ctrl+left", "ctrl+right", "shift+tab",
    "alt+left", "alt+right", "alt+tab", "win+d", "win+e", "win+left", "win+right", "win+up", "win+down",
    "win+shift+s", "win+tab",
}
_SEARCH_FIELD = re.compile(r"search|address|url|חיפוש|חפש|כתובת", re.I)


@dataclass(frozen=True)
class Control:
    name: str
    link: str
    box: tuple[int, int, int, int]  # left, top, right, bottom in screen pixels


@contextmanager
def _real_pixels():
    """Screen positions in real pixels on every monitor, whatever its scaling."""
    before = _USER.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        yield
    finally:
        if before:
            _USER.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def _automation():
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    api = comtypes.client.GetModule("UIAutomationCore.dll")
    return comtypes.client.CreateObject(api.CUIAutomation, interface=api.IUIAutomation)


def _controls(window: int, links_only: bool = False) -> list[Control]:
    """Visible clickable controls of a window, in the order of its tree."""
    automation = _automation()
    cache = automation.CreateCacheRequest()
    for wanted in (_NAME, _BOX, _TYPE, _VALUE):
        cache.AddProperty(wanted)
    condition = automation.CreateAndCondition(
        automation.CreatePropertyCondition(_OFFSCREEN, False),
        automation.CreatePropertyCondition(_ENABLED, True))
    if links_only:
        condition = automation.CreateAndCondition(
            condition, automation.CreatePropertyCondition(_TYPE, _LINK))
    found = automation.ElementFromHandle(window).FindAllBuildCache(_DESCENDANTS, condition, cache)
    result = []
    for index in range(min(found.Length, _LIMIT)):
        element = found.GetElement(index)
        if element.CachedControlType in _CLICKABLE:
            box = element.CachedBoundingRectangle
            if box.right - box.left > 3 and box.bottom - box.top > 3:
                result.append(Control(
                    (element.CachedName or "").strip(), str(element.GetCachedPropertyValue(_VALUE) or ""),
                    (box.left, box.top, box.right, box.bottom)))
    return result


def _top_window() -> tuple[int, str, str] | None:
    """The topmost ordinary window that does not belong to DEUS."""
    for window in computer._windows():
        cloaked = wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(window[0]), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        box = wintypes.RECT()
        _USER.GetWindowRect(wintypes.HWND(window[0]), ctypes.byref(box))
        if not cloaked.value and not _USER.IsIconic(wintypes.HWND(window[0])) and box.right - box.left > 120:
            return window
    return None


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


def _focus(window: int) -> bool:
    if _USER.IsIconic(wintypes.HWND(window)):
        _USER.ShowWindow(wintypes.HWND(window), 9)
        time.sleep(0.3)
    if _USER.GetForegroundWindow() != window:
        # Windows gives the focus away only to a program that handled the latest
        # input. A lone Alt press and release counts, and opens no menu here.
        _send(0x12, 0, 0)
        _send(0x12, 0, 0x0002)
        _USER.SetForegroundWindow(wintypes.HWND(window))
        time.sleep(0.25)
    return _USER.GetForegroundWindow() == window


def _glide(x: int, y: int) -> bool:
    """Move the mouse visibly. Stops, returning False, if the user moves it too."""
    now = wintypes.POINT()
    _USER.GetCursorPos(ctypes.byref(now))
    start, last = (now.x, now.y), None
    steps = 45
    for step in range(1, steps + 1):
        if last:
            _USER.GetCursorPos(ctypes.byref(now))
            if abs(now.x - last[0]) + abs(now.y - last[1]) > 12:
                return False
        part = step / steps
        part = part * part * (3 - 2 * part)
        _USER.SetCursorPos(round(start[0] + (x - start[0]) * part), round(start[1] + (y - start[1]) * part))
        _USER.GetCursorPos(ctypes.byref(now))
        last = (now.x, now.y)
        time.sleep(0.011)
    time.sleep(0.12)
    return abs(last[0] - x) + abs(last[1] - y) <= 4


def _is_at(control: Control, x: int, y: int) -> bool:
    """Whether the control, or something inside it, is really what lies at a point."""
    automation = _automation()
    element = automation.ElementFromPoint(wintypes.POINT(x, y))
    walker = automation.ControlViewWalker
    for _ in range(8):
        if not element:
            return False
        box = element.CurrentBoundingRectangle
        if (element.CurrentName or "").strip() == control.name and all(
                abs(a - b) <= 6 for a, b in zip(control.box, (box.left, box.top, box.right, box.bottom))):
            return True
        element = walker.GetParentElement(element)
    return False


def _mouse(window: int, control: Control, how: str = "left") -> dict | None:
    """Move to a control and click it. Returns an error, or None on success."""
    x, y = (control.box[0] + control.box[2]) // 2, (control.box[1] + control.box[3]) // 2
    if not _focus(window):
        return {"error": "the window could not be brought to the front"}
    if not _glide(x, y):
        return {"error": "stopped, because the user moved the mouse"}
    if _USER.GetAncestor(_USER.WindowFromPoint(wintypes.POINT(x, y)), 2) != window or not _is_at(control, x, y):
        return {"error": "it moved, or something covers it"}
    down, up = (0x0008, 0x0010) if how == "right" else (0x0002, 0x0004)
    for _ in range({"move": 0, "double": 2}.get(how, 1)):
        _USER.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.04)
        _USER.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.06)
    return None


@tool("click_on", "Use the mouse on a button, link, tab or menu item in the window in front, found by the "
      "words written on it. how: left, right or double click, or move to only point at it. Labels may be in "
      "English, so if the Hebrew words fail, try the usual English label.",
      {"label": {"type": "string"}, "how": {"type": "string", "enum": ["left", "right", "double", "move"]}},
      action=True)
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
        risky = _RISKY.search(label) or (len(control.name) < 40 and _RISKY.search(control.name))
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
def scroll(direction: str, pages: int) -> dict:
    window = _front_window()
    if not window or not _focus(window[0]):
        return {"error": "no window to scroll"}
    with _real_pixels():
        box = wintypes.RECT()
        _USER.GetWindowRect(wintypes.HWND(window[0]), ctypes.byref(box))
        if not _glide((box.left + box.right) // 2, (box.top + box.bottom) // 2):
            return {"error": "stopped, because the user moved the mouse"}
        for _ in range(min(10, max(1, int(pages))) * 6):
            _USER.mouse_event(0x0800, 0, 0, ctypes.c_uint32(120 if direction == "up" else -120).value, 0)
            time.sleep(0.03)
    return {"scrolled": direction}


class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Any(ctypes.Union):
        _fields_ = [("key", _KeyInput), ("size", ctypes.c_byte * 32)]

    _anonymous_ = ("any",)
    _fields_ = [("type", wintypes.DWORD), ("any", _Any)]


def _send(vk: int, scan: int, flags: int) -> None:
    event = _Input(type=1)
    event.key = _KeyInput(vk, scan, flags, 0, 0)
    _USER.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))


def _write(window: int, text: str) -> bool:
    """Type into a window, and stop at once if another one becomes active."""
    units = text.encode("utf-16-le")
    for index in range(0, len(units), 2):
        if _USER.GetForegroundWindow() != window:
            return False
        code = int.from_bytes(units[index : index + 2], "little")
        _send(0, code, 0x0004)
        _send(0, code, 0x0004 | 0x0002)
        time.sleep(0.012)
    return True


def _strike(names: list[str]) -> None:
    codes = [_KEYS[name] for name in names]
    try:
        for code in codes:
            _send(code, 0, code in _EXTENDED)
            time.sleep(0.02)
    finally:
        for code in reversed(codes):
            _send(code, 0, 0x0002 | (code in _EXTENDED))


def _focused_field() -> tuple[bool, str]:
    """Whether the active field hides a password, and its label."""
    element = _automation().GetFocusedElement()
    return bool(element.CurrentIsPassword), element.CurrentName or ""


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
def type_text(text: str) -> dict:
    # A line break could send a message or run a command.
    text = " ".join(text.split())[:2000]
    window = _front_window()
    if not text or not window:
        return {"error": "no text, or no window is open"}
    if window[2].casefold() in _COMMAND_WINDOWS or window[1] in ("Run", "הפעלה"):
        return consent.ask(f"להקליד בחלון פקודות: {text[:120]}?", lambda: _type(window[0], text))
    return _type(window[0], text)


def _press_in(window: int, names: list[str]) -> dict:
    if not _focus(window):
        return {"error": "the window could not be brought to the front"}
    _strike(names)
    return {"pressed": "+".join(names)}


@tool("press_keys", "Press one key or a keyboard shortcut in the window in front, such as enter, esc, ctrl+c, "
      "ctrl+shift+t, alt+tab or f5.", {"keys": {"type": "string"}}, action=True)
def press_keys(keys: str) -> dict:
    names = [name.strip() for name in keys.casefold().split("+") if name.strip()]
    names = [name for name in _MODIFIERS if name in names] + [n for n in names if n not in _MODIFIERS]
    if not names or len(names) > 4 or any(name not in _KEYS for name in names):
        return {"error": "unknown key", "keys": list(_KEYS)}
    combo = "+".join(names)
    window = _front_window()
    if not window:
        return {"error": "no window is open"}
    safe = combo in _SAFE_COMBOS or combo in _SAFE_PLAIN
    if window[2].casefold() in _COMMAND_WINDOWS:
        safe = combo in ("esc", "up", "down", "left", "right")
    elif combo == "enter":
        # Enter searches in a search or address field. Elsewhere it may send or approve.
        safe = _focus(window[0]) and bool(_SEARCH_FIELD.search(_focused_field()[1]))
    if safe:
        return _press_in(window[0], names)
    return consent.ask(f"ללחוץ על {combo.replace('+', ' ')} בחלון הקדמי?", lambda: _press_in(window[0], names))


def open_zen_tab(url: str) -> bool:
    """Open a tab in the main window of the Zen browser, the way a person would.

    Zen shows links from other programs in a small separate window.
    """
    window = next((w[0] for w in computer._windows()
                   if w[2].casefold() == "zen" and "Little Zen" not in w[1]), None)
    if not window or not _focus(window):
        return False
    _strike(["ctrl", "t"])
    for _ in range(10):
        time.sleep(0.15)
        if _USER.GetForegroundWindow() == window and _SEARCH_FIELD.search(_focused_field()[1]):
            if not _write(window, url):
                return False
            _strike(["enter"])
            return True
    return False


def _shows(window: int, song: str) -> bool:
    """Whether a browser window is on the YouTube search for this song."""
    automation = _automation()
    # Zen describes background tabs too. Only the one on screen counts.
    pages = automation.ElementFromHandle(window).FindAll(_DESCENDANTS, automation.CreateAndCondition(
        automation.CreatePropertyCondition(_TYPE, _DOCUMENT),
        automation.CreatePropertyCondition(_OFFSCREEN, False)))
    return any(_is_search(str(pages.GetElement(i).GetCurrentPropertyValue(_VALUE) or ""), song)
               for i in range(pages.Length))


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


@tool("play_song", "Play one song or video: opens YouTube, moves the mouse to the best result and clicks "
      "it. Give the original song name and artist, not a translation. When the user asks for a random song or for your choice, "
      "pick a real, well-known one yourself that fits song_idea, different from songs already played in the conversation.",
      {"song_and_artist": {"type": "string"}}, action=True)
def play_song(song_and_artist: str) -> dict:
    song = song_and_artist.strip()[:120]
    if not song:
        return {"error": "a song name is needed"}
    computer._open("https://www.youtube.com/results?search_query=" + quote_plus(song))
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
