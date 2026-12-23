"""Hebrew speech from the voice built into macOS. Works offline."""

import logging
import re
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

RATE = 22050
_WORDS_A_MINUTE = 175


@lru_cache
def _hebrew_voice() -> str | None:
    listed = subprocess.run(["/usr/bin/say", "-v", "?"], capture_output=True, timeout=15).stdout.decode("utf-8", "replace")
    # A line looks like: "Carmit              he_IL    # שלום, שמי כרמית."
    names = re.findall(r"^(.+?)\s+he[_-]IL\b", listed, re.M)
    # The better versions of a voice carry a note in brackets.
    return max(names, key=lambda name: "(" in name, default=None)


def is_installed() -> bool:
    try:
        return _hebrew_voice() is not None
    except (OSError, subprocess.SubprocessError):
        return False


def synthesize(text: str, rate: int = 0) -> bytes | None:
    """Return WAV bytes, or None when macOS has no Hebrew voice. rate is from -3 to 3."""
    if not is_installed():
        return None
    try:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "speech.wav"
            subprocess.run(
                ["/usr/bin/say", "-v", _hebrew_voice(), "-r", str(_WORDS_A_MINUTE + rate * 18), "-o", str(target),
                 "--file-format=WAVE", f"--data-format=LEI16@{RATE}", "-f", "-"],
                input=text.encode(), capture_output=True, timeout=30, check=True)
            return target.read_bytes()
    except (OSError, subprocess.SubprocessError):
        log.exception("macOS voice failed")
        return None
