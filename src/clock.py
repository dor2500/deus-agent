"""Speaks reminders when they are due."""

import logging
import threading
import time
from datetime import datetime
from typing import Callable

from src.memory import Memory
from tools import reminders

log = logging.getLogger(__name__)

_LATE_SECONDS = 180
_BUSY_SECONDS = 2
_LONGEST_WAIT = 30  # Also notices a computer that slept or a clock that was changed.


class Clock:
    def __init__(self, memory: Memory, announce: Callable[[str, str], bool]):
        """announce(text, missed_at) returns False while DEUS is busy."""
        self._memory = memory
        self._announce = announce
        self._changed = threading.Event()
        reminders.changed = self._changed.set

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        while True:
            self._changed.clear()
            try:
                wait = self.check()
            except Exception:
                log.exception("Reminders could not be checked")
                wait = _LONGEST_WAIT
            self._changed.wait(wait)

    def check(self) -> float:
        """Announce the first reminder that is due. Returns the seconds until the next check."""
        waiting, now = self._memory.reminders(), time.time()
        if not waiting:
            return _LONGEST_WAIT
        first = waiting[0]
        if first["at"] > now:
            return min(first["at"] - now, _LONGEST_WAIT)
        late = now - first["at"] > _LATE_SECONDS
        missed = datetime.fromtimestamp(first["at"]).strftime("%H:%M") if late else ""
        if self._announce(first["text"], missed):
            again = reminders.next_time(first["at"], first["repeat"], now)
            if again:
                self._memory.move_reminder(first["id"], again)
            else:
                self._memory.delete_reminder(first["id"])
        return _BUSY_SECONDS
