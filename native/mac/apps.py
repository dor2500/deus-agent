"""Programs, windows, sound and the desktop on macOS."""

import ctypes
import os
import subprocess
from pathlib import Path

import AppKit
import Quartz
from Foundation import NSURL, NSFileManager

FOLDERS = {
    "desktop": "~/Desktop", "downloads": "~/Downloads", "documents": "~/Documents", "pictures": "~/Pictures",
    "music": "~/Music", "videos": "~/Movies", "recycle_bin": "~/.Trash", "this_pc": "/",
}
# Volume needs no key. The numbers are the media keys of a Mac keyboard.
MEDIA_KEYS = {"up": None, "down": None, "mute": None, "play_pause": 16, "next": 17, "previous": 18}
OWN_PROCESS = os.getpid()
QUIET = {}
AI_FOLDERS = (
    "~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin", "~/.bun/bin",
    "~/.volta/bin",
)
_APP_FOLDERS = ("/Applications", "/System/Applications", "~/Applications")


def data_folder() -> Path:
    return Path.home() / "Library" / "Application Support" / "DEUS"


def has_ollama() -> bool:
    return Path("/Applications/Ollama.app").exists()


def start(target: str) -> None:
    # "--" and the full path keep a file name from being read as an option.
    subprocess.run(["/usr/bin/open", "--", os.path.expanduser(target)], check=True, timeout=20, capture_output=True)


def installed() -> list[dict]:
    """Programs under both the name shown in Finder and the English file name."""
    manager, found = NSFileManager.defaultManager(), {}
    for place in _APP_FOLDERS:
        folder = Path(place).expanduser()
        for path in sorted([*folder.glob("*.app"), *folder.glob("*/*.app")]):
            shown = str(manager.displayNameAtPath_(str(path))).removesuffix(".app")
            for name in (path.stem, shown):
                found.setdefault(name, str(path))
    found.setdefault("Finder", "/System/Library/CoreServices/Finder.app")
    return [{"Name": name, "AppID": path} for name, path in found.items()]


def app_target(identifier: str) -> str:
    return identifier


def _script(text: str) -> str:
    done = subprocess.run(["/usr/bin/osascript", "-e", text], capture_output=True, timeout=10, text=True)
    if done.returncode:
        raise OSError(done.stderr.strip())
    return done.stdout.strip()


def set_volume(percent: int) -> None:
    _script(f"set volume output volume {int(percent)} without output muted")


def media(command: str) -> None:
    if command in ("up", "down"):
        now = _script("output volume of (get volume settings)")
        # Some outputs, such as HDMI, have no volume of their own.
        if now.isdigit():
            set_volume(min(100, max(0, int(now) + (10 if command == "up" else -10))))
        return
    if command == "mute":
        muted = _script("output muted of (get volume settings)") == "true"
        _script(f"set volume {'without' if muted else 'with'} output muted")
        return
    for state in (0xA, 0xB):  # Key down, key up.
        event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            AppKit.NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8,
            (MEDIA_KEYS[command] << 16) | (state << 8), -1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())


def program_of(process: int) -> str:
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
    url = app.bundleURL() if app else None
    return Path(str(url.path())).stem if url else ""


def on_screen() -> list[dict]:
    """Ordinary windows on the screen, from front to back."""
    listed = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
    return [w for w in listed or [] if w.get("kCGWindowLayer") == 0 and w["kCGWindowOwnerPID"] != OWN_PROCESS]


def windows() -> list[tuple[int, str, str]]:
    """Visible windows as (handle, title, program), without DEUS itself."""
    from native.mac import hands

    result = []
    for window in on_screen():
        title = window.get("kCGWindowName") or hands.title_of(window) or window.get("kCGWindowOwnerName") or ""
        program = program_of(window["kCGWindowOwnerPID"]) or window.get("kCGWindowOwnerName") or ""
        result.append((int(window["kCGWindowNumber"]), str(title), program))
    return result


def closable() -> list[tuple[int, str, str]]:
    """Running programs. On a Mac a program is quit, since closing its windows leaves it open."""
    return [
        (app.processIdentifier(), str(app.localizedName() or ""), program_of(app.processIdentifier()))
        for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
        if app.activationPolicy() == AppKit.NSApplicationActivationPolicyRegular
        and app.processIdentifier() != OWN_PROCESS and app.bundleIdentifier() != "com.apple.finder"
    ]


def close(handles: list[int]) -> None:
    """Quit politely, so every program can still ask to save."""
    for process in handles:
        app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
        if app:
            app.terminate()


def lock() -> None:
    # The function behind "Lock Screen" in the Apple menu.
    login = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login")
    login.SACLockScreenImmediate()


def show_desktop() -> None:
    subprocess.run(
        ["/System/Applications/Mission Control.app/Contents/MacOS/Mission Control", "1"],
        timeout=10, capture_output=True, check=True)


def open_with(name: str, path: Path) -> bool:
    """Open a file with a program that accepts it. False if this one does not."""
    file = NSURL.fileURLWithPath_(str(path))
    for app in AppKit.NSWorkspace.sharedWorkspace().URLsForApplicationsToOpenURL_(file) or []:
        if Path(str(app.path())).stem.casefold() == name.casefold():
            subprocess.run(["/usr/bin/open", "-a", str(app.path()), "--", str(path)],
                           check=True, timeout=20, capture_output=True)
            return True
    return False
