"""Memory, disk and battery on Windows."""

import ctypes
import os
import platform
import shutil
from ctypes import wintypes


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong)
        for name in ("total", "free", "page_total", "page_free", "virt_total", "virt_free", "ext")
    ]


class _PowerStatus(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ubyte) for n in ("ac", "flag", "percent", "saver")] + [
        ("life", wintypes.DWORD),
        ("full_life", wintypes.DWORD),
    ]


def read() -> dict:
    gigabyte = 1024**3
    memory = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    power = _PowerStatus()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
    disk = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return {
        "windows": platform.platform(),
        "logical_processors": os.cpu_count(),
        "memory_used_percent": memory.load,
        "memory_total_gb": round(memory.total / gigabyte, 1),
        "system_disk_free_gb": round(disk.free / gigabyte, 1),
        "system_disk_total_gb": round(disk.total / gigabyte, 1),
        # 255 means the battery level is unknown, 128 means there is no battery.
        "battery_percent": None if power.percent == 255 or power.flag & 128 else power.percent,
        "plugged_in": power.ac == 1,
    }
