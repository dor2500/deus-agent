"""The DEUS window and its single running copy on macOS."""

import fcntl
import os
import subprocess
from pathlib import Path

import AppKit
import objc

# pywebview chooses the engine of macOS by itself.
ENGINE = None
SETUP = "DEUS-mac.dmg"
# The menu bar, which pywebview builds in English.
MENU = {
    "global.quitConfirmation": "לצאת מדאוס?", "global.ok": "אישור", "global.quit": "יציאה", "global.cancel": "ביטול",
    "global.saveFile": "שמירת קובץ", "cocoa.menu.about": "אודות", "cocoa.menu.services": "שירותים",
    "cocoa.menu.view": "תצוגה", "cocoa.menu.edit": "עריכה", "cocoa.menu.hide": "הסתרת",
    "cocoa.menu.hideOthers": "הסתרת האחרים", "cocoa.menu.showAll": "הצגת הכול", "cocoa.menu.quit": "יציאה מ-",
    "cocoa.menu.fullscreen": "מסך מלא", "cocoa.menu.cut": "גזירה", "cocoa.menu.copy": "העתקה",
    "cocoa.menu.paste": "הדבקה", "cocoa.menu.selectAll": "בחירת הכול",
}
_BUNDLE = "io.github.dor2500.deus"

# Waits for DEUS to close, copies the new app next to the old one, and swaps them
# only when the copy is complete. The old app comes back if anything fails.
_REPLACE = """\
image=$1; app=$2; process=$3
mount=$(mktemp -d)
for _ in $(seq 100); do kill -0 "$process" 2>/dev/null || break; sleep 0.2; done
if hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$mount" "$image"; then
  rm -rf "$app.new" "$app.old"
  if ditto "$mount/DEUS.app" "$app.new" && codesign --verify --deep "$app.new"; then
    mv "$app" "$app.old" && { mv "$app.new" "$app" || mv "$app.old" "$app"; }
  fi
  rm -rf "$app.new" "$app.old"
  hdiutil detach "$mount"
fi
open "$app"
"""


def claim_single_instance(_title: str, folder: Path):
    """Return an open lock file, or None after focusing the running instance."""
    lock = open(folder / "deus.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock
    except OSError:
        lock.close()
    for app in AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(_BUNDLE):
        if app.processIdentifier() != os.getpid():
            app.activateWithOptions_(AppKit.NSApplicationActivateAllWindows)
    return None


def set_on_top(window, enabled: bool) -> None:
    window.on_top = enabled


def stay_on(_window, _address: str) -> None:
    """Nothing to add here: the page itself refuses dropped files and links (ui/js/app.js)."""


def allow_devices(_window, address: str, allowed, _microphone) -> None:
    """Answer the page's camera request from DEUS's own setting. macOS itself still asks once."""
    # The page view looks for this method once, when it is created.
    from webview.platforms.cocoa import BrowserView

    def answer(_self, _view, origin, _frame, kind, decide):
        own = f"{origin.protocol()}://{origin.host()}:{origin.port()}" == address
        # Kind 0 is the camera alone. Decision 1 grants, 2 denies.
        decide(1 if own and kind == 0 and allowed() else 2)

    objc.classAddMethods(BrowserView.BrowserDelegate, [objc.selector(
        answer,
        selector=b"webView:requestMediaCapturePermissionForOrigin:initiatedByFrame:type:decisionHandler:",
        signature=b"v@:@@@q@?")])


def _bundle(program: Path) -> Path | None:
    # DEUS.app/Contents/MacOS/DEUS
    app = program.parent.parent.parent
    return app if app.suffix == ".app" else None


def is_installed(program: Path) -> bool:
    """Whether the app can be replaced. macOS runs one that was never moved to Applications from a read-only copy."""
    app = _bundle(program)
    return bool(app) and "/AppTranslocation/" not in str(app) and os.access(app.parent, os.W_OK)


def start_update(setup: Path, environment: dict, program: Path) -> None:
    """Start what waits for DEUS to close, replaces the app and opens it again."""
    with open(setup.with_suffix(".log"), "wb") as log:
        subprocess.Popen(
            ["/bin/bash", "-c", _REPLACE, "deus-update", str(setup), str(_bundle(program)), str(os.getpid())],
            env=environment, cwd="/", stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


_full = set()


def place(window, fullscreen: bool, width: int, height: int, only_if_outside: bool = False) -> None:
    """Enter or leave macOS's own full screen, or open at the window's size."""
    if fullscreen != (id(window) in _full):
        # Leaving it, macOS puts the window back where it was.
        window.toggle_fullscreen()
        _full.symmetric_difference_update({id(window)})
    elif not fullscreen and not only_if_outside:
        window.resize(width, height)


def on_screen_change(_window, _callback) -> None:
    """macOS keeps a full-screen window on its screen by itself."""
