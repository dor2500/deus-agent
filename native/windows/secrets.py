"""Encrypts API keys with Windows DPAPI, bound to the current Windows user."""

import base64
import ctypes
from ctypes import wintypes

PREFIX = "dpapi:"
_NO_UI = 0x1


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _call(name: str, raw: bytes) -> bytes:
    buffer = ctypes.create_string_buffer(raw, len(raw))
    source = _Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = _Blob()
    function = getattr(ctypes.windll.crypt32, name)
    if not function(ctypes.byref(source), None, None, None, None, _NO_UI, ctypes.byref(target)):
        raise OSError(f"{name} failed")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(target.data, ctypes.c_void_p))


def encrypt(text: str) -> str:
    if not text:
        return ""
    return PREFIX + base64.b64encode(_call("CryptProtectData", text.encode())).decode()


def decrypt(value: str) -> str:
    """Return the plain key, or an empty string if this user cannot decrypt it."""
    if not value.startswith(PREFIX):
        return value
    try:
        return _call("CryptUnprotectData", base64.b64decode(value[len(PREFIX):])).decode()
    except (OSError, ValueError):
        return ""


def delete(_text: str) -> None:
    """Nothing to do: the encrypted key exists only in the settings file."""
