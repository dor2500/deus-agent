"""Programs, sites, files and sound. The mouse and keyboard are in pointer.py.

Nothing here runs a command line, deletes, installs or shuts down. Programs are
opened only by their Start menu entry, never by a path the model supplies.
"""

import ctypes
import json
import logging
import os
import re
import subprocess
import threading
import time
import winreg
from ctypes import wintypes
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

from tools.registry import tool

log = logging.getLogger(__name__)

# Start menu entries that are not programs, or that would remove one.
_SKIP_NAME = re.compile(r"uninst|unins\d|remove|הסר|\bhelp\b|read ?me|documentation|manual|release notes", re.I)
_SKIP_TARGET = re.compile(r"unins|\.(chm|html?|txt|url|pdf|rtf|cmd|bat|ps1|vbs)$|^https?:", re.I)
_LIST_APPS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"
)
_REFRESH_SECONDS = 600

FOLDERS = {
    "desktop": "shell:Desktop", "downloads": "shell:Downloads", "documents": "shell:Personal",
    "pictures": "shell:My Pictures", "music": "shell:My Music", "videos": "shell:My Video",
    "recycle_bin": "shell:RecycleBinFolder", "this_pc": "shell:MyComputerFolder",
}
_SEARCHED = ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Videos")
# Only files that open in a viewer or editor. Never programs, scripts or shortcuts.
_DOCUMENTS = {
    ".pdf", ".txt", ".md", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".csv", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".psd",
    ".mp3", ".wav", ".flac", ".m4a", ".ogg", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".zip",
}
_SEARCH_SECONDS = 4
_KEYS = {
    "up": 0xAF, "down": 0xAE, "mute": 0xAD,
    "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2,
}
_WM_CLOSE = 0x0010
_BROWSER_CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
_OWN_PROCESS = os.getpid()

_apps: dict[str, str] = {}
_apps_at = 0.0
_apps_lock = threading.Lock()
# When something was last opened, and the window on top just before. Lets the
# mouse and keyboard wait for the new window.
opened_at = 0.0
top_before_open: tuple[int, str] | None = None


def _default_browser() -> Path | None:
    """Program file of the browser that the user chose in Windows."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BROWSER_CHOICE) as key:
            kind = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, kind + r"\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0]
    except OSError:
        return None
    program = re.match(r'"([^"]+\.exe)"|(\S+\.exe)', command, re.I)
    path = Path(program[1] or program[2]) if program else None
    return path if path and path.is_file() else None


def _start(target: str) -> None:
    browser = _default_browser() if target.startswith(("http://", "https://")) else None
    if browser and browser.stem.casefold() == "zen":
        from tools import pointer

        if pointer.open_zen_tab(target):
            return
    os.startfile(target)


def _open(target: str) -> None:
    global opened_at, top_before_open
    top_before_open = next((window[:2] for window in _windows()), None)
    _start(target)
    opened_at = time.monotonic()


def _press(key: int, times: int = 1) -> None:
    for _ in range(times):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def _read_start_menu() -> list[dict]:
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _LIST_APPS],
        capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(done.stdout.decode("utf-8-sig", "replace"))


def apps() -> dict[str, str]:
    """Openable programs as {name: Start menu id}."""
    global _apps, _apps_at
    with _apps_lock:
        if not _apps or time.monotonic() - _apps_at > _REFRESH_SECONDS:
            try:
                _apps = {
                    entry["Name"]: entry["AppID"] for entry in _read_start_menu()
                    if not _SKIP_NAME.search(entry["Name"]) and not _SKIP_TARGET.search(entry["AppID"])
                }
                _apps_at = time.monotonic()
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                log.exception("Could not list the installed programs")
        return _apps


def _match(wanted: str, names: list[str]) -> str | None:
    wanted = wanted.strip().casefold()
    if not wanted:
        return None

    def score(name: str) -> float:
        name = name.casefold()
        if name == wanted:
            return 3
        if wanted in re.split(r"\W+", name) or name.startswith(wanted):
            return 2 - len(name) / 1000
        if wanted in name:
            return 1.5 - len(name) / 1000
        return SequenceMatcher(None, wanted, name).ratio()

    best = max(names, key=score, default=None)
    return best if best is not None and score(best) >= 0.75 else None


@tool("open_app", "Open a program installed on this computer. Use its exact name from the installed "
      "programs list when you have it, for example 'Google Chrome'.",
      {"name": {"type": "string"}}, action=True)
def open_app(name: str) -> dict:
    available = apps()
    match = _match(name, list(available))
    if not match:
        return {"error": f"no installed program matches {name!r}", "installed": sorted(available)}
    _open("shell:AppsFolder\\" + available[match])
    return {"opened": match}


@tool("open_website", "Open a web address in the default browser. To search, use the search address "
      "of Google, YouTube or another site.",
      {"url": {"type": "string"}}, action=True)
def open_website(url: str) -> dict:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or re.search(r"[\s\"<>]", url):
        return {"error": "only http and https addresses can be opened"}
    _open(url)
    return {"opened": url}


@tool("open_folder", "Open one of the user's standard folders in File Explorer.",
      {"folder": {"type": "string", "enum": list(FOLDERS)}}, action=True)
def open_folder(folder: str) -> dict:
    if folder not in FOLDERS:
        return {"error": "unknown folder", "folders": list(FOLDERS)}
    _open(FOLDERS[folder])
    return {"opened": folder}


def _find_files(query: str) -> list[Path]:
    words = query.casefold().split()
    deadline = time.monotonic() + _SEARCH_SECONDS
    found = []
    for place in _SEARCHED:
        for folder, inner, files in os.walk(Path.home() / place):
            inner[:] = [n for n in inner if not n.startswith((".", "$")) and n not in ("node_modules", "venv")]
            for name in files:
                path = Path(folder, name)
                if path.suffix.lower() in _DOCUMENTS and all(w in name.casefold() for w in words):
                    found.append(path)
            if time.monotonic() > deadline:
                return found
    return found


@tool("open_file", "Find a document, picture, song or video by words from its file name in the user's "
      "folders, and open the most recent match.",
      {"name_contains": {"type": "string"}}, action=True)
def open_file(name_contains: str) -> dict:
    if len(name_contains.strip()) < 2:
        return {"error": "a file name is needed"}
    found = _find_files(name_contains)
    if not found:
        return {"error": "no matching file was found"}
    newest = max(found, key=lambda path: path.stat().st_mtime)
    _open(str(newest))
    return {"opened": newest.name, "matches": len(found)}


@tool("set_volume", "Set the computer's sound volume, from 0 to 100 percent.",
      {"percent": {"type": "integer"}}, action=True)
def set_volume(percent: int) -> dict:
    percent = min(100, max(0, int(percent)))
    # Each key press moves the volume by two percent.
    _press(_KEYS["down"], 50)
    _press(_KEYS["up"], round(percent / 2))
    return {"volume": percent}


@tool("media_control", "Make the sound a little louder (up) or quieter (down), toggle mute, or control "
      "whatever music or video is playing.",
      {"command": {"type": "string", "enum": list(_KEYS)}}, action=True)
def media_control(command: str) -> dict:
    if command not in _KEYS:
        return {"error": "unknown command", "commands": list(_KEYS)}
    _press(_KEYS[command], 5 if command in ("up", "down") else 1)
    return {"done": command}


def _windows() -> list[tuple[int, str, str]]:
    """Visible windows as (handle, title, program), without DEUS itself."""
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        title = ctypes.create_unicode_buffer(300)
        if user.IsWindowVisible(handle) and user.GetWindowTextW(handle, title, 300):
            process = wintypes.DWORD()
            user.GetWindowThreadProcessId(handle, ctypes.byref(process))
            path, size = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
            opened = wintypes.HANDLE(kernel.OpenProcess(0x1000, False, process.value))
            if opened:
                kernel.QueryFullProcessImageNameW(opened, 0, path, ctypes.byref(size))
                kernel.CloseHandle(opened)
            if process.value != _OWN_PROCESS and title.value != "Program Manager":
                program = Path(path.value).stem
                # Store apps share one host process, so their title is the name.
                if program == "ApplicationFrameHost":
                    program = title.value
                result.append((handle, title.value, program))
        return True

    user.EnumWindows(visit, 0)
    return result


@tool("close_app", "Close a program's windows politely, so it can still ask to save. Use its name "
      "from the installed programs list, or its process name such as 'chrome'.",
      {"name": {"type": "string"}}, action=True)
def close_app(name: str) -> dict:
    wanted = name.strip().casefold()
    if len(wanted) < 2:
        return {"error": "a program name is needed"}
    windows = _windows()
    # Titles end with the program name; earlier parts are documents and pages.
    chosen = [w for w in windows if w[2].casefold() in (wanted, wanted.replace(" ", ""))
              or re.split(r" [-–—] ", w[1])[-1].strip(" \u200e\u200f").casefold() == wanted
              or (w[2] and w[2].casefold() in wanted.split())]
    if not chosen:
        return {"error": "no open window matches", "open_programs": sorted({w[2] for w in windows if w[2]})}
    for handle, _, _ in chosen:
        ctypes.windll.user32.PostMessageW(wintypes.HWND(handle), _WM_CLOSE, 0, 0)
    return {"asked_to_close": sorted({w[2] or w[1] for w in chosen}), "windows": len(chosen)}


@tool("control_desktop", "Show the desktop (press again to bring the windows back), or lock the computer.",
      {"command": {"type": "string", "enum": ["show_desktop", "lock"]}}, action=True)
def control_desktop(command: str) -> dict:
    if command == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif command == "show_desktop":
        user = ctypes.windll.user32
        user.keybd_event(0x5B, 0, 0, 0)
        user.keybd_event(0x44, 0, 0, 0)
        user.keybd_event(0x44, 0, 2, 0)
        user.keybd_event(0x5B, 0, 2, 0)
    else:
        return {"error": "unknown command"}
    return {"done": command}
