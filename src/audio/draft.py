"""Starts writing down what was said at the first short silence.

DEUS waits about a second to be sure that the user finished. If they did, the text
is ready by then. If they went on, the draft no longer fits and is dropped.
"""

from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="draft")


class Draft:
    def __init__(self, transcribe: Callable[[bytes], str]):
        self._transcribe = transcribe
        self._future: Future | None = None
        self._speech = -1.0

    def start(self, wav: bytes, speech: float) -> None:
        """speech is how many seconds of talking the recording has, which tells drafts apart."""
        if self._future and not self._future.done() and not self._future.cancel():
            return  # One at a time: each already uses many cores.
        self._speech, self._future = speech, _pool.submit(self._transcribe, wav)

    def text(self, speech: float) -> str | None:
        """The finished draft, or None if the user has spoken since or it failed."""
        if not self._future or speech != self._speech or self._future.cancelled():
            return None
        try:
            return self._future.result()
        except Exception:
            return None  # The normal way reports the problem.
