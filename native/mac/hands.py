"""The mouse, the keyboard and named controls on macOS, through the Accessibility API.

Positions are in points, with the origin at the top left of the main screen, which
is what both the Accessibility API and mouse events use.
"""

import time
from collections import deque
from contextlib import nullcontext

import ApplicationServices as AX
import Quartz

from native.control import Control
from native.mac import apps

_CLICKABLE = {
    "AXButton", "AXCheckBox", "AXComboBox", "AXLink", "AXMenuItem", "AXMenuButton", "AXPopUpButton",
    "AXRadioButton", "AXTab", "AXDisclosureTriangle", "AXCell", "AXRow", "AXMenuBarItem", "AXDockItem",
}
_FIELDS = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"}
_WANTED = [
    "AXRole", "AXTitle", "AXDescription", "AXValue", "AXPosition", "AXSize", "AXEnabled", "AXURL", "AXChildren",
    "AXHelp", "AXPlaceholderValue", "AXSubrole",
]
_LIMIT = 6000
_TREE_SECONDS = 4
_MESSAGE_SECONDS = 1.5

# Programs where typed text can run as a command.
COMMAND_WINDOWS = {
    "terminal", "iterm", "iterm2", "warp", "alacritty", "kitty", "wezterm", "hyper", "ghostty", "tabby",
    "script editor", "python", "idle",
}
# Ordinary programs with a place that runs what is typed.
LAUNCHERS = {"finder", "spotlight", "alfred", "raycast", "visual studio code", "code", "cursor", "windsurf", "xcode"}
PASTE = {"cmd+v"}
# Physical keys of a US keyboard. macOS uses these for shortcuts in Hebrew too.
KEYS = {
    "cmd": 55, "shift": 56, "alt": 58, "ctrl": 59,
    "enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53, "delete": 117,
    "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "left": 123, "right": 124, "down": 125, "up": 126,
    "plus": 24, "minus": 27, ",": 43,
    **dict(zip("asdfhgzxcv", range(10))), **dict(zip("bqweryt", range(11, 18))),
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
    "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
    **dict(zip((f"f{n}" for n in range(1, 13)), (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111))),
}
MODIFIERS = ("cmd", "ctrl", "alt", "shift")
ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl", "return": "enter", "escape": "esc"}
_FLAGS = {
    "cmd": Quartz.kCGEventFlagMaskCommand, "shift": Quartz.kCGEventFlagMaskShift,
    "alt": Quartz.kCGEventFlagMaskAlternate, "ctrl": Quartz.kCGEventFlagMaskControl,
}
# Keys that work at once. Everything else waits for approval.
SAFE_PLAIN = {
    "tab", "esc", "space", "backspace", "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
}
SAFE_COMBOS = {
    "cmd+a", "cmd+c", "cmd+x", "cmd+v", "cmd+z", "cmd+shift+z", "cmd+s", "cmd+f", "cmd+t", "cmd+n", "cmd+l", "cmd+r",
    "cmd+b", "cmd+i", "cmd+u", "cmd+w", "cmd+plus", "cmd+minus", "cmd+0", "ctrl+tab", "ctrl+shift+tab",
    "cmd+shift+t", "cmd+up", "cmd+down", "cmd+left", "cmd+right", "alt+left", "alt+right", "shift+tab", "cmd+tab",
    "cmd+space", "cmd+m", "cmd+h", "cmd+shift+4", "cmd+shift+3",
}
EXAMPLES = "enter, esc, cmd+c, cmd+shift+t, cmd+tab or cmd+space. This is a Mac, so shortcuts use cmd and not ctrl"

real_pixels = nullcontext


def blocked() -> str | None:
    """Ask for the Accessibility permission once it is needed, and say what is missing."""
    if AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True}):
        return None
    return ("macOS did not allow it yet. Tell the user: System Settings, Privacy & Security, Accessibility, "
            "turn on DEUS, and ask again")


# -- Reading the screen --------------------------------------------------------


def _get(element, name: str):
    error, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    return value if error == 0 else None


def _application(process: int):
    element = AX.AXUIElementCreateApplication(process)
    AX.AXUIElementSetMessagingTimeout(element, _MESSAGE_SECONDS)
    return element


def _pair(value, kind) -> tuple[float, float] | None:
    if value is None or isinstance(value, (int, str)):
        return None
    ok, pair = AX.AXValueGetValue(value, kind, None)
    if not ok:
        return None
    return (pair.x, pair.y) if kind == AX.kAXValueCGPointType else (pair.width, pair.height)


def _box(position, size) -> tuple[int, int, int, int] | None:
    start, extent = _pair(position, AX.kAXValueCGPointType), _pair(size, AX.kAXValueCGSizeType)
    if not start or not extent:
        return None
    return (round(start[0]), round(start[1]), round(start[0] + extent[0]), round(start[1] + extent[1]))


def _bounds(info) -> tuple[int, int, int, int]:
    b = info["kCGWindowBounds"]
    return (round(b["X"]), round(b["Y"]), round(b["X"] + b["Width"]), round(b["Y"] + b["Height"]))


def _info(window: int):
    return next((w for w in apps.on_screen() if w["kCGWindowNumber"] == window), None)


def _element(info):
    """The accessibility element of a window. The system links the two only by position."""
    if not info or not AX.AXIsProcessTrusted():
        return None
    wanted = _bounds(info)
    for element in _get(_application(info["kCGWindowOwnerPID"]), "AXWindows") or []:
        box = _box(_get(element, "AXPosition"), _get(element, "AXSize"))
        if box and all(abs(a - b) <= 2 for a, b in zip(box, wanted)):
            return element
    return None


def title_of(info) -> str:
    element = _element(info)
    return str(_get(element, "AXTitle") or "") if element else ""


def _walk(window: int):
    """Everything inside a window, in reading order, as attribute dictionaries."""
    info = _info(window)
    root = _element(info)
    if root is None:
        return
    # Chromium and Electron describe their pages only when asked.
    program = _application(info["kCGWindowOwnerPID"])
    AX.AXUIElementSetAttributeValue(program, "AXManualAccessibility", True)
    AX.AXUIElementSetAttributeValue(program, "AXEnhancedUserInterface", True)
    left, top, right, bottom = _bounds(info)
    queue, deadline, count = deque([root]), time.monotonic() + _TREE_SECONDS, 0
    while queue and count < _LIMIT and time.monotonic() < deadline:
        element = queue.popleft()
        count += 1
        error, values = AX.AXUIElementCopyMultipleAttributeValues(element, _WANTED, 0, None)
        if error or not values:
            continue
        # A missing attribute comes back as an error value and not as None.
        item = {name: None if _is_error(value) else value for name, value in zip(_WANTED, values)}
        box = _box(item["AXPosition"], item["AXSize"])
        if box and (box[2] <= left or box[0] >= right or box[3] <= top or box[1] >= bottom) and box[2] > box[0]:
            continue  # Scrolled out of view, with everything inside it.
        item["box"] = box
        yield item
        queue.extendleft(reversed(item["AXChildren"] or []))


def _is_error(value) -> bool:
    try:
        return AX.AXValueGetType(value) == AX.kAXValueAXErrorType
    except (TypeError, ValueError):
        return False


def _text(item: dict) -> str:
    for name in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp"):
        if isinstance(item[name], str) and item[name].strip():
            return " ".join(item[name].split())
    return ""


def _inner_text(item: dict, depth: int = 4) -> str:
    """The words written inside a control that has no name of its own."""
    words, layer = [], list(item["AXChildren"] or [])
    for _ in range(depth):
        below = []
        for element in layer[:20]:
            own = _get(element, "AXValue") if _get(element, "AXRole") == "AXStaticText" else _get(element, "AXTitle")
            if isinstance(own, str) and own.strip():
                words.append(own.strip())
            else:
                below += _get(element, "AXChildren") or []
        layer = below
        if words or not layer:
            break
    return " ".join(words)[:200]


def controls(window: int, links_only: bool = False) -> list[Control]:
    """Visible clickable controls of a window, in reading order."""
    result = []
    for item in _walk(window):
        role, box = item["AXRole"], item["box"]
        if role not in _CLICKABLE | _FIELDS or (links_only and role != "AXLink") or item["AXEnabled"] is False or not box:
            continue
        if box[2] - box[0] > 3 and box[3] - box[1] > 3:
            name = _text(item) or ("Search" if item["AXSubrole"] == "AXSearchField" else _inner_text(item))
            result.append(Control(name, str(item["AXURL"] or ""), box, role in _FIELDS, role == "AXButton"))
    return result


def addresses(window: int) -> list[str]:
    """Addresses of the pages a browser window is showing."""
    found = []
    for item in _walk(window):
        if item["AXRole"] == "AXWebArea":
            found.append(str(item["AXURL"] or ""))
            break  # Frames inside the page do not matter, and pages are large.
    return found


def top_window() -> tuple[int, str, str] | None:
    """The topmost ordinary window that does not belong to DEUS."""
    for info in apps.on_screen():
        if info["kCGWindowBounds"]["Width"] > 120 and info["kCGWindowBounds"]["Height"] > 60:
            number = int(info["kCGWindowNumber"])
            return next((window for window in apps.windows() if window[0] == number), None)
    return None


def middle(window: int) -> tuple[int, int]:
    left, top, right, bottom = _bounds(_info(window))
    return (left + right) // 2, (top + bottom) // 2


# -- Focus ---------------------------------------------------------------------


def _is_front(window: int) -> bool:
    info = _info(window)
    if not info or not _get(_application(info["kCGWindowOwnerPID"]), "AXFrontmost"):
        return False
    first = next((w for w in apps.on_screen() if w["kCGWindowOwnerPID"] == info["kCGWindowOwnerPID"]), None)
    return bool(first) and first["kCGWindowNumber"] == window


def focus(window: int) -> bool:
    if _is_front(window):
        return True
    info = _info(window)
    element = _element(info)
    if element is None:
        return False
    AX.AXUIElementPerformAction(element, "AXRaise")
    AX.AXUIElementSetAttributeValue(_application(info["kCGWindowOwnerPID"]), "AXFrontmost", True)
    for _ in range(10):
        time.sleep(0.1)
        if _is_front(window):
            return True
    return False


def focused_field() -> tuple[bool, str]:
    """Whether the active field hides a password, and its label."""
    field = _get(AX.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
    if field is None:
        return False, ""
    subrole = _get(field, "AXSubrole")
    names = [_get(field, name) for name in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXRoleDescription")]
    label = " ".join(name for name in names if isinstance(name, str))
    return subrole == "AXSecureTextField", f"search {label}" if subrole == "AXSearchField" else label


# -- Mouse ---------------------------------------------------------------------


def _cursor() -> tuple[float, float]:
    point = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return point.x, point.y


def _post(kind: int, x: float, y: float, button: int = 0, clicks: int = 1) -> None:
    event = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), button)
    Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, clicks)
    # Keys the user happens to hold must not turn this into another click.
    Quartz.CGEventSetFlags(event, 0)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def glide(x: int, y: int) -> bool:
    """Move the mouse visibly. Stops, returning False, if the user moves it too."""
    start, last, steps = _cursor(), None, 45
    for step in range(1, steps + 1):
        now = _cursor()
        if last and abs(now[0] - last[0]) + abs(now[1] - last[1]) > 12:
            return False
        part = step / steps
        part = part * part * (3 - 2 * part)
        last = (start[0] + (x - start[0]) * part, start[1] + (y - start[1]) * part)
        _post(Quartz.kCGEventMouseMoved, *last)
        time.sleep(0.011)
    time.sleep(0.12)
    now = _cursor()
    return abs(now[0] - x) + abs(now[1] - y) <= 4


def _is_at(control: Control, x: int, y: int) -> bool:
    """Whether the control, or something inside it, is really what lies at a point."""
    error, element = AX.AXUIElementCopyElementAtPosition(AX.AXUIElementCreateSystemWide(), x, y, None)
    for _ in range(12):
        if error or element is None:
            return False
        box = _box(_get(element, "AXPosition"), _get(element, "AXSize"))
        if _get(element, "AXRole") in _CLICKABLE | _FIELDS and box and all(
                abs(a - b) <= 6 for a, b in zip(control.box, box)):
            return True
        element = _get(element, "AXParent")
    return False


def mouse(window: int, control: Control, how: str = "left") -> dict | None:
    """Move to a control and click it. Returns an error, or None on success."""
    x, y = (control.box[0] + control.box[2]) // 2, (control.box[1] + control.box[3]) // 2
    if not focus(window):
        return {"error": "the window could not be brought to the front"}
    if not glide(x, y):
        return {"error": "stopped, because the user moved the mouse"}
    if not _is_at(control, x, y):
        return {"error": "it moved, or something covers it"}
    right = how == "right"
    down, up = ((Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp) if right
                else (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp))
    for click in range(1, {"move": 0, "double": 2}.get(how, 1) + 1):
        _post(down, x, y, int(right), click)
        time.sleep(0.04)
        _post(up, x, y, int(right), click)
        time.sleep(0.06)
    return None


def wheel(up: bool) -> None:
    """One notch of the mouse wheel."""
    event = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 1, 4 if up else -4)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


# -- Keyboard ------------------------------------------------------------------


def write(window: int, text: str) -> bool:
    """Type into a window, and stop at once if another one becomes active."""
    for index, character in enumerate(text):
        if index % 8 == 0 and not _is_front(window):
            return False
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventSetFlags(event, 0)
            units = len(character.encode("utf-16-le")) // 2
            Quartz.CGEventKeyboardSetUnicodeString(event, units, character)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.012)
    return True


def strike(names: list[str]) -> None:
    flags = 0
    for name in names:
        flags |= _FLAGS.get(name, 0)
    for down in (True, False):
        for name in names if down else reversed(names):
            event = Quartz.CGEventCreateKeyboardEvent(None, KEYS[name], down)
            Quartz.CGEventSetFlags(event, 0 if name in _FLAGS and not down else flags)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
            time.sleep(0.02)
