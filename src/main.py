"""DEUS entry point."""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Lets "python src/main.py" find the native, src and tools packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview  # noqa: E402

from native import window as window_system  # noqa: E402
from src.bridge import HEIGHT, WIDTH, Api, EventBus  # noqa: E402
from src.config import Config  # noqa: E402
from src.memory import Memory  # noqa: E402
from src.paths import data_dir, resource_root  # noqa: E402
from src.server import serve  # noqa: E402

TITLE = "DEUS"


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
        # One photo needs no graphics card, and some drivers end the camera at once on that path.
        "--disable-features=MediaFoundationD3D11VideoCapture,ZeroCopyVideoCapture",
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
    instance = window_system.claim_single_instance(TITLE, folder)
    if not instance:
        return

    config = Config(folder / "config.json")
    api = Api(config, Memory(folder / "history.db"), EventBus())
    address = serve(resource_root())
    webview.settings["ALLOW_FILE_URLS"] = False
    window = webview.create_window(
        TITLE,
        address + "/ui/index.html",
        js_api=api,
        width=WIDTH,
        height=HEIGHT,
        # Small enough for a small screen at high scaling, where the window shrinks to fit.
        min_size=(640, 360),
        frameless=True,
        easy_drag=False,
        on_top=config["always_on_top"],
        background_color="#03080c",
    )
    window_system.stay_on(window, address)
    window_system.allow_devices(window, address, lambda: config["camera"], lambda: config["interrupt"] and not config["muted"])
    webview.start(api._attach, window, gui=window_system.ENGINE, localization=window_system.MENU)


if __name__ == "__main__":
    main()
