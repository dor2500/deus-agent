"""Connection between Python and the page.

JavaScript calls the public methods of Api. Python sends events through
EventBus, whose single thread keeps them ordered.
"""

import ctypes
import json
import logging
import queue
import socket
import threading
from ctypes import wintypes

from src import brain, updates
from src.agent import Agent
from src.audio import local_voice, local_whisper, models, stt, windows_voice
from src.audio.recorder import list_microphones
from src.config import Config
from src.errors import DeusError
from src.memory import Memory
from tools import computer

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1280, 720
_UPDATE_CHECK_SECONDS = 6 * 60 * 60
_TOPMOST, _NOT_TOPMOST = -1, -2
_KEEP_PLACE = 0x0001 | 0x0002 | 0x0010  # Same size, same position, no activation.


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
        self._agent = Agent(config, memory, bus.emit, self._on_wake)
        self._window = None
        self._minimized = False
        self._updating = threading.Lock()

    def _on_wake(self) -> None:
        # Brings a minimized window back, so the eye is visible while listening.
        if self._window and self._minimized:
            self._window.restore()

    def _attach(self, window) -> None:
        self._window = window
        window.events.minimized += lambda: self._set_minimized(True)
        window.events.restored += lambda: self._set_minimized(False)
        # pywebview sizes the window before removing its frame, which shrinks it.
        window.resize(WIDTH, HEIGHT)
        self._bus.start(window)
        threading.Thread(target=self._watch_network, daemon=True).start()

    def _set_minimized(self, minimized: bool) -> None:
        self._minimized = minimized

    def _watch_network(self) -> None:
        previous = None
        while True:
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
        stt.preload(self._config)
        local_voice.preload()
        self._agent.update_wake_listener()
        threading.Thread(target=computer.apps, daemon=True).start()
        threading.Thread(target=self._watch_updates, daemon=True).start()
        return {"settings": self._settings(), "history": self._memory.recent(200)}

    def _settings(self) -> dict:
        return self._config.public() | {
            "ready": brain.ready(self._config),
            "installed": brain.installed(),
            "facts": self._memory.facts(),
            "local_speech": local_whisper.installed(),
            "missing_mb": models.missing_mb(),
            "windows_voice": windows_voice.is_installed(),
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

    # -- Updates -----------------------------------------------------------

    def _watch_updates(self) -> None:
        updates.clean_up()
        while True:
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
            updates.start_installer(setup)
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
            before = self._config["wake_word"], self._config["microphone"]
            self._config.update(changes)
            if before != (self._config["wake_word"], self._config["microphone"]):
                self._agent.update_wake_listener()
        return self._settings()

    def get_settings(self) -> dict:
        return self._settings()

    def forget_fact(self, fact_id: int) -> None:
        self._memory.delete_fact(int(fact_id))

    def clear_history(self) -> None:
        self._memory.clear()

    # -- Conversation ------------------------------------------------------

    def listen(self, auto_stop: bool) -> None:
        self._agent.listen(bool(auto_stop))

    def enable_auto_stop(self) -> None:
        self._agent.enable_auto_stop()

    def finish_listening(self) -> None:
        self._agent.finish_listening()

    def ask(self, text: str) -> None:
        self._agent.ask(str(text))

    def cancel(self) -> None:
        self._agent.cancel()

    def speech_finished(self, turn: int) -> None:
        self._agent.speech_finished(turn)

    # -- Window ------------------------------------------------------------

    def set_on_top(self, enabled: bool) -> None:
        # pywebview changes this from the wrong thread while holding the Python
        # lock, and the window freezes. A direct call releases the lock.
        handle = wintypes.HWND(self._window.native.Handle.ToInt64())
        ctypes.windll.user32.SetWindowPos(
            handle, wintypes.HWND(_TOPMOST if enabled else _NOT_TOPMOST), 0, 0, 0, 0, _KEEP_PLACE)
        self._config.update({"always_on_top": bool(enabled)})

    def minimize(self) -> None:
        self._window.minimize()

    def close(self) -> None:
        self._agent.cancel()
        # Deferred, so this call can return to the page before it disappears.
        threading.Timer(0.05, self._window.destroy).start()
