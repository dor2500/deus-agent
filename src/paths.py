"""Filesystem locations for bundled resources and per-user data."""

import os
import sys
from pathlib import Path

from native import MAC, apps


def resource_root() -> Path:
    """Folder holding ui/ and assets/ (PyInstaller unpack dir when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Folder for config, history and logs.

    A config.json next to the executable switches the app to portable mode.
    """
    override = os.environ.get("DEUS_HOME")
    if override:
        folder = Path(override)
    elif not MAC and getattr(sys, "frozen", False) and (Path(sys.executable).parent / "config.json").exists():
        folder = Path(sys.executable).parent
    else:
        folder = apps.data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    return folder
