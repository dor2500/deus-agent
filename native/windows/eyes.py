"""Takes a picture of the screen on Windows."""

import ctypes
import tempfile
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from native.windows.apps import OWN_PROCESS

_LONG_SIDE = 1920  # Small text stays readable, and services accept the size.
_MAX_BYTES = 3_500_000
_PNG = "{557CF406-1A04-11D3-9A73-0000F81EF32E}"
_JPEG = "{557CF401-1A04-11D3-9A73-0000F81EF32E}"
_HIDDEN_FROM_CAPTURE = 0x11



def blocked() -> str | None:
    """Why the screen cannot be captured. Windows needs no permission."""
    return None


@contextmanager
def without_deus():
    """Leave the DEUS window out, so the picture shows what is behind it."""
    user = ctypes.windll.user32
    own = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        process = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(process))
        if process.value == OWN_PROCESS and user.IsWindowVisible(wintypes.HWND(handle)):
            own.append(handle)
        return True

    user.EnumWindows(visit, 0)
    hidden = [h for h in own if user.SetWindowDisplayAffinity(wintypes.HWND(h), _HIDDEN_FROM_CAPTURE)]
    if hidden:
        time.sleep(0.1)  # Takes effect with the next frames.
    try:
        yield
    finally:
        for handle in hidden:
            user.SetWindowDisplayAffinity(wintypes.HWND(handle), 0)


def monitors(window: int | None) -> tuple[tuple, list[tuple]]:
    """Return the monitor of a window (or the main one), and the rest, as boxes."""
    user = ctypes.WinDLL("user32")
    user.MonitorFromWindow.restype = wintypes.HMONITOR
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    boxes = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def visit(handle, _dc, box, _):
        b = box.contents
        boxes[handle] = (b.left, b.top, b.right - b.left, b.bottom - b.top)
        return True

    user.EnumDisplayMonitors(None, None, visit, 0)
    front = boxes.pop(user.MonitorFromWindow(window, 1))
    return front, list(boxes.values())


def capture(box: tuple[int, int, int, int]) -> tuple[bytes, str]:
    left, top, width, height = box
    scale = min(1, _LONG_SIDE / max(width, height))
    size = round(width * scale), round(height * scale)
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32", use_last_error=True)
    for function in (user.GetDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject):
        function.restype = wintypes.HANDLE
    screen = wintypes.HDC(user.GetDC(None))
    memory = wintypes.HDC(gdi.CreateCompatibleDC(screen))
    bitmap = wintypes.HANDLE(gdi.CreateCompatibleBitmap(screen, *size))
    before = wintypes.HANDLE(gdi.SelectObject(memory, bitmap))
    try:
        gdi.SetStretchBltMode(memory, 4)  # HALFTONE averages pixels, which keeps text readable.
        gdi.SetBrushOrgEx(memory, 0, 0, None)
        copied = gdi.StretchBlt(memory, 0, 0, *size, screen, left, top, width, height, 0x00CC0020)
        gdi.SelectObject(memory, before)
        if not copied:
            raise OSError("the screen cannot be captured now")
        data = _encode(bitmap, _PNG)
        return (data, "image/png") if len(data) <= _MAX_BYTES else (_encode(bitmap, _JPEG), "image/jpeg")
    finally:
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(memory)
        user.ReleaseDC(None, screen)


def _encode(bitmap, encoder: str) -> bytes:
    """Encode with GDI+, which is part of Windows."""
    plus, token, image = ctypes.WinDLL("gdiplus"), ctypes.c_size_t(), ctypes.c_void_p()
    # GdiplusStartupInput: version 1, no callback, both switches off.
    start = (ctypes.c_size_t * 3)(1, 0, 0)
    kind = (ctypes.c_byte * 16)()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(encoder), kind)
    if plus.GdiplusStartup(ctypes.byref(token), start, None):
        raise OSError("GDI+ is not available")
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "screen"
            failed = plus.GdipCreateBitmapFromHBITMAP(bitmap, None, ctypes.byref(image))
            if not failed:
                failed = plus.GdipSaveImageToFile(image, ctypes.c_wchar_p(str(path)), kind, None)
                plus.GdipDisposeImage(image)
            if failed:
                raise OSError(f"GDI+ error {failed}")
            return path.read_bytes()
    finally:
        plus.GdiplusShutdown(token)
