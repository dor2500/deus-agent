"""One running Claude Code process, started before it is needed.

Starting the program takes longer than the first words of an answer, so it starts
while the user is still talking, and waits for the question on its standard input.
It stays open for the rounds of one request, and is never shared between requests.
"""

import json
import logging
import subprocess
import threading
from pathlib import Path
from typing import Callable

from native import apps

log = logging.getLogger(__name__)

SPARE_SECONDS = 90  # How long an unused process may wait.


class SessionError(Exception):
    """Claude Code ended or reported a failure. The text is its own."""


class SessionTimeout(Exception):
    pass


class Session:
    def __init__(self, command: list[str], folder: Path, environment: dict):
        self.key = tuple(command)
        self._errors: list[str] = []
        self._process = subprocess.Popen(
            command, cwd=folder, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, encoding="utf-8", errors="replace", **apps.QUIET)
        # An unread error stream would block the program once it fills up.
        threading.Thread(target=lambda: self._errors.extend(self._process.stderr), daemon=True).start()

    def alive(self) -> bool:
        return self._process.poll() is None

    def ask(self, content: list[dict], seconds: float, on_text: Callable[[str], None] | None = None) -> str:
        """Send one message and return the answer. on_text gets all the text so far, as it is written."""
        late = threading.Event()

        def stop():
            late.set()
            self.close()

        timer = threading.Timer(seconds, stop)
        timer.daemon = True
        timer.start()
        try:
            return self._ask(content, on_text)
        except (OSError, ValueError, SessionError) as exc:
            if late.is_set():
                raise SessionTimeout from exc
            if isinstance(exc, SessionError):
                raise
            raise SessionError(f"{exc} {''.join(self._errors)}") from exc
        finally:
            timer.cancel()

    def _ask(self, content: list[dict], on_text: Callable[[str], None] | None) -> str:
        message = {"type": "user", "message": {"role": "user", "content": content}}
        self._process.stdin.write(json.dumps(message) + "\n")
        self._process.stdin.flush()
        text = ""
        for line in self._process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "result":
                if event.get("is_error") or not event.get("result"):
                    raise SessionError(str(event.get("result") or event.get("subtype")))
                return event["result"]
            delta = (event.get("event") or {}).get("delta") or {}
            if on_text and event.get("type") == "stream_event" and delta.get("type") == "text_delta":
                text += delta.get("text", "")
                on_text(text)
        self._process.wait(5)
        raise SessionError(f"exit {self._process.returncode} {''.join(self._errors)}")

    def close(self) -> None:
        # Without its input the program also ends by itself, even behind a wrapper script.
        for end in (self._process.kill, self._process.stdin.close):
            try:
                end()
            except (OSError, ValueError):
                pass


_spare: Session | None = None
_expiry: threading.Timer | None = None
_lock = threading.Lock()


def _swap(new: Session | None) -> Session | None:
    """Replace the waiting process. Call with the lock held."""
    global _spare, _expiry
    if _expiry:
        _expiry.cancel()
        _expiry = None
    old, _spare = _spare, new
    if new:
        _expiry = threading.Timer(SPARE_SECONDS, _expire, (new,))
        _expiry.daemon = True
        _expiry.start()
    return old


def _expire(session: Session) -> None:
    with _lock:
        if _spare is session:
            _swap(None)
            session.close()


def warm(command: list[str], folder: Path, environment: dict) -> None:
    """Have a process waiting for these exact settings."""
    with _lock:
        if _spare and _spare.key == tuple(command) and _spare.alive():
            return
        old = _swap(Session(command, folder, environment))
    if old:
        old.close()


def take(command: list[str], folder: Path, environment: dict) -> Session:
    """The waiting process if it fits, or a new one."""
    with _lock:
        spare = _swap(None)
    if spare:
        if spare.key == tuple(command) and spare.alive():
            return spare
        spare.close()
    return Session(command, folder, environment)
