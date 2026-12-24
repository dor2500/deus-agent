"""Runs a conversation turn: record, transcribe, think, speak.

Every turn has an id. Starting or cancelling a turn changes the current id, and
work belonging to an older id is discarded, so a late network reply can never
overwrite a newer turn.
"""

import base64
import logging
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from src import brain, shortcuts
from src.audio import local_whisper, speaker, stt, tts
from src.audio.draft import Draft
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
STRANGER = "לא זיהיתי את הקול שלך. אפשר ללחוץ על העין ולדבר, או ללמד אותי אותו שוב בהגדרות."
DOUBT = "לא זיהיתי בוודאות את הקול שלך. אמור במשפט מלא: כן, תעשה את זה. אפשר גם לכתוב כן."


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
        self._phone_turn = 0
        self._recorder: Recorder | None = None
        self._draft: Draft | None = None
        self._on_wake = on_wake
        self._on_nothing = on_nothing
        self._wake: WakeListener | None = None
        self._woken = False
        self._sure = True  # False when the wake phrase still needs the Hebrew model's word.
        self._interrupter = Interrupter(lambda level: emit("duck", level=level), self._interrupt)
        self._called = False  # Called without a request, so one is still expected.
        self._guarded = False  # Whether this recording must be in the user's own voice.
        self._doubted = False  # Whether the last approval came in a voice that was not recognized.
        self._takes: list = []  # Sentences heard so far while learning the user's voice.
        self._unsaved: list[dict] = []  # The conversation of private mode. It is never written down.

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
            # The detail may quote the conversation.
            log.warning("Turn failed: %s", "private mode" if self.config["private"] else error.detail or "configuration")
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
            if self.config["wake_word"] and not self.config["muted"] and local_whisper.installed():
                self._wake = WakeListener(
                    self.config["microphone"], self._wake_up,
                    lambda active: self._emit("wake_status", active=active))
                self._wake.set_active(self.state is State.IDLE)
            else:
                self._emit("wake_status", active=False)

    def apply_privacy(self) -> None:
        """Follow a change of private mode or of the microphone switch."""
        with self._lock:
            if not self.config["private"]:
                self._unsaved = []
            if self.config["muted"] and self.state is State.LISTENING:
                self.cancel()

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

    def listen(self, auto_stop: bool, take_lead: Callable[[], list] | None = None, guarded: bool = False) -> None:
        """guarded marks a recording that no one started by hand, so it may be anybody."""
        with self._lock:
            if self.config["muted"]:
                turn = self._begin(State.IDLE)
                self._advance(turn, None, ("notice", {"text": "המיקרופון מושתק. אפשר לכתוב לי, או להדליק אותו למטה."}))
                return
            turn = self._begin(State.LISTENING)
            try:
                stt.check(self.config)
                self._woken = take_lead is not None
                self._guarded = guarded or self._woken
                # An online service would charge for a draft that is then dropped.
                draft = self._draft = Draft(lambda wav: stt.transcribe(self.config, wav)) if stt.is_local(self.config) else None
                self.get_ready()
                self._recorder = Recorder(
                    self.config["microphone"],
                    on_level=lambda level: self._emit("mic_level", level=round(level, 3)),
                    on_end=lambda: self.finish_listening(turn),
                    take_lead=take_lead,
                    on_pause=draft.start if draft else None,
                )
                self._recorder.auto_stop = auto_stop
            except Exception as exc:
                self._fail(turn, exc)

    def get_ready(self) -> None:
        """A question is coming: start what takes time."""
        threading.Thread(target=brain.warm, args=(self.config,), daemon=True).start()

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
            woken, sure, guarded = self._woken, self._sure, self._guarded
            wav = recorder.stop()
            draft, speech = self._draft, recorder.speech
            if wav is None:
                self._advance(turn, State.IDLE, ("notice", {"text": "לא שמעתי דבר."}))
                if woken:
                    self._on_nothing()
                return
            self._set_state(State.THINKING)
        threading.Thread(target=self._run, args=(turn, None, wav, woken, sure),
                         kwargs={"guarded": guarded, "draft": lambda: draft.text(speech) if draft else None}, daemon=True).start()

    def ask(self, text: str) -> None:
        text = text.strip()[:8000]
        if text:
            turn = self._begin(State.THINKING)
            threading.Thread(target=self._run, args=(turn, text, None), daemon=True).start()

    def cancel(self) -> None:
        self._begin(State.IDLE)

    def hear(self, turn: int, blocks: list[str]) -> None:
        """Microphone audio that arrived while DEUS speaks."""
        if self.state is State.SPEAKING and turn == self._turn and not self.config["muted"]:
            for data in blocks:
                self._interrupter.hear(turn, data)

    def _interrupt(self, turn: int, text: str, wav: bytes) -> bool:
        # Anybody may silence him, but a request has to come from the user.
        if text and not speaker.is_user(self.config, wav, strict=consent.question() is not None):
            return False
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
            if self._advance(turn, State.IDLE) and (called or consent.question()) and not self.config["muted"]:
                self.listen(True, guarded=True)  # Hear the request, or the yes or no, without a wake phrase.

    # -- Worker ------------------------------------------------------------

    def _run(self, turn: int, text: str | None, wav: bytes | None, woken: bool = False,
             sure: bool = True, spoken: bool = False, guarded: bool = False,
             draft: Callable[[], str | None] = lambda: None) -> None:
        voice = None
        began = time.monotonic()
        try:
            if text is None:
                if self._is_stranger(turn, wav, woken, guarded):
                    return
                text = draft()
                if text is None:
                    text = stt.transcribe(self.config, wav)
                log.info("Understood after %.1f s", time.monotonic() - began)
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
            voice = _Voice(self, turn)
            answer = self._reply(turn, text, spoken or wav is not None, voice.hear, shortcuts.run)
            if answer is None:
                return
            log.info("Answered after %.1f s", time.monotonic() - began)
            voice.finish(answer)
        except Exception as exc:
            self._fail(turn, exc)
        finally:
            if voice:
                voice.close()

    def _is_stranger(self, turn: int, wav: bytes, woken: bool, guarded: bool) -> bool:
        """Turn away a voice that is not the user's, where that matters, before writing its words down."""
        asked = consent.question() is not None
        if not (guarded or asked) or speaker.is_user(self.config, wav, strict=asked):
            self._doubted = False
            return False
        # An approval keeps waiting. It is asked for once more, and not forever, as the voice may be a television.
        self._doubted = asked and not self._doubted
        if self._doubted:
            self._speak(turn, DOUBT)
        elif self._advance(turn, State.IDLE, ("notice", {"text": STRANGER})) and woken:
            self._on_nothing()
        return True

    # -- Learning the user's voice -------------------------------------------

    def learn_voice(self, start_over: bool) -> None:
        """Record the sentences one after another. Goes on from the last good one unless told otherwise."""
        with self._lock:
            if start_over:
                self._takes = []
            if self.config["muted"]:
                self._emit("voiceprint", error="המיקרופון מושתק. הדלק אותו ונסה שוב.")
                return
            self._record_sentence(self._begin(State.LISTENING))

    def _record_sentence(self, turn: int) -> None:
        try:
            self._recorder = Recorder(
                self.config["microphone"],
                on_level=lambda level: self._emit("mic_level", level=round(level, 3)),
                on_end=lambda: self._learn_sentence(turn))
            self._recorder.auto_stop = True
        except DeusError as exc:
            self._stop_learning(turn, str(exc))
            return
        self._emit("voiceprint", step=len(self._takes) + 1, of=len(speaker.SENTENCES),
                   sentence=speaker.SENTENCES[len(self._takes)])

    def _stop_learning(self, turn: int, error: str) -> None:
        self._advance(turn, State.IDLE, ("voiceprint", {"error": error}))

    def _learn_sentence(self, turn: int) -> None:
        with self._lock:
            if turn != self._turn or not self._recorder:
                return
            recorder, self._recorder = self._recorder, None
            wav = recorder.stop()
            try:
                take, frames = speaker.embed(wav) if wav else (None, 0)
                error = speaker.problem(self._takes, take, frames) if wav else "לא שמעתי דבר. בדוק את המיקרופון ונסה שוב."
            except Exception:
                log.exception("Could not learn the voice")
                error = "לא הצלחתי ללמוד את הקול. נסה שוב."
            if error:
                self._stop_learning(turn, error)
                return
            self._takes.append(take)
            if len(self._takes) < len(speaker.SENTENCES):
                self._record_sentence(turn)
                return
            speaker.save(self.config, self._takes)
            self._takes = []
            self._advance(turn, State.IDLE, ("voiceprint", {"done": True}))

    def _reply(self, turn: int, text: str, spoken: bool, on_text: Callable[[str], None],
               quick: Callable[[str], str | None] = lambda _text: None) -> str | None:
        """Answer and remember the exchange. None when the turn was replaced meanwhile."""
        private = self.config["private"]
        past = self._unsaved[-CONTEXT_MESSAGES:] if private else self.memory.recent(CONTEXT_MESSAGES)
        history = past + [{"role": "user", "content": text}]
        registry.load_all()
        answer = (self._approval(text, spoken, history) or self._routine(text) or quick(text)
                  or brain.think(self.config, history, on_text))
        looked, screen.looked = screen.looked, False
        with self._lock:
            if not self._advance(turn, None, ("message", {"role": "assistant", "text": answer})):
                return None
            if not private:
                self.memory.add_exchange(text, answer, looked)
            elif self.config["private"]:
                self._unsaved += [{"role": "user", "content": text},
                                  {"role": "assistant", "content": answer, "outside": looked}]
        return answer

    # -- Phone -------------------------------------------------------------

    def answer_phone(self, text: str, spoken: bool, on_text: Callable[[str], None],
                     gone: threading.Event) -> tuple[str, bool] | None:
        """Answer a request from the phone, which speaks the answer itself. None when it was cancelled.

        The second value says whether a yes or a no is expected now.
        """
        with self._lock:
            if self.state not in (State.IDLE, State.ALERT):
                raise DeusError("דאוס באמצע שיחה במחשב. נסה שוב בעוד רגע.")
            if gone.is_set() or not text:
                return None
            turn = self._phone_turn = self._begin(State.THINKING)
        self._advance(turn, None, ("message", {"role": "user", "text": text}))
        try:
            answer = self._reply(turn, text, spoken, on_text)
        finally:
            self._advance(turn, State.IDLE)
        return (answer, bool(consent.question())) if answer else None

    def cancel_phone(self) -> None:
        with self._lock:
            if self._turn == self._phone_turn and self.state is State.THINKING:
                self.cancel()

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
        voice = _Voice(self, turn)
        try:
            voice.finish(answer)
        finally:
            voice.close()


class _Voice:
    """Speaks one answer. The first sentences may start before the rest of the answer exists.

    Sentences are synthesized in parallel but delivered in order.
    """

    def __init__(self, agent: Agent, turn: int):
        self._agent, self._turn = agent, turn
        self._count = 0  # Sentences on their way.
        self._parts: queue.Queue = queue.Queue()
        self._pool: ThreadPoolExecutor | None = None
        self._thread: threading.Thread | None = None
        self._problem: Exception | None = None

    def hear(self, text: str) -> None:
        """The answer so far. Its last sentence may still grow, so it waits."""
        self._add(text, tts.split_sentences(text)[self._count:-1], False)

    def finish(self, answer: str) -> None:
        """The whole answer. Returns once all of it was handed over."""
        chunks = tts.split_sentences(answer)
        if not chunks:
            self._agent._advance(self._turn, State.IDLE)
            return
        # There is always something left, because the last sentence so far is held back.
        self._add(answer, chunks[self._count:] or chunks[-1:], True)
        self._thread.join()
        if self._problem:
            raise self._problem

    def _add(self, text: str, chunks: list[str], ends: bool) -> None:
        if not chunks:
            return
        if not self._thread:
            self._pool = ThreadPoolExecutor(max_workers=3)
            self._thread = threading.Thread(target=self._deliver, daemon=True)
            self._thread.start()
        self._agent._interrupter.speaking = text
        for index, chunk in enumerate(chunks):
            audio = self._pool.submit(tts.synthesize, self._agent.config, chunk)
            self._parts.put((chunk, audio, ends and index == len(chunks) - 1))
        self._count += len(chunks)

    def _deliver(self) -> None:
        first = True
        try:
            while part := self._parts.get():
                chunk, audio, last = part
                event = ("speech", {"audio": base64.b64encode(audio.result()).decode(), "text": chunk, "last": last})
                if not self._agent._advance(self._turn, State.SPEAKING if first else None, event) or last:
                    return
                first = False
        except Exception as exc:
            self._problem = exc

    def close(self) -> None:
        self._parts.put(None)
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)
