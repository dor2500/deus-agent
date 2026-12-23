"""Read-only information about this computer."""

from datetime import datetime

from native import status
from tools.registry import tool


@tool("get_current_time", "Get the local date, time and weekday.")
def get_current_time() -> dict:
    now = datetime.now().astimezone()
    return {"iso": now.isoformat(timespec="seconds"), "weekday": now.strftime("%A")}


@tool("get_system_status", "Get this computer's memory, system disk, battery and system version.")
def get_system_status() -> dict:
    return status.read()
