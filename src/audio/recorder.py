"""Microphone capture with live level metering and automatic stop on silence."""

import io
import logging
import threading
import wave
from typing import Callable

import numpy as np
import sounddevice as sd

from src.errors import DeusError

log = logging.getLogger(__name__)

RATE = 16000
BLOCK = 512  # 32 ms
BLOCK_SECONDS = BLOCK / RATE
SILENCE_SECONDS = 1.0
PAUSE_SECONDS = 0.2  # Long enough to be worth a draft.
NO_SPEECH_SECONDS = 8.0
MAX_SECONDS = 60.0
WAKE_PHRASE_SECONDS = 1.35


def list_microphones() -> list[str]:
    """Input device names. The first audio system, MME or Core Audio, resamples to any rate.

    MME cuts names at 31 characters, sometimes after a space, which the settings do not keep.
    """
    try:
        return [d["name"].strip() for d in sd.query_devices(kind=None)
                if d["hostapi"] == 0 and d["max_input_channels"] > 0]
    except sd.PortAudioError:
        return []


def _find_device(name: str) -> int | None:
    if name:
        for index, device in enumerate(sd.query_devices()):
            if device["name"].strip() == name.strip() and device["hostapi"] == 0 and device["max_input_channels"]:
                return index
        log.warning("Saved microphone is missing, using the system default")
    return None


def loudness(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean((block / 32768.0) ** 2)))


def open_stream(device: str, on_block: Callable[[np.ndarray], None]) -> sd.InputStream:
    def callback(data, _frames, _time, status):
        if status:
            log.debug("Audio input status: %s", status)
        on_block(data[:, 0].copy())

    try:
        stream = sd.InputStream(
            samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16",
            device=_find_device(device), callback=callback,
        )
        stream.start()
        return stream
    except (sd.PortAudioError, ValueError) as exc:
        raise DeusError("לא ניתן לגשת למיקרופון. בחר מיקרופון אחר בהגדרות.", str(exc)) from exc


class SilenceDetector:
    """Decides when an utterance has ended, from per-block RMS levels."""

    def __init__(self):
        self.noise = 0.004
        self.elapsed = 0.0
        self.quiet = 0.0
        self.speech = 0.0

    def feed(self, rms: float) -> bool:
        self.elapsed += BLOCK_SECONDS
        if rms > max(0.010, self.noise * 3):
            self.speech += BLOCK_SECONDS
            self.quiet = 0.0
        else:
            self.quiet += BLOCK_SECONDS
            self.noise += (rms - self.noise) * 0.05
        if self.has_speech:
            return self.quiet >= SILENCE_SECONDS
        return self.elapsed >= NO_SPEECH_SECONDS

    @property
    def has_speech(self) -> bool:
        return self.speech >= 0.2


class Recorder:
    def __init__(
        self,
        device: str,
        on_level: Callable[[float], None],
        on_end: Callable[[], None],
        take_lead: Callable[[], list[np.ndarray]] | None = None,
        on_pause: Callable[[bytes, float], None] | None = None,
    ):
        """on_end fires once, from its own thread, when recording should stop.

        take_lead returns audio captured before this recorder existed. It is
        called once the new stream runs, so no word is lost in between.
        on_pause gets the recording so far, and its seconds of speech, at each short silence.
        """
        self.auto_stop = False
        self._blocks: list[np.ndarray] = []
        self._detector = SilenceDetector()
        self._on_level = on_level
        self._on_end = on_end
        self._on_pause = on_pause
        self._paused_at = 0.0  # Seconds of speech at the last pause.
        self._ended = False
        self._stream = open_stream(device, self._on_block)
        if take_lead:
            lead = take_lead()
            self._blocks[:0] = lead
            # Speech after the wake phrase already counts as the command.
            for block in lead[int(WAKE_PHRASE_SECONDS / BLOCK_SECONDS):]:
                self._detector.feed(loudness(block))

    def _on_block(self, block: np.ndarray) -> None:
        self._blocks.append(block)
        rms = loudness(block)
        self._on_level(min(1.0, rms * 9) ** 0.6)
        detector = self._detector
        if (self._on_pause and detector.has_speech and detector.quiet >= PAUSE_SECONDS
                and detector.speech != self._paused_at and not self._ended):
            self._paused_at = detector.speech
            threading.Thread(target=self._on_pause, args=(self._wav(), detector.speech), daemon=True).start()
        finished = self._detector.feed(rms) and self.auto_stop
        if (finished or self._detector.elapsed >= MAX_SECONDS) and not self._ended:
            self._ended = True
            threading.Thread(target=self._on_end, daemon=True).start()

    def stop(self) -> bytes | None:
        """Close the stream. Returns WAV bytes, or None if nobody spoke."""
        self._ended = True
        self._stream.close()
        if not self._detector.has_speech:
            return None
        return self._wav()

    @property
    def speech(self) -> float:
        return self._detector.speech

    def _wav(self) -> bytes:
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(np.concatenate(self._blocks).tobytes())
        return output.getvalue()
