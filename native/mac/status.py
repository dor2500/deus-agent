"""Memory, disk and battery on macOS."""

import os
import platform
import re
import shutil
import subprocess


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, timeout=5, text=True).stdout


def _memory() -> tuple[int, int]:
    """Total bytes, and the bytes in use the way Activity Monitor counts them."""
    total = int(_output("/usr/sbin/sysctl", "-n", "hw.memsize"))
    text = _output("/usr/bin/vm_stat")
    page = int(re.search(r"page size of (\d+)", text)[1])
    pages = {name: int(count) for name, count in re.findall(r"^\"?([^:\"]+)\"?:\s+(\d+)\.", text, re.M)}
    used = pages["Anonymous pages"] - pages["Pages purgeable"] + pages["Pages wired down"]
    return total, (used + pages["Pages occupied by compressor"]) * page


def read() -> dict:
    gigabyte = 1024**3
    total, used = _memory()
    disk = shutil.disk_usage("/System/Volumes/Data" if os.path.isdir("/System/Volumes/Data") else "/")
    power = _output("/usr/bin/pmset", "-g", "batt")
    battery = re.search(r"(\d+)%", power)
    return {
        "macos": platform.mac_ver()[0],
        "logical_processors": os.cpu_count(),
        "memory_used_percent": round(used * 100 / total),
        "memory_total_gb": round(total / gigabyte, 1),
        "system_disk_free_gb": round(disk.free / gigabyte, 1),
        "system_disk_total_gb": round(disk.total / gigabyte, 1),
        "battery_percent": int(battery[1]) if battery else None,
        "plugged_in": "AC Power" in power,
    }
