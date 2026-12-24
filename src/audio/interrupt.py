"""Hears the user while DEUS speaks, so "דאוס, עצור" works in the middle of a sentence.

The page sends the microphone with DEUS's own voice already removed by the browser's
echo cancellation. Speech lowers his volume at once; only words that are really
meant for him stop him. Everything stays in memory and on this computer.
"""

import base64
import difflib
import io
import logging
import queue
import re
import threading
import wave
from typing import Callable

import numpy as np

from src.audio import local_whisper
from src.audio.recorder import BLOCK_SECONDS, RATE, loudness
from src.audio.wake import called_by_name, strip_phrase

log = logging.getLogger(__name__)

_LOUD_BLOCKS = 5
_LEAD_IN = 12
_PAUSE_SECONDS = 0.5
_LONGEST_SECONDS = 8
_STOP = re.compile(r"^\W*(?:(?:די|לא|אוקיי|טוב|רגע)\W+)?(?:ת?עצ[ו]?רי?|די|מספיק|שקט|תהיה בשקט|תשתו?ק|שתוק|סטופ|חכה|רגע)(?: (?:רגע|בבקשה|כבר|עם זה))?\W*$")


def request(text: str, speaking: str) -> str | None:
    """What was asked of DEUS: "" to only stop, or the words after his name. None when it was not for him."""
    words = " ".join(re.findall(r"\w+", text))
    own = " ".join(re.findall(r"\w+", speaking))
    # What is left of his own voice.
    if len(words) > 5 and (words in own or difflib.SequenceMatcher(None, words, own).find_longest_match().size > 0.7 * len(words)):
        return None
    if _STOP.match(text):
        return ""
    if called_by_name(text):
        rest = strip_phrase(text)
        return "" if _STOP.match(rest) else rest
    return None


class Interrupter:
    def __init__(self, on_speech: Callable[[bool], None], on_request: Callable[[int, str], bool]):
        """on_speech tells when someone may be talking. on_request returns whether DEUS stopped."""
        self._on_speech = on_speech
        self._on_request = on_request
        self._queue: queue.Queue[tuple[int, np.ndarray]] = queue.Queue(maxsize=400)
        self._turn = -1
        self.speaking = ""  # What DEUS is saying in this turn.
        self._reset()
        threading.Thread(target=self._run, daemon=True).start()

    def _reset(self) -> None:
        self._blocks: list[np.ndarray] = []
        self._loud, self._quiet, self._talking = 0, 0.0, False
        self._noise = 0.004

    def hear(self, turn: int, data: str) -> None:
        try:
            self._queue.put_nowait((turn, np.frombuffer(base64.b64decode(data), np.int16)))
        except (queue.Full, ValueError):
            pass

    def _run(self) -> None:
        while True:
            turn, block = self._queue.get()
            try:
                self._feed(turn, block)
            except Exception:
                log.exception("Could not listen while speaking")
                self._reset()

    def _feed(self, turn: int, block: np.ndarray) -> None:
        if turn != self._turn:
            self._turn = turn
            self._reset()
        level = loudness(block)
        loud = level > max(0.012, self._noise * 3)
        if not loud:
            self._noise += (level - self._noise) * 0.05
        self._blocks.append(block)
        if not self._talking:
            self._loud = self._loud + 1 if loud else max(0, self._loud - 1)
            del self._blocks[:-_LEAD_IN]
            if self._loud >= _LOUD_BLOCKS:
                self._talking, self._quiet = True, 0.0
                self._on_speech(True)
            return
        self._quiet = 0.0 if loud else self._quiet + BLOCK_SECONDS
        if self._quiet < _PAUSE_SECONDS and len(self._blocks) * BLOCK_SECONDS < _LONGEST_SECONDS:
            return
        samples, noise = np.concatenate(self._blocks), self._noise
        self._reset()
        self._noise = noise
        wanted = request(local_whisper.transcribe(_wav(samples)), self.speaking)
        if wanted is None or not self._on_request(turn, wanted):
            self._on_speech(False)


def _wav(samples: np.ndarray) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.astype("<i2").tobytes())
    return output.getvalue()
