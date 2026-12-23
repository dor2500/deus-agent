"""Takes a picture of the screen on macOS."""

import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import AppKit
import Quartz
from PyObjCTools import AppHelper

from native.mac import hands

_LONG_SIDE = 1920  # Small text stays readable, and services accept the size.
_MAX_BYTES = 3_500_000


def blocked() -> str | None:
    """Without the permission, macOS returns the wallpaper alone and reports no error."""
    if Quartz.CGPreflightScreenCaptureAccess() or Quartz.CGRequestScreenCaptureAccess():
        return None
    return ("macOS did not allow it yet. Tell the user: System Settings, Privacy & Security, Screen Recording, "
            "turn on DEUS, reopen DEUS and ask again")


@contextmanager
def without_deus():
    """Hide the DEUS window for a moment, so the picture shows what is behind it."""
    def show(alpha: float) -> None:
        for window in AppKit.NSApplication.sharedApplication().windows():
            window.setAlphaValue_(alpha)

    AppHelper.callAfter(show, 0.0)
    time.sleep(0.15)
    try:
        yield
    finally:
        AppHelper.callAfter(show, 1.0)


def monitors(window: int | None) -> tuple[tuple, list[tuple]]:
    """Return the monitor of a window (or the main one), and the rest, as boxes."""
    _, screens, count = Quartz.CGGetActiveDisplayList(16, None, None)
    boxes = []
    for screen in screens[:count]:
        b = Quartz.CGDisplayBounds(screen)
        boxes.append((round(b.origin.x), round(b.origin.y), round(b.size.width), round(b.size.height)))
    front = boxes[0]
    if window is not None and hands._info(window):
        x, y = hands.middle(window)
        front = next((b for b in boxes if b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]), front)
    return front, [box for box in boxes if box != front]


def capture(box: tuple[int, int, int, int]) -> tuple[bytes, str]:
    with tempfile.TemporaryDirectory() as folder:
        picture, small = Path(folder) / "screen.png", Path(folder) / "screen.jpg"
        area = ",".join(str(side) for side in box)
        _run("/usr/sbin/screencapture", "-x", "-t", "png", f"-R{area}", str(picture))
        if not picture.exists():
            raise OSError("the screen cannot be captured now")
        _run("/usr/bin/sips", "--resampleHeightWidthMax", str(_LONG_SIDE), str(picture))
        if picture.stat().st_size <= _MAX_BYTES:
            return picture.read_bytes(), "image/png"
        _run("/usr/bin/sips", "-s", "format", "jpeg", str(picture), "--out", str(small))
        return small.read_bytes(), "image/jpeg"


def _run(*command: str) -> None:
    done = subprocess.run(command, capture_output=True, timeout=15, text=True)
    if done.returncode:
        raise OSError(f"{Path(command[0]).name}: {done.stderr.strip()}")
