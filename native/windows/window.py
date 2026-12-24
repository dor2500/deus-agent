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
_NEW_PLACE = 0x0004 | 0x0010 | 0x0020  # Same layer, no activation, frame redrawn.
_NEAREST = 2  # The monitor that holds most of the window.
_CORNERS = 33  # DWMWA_WINDOW_CORNER_PREFERENCE: 0 lets Windows choose, 1 keeps them square.


class _Monitor(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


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


def fit(room: tuple[int, int, int, int], scale: float, width: int, height: int) -> tuple[int, int, int, int]:
    """The window's place in device pixels: its own size, shrunk to fit the room if needed, in the room's middle."""
    left, top, right, bottom = room
    shrink = min(1, (right - left) / (width * scale), (bottom - top) / (height * scale))
    size = round(width * scale * shrink), round(height * scale * shrink)
    return left + (right - left - size[0]) // 2, top + (bottom - top - size[1]) // 2, *size


def _rooms(handle) -> tuple[tuple, tuple]:
    """The whole monitor under the window, and the part of it the taskbar leaves free, in device pixels."""
    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Monitor))
    info = _Monitor(cbSize=ctypes.sizeof(_Monitor))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(handle, _NEAREST), ctypes.byref(info))
    edges = lambda r: (r.left, r.top, r.right, r.bottom)  # noqa: E731
    return edges(info.rcMonitor), edges(info.rcWork)


def place(window, fullscreen: bool, width: int, height: int, only_if_outside: bool = False) -> None:
    """Fill the whole screen, over the taskbar, or open at the window's size where the taskbar leaves room.

    DEUS is aware of the screen's scaling, so the room is in device pixels, while width and height are
    page pixels, which scaling enlarges. A window with only_if_outside stays where it is if it still fits.
    """
    handle = wintypes.HWND(window.native.Handle.ToInt64())
    user32 = ctypes.windll.user32
    if user32.IsZoomed(handle):
        user32.ShowWindow(handle, _SW_RESTORE)
    screen, work = _rooms(handle)
    if fullscreen:
        left, top, right, bottom = screen
        box = left, top, right - left, bottom - top
    else:
        if only_if_outside:
            now = wintypes.RECT()
            user32.GetWindowRect(handle, ctypes.byref(now))
            if (work[0] <= now.left and work[1] <= now.top and now.right <= work[2] and now.bottom <= work[3]):
                return
        box = fit(work, (user32.GetDpiForWindow(handle) or 96) / 96, width, height)
    # Square corners leave no gaps at the screen's edges.
    corners = ctypes.c_int(1 if fullscreen else 0)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, _CORNERS, ctypes.byref(corners), ctypes.sizeof(corners))
    user32.SetWindowPos(handle, None, *box, _NEW_PLACE)


def on_screen_change(window, callback) -> None:
    """Call back when a screen is added, removed, or changes resolution or scaling."""
    from System import Action

    def work():
        from Microsoft.Win32 import SystemEvents

        SystemEvents.DisplaySettingsChanged += lambda *_: callback()

    # Windows tells a program's window thread about its screens.
    window.native.BeginInvoke(Action(work))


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
