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

from src import brain, shortcuts
from src.audio import local_whisper, stt, tts
from src.audio.interrupt import Interrupter
from src.audio.recorder import Recorder
from src.audio.wake import WakeListener, called_by_name, strip_phrase
from src.config import Config
from src.errors import DeusError
from src.memory import Memory
from src.state import State
from tools import agenda, consent, home, mailbox, profile, registry, reminders, routines, screen

log = logging.getLogger(__name__)

CONTEXT_MESSAGES = 24
_GO_ON = ("אישרתי, והפעולה ששאלת עליה כבר בוצעה. אל תחזור עליה. "
          "המשך עכשיו בשלבים שנשארו בבקשה הקודמת שלי, ואם לא נשאר דבר, אמור זאת בקצרה.")
PRESENT = "כן, אני כאן."


class Agent:
    def __init__(self, config: Config, memory: Memory, emit: Callable[..., None],
                 on_wake: Callable[[], None] = lambda: None,
                 on_nothing: Callable[[], None] = lambda: None):
        self.config = config
        self.memory = memory
        profile.bind(config, memory)
        reminders.bind(memory)
        routines.bind(memory)
        for connection in (agenda, mailbox, home):
            connection.bind(config)
        self.state = State.IDLE
        self._emit = emit
        screen.on_look = lambda: emit("looking")
        self._lock = threading.RLock()
        self._turn = 0
        self._recorder: Recorder | None = None
        self._on_wake = on_wake
        self._on_nothing = on_nothing
        self._wake: WakeListener | None = None
        self._woken = False
        self._sure = True  # False when the wake phrase still needs the Hebrew model's word.
        self._interrupter = Interrupter(lambda level: emit("duck", level=level), self._interrupt)
        self._called = False  # Called without a request, so one is still expected.

    # -- Turn bookkeeping --------------------------------------------------

    def _begin(self, state: State) -> int:
        """Invalidate whatever is running and enter a new turn."""
        with self._lock:
            self._turn += 1
            self._called = False
            if self._recorder:
                self._recorder.stop()
                self._recorder = None
            self._set_state(state)
            return self._turn

    def _set_state(self, state: State) -> None:
        self.state = state
        if self._wake:
            self._wake.set_active(state is State.IDLE)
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

    # -- Wake phrase -------------------------------------------------------

    def update_wake_listener(self) -> None:
        """Start, restart or stop background listening to match the settings."""
        with self._lock:
            if self._wake:
                self._wake.close()
                self._wake = None
            if self.config["wake_word"] and local_whisper.installed():
                self._wake = WakeListener(
                    self.config["microphone"], self._wake_up,
                    lambda active: self._emit("wake_status", active=active))
                self._wake.set_active(self.state is State.IDLE)
            else:
                self._emit("wake_status", active=False)

    def is_waking(self) -> bool:
        return self._wake is not None

    def _wake_up(self) -> None:
        with self._lock:
            if self.state is not State.IDLE or not self._wake:
                return
            self._sure = self._wake.sure
            self._emit("wake")
            self.listen(True, self._wake.take)
        self._on_wake()

    # -- Commands from the UI ----------------------------------------------

    def listen(self, auto_stop: bool, take_lead: Callable[[], list] | None = None) -> None:
        with self._lock:
            turn = self._begin(State.LISTENING)
            try:
                stt.check(self.config)
                self._woken = take_lead is not None
                self._recorder = Recorder(
                    self.config["microphone"],
                    on_level=lambda level: self._emit("mic_level", level=round(level, 3)),
                    on_end=lambda: self.finish_listening(turn),
                    take_lead=take_lead,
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
            woken, sure = self._woken, self._sure
            wav = recorder.stop()
            if wav is None:
                self._advance(turn, State.IDLE, ("notice", {"text": "לא שמעתי דבר."}))
                if woken:
                    self._on_nothing()
                return
            self._set_state(State.THINKING)
        threading.Thread(target=self._run, args=(turn, None, wav, woken, sure), daemon=True).start()

    def ask(self, text: str) -> None:
        text = text.strip()[:8000]
        if text:
            turn = self._begin(State.THINKING)
            threading.Thread(target=self._run, args=(turn, text, None), daemon=True).start()

    def cancel(self) -> None:
        self._begin(State.IDLE)

    def hear(self, turn: int, blocks: list[str]) -> None:
        """Microphone audio that arrived while DEUS speaks."""
        if self.state is State.SPEAKING and turn == self._turn:
            for data in blocks:
                self._interrupter.hear(turn, data)

    def _interrupt(self, turn: int, text: str) -> bool:
        with self._lock:
            if self.state is not State.SPEAKING or turn != self._turn:
                return False
            log.info("Stopped by the user")
            if not text:
                self.cancel()
                return True
            turn = self._begin(State.THINKING)
        threading.Thread(target=self._run, args=(turn, text, None), kwargs={"spoken": True}, daemon=True).start()
        return True

    def speech_finished(self, turn: int) -> None:
        if self.state is State.SPEAKING:
            called, self._called = self._called, False
            if self._advance(turn, State.IDLE) and (called or consent.question()):
                self.listen(True)  # Hear the request, or the yes or no, without a wake phrase.

    # -- Worker ------------------------------------------------------------

    def _run(self, turn: int, text: str | None, wav: bytes | None, woken: bool = False,
             sure: bool = True, spoken: bool = False) -> None:
        try:
            if text is None:
                text = stt.transcribe(self.config, wav)
                if woken and not sure and not called_by_name(text):
                    # Somebody only mentioned him. The words are dropped here.
                    log.info("Not a call after all")
                    if self._advance(turn, State.IDLE):
                        self._on_nothing()
                    return
                # A routine may be a greeting, such as "good morning DEUS".
                if woken and text and not routines.find(text):
                    text = strip_phrase(text)
                    if not text:
                        self._called = True
                        self._speak(turn, PRESENT)
                        return
                if not text:
                    self._advance(turn, State.IDLE, ("notice", {"text": "לא הצלחתי להבין. נסה שוב."}))
                    return
            if not self._advance(turn, None, ("message", {"role": "user", "text": text})):
                return
            history = self.memory.recent(CONTEXT_MESSAGES) + [{"role": "user", "content": text}]
            registry.load_all()
            answer = (self._approval(text, spoken or wav is not None, history) or self._routine(text) or shortcuts.run(text)
                      or brain.think(self.config, history))
            looked, screen.looked = screen.looked, False
            with self._lock:
                if not self._advance(turn, None, ("message", {"role": "assistant", "text": answer})):
                    return
                self.memory.add_exchange(text, answer, looked)
            self._speak(turn, answer)
        except Exception as exc:
            self._fail(turn, exc)

    def _approval(self, text: str, spoken: bool, history: list[dict]) -> str | None:
        """Handle a yes or a no, and carry on with a task that was waiting for it."""
        answer = consent.answer(text, spoken)
        if answer != consent.DONE or not consent.unfinished:
            return answer
        consent.unfinished = False
        return brain.think(self.config, history[:-1] + [{"role": "user", "content": _GO_ON}])

    def _routine(self, text: str) -> str | None:
        """Run a saved routine. None when these words are not one."""
        routine = routines.find(text)
        if not routine:
            return None
        screen.forget()  # The user approved these actions when saving them.
        said, question = routines.run(routine)
        if question:
            said += " " + brain.think(self.config, [{"role": "user", "content": question}])
        return said.strip()

    def announce(self, text: str, missed_at: str) -> bool:
        """Speak a reminder, or run the routine it names. False while DEUS is busy."""
        with self._lock:
            if self.state not in (State.IDLE, State.ALERT) or consent.question():
                return False
            turn = self._begin(State.THINKING)
        self._on_wake()
        self._emit("wake")
        threading.Thread(target=self._announce, args=(turn, text, missed_at), daemon=True).start()
        return True

    def _announce(self, turn: int, text: str, missed_at: str) -> None:
        try:
            # A routine that was missed is not worth starting hours later.
            said = self._routine(text) if not missed_at else None
            said = said or (f"הייתה לך תזכורת לשעה {missed_at}: {text}." if missed_at else f"תזכורת: {text}.")
            if self._advance(turn, None, ("message", {"role": "assistant", "text": said})):
                self._speak(turn, said)
        except Exception as exc:
            self._fail(turn, exc)

    def _speak(self, turn: int, answer: str) -> None:
        chunks = tts.split_sentences(answer)
        if not chunks:
            self._advance(turn, State.IDLE)
            return
        self._interrupter.speaking = answer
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
