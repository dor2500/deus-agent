"""Listens for "היי דאוס", "דאוס" and similar calls in the background, entirely on this computer.

A cheap loudness check finds the start of speech. Only then does a small Whisper
model look at the first second or so. Audio that is not the wake phrase is
dropped from memory and never written or sent anywhere.
"""

import logging
import queue
import re
import threading
from collections import deque
from typing import Callable

import numpy as np

from src.audio import local_whisper
from src.audio.recorder import BLOCK_SECONDS, loudness, open_stream
from src.errors import DeusError

log = logging.getLogger(__name__)

PHRASE_SECONDS = 1.4  # Long enough for the phrase, short enough to feel instant.
PAUSE_SECONDS = 0.35
LEAD_IN_BLOCKS = 10
STALLED_SECONDS = 3

# The small model knows only English, so the phrase comes out as "Hi Deos",
# "Hey Doze", "Hi, does" and similar spellings.
_HEARD = re.compile(r"^\W*(hi|hey|hay|high|ei|ay)\W+(de|di|da|do|the|tho)\w{0,3}[sz]e?\b", re.I)
_HEARD_NOT = re.compile(r"^\W*\w+\W+(this|these|dies|dress|dis\w+)\b", re.I)
# The name without "hey", and other ways to call. These also fit some ordinary speech,
# so the Hebrew model confirms them afterwards (see called_by_name).
_NAME = r"(?:d(?:eo|eu|ou|ow|au|a?ou|auu|ao)[sz]e?|dao's|(?:the|da|de) (?:loose?|luz))"
_SOUND = rf"(?:{_NAME}|does|dose|doze|those)"
_CALL = (r"(?:hello|hallo|shal+o[mn]|ok|okay|come|both|bode|yellow|yalla|jalla|sli\W?k?ha|a?h?e?[lh]?all?an|(?:michael|mac\w+|mako)(?: with)?"
         r"|(?:e?reft|bok\w+|buc?ket|book|here|and if)(?: \w+){0,3}?|t\w+(?: \w+)?|dixi\w+)")
_CALLED = re.compile(
    rf"^\W*(?:{_SOUND}\W*$|(?:{_NAME}|dose)\b(?!\W+(?:is|it|i|in|are|not|of|for|zots\w*|zets\w*|let's)\b)"
    rf"|{_CALL}\W+{_SOUND}\b"
    r"|(?:shalon|ahelan|jala|yala|kum|budd?h?a?|bod|slicc?ha|sli\W?k?ha|mashlom kha)\W?(?:d+|h|b)[aeouh]+(?:s|ce|se)\b)", re.I)

_GREETING = (r"ה?היי?|אי|הדי|היא|יי|שלום|הלו|הלא|הלוא|אהלן|אלן|או?קיי?|סליחה|יאללה|בוא|קום|תקשיב|הקשב|תתעורר|התעורר|תגיד"
             r"|(?:בוקר|ערב|לילה|יום|שבוע) טוב|צהריי?ם טובים|שבת שלום")
_SPELLED = r"ה?ד[אעהי]*ו+[אע]?ס"
_ATTENTION = r"(?:אתה (?:שם|ער|כאן|פה|איתי|שומע(?: אותי)?)|תתעורר|התעורר|קום|תקשיב|הקשב|בוא(?: הנה)?)"
# How the Hebrew model may spell the phrase at the start of a command.
_WRITTEN = re.compile(rf"^\W*(?:(?:{_GREETING})\W*)?(?:{_SPELLED}\b\W*|דרס,\s*)(?:{_ATTENTION}\W*$)?")
_BY_NAME = re.compile(rf"^\W*(?:\w+\W+){{0,3}}?{_SPELLED}\b(?!\W+(?:היא|הוא|זאת|זו|זה|היה|הייתה)\b)")
_ABOUT = re.compile(r"\b(?:את|על|של|עם|כמו|ראיתי|סדרה|הסדרה)(?:\W+\w+)?$")


def is_phrase(text: str) -> bool:
    return bool(_HEARD.match(text)) and not _HEARD_NOT.match(text)


def may_be_call(text: str) -> bool:
    """Whether the English spelling fits the bare name or another way to call DEUS."""
    return bool(_CALLED.match(text))


def called_by_name(text: str) -> bool:
    """Whether the Hebrew text really starts by calling DEUS, and does not just mention him."""
    found = _BY_NAME.match(text)
    return bool(found) and not _ABOUT.search(re.sub(rf"\W*{_SPELLED}$", "", found[0]))


def after_name(text: str) -> str:
    """The words after DEUS's name, whatever came before it."""
    found = re.search(rf"{_SPELLED}\b", text)
    return strip_phrase(text[found.start():]) if found else text


def strip_phrase(text: str) -> str:
    return _WRITTEN.sub("", text, count=1).strip()


class PhraseDetector:
    """Splits a stream of blocks into utterances and checks how each one starts."""

    def __init__(self, check: Callable[[np.ndarray], bool]):
        self._check = check
        self.noise = 0.004
        self.reset()

    def reset(self) -> None:
        self.blocks: list[np.ndarray] = []
        self._lead_in: deque = deque(maxlen=LEAD_IN_BLOCKS)
        self._loud = 0
        self._quiet = 0.0
        self._checked = False

    def feed(self, block: np.ndarray) -> bool:
        """Return True when this block completes the wake phrase."""
        rms = loudness(block)
        loud = rms > max(0.010, self.noise * 3)
        # Quiet sets the noise floor. Endless sound, such as a fan, raises it slowly.
        if not loud:
            self.noise += (rms - self.noise) * 0.05
        elif self._checked:
            self.noise += (rms - self.noise) * 0.005

        if not self.blocks:
            self._lead_in.append(block)
            self._loud = self._loud + 1 if loud else max(0, self._loud - 1)
            if self._loud >= 3:
                self.blocks = list(self._lead_in)
            return False

        self._quiet = 0.0 if loud else self._quiet + BLOCK_SECONDS
        ended = self._quiet >= PAUSE_SECONDS
        if not self._checked:
            self.blocks.append(block)
            if ended or len(self.blocks) * BLOCK_SECONDS >= PHRASE_SECONDS:
                self._checked = True
                if self._check(np.concatenate(self.blocks)):
                    return True
        if ended:
            self.reset()
        return False


class WakeListener:
    def __init__(self, device: str, on_wake: Callable[[], None], on_status: Callable[[bool], None]):
        self._device = device
        self._on_wake = on_wake
        self._on_status = on_status
        self._queue: queue.Queue[np.ndarray] = queue.Queue()
        self._detector = PhraseDetector(self._matches)
        self._model = None
        self._stream = None
        self._closed = threading.Event()
        self._active = True
        self.sure = False  # Whether the last call was an unmistakable "hey DEUS".
        threading.Thread(target=self._run, daemon=True).start()

    def _matches(self, samples: np.ndarray) -> bool:
        text = local_whisper.hear_phrase(self._model, samples)
        # The text itself is not logged: it may be a private conversation.
        self.sure = is_phrase(text)
        return self.sure or may_be_call(text)

    def set_active(self, active: bool) -> None:
        """Pause while DEUS is busy, so it never reacts to its own voice."""
        self._active = active

    def take(self) -> list[np.ndarray]:
        """Hand over the audio since the phrase began, up to this moment."""
        blocks = list(self._detector.blocks)
        while True:
            try:
                blocks.append(self._queue.get_nowait())
            except queue.Empty:
                return blocks

    def close(self) -> None:
        self._closed.set()

    def _open(self) -> None:
        if self._stream:
            self._stream.close()
        self._stream = open_stream(self._device, self._queue.put)

    def _run(self) -> None:
        try:
            self._model = local_whisper.load_wake_model()
            self._open()
            self._on_status(True)
            was_active = True
            while not self._closed.is_set():
                try:
                    block = self._queue.get(timeout=STALLED_SECONDS)
                except queue.Empty:
                    self._open()
                    continue
                if not self._active:
                    was_active = False
                    continue
                if not was_active:
                    self._detector.reset()
                    was_active = True
                if self._detector.feed(block):
                    log.info("Wake phrase heard")
                    self._on_wake()
                    self._detector.reset()
        except DeusError as exc:
            log.warning("Wake phrase is unavailable: %s", exc.detail or exc)
        except Exception:
            log.exception("Wake listener stopped")
        finally:
            if self._stream:
                self._stream.close()
            self._on_status(False)
