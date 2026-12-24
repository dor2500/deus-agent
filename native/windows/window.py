"""The DEUS window and its single running copy on Windows."""

import ctypes
import hashlib
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

from native.windows import apps

# pywebview's name for the engine that draws the page.
ENGINE = "edgechromium"
SETUP = "DEUS-setup.exe"
MENU = {}  # Windows shows no menu bar.
_ALREADY_EXISTS = 183
_SW_RESTORE = 9
_TOPMOST, _NOT_TOPMOST = -1, -2
_KEEP_PLACE = 0x0001 | 0x0002 | 0x0010  # Same size, same position, no activation.


def claim_single_instance(title: str, _folder: Path):
    """Return a mutex handle, or None after focusing the running instance."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    name = "Local\\DEUS-Agent-Instance"
    if os.environ.get("DEUS_HOME"):
        # A separate data folder is a separate DEUS.
        name += "-" + hashlib.sha256(os.environ["DEUS_HOME"].encode()).hexdigest()[:12]
    handle = kernel.CreateMutexW(None, False, name)
    if ctypes.get_last_error() != _ALREADY_EXISTS:
        return handle
    window = ctypes.windll.user32.FindWindowW(None, title)
    if window:
        ctypes.windll.user32.ShowWindow(window, _SW_RESTORE)
        ctypes.windll.user32.SetForegroundWindow(window)
    return None


def set_on_top(window, enabled: bool) -> None:
    # pywebview changes this from the wrong thread while holding the Python
    # lock, and the window freezes. A direct call releases the lock.
    handle = wintypes.HWND(window.native.Handle.ToInt64())
    ctypes.windll.user32.SetWindowPos(
        handle, wintypes.HWND(_TOPMOST if enabled else _NOT_TOPMOST), 0, 0, 0, 0, _KEEP_PLACE)


def is_own(url: str, address: str) -> bool:
    """Whether an address belongs to DEUS's own page server."""
    return url == address or url.startswith(address + "/")


def stay_on(window, address: str) -> None:
    """Keep the window, which can reach Python, from opening anything but DEUS's own page."""
    def check(_, navigation):
        if not is_own(str(navigation.Uri), address):
            navigation.Cancel = True

    def listen():
        from System import Action

        def work():
            window.native.browser.webview.CoreWebView2.NavigationStarting += check

        window.native.BeginInvoke(Action(work))

    window.events.loaded += listen


def allow_devices(window, address: str, camera, microphone) -> None:
    """Answer the page's requests from DEUS's own settings instead of a browser prompt."""
    settings = {"Camera": camera, "Microphone": microphone}

    def answer(_, request):
        allowed = settings.get(str(request.PermissionKind))
        if allowed:
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as Permission

            request.State = Permission.Allow if is_own(str(request.Uri), address) and allowed() else Permission.Deny
            request.Handled = True

    def listen():
        from System import Action

        def work():
            window.native.browser.webview.CoreWebView2.PermissionRequested += answer

        window.native.BeginInvoke(Action(work))

    window.events.loaded += listen


def is_installed(program: Path) -> bool:
    """Whether the installer put this copy here. A portable file cannot be replaced by it."""
    return program.with_name("unins000.exe").exists()


def start_update(setup: Path, environment: dict, _program: Path) -> None:
    """Start the installer, which waits for DEUS to close and then opens the new copy."""
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen([str(setup), "/SILENT", "/NORESTART", "/UPDATE=1"], env=environment, cwd=setup.parent, **apps.QUIET)
