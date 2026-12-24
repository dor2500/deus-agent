"""Downloads large files once, resuming partial ones and checking every byte."""

import hashlib
import shutil
from pathlib import Path
from typing import Callable

import requests

from src.errors import DeusError


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(url: str, target: Path, size: int, sha256: str, on_bytes: Callable[[int], None]) -> None:
    """on_bytes receives how much of this file is on disk so far."""
    partial = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    have = partial.stat().st_size if partial.exists() else 0
    if shutil.disk_usage(target.parent).free < size - have + 500_000_000:
        raise DeusError("אין מספיק מקום פנוי בדיסק.")
    if have < size:
        _download(url, partial, have, on_bytes)
    found = digest(partial)
    if found != sha256:
        partial.unlink()
        raise DeusError("הקובץ שירד פגום. נסה להוריד שוב.", f"{target.name}: sha256 {found}")
    partial.replace(target)


def _download(url: str, partial: Path, have: int, on_bytes: Callable[[int], None]) -> None:
    headers = {"Range": f"bytes={have}-"} if have else {}
    with requests.get(url, headers=headers, stream=True, timeout=30) as response:
        response.raise_for_status()
        if response.status_code != 206:
            have = 0
        with partial.open("ab" if have else "wb") as file:
            for block in response.iter_content(1 << 20):
                file.write(block)
                have += len(block)
                on_bytes(have)
