"""Connection between Python and the page.

JavaScript calls the public methods of Api. Python sends events through
EventBus, whose single thread keeps them ordered.
"""

import base64
import json
import logging
import queue
import socket
import threading

import requests

from native import MAC, voice
from native import tray
from native import window as window_system
from src import brain, privacy, terms, updates
from src.agent import Agent
from src.audio import local_voice, local_whisper, models, speaker, stt
from src.audio.recorder import list_microphones
from src.clock import Clock
from src.config import Config
from src.errors import DeusError
from src.memory import Memory
from src.paths import resource_root
from src.phone import PhoneLink
from tools import agenda, camera, computer, home, mailbox, reminders

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1280, 720
_UPDATE_CHECK_SECONDS = 6 * 60 * 60
_CAMERA_SECONDS = 15  # Some cameras need several seconds to start.


class EventBus:
    def __init__(self):
        self._queue: queue.Queue[dict] = queue.Queue()
        self._ready = threading.Event()

    def emit(self, name: str, **payload) -> None:
        self._queue.put({"name": name, **payload})

    def page_ready(self) -> None:
        self._ready.set()

    def start(self, window) -> None:
        threading.Thread(target=self._pump, args=(window,), daemon=True).start()

    def _pump(self, window) -> None:
        self._ready.wait()
        while True:
            batch = [self._queue.get()]
            while not self._queue.empty():
                batch.append(self._queue.get_nowait())
            # Only the newest microphone level in a batch matters.
            levels = [e for e in batch if e["name"] == "mic_level"]
            batch = [e for e in batch if e["name"] != "mic_level"] + levels[-1:]
            try:
                window.run_js(f"window.deus.receive({json.dumps(batch)})")
            except Exception:
                log.exception("Could not deliver events to the page")


class Api:
    """Methods callable from JavaScript. Private names are not exposed."""

    def __init__(self, config: Config, memory: Memory, bus: EventBus):
        self._config = config
        self._memory = memory
        self._bus = bus
        self._agent = Agent(config, memory, bus.emit, self._on_wake, self._on_nothing)
        self._clock = Clock(memory, self._agent.announce)
        self._phone = PhoneLink(config, self._agent, updates.current(), lambda: bus.emit("phone_paired"))
        self._window = None
        self._tray = None
        self._hidden = False
        self._came_for_wake = False
        self._pictures: queue.Queue[tuple[int, str, str]] = queue.Queue()
        self._picture_id = 0
        camera.is_on = lambda: config["camera"]
        camera._take = self._take_picture
        self._updating = threading.Lock()
        self._learning = threading.Lock()
        self._wants_voice = False  # Whether the page still waits to teach the voice.
        self._started = False

    def _on_wake(self) -> None:
        # Brings the window back from the tray, so the eye is visible while listening.
        self._came_for_wake = self._hidden
        if self._hidden:
            self._show()

    def _on_nothing(self) -> None:
        # Woken by mistake, or for nothing: back to the tray, if he came from there.
        if self._came_for_wake:
            self.minimize()

    def _attach(self, window) -> None:
        self._window = window
        # This runs beside the window's own thread, which may not have made it yet.
        window.events.shown.wait()
        # pywebview sizes the window before removing its frame, which shrinks it, and does not
        # keep it clear of the taskbar. This also fits it to a small or scaled screen.
        self._place()
        window_system.on_screen_change(window, lambda: self._place(only_if_outside=True))
        self._tray = tray.Tray(
            window, str(resource_root() / "assets" / "deus_eye.ico"), self._show, self.close,
            self.minimize, self._set_visible)
        self._bus.start(window)

    def _set_visible(self, visible: bool) -> None:
        self._hidden = not visible
        self._bus.emit("visible", visible=visible)

    def _show(self) -> None:
        self._tray.show(self._config["always_on_top"])

    def _watch_network(self) -> None:
        previous = None
        while True:
            if self._config["local_only"]:
                # Not even a sign of life goes out.
                if previous != "local":
                    self._bus.emit("network", online=None)
                    previous = "local"
                threading.Event().wait(5)
                continue
            try:
                socket.create_connection(("speech.platform.bing.com", 443), timeout=4).close()
                online = True
            except OSError:
                online = False
            if online != previous:
                self._bus.emit("network", online=online)
                previous = online
            threading.Event().wait(20)

    # -- Startup and settings ----------------------------------------------

    def ready(self) -> dict:
        self._bus.page_ready()
        self._start()
        return {"settings": self._settings(), "history": self._memory.recent(200)}

    def accept_terms(self) -> None:
        self._config.update({"terms": terms.version()})
        self._start()

    def _start(self) -> None:
        """Nothing listens, looks or connects before the user agreed to the terms."""
        if self._started or not terms.accepted(self._config):
            return
        self._started = True
        self._memory.drop_older(self._config["keep_days"])
        threading.Thread(target=self._watch_network, daemon=True).start()
        stt.preload(self._config)
        local_voice.preload()
        speaker.preload(self._config)
        self._agent.update_wake_listener()
        self._clock.start()
        threading.Thread(target=self._follow_phone, daemon=True).start()
        threading.Thread(target=computer.apps, daemon=True).start()
        threading.Thread(target=self._watch_updates, daemon=True).start()

    def _follow_phone(self) -> str:
        """Open or close the connection to the phone. Returns what went wrong, if anything."""
        try:
            self._phone.follow_settings()
        except DeusError as exc:
            log.warning("Phone connection: %s", exc.detail or exc)
            self._config.update({"phone_link": False})
            return str(exc)
        return ""

    def switch_phone(self, enabled: bool) -> dict:
        self._config.update({"phone_link": bool(enabled)})
        return {"error": self._follow_phone(), "settings": self._settings()}

    def pair_phone(self) -> dict:
        try:
            return self._phone.offer()
        except DeusError as exc:
            return {"error": str(exc)}

    def remove_phone(self, number: int) -> None:
        self._phone.store.remove(int(number))

    def _settings(self) -> dict:
        return self._config.public() | {
            "ready": brain.ready(self._config),
            "installed": brain.installed(),
            "facts": self._memory.facts(),
            "reminders": self._memory.reminders(),
            "routines": [{"id": r["id"], "phrase": r["phrase"]} for r in self._memory.routines()],
            "local_speech": local_whisper.installed(),
            "missing_mb": models.missing_mb(),
            "system_voice": voice.is_installed(),
            "mac": MAC,
            "phones": self._phone.store.phones(),
            "terms_accepted": terms.accepted(self._config),
        }

    def download_speech(self) -> None:
        threading.Thread(target=self._download_speech, daemon=True).start()

    def _download_speech(self) -> None:
        try:
            models.download(lambda percent: self._bus.emit("speech_model", percent=percent))
        except DeusError as exc:
            log.warning("Speech model download failed: %s", exc.detail or exc)
            self._bus.emit("speech_model", error=str(exc))
            return
        self._bus.emit("speech_model", percent=100)
        stt.preload(self._config)
        local_voice.preload()
        self._agent.update_wake_listener()

    def learn_voice(self, start_over: bool) -> None:
        """Teach DEUS the user's voice. The first time, this also downloads the small model for it."""
        self._wants_voice = True
        threading.Thread(target=self._learn_voice, args=(bool(start_over),), daemon=True).start()

    def stop_learning(self) -> None:
        self._wants_voice = False
        self._agent.cancel()

    def _learn_voice(self, start_over: bool) -> None:
        if not self._learning.acquire(blocking=False):
            return
        try:
            if not speaker.installed():
                self._agent.cancel()
                self._bus.emit("voiceprint", percent=0)
                speaker.download(lambda have: self._bus.emit("voiceprint", percent=have * 100 // speaker.SIZE))
            if self._wants_voice:
                self._agent.learn_voice(start_over)
        except DeusError as exc:
            log.warning("Voice recognition download failed: %s", exc.detail or exc)
            self._bus.emit("voiceprint", error=str(exc))
        except (requests.RequestException, OSError) as exc:
            log.warning("Voice recognition download failed: %r", exc)
            self._bus.emit("voiceprint", error="ההורדה נקטעה. נסה שוב, והיא תמשיך מאותה נקודה.")
        finally:
            self._learning.release()

    # -- Updates -----------------------------------------------------------

    def _watch_updates(self) -> None:
        updates.clean_up()
        while True:
            self._memory.drop_older(self._config["keep_days"])
            found = self.check_update()
            if found.get("version"):
                self._bus.emit("update", **found)
            threading.Event().wait(_UPDATE_CHECK_SECONDS)

    def check_update(self) -> dict:
        try:
            release = updates.find()
        except DeusError as exc:
            log.warning("Update check failed: %s", exc.detail or exc)
            return {"error": str(exc)}
        return {"version": release.version if release else ""}

    def install_update(self) -> None:
        threading.Thread(target=self._install_update, daemon=True).start()

    def _install_update(self) -> None:
        if not self._updating.acquire(blocking=False):
            return
        try:
            release = updates.find()
            if not release:
                self._bus.emit("update", version="")
                return
            if not updates.is_installed():
                computer._open(updates.PAGE)
                self._bus.emit("update", version=release.version, opened=True)
                return
            self._bus.emit("update", percent=0)
            setup = updates.download(release, lambda percent: self._bus.emit("update", percent=percent))
            updates.start_installer(setup, release.sha256)
            self._bus.emit("update", percent=100)
            log.info("Updating to %s", release.version)
            self.close()
        except DeusError as exc:
            log.warning("Update failed: %s", exc.detail or exc)
            self._bus.emit("update", error=str(exc))
        finally:
            self._updating.release()

    def get_microphones(self) -> list[str]:
        return list_microphones()

    def save_settings(self, changes: dict) -> dict:
        if isinstance(changes, dict):
            listening = lambda: [self._config[key] for key in ("wake_word", "microphone", "muted")]
            before = listening()
            self._config.update(changes)
            self._agent.apply_privacy()
            self._memory.drop_older(self._config["keep_days"])
            if self._started and before != listening():
                self._agent.update_wake_listener()
        return self._settings()

    def get_settings(self) -> dict:
        return self._settings()

    def get_privacy(self) -> dict:
        return privacy.report(self._config, self._memory, len(self._phone.store.phones()))

    def erase_everything(self) -> None:
        """Delete all that DEUS knows and keeps, and close."""
        self._agent.cancel()
        self._phone.stop()
        self._phone.store.erase()
        privacy.erase(self._config, self._memory)
        self.close()

    def check_connection(self, name: str) -> dict:
        """Try the calendar, the mail or the home devices with the saved details."""
        try:
            return {"text": {"calendar": agenda, "mail": mailbox, "home": home}[name].check()}
        except DeusError as exc:
            log.warning("Connection %s failed: %s", name, exc.detail or type(exc).__name__)
            return {"error": str(exc)}

    def forget_fact(self, fact_id: int) -> None:
        self._memory.delete_fact(int(fact_id))

    def delete_reminder(self, reminder_id: int) -> None:
        self._memory.delete_reminder(int(reminder_id))
        reminders.changed()

    def delete_routine(self, routine_id: int) -> None:
        self._memory.delete_routine(int(routine_id))

    def clear_history(self) -> None:
        self._memory.clear()

    # -- Conversation ------------------------------------------------------

    def listen(self, auto_stop: bool) -> None:
        self._agent.listen(bool(auto_stop))

    def enable_auto_stop(self) -> None:
        self._agent.enable_auto_stop()

    def finish_listening(self) -> None:
        self._agent.finish_listening()

    def get_ready(self) -> None:
        """The user began to write."""
        self._agent.get_ready()

    def ask(self, text: str) -> None:
        self._agent.ask(str(text))

    def cancel(self) -> None:
        self._agent.cancel()

    def hear(self, turn: int, blocks: list[str]) -> None:
        self._agent.hear(int(turn), blocks)

    def speech_finished(self, turn: int) -> None:
        self._agent.speech_finished(turn)

    # -- Camera ------------------------------------------------------------

    def _take_picture(self) -> bytes:
        self._picture_id += 1
        self._bus.emit("camera", id=self._picture_id)
        while True:
            try:
                number, data, problem = self._pictures.get(timeout=_CAMERA_SECONDS)
            except queue.Empty:
                raise OSError("the camera did not answer") from None
            if number == self._picture_id:  # Not a late answer to an earlier request.
                break
        if problem:
            raise OSError(problem)
        return base64.b64decode(data)

    def camera_picture(self, number: int, data: str, problem: str) -> None:
        self._pictures.put((number, data, problem))

    # -- Window ------------------------------------------------------------

    def _place(self, only_if_outside: bool = False) -> None:
        window_system.place(self._window, self._config["fullscreen"], WIDTH, HEIGHT, only_if_outside)

    def set_fullscreen(self, enabled: bool) -> None:
        """Cover the whole screen, taskbar included, or go back to a window. Remembered for next time."""
        self._config.update({"fullscreen": bool(enabled)})
        self._place()

    def set_on_top(self, enabled: bool) -> None:
        window_system.set_on_top(self._window, bool(enabled))
        self._config.update({"always_on_top": bool(enabled)})

    def minimize(self) -> None:
        """Hide in the tray, where DEUS keeps listening."""
        self._tray.hide("אמור \"דאוס\" כדי להעיר אותי, או לחץ על הסמל."
                        if self._agent.is_waking() else "לחיצה על הסמל פותחת אותי.")

    def close(self) -> None:
        self._agent.cancel()
        # Deferred, so this call can return to the page before it disappears.
        threading.Timer(0.05, self._window.destroy).start()
