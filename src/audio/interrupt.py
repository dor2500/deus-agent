"""Hears the user while DEUS speaks, so "דאוס, עצור" works in the middle of a sentence.

The page sends the microphone together with the sound it plays, so DEUS's own voice
can be removed (see echo.py). Speech lowers his volume at once. If a quick check finds his
name he pauses, and the full model then decides whether the words were really for him. Everything stays in memory and on this computer.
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
from src.audio.echo import EchoCanceller
from src.audio.recorder import BLOCK, BLOCK_SECONDS, RATE, loudness
from src.audio.wake import after_name, called_by_name, is_phrase, may_be_call

log = logging.getLogger(__name__)

_LOUD_BLOCKS = 6
NORMAL, QUIET, PAUSED = 1.0, 0.25, 0.0
_LEAD_IN = 12
_LEARNING_SECONDS = 0.6  # Of DEUS's voice, before his echo can be removed.
_PAUSE_SECONDS = 0.5
_LONGEST_SECONDS = 8
# How the quick model, which knows only English, spells "stop", "enough" and "quiet" in Hebrew.
_MAY_BE_STOP = re.compile(
    r"^\W*(?:at s\w+|that's \w+|die\b.*|m[uy]\w* (?:be|speak|pick|beak)|sh\w+ ?k?it|.*(?:check ?it|be?shi?e?\w*k\w*t)"
    r"|reg\w+|they got|there you go|[td]\w* ?sto(?:c?k)\w?)\W*$", re.I)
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
        rest = after_name(text)
        return "" if _STOP.match(rest) else rest
    return None


class Interrupter:
    def __init__(self, on_speech: Callable[[float], None], on_request: Callable[[int, str, bytes], bool]):
        """on_speech gets the volume to speak at. on_request returns whether DEUS stopped."""
        self._on_speech = on_speech
        self._on_request = on_request
        self._queue: queue.Queue[tuple[int, np.ndarray]] = queue.Queue(maxsize=400)
        self._calls: queue.Queue[tuple[int, np.ndarray]] = queue.Queue()
        self._turn = -1
        self._paused = -1  # The turn that waits for the full model.
        self._names = None  # The quick model.
        self._echo = EchoCanceller(BLOCK)
        self._echo_level = 0.0
        self._leak = 0.3  # The part of the echo that the filter leaves.
        self._learned = 0.0
        self.speaking = ""  # What DEUS is saying in this turn.
        self._reset()
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._check, daemon=True).start()

    def _reset(self) -> None:
        self._blocks: list[np.ndarray] = []
        self._loud, self._quiet, self._talking = 0, 0.0, False
        self._noise = 0.004

    def hear(self, turn: int, data: str) -> None:
        """data is one block from the microphone, and then the block that was played."""
        try:
            sound = np.frombuffer(base64.b64decode(data), np.int16)
            if len(sound) == 2 * BLOCK:
                self._queue.put_nowait((turn, sound))
        except (queue.Full, ValueError):
            pass

    def _run(self) -> None:
        while True:
            turn, sound = self._queue.get()
            try:
                self._names = self._names or local_whisper.load_wake_model()
                self._feed(turn, sound)
            except Exception:
                log.exception("Could not listen while speaking")
                self._reset()

    def _feed(self, turn: int, sound: np.ndarray) -> None:
        if turn == self._paused:
            return
        if turn != self._turn:
            self._turn = turn
            self._reset()
            self._echo.restart()
            self._learned, self._leak = 0.0, 0.3
        left, echo = self._echo.process(sound[:BLOCK] / 32768, sound[BLOCK:] / 32768)
        block = np.clip(left * 32768, -32768, 32767).astype(np.int16)
        level = loudness(block)
        # Some of the echo always stays, so words must stand out from it too.
        self._echo_level = max(float(np.sqrt(np.mean(echo ** 2))), self._echo_level * 0.8)
        loud = level > max(0.012, self._noise * 3, self._echo_level * min(0.5, max(0.1, 3 * self._leak)))
        if not loud:
            self._noise += (level - self._noise) * (0.1 if level < self._noise else 0.02)
            if self._echo_level > 0.02:
                self._leak += (min(1.0, level / self._echo_level) - self._leak) * 0.05
        self._blocks.append(block)
        if self._learned < _LEARNING_SECONDS:
            self._learned += BLOCK_SECONDS * bool(loudness(sound[BLOCK:]) > 0.01)
            loud = False
        if not self._talking:
            self._loud = self._loud + 1 if loud else max(0, self._loud - 1)
            del self._blocks[:-_LEAD_IN]
            if self._loud >= _LOUD_BLOCKS:
                self._talking, self._quiet = True, 0.0
                self._on_speech(QUIET)
            return
        self._quiet = 0.0 if loud else self._quiet + BLOCK_SECONDS
        if self._quiet < _PAUSE_SECONDS and len(self._blocks) * BLOCK_SECONDS < _LONGEST_SECONDS:
            return
        samples, noise = np.concatenate(self._blocks), self._noise
        self._reset()
        self._noise = noise
        heard = local_whisper.hear_phrase(self._names, samples)
        if is_phrase(heard) or may_be_call(heard):
            self._paused = turn
            self._on_speech(PAUSED)
        elif not _MAY_BE_STOP.match(heard):
            self._on_speech(NORMAL)
            return
        self._calls.put((turn, samples))

    def _check(self) -> None:
        """Confirm with the full model, which takes seconds, while the listening goes on."""
        while True:
            turn, samples = self._calls.get()
            wav = _wav(samples)
            try:
                wanted = request(local_whisper.transcribe(wav), self.speaking)
            except Exception:
                log.exception("Could not check what was said")
                wanted = None
            self._paused = -1
            if wanted is None or not self._on_request(turn, wanted, wav):
                self._on_speech(NORMAL)


def _wav(samples: np.ndarray) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.astype("<i2").tobytes())
    return output.getvalue()
