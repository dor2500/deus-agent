"""Updates DEUS from the releases published on GitHub."""

import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from native import window
from src import downloads
from src.errors import DeusError
from src.paths import data_dir, resource_root

log = logging.getLogger(__name__)

PAGE = "https://github.com/dor2500/deus-agent/releases/latest"
_API = "https://api.github.com/repos/dor2500/deus-agent/releases/latest"
_FILES = "https://github.com/dor2500/deus-agent/releases/download/"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str


def current() -> str:
    """The version shown in the window is the single source."""
    page = (resource_root() / "ui" / "index.html").read_text(encoding="utf-8")
    return re.search(r"V(\d+(?:\.\d+)+)<", page)[1]


def _parts(version: str) -> tuple[int, ...]:
    numbers = [int(part) for part in version.split(".")]
    return tuple(numbers + [0] * (4 - len(numbers)))


def find() -> Release | None:
    """The published release, if it is newer than this copy."""
    try:
        response = requests.get(_API, headers={"Accept": "application/vnd.github+json"}, timeout=10)
        response.raise_for_status()
        release = response.json()
        version = re.fullmatch(r"v?([0-9]+(?:\.[0-9]+){1,3})", release["tag_name"])[1]
        if _parts(version) <= _parts(current()):
            return None
        setup = next(asset for asset in release["assets"] if asset["name"] == window.SETUP)
        url, size = setup["browser_download_url"], int(setup["size"])
        sha256 = re.fullmatch(r"sha256:([0-9a-f]{64})", setup["digest"])[1]
    except requests.RequestException as exc:
        raise DeusError("לא הצלחתי לבדוק אם יש עדכון. בדוק את הרשת.", type(exc).__name__) from exc
    except (KeyError, TypeError, ValueError, StopIteration) as exc:
        # A release without its installer is still being published.
        raise DeusError("העדכון עוד לא מוכן להורדה. נסה שוב מאוחר יותר.", repr(exc)) from exc
    if url != f"{_FILES}{release['tag_name']}/{window.SETUP}":
        raise DeusError("העדכון עוד לא מוכן להורדה. נסה שוב מאוחר יותר.", f"unexpected address {url}")
    return Release(version, url, size, sha256)


def is_installed() -> bool:
    """Whether this copy can replace itself."""
    return bool(getattr(sys, "frozen", False)) and window.is_installed(Path(sys.executable))


def _folder() -> Path:
    return data_dir() / "updates"


def clean_up() -> None:
    shutil.rmtree(_folder(), ignore_errors=True)


def download(release: Release, on_percent: Callable[[int], None]) -> Path:
    target = _folder() / f"{release.version}-{window.SETUP}"
    shown = -1

    def report(have: int) -> None:
        nonlocal shown
        percent = min(99, have * 100 // release.size)
        if percent != shown:
            shown = percent
            on_percent(percent)

    try:
        downloads.fetch(release.url, target, release.size, release.sha256, report)
    except (requests.RequestException, OSError) as exc:
        raise DeusError("ההורדה נקטעה. לחץ שוב כדי להמשיך.", repr(exc)) from exc
    return target


def start_installer(setup: Path, sha256: str) -> None:
    """Start what replaces DEUS once it closes, and then opens the new copy."""
    # The file waited on the disk since it was checked.
    if downloads.digest(setup) != sha256:
        raise DeusError("קובץ העדכון השתנה אחרי ההורדה, ולכן לא הופעל.", setup.name)
    # PyInstaller marks its child processes. With the marks, the new DEUS
    # would look for its files in the folder of this one, which is about to go.
    environment = {name: value for name, value in os.environ.items()
                   if not name.upper().startswith(("_PYI", "_MEI"))}
    try:
        window.start_update(setup, environment, Path(sys.executable))
    except OSError as exc:
        raise DeusError("לא הצלחתי להפעיל את ההתקנה.", repr(exc)) from exc
