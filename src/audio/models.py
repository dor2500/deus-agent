"""The one-time download of everything DEUS runs on this computer."""

import threading
from typing import Callable

import requests

from src.audio import local_voice, local_whisper
from src.errors import DeusError

_lock = threading.Lock()


def _missing() -> list[tuple[int, Callable]]:
    """(size, download function) for each part that is not installed."""
    parts = [(model.size, lambda report, model=model: local_whisper.download(model, report))
             for model in local_whisper.MODELS if not local_whisper.find(model)]
    if not local_voice.installed():
        parts.append((local_voice.missing_size(), local_voice.download))
    return parts


def missing_mb() -> int:
    return round(sum(size for size, _ in _missing()) / 1e6)


def download(on_progress: Callable[[int], None]) -> None:
    """Fetch what is missing. on_progress gets a percentage of the whole."""
    if not _lock.acquire(blocking=False):
        return
    try:
        parts = _missing()
        total = sum(size for size, _ in parts)
        done, shown = 0, -1

        def report(part_bytes: int) -> None:
            nonlocal shown
            percent = min(99, (done + part_bytes) * 100 // total)
            if percent != shown:
                shown = percent
                on_progress(percent)

        for size, fetch in parts:
            fetch(report)
            done += size
    except (requests.RequestException, OSError) as exc:
        raise DeusError("ההורדה נקטעה. לחיצה נוספת תמשיך מאותה נקודה.", repr(exc)) from exc
    finally:
        _lock.release()
