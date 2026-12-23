"""DEUS entry point."""

import ctypes
import hashlib
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Lets "python src/main.py" find the src and tools packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview  # noqa: E402

from src.bridge import HEIGHT, WIDTH, Api, EventBus  # noqa: E402
from src.config import Config  # noqa: E402
from src.memory import Memory  # noqa: E402
from src.paths import data_dir, resource_root  # noqa: E402
from src.server import serve  # noqa: E402

TITLE = "DEUS"
_ALREADY_EXISTS = 183
_SW_RESTORE = 9


def _claim_single_instance():
    """Return a mutex handle, or None after focusing the running instance."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    name = "Local\\DEUS-Agent-Instance"
    if os.environ.get("DEUS_HOME"):
        # A separate data folder is a separate DEUS.
        name += "-" + hashlib.sha256(os.environ["DEUS_HOME"].encode()).hexdigest()[:12]
    handle = kernel.CreateMutexW(None, False, name)
    if ctypes.get_last_error() != _ALREADY_EXISTS:
        return handle
    window = ctypes.windll.user32.FindWindowW(None, TITLE)
    if window:
        ctypes.windll.user32.ShowWindow(window, _SW_RESTORE)
        ctypes.windll.user32.SetForegroundWindow(window)
    return None


def main() -> None:
    # Never run a program that happens to sit in the current folder.
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    # The wake phrase starts a reply without a click, so sound must not wait for one.
    # The other switches keep the page working while its window is covered or minimized.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join((
        os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", ""),
        "--autoplay-policy=no-user-gesture-required",
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows",
    )).strip()
    folder = data_dir()
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(folder / "deus.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
        ],
    )
    instance = _claim_single_instance()
    if not instance:
        return

    config = Config(folder / "config.json")
    api = Api(config, Memory(folder / "history.db"), EventBus())
    window = webview.create_window(
        TITLE,
        serve(resource_root()) + "/ui/index.html",
        js_api=api,
        width=WIDTH,
        height=HEIGHT,
        min_size=(960, 540),
        frameless=True,
        easy_drag=False,
        on_top=config["always_on_top"],
        background_color="#03080c",
    )
    webview.start(api._attach, window, gui="edgechromium")


if __name__ == "__main__":
    main()
