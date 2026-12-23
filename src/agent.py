"""Runs a conversation turn: record, transcribe, think, speak.

Every turn has an id. Starting or cancelling a turn changes the current id, and
work belonging to an older id is discarded, so a late network reply can never
overwrite a newer turn.
"""

import base64
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterator

from src import brain
from src.audio import stt, tts
from src.audio.recorder import Recorder
from src.config import Config
from src.errors import DeusError
from src.memory import Memory
from src.state import State

log = logging.getLogger(__name__)

CONTEXT_MESSAGES = 24


class Agent:
    def __init__(self, config: Config, memory: Memory, emit: Callable[..., None]):
        self.config = config
        self.memory = memory
        self.state = State.IDLE
        self._emit = emit
        self._lock = threading.RLock()
        self._turn = 0
        self._recorder: Recorder | None = None

    # -- Turn bookkeeping --------------------------------------------------

    def _begin(self, state: State) -> int:
        """Invalidate whatever is running and enter a new turn."""
        with self._lock:
            self._turn += 1
            if self._recorder:
                self._recorder.stop()
                self._recorder = None
            self._set_state(state)
            return self._turn

    def _set_state(self, state: State) -> None:
        self.state = state
        self._emit("state", state=state.value, turn=self._turn)

    def _advance(self, turn: int, state: State | None = None, *events: tuple[str, dict]) -> bool:
        """Change state, then emit events, only if the turn is still current."""
        with self._lock:
            if turn != self._turn:
                return False
            if state:
                self._set_state(state)
            for name, payload in events:
                self._emit(name, turn=turn, **payload)
            return True

    def _fail(self, turn: int, error: Exception) -> None:
        if isinstance(error, DeusError):
            log.warning("Turn failed: %s", error.detail or "configuration")
            message = str(error)
        else:
            log.error("Unexpected failure", exc_info=error)
            message = "אירעה תקלה פנימית. הפרטים נשמרו ביומן."
        self._advance(turn, State.ALERT, ("notice", {"text": message}))

    # -- Commands from the UI ----------------------------------------------

    def listen(self, auto_stop: bool) -> None:
        with self._lock:
            turn = self._begin(State.LISTENING)
            try:
                stt.check(self.config)
                self._recorder = Recorder(
                    self.config["microphone"],
                    on_level=lambda level: self._emit("mic_level", level=round(level, 3)),
                    on_end=lambda: self.finish_listening(turn),
                )
                self._recorder.auto_stop = auto_stop
            except Exception as exc:
                self._fail(turn, exc)

    def enable_auto_stop(self) -> None:
        with self._lock:
            if self._recorder:
                self._recorder.auto_stop = True

    def finish_listening(self, turn: int | None = None) -> None:
        with self._lock:
            if not self._recorder or (turn is not None and turn != self._turn):
                return
            turn = self._turn
            recorder, self._recorder = self._recorder, None
            wav = recorder.stop()
            if wav is None:
                self._advance(turn, State.IDLE, ("notice", {"text": "לא שמעתי דבר."}))
                return
            self._set_state(State.THINKING)
        threading.Thread(target=self._run, args=(turn, None, wav), daemon=True).start()

    def ask(self, text: str) -> None:
        text = text.strip()[:8000]
        if text:
            turn = self._begin(State.THINKING)
            threading.Thread(target=self._run, args=(turn, text, None), daemon=True).start()

    def cancel(self) -> None:
        self._begin(State.IDLE)

    def speech_finished(self, turn: int) -> None:
        if self.state is State.SPEAKING:
            self._advance(turn, State.IDLE)

    # -- Worker ------------------------------------------------------------

    def _run(self, turn: int, text: str | None, wav: bytes | None) -> None:
        try:
            if text is None:
                text = stt.transcribe(self.config, wav)
                if not text:
                    self._advance(turn, State.IDLE, ("notice", {"text": "לא הצלחתי להבין. נסה שוב."}))
                    return
            if not self._advance(turn, None, ("message", {"role": "user", "text": text})):
                return
            history = self.memory.recent(CONTEXT_MESSAGES) + [{"role": "user", "content": text}]
            answer = brain.think(self.config, history)
            with self._lock:
                if not self._advance(turn, None, ("message", {"role": "assistant", "text": answer})):
                    return
                self.memory.add_exchange(text, answer)
            self._speak(turn, answer)
        except Exception as exc:
            self._fail(turn, exc)

    def _speak(self, turn: int, answer: str) -> None:
        chunks = tts.split_sentences(answer)
        if not chunks:
            self._advance(turn, State.IDLE)
            return
        # Sentences are synthesized in parallel but delivered in order.
        pool = ThreadPoolExecutor(max_workers=3)
        try:
            self._deliver(turn, chunks, pool.map(lambda c: tts.synthesize(self.config, c), chunks))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _deliver(self, turn: int, chunks: list[str], audio_parts: Iterator[bytes]) -> None:
        for index, (chunk, audio) in enumerate(zip(chunks, audio_parts)):
            event = ("speech", {
                "audio": base64.b64encode(audio).decode(),
                "text": chunk,
                "last": index == len(chunks) - 1,
            })
            if not self._advance(turn, State.SPEAKING if index == 0 else None, event):
                return
