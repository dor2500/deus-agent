"""Programs, sites, files and sound. The mouse and keyboard are in pointer.py.

Nothing here runs a command line, deletes, installs or shuts down. Programs are
opened only by their entry in the list of installed programs, never by a path the model supplies.
"""

import logging
import os
import re
import subprocess
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

from native import apps as system
from tools.registry import tool

log = logging.getLogger(__name__)

# Start menu entries that are not programs, or that would remove one.
_SKIP_NAME = re.compile(r"uninst|unins\d|remove|הסר|\bhelp\b|read ?me|documentation|manual|release notes", re.I)
_SKIP_TARGET = re.compile(r"unins|\.(chm|html?|txt|url|pdf|rtf|cmd|bat|ps1|vbs)$|^https?:", re.I)
_REFRESH_SECONDS = 600

_SEARCHED = ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Videos", "Movies")
# Only files that open in a viewer or editor. Never programs, scripts or shortcuts.
_DOCUMENTS = {
    ".pdf", ".txt", ".md", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".csv", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".psd",
    ".mp3", ".wav", ".flac", ".m4a", ".ogg", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".mid", ".midi", ".zip",
}
_SEARCH_SECONDS = 4

_apps: dict[str, str] = {}
_apps_at = 0.0
_apps_lock = threading.Lock()
# When something was last opened, and the window on top just before. Lets the
# mouse and keyboard wait for the new window.
opened_at = 0.0
top_before_open: tuple[int, str] | None = None


_start = system.start
_windows = system.windows
_closable = system.closable
_read_start_menu = system.installed
_media = system.media
_set_volume = system.set_volume


def _open(target: str) -> None:
    global opened_at, top_before_open
    top_before_open = next((window[:2] for window in _windows()), None)
    _start(target)
    opened_at = time.monotonic()


def apps() -> dict[str, str]:
    """Openable programs as {name: identifier}."""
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
    _open(system.app_target(available[match]))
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


@tool("open_folder", "Open one of the user's standard folders in the file manager.",
      {"folder": {"type": "string", "enum": list(system.FOLDERS)}}, action=True)
def open_folder(folder: str) -> dict:
    if folder not in system.FOLDERS:
        return {"error": "unknown folder", "folders": list(system.FOLDERS)}
    _open(system.FOLDERS[folder])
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
    # Whoever sent the file chose its name.
    from tools import screen

    screen.mark_outside()
    return {"opened": newest.name, "matches": len(found)}


@tool("set_volume", "Set the computer's sound volume, from 0 to 100 percent.",
      {"percent": {"type": "integer"}}, action=True)
def set_volume(percent: int) -> dict:
    percent = min(100, max(0, int(percent)))
    _set_volume(percent)
    return {"volume": percent}


@tool("media_control", "Make the sound a little louder (up) or quieter (down), toggle mute, or control "
      "whatever music or video is playing.",
      {"command": {"type": "string", "enum": list(system.MEDIA_KEYS)}}, action=True)
def media_control(command: str) -> dict:
    if command not in system.MEDIA_KEYS:
        return {"error": "unknown command", "commands": list(system.MEDIA_KEYS)}
    _media(command)
    return {"done": command}


@tool("close_app", "Close a program's windows politely, so it can still ask to save. Use its name "
      "from the installed programs list, or its process name such as 'chrome'.",
      {"name": {"type": "string"}}, action=True)
def close_app(name: str) -> dict:
    wanted = name.strip().casefold()
    if len(wanted) < 2:
        return {"error": "a program name is needed"}
    windows = _closable()
    # Titles end with the program name; earlier parts are documents and pages.
    chosen = [w for w in windows if w[2].casefold() in (wanted, wanted.replace(" ", ""))
              or re.split(r" [-–—] ", w[1])[-1].strip(" \u200e\u200f").casefold() == wanted
              or (w[2] and w[2].casefold() in wanted.split())]
    if not chosen:
        return {"error": "no open window matches", "open_programs": sorted({w[2] for w in windows if w[2]})}
    system.close([handle for handle, _, _ in chosen])
    return {"asked_to_close": sorted({w[2] or w[1] for w in chosen}), "windows": len(chosen)}


@tool("control_desktop", "Show the desktop (press again to bring the windows back), or lock the computer.",
      {"command": {"type": "string", "enum": ["show_desktop", "lock"]}}, action=True)
def control_desktop(command: str) -> dict:
    if command == "lock":
        system.lock()
    elif command == "show_desktop":
        system.show_desktop()
    else:
        return {"error": "unknown command"}
    return {"done": command}
