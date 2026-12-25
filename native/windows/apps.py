"""Programs, windows, sound and the desktop on Windows."""

import ctypes
import json
import os
import re
import subprocess
import winreg
from ctypes import wintypes
from pathlib import Path

_LIST_APPS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"
)
FOLDERS = {
    "desktop": "shell:Desktop", "downloads": "shell:Downloads", "documents": "shell:Personal",
    "pictures": "shell:My Pictures", "music": "shell:My Music", "videos": "shell:My Video",
    "recycle_bin": "shell:RecycleBinFolder", "this_pc": "shell:MyComputerFolder",
}
MEDIA_KEYS = {
    "up": 0xAF, "down": 0xAE, "mute": 0xAD,
    "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2,
}
_WM_CLOSE = 0x0010
_BROWSER_CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
OWN_PROCESS = os.getpid()
# For child processes, so no console window flashes.
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW}
# Default install folders of the AI tools, for when PATH was changed after sign-in.
AI_FOLDERS = (
    r"%USERPROFILE%\.local\bin",
    r"%LOCALAPPDATA%\agy\bin",
    r"%LOCALAPPDATA%\Programs\OpenAI\Codex\bin",
    r"%APPDATA%\npm",
)


def data_folder() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DEUS"


def has_ollama() -> bool:
    return (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe").exists()


def _default_browser() -> Path | None:
    """Program file of the browser that the user chose in Windows."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BROWSER_CHOICE) as key:
            kind = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, kind + r"\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0]
    except OSError:
        return None
    program = re.match(r'"([^"]+\.exe)"|(\S+\.exe)', command, re.I)
    path = Path(program[1] or program[2]) if program else None
    return path if path and path.is_file() else None


def start(target: str) -> None:
    browser = _default_browser() if target.startswith(("http://", "https://")) else None
    if browser and browser.stem.casefold() == "zen":
        from native.windows import hands

        if hands.open_zen_tab(target):
            return
    os.startfile(target)


def _press(key: int, times: int = 1) -> None:
    for _ in range(times):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def installed() -> list[dict]:
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _LIST_APPS],
        capture_output=True, timeout=20, **QUIET)
    return json.loads(done.stdout.decode("utf-8-sig", "replace"))


def app_target(identifier: str) -> str:
    return "shell:AppsFolder\\" + identifier


def media(command: str) -> None:
    _press(MEDIA_KEYS[command], 5 if command in ("up", "down") else 1)


def set_volume(percent: int) -> None:
    # Each key press moves the volume by two percent.
    _press(MEDIA_KEYS["down"], 50)
    _press(MEDIA_KEYS["up"], round(percent / 2))


def _file_of(process: int) -> str:
    """Path of a running program, or an empty text."""
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    path, size = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
    opened = wintypes.HANDLE(kernel.OpenProcess(0x1000, False, process))
    if opened:
        kernel.QueryFullProcessImageNameW(opened, 0, path, ctypes.byref(size))
        kernel.CloseHandle(opened)
    return path.value


def program_file(window: int) -> Path | None:
    """The program file behind a window."""
    process = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(process))
    path = _file_of(process.value)
    return Path(path) if path else None


def file_version(path: Path) -> tuple[int, int]:
    """Major and minor version of a program file, or zeros."""
    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(str(path), None)
    data, found, length = ctypes.create_string_buffer(size or 1), ctypes.c_void_p(), wintypes.UINT()
    if not (size and version.GetFileVersionInfoW(str(path), 0, size, data)
            and version.VerQueryValueW(data, "\\", ctypes.byref(found), ctypes.byref(length))):
        return 0, 0
    # The third number of VS_FIXEDFILEINFO holds both parts.
    both = ctypes.cast(found, ctypes.POINTER(wintypes.DWORD))[2]
    return both >> 16, both & 0xFFFF


def windows() -> list[tuple[int, str, str]]:
    """Visible windows as (handle, title, program), without DEUS itself."""
    user = ctypes.windll.user32
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        title = ctypes.create_unicode_buffer(300)
        if user.IsWindowVisible(handle) and user.GetWindowTextW(handle, title, 300):
            process = wintypes.DWORD()
            user.GetWindowThreadProcessId(handle, ctypes.byref(process))
            if process.value != OWN_PROCESS and title.value != "Program Manager":
                program = Path(_file_of(process.value)).stem
                # Store apps share one host process, so their title is the name.
                if program == "ApplicationFrameHost":
                    program = title.value
                result.append((handle, title.value, program))
        return True

    user.EnumWindows(visit, 0)
    return result


# Closing works on windows, so every program can still ask to save.
closable = windows


def close(handles: list[int]) -> None:
    for handle in handles:
        ctypes.windll.user32.PostMessageW(wintypes.HWND(handle), _WM_CLOSE, 0, 0)


def lock() -> None:
    ctypes.windll.user32.LockWorkStation()


def show_desktop() -> None:
    user = ctypes.windll.user32
    user.keybd_event(0x5B, 0, 0, 0)
    user.keybd_event(0x44, 0, 0, 0)
    user.keybd_event(0x44, 0, 2, 0)
    user.keybd_event(0x5B, 0, 2, 0)


def open_with(name: str, path: Path) -> bool:
    """Open a file with a program from its "Open with" list. False if it is not there."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    text, unknown = ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(IUnknown)

    class IAssocHandler(IUnknown):
        _iid_ = GUID("{F04061AC-1659-4A3F-A954-775AA57FC083}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetName", (["in"], text, "name")),
            COMMETHOD([], HRESULT, "GetUIName", (["in"], text, "name")),
            COMMETHOD([], HRESULT, "GetIconLocation", (["in"], text, "path"), (["in"], ctypes.POINTER(ctypes.c_int), "i")),
            COMMETHOD([], ctypes.c_long, "IsRecommended"),
            COMMETHOD([], HRESULT, "MakeDefault", (["in"], wintypes.LPCWSTR, "description")),
            COMMETHOD([], HRESULT, "Invoke", (["in"], unknown, "data")),
        ]

    class IEnumAssocHandlers(IUnknown):
        _iid_ = GUID("{973810AE-9599-4B88-9E4D-6EE98C9552DA}")
        _methods_ = [COMMETHOD(
            [], ctypes.c_long, "Next", (["in"], wintypes.ULONG, "count"),
            (["in"], ctypes.POINTER(ctypes.POINTER(IAssocHandler)), "handlers"),
            (["in"], ctypes.POINTER(wintypes.ULONG), "fetched"))]

    comtypes.CoInitialize()
    shell, wanted = ctypes.OleDLL("shell32"), name.casefold()
    listed = ctypes.POINTER(IEnumAssocHandlers)()
    shell.SHAssocEnumHandlers(ctypes.c_wchar_p(path.suffix), 0, ctypes.byref(listed))
    while True:
        handler, fetched = ctypes.POINTER(IAssocHandler)(), wintypes.ULONG()
        if listed.Next(1, ctypes.byref(handler), ctypes.byref(fetched)) or not fetched.value:
            return False
        label = wintypes.LPWSTR()
        try:
            handler.GetUIName(ctypes.byref(label))
        except comtypes.COMError:
            continue  # Left behind by a program that was removed.
        shown = (label.value or "").casefold()
        ctypes.windll.ole32.CoTaskMemFree(label)
        # The list and the Start menu may differ a little: "VLC" and "VLC media player".
        if shown and (shown == wanted or wanted.startswith(shown + " ") or shown.startswith(wanted + " ")):
            break
    # The file as an item of the desktop, the root of everything in the shell.
    item, data, desktop = ctypes.c_void_p(), unknown(), ctypes.create_string_buffer(2)
    shell.SHParseDisplayName(ctypes.c_wchar_p(str(path)), None, ctypes.byref(item), 0, None)
    try:
        shell.SHCreateDataObject(
            desktop, 1, ctypes.byref(item), None,
            ctypes.byref(GUID("{0000010E-0000-0000-C000-000000000046}")), ctypes.byref(data))
    finally:
        ctypes.windll.ole32.CoTaskMemFree(item)
    handler.Invoke(data)
    return True
