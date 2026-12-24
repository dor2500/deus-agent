"""Hebrew speech recognition on this computer, with ivrit-ai's Whisper model.

A copy already in the Hugging Face cache is used as is. Otherwise the model is
downloaded once, when the user asks for it.
"""

import io
import logging
import os
import sys
import threading
import types
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from src import downloads
from src.errors import DeusError
from src.paths import data_dir

log = logging.getLogger(__name__)

WEIGHTS = "model.bin"


@dataclass(frozen=True)
class Model:
    folder: str
    repo: str
    revision: str
    size: int
    sha256: str
    files: dict[str, tuple[int, str]]  # Size and SHA-256 of the small files.


HEBREW = Model(
    "whisper-he", "ivrit-ai/whisper-large-v3-turbo-ct2", "72ad623a37947395efcc3933132353790e5a12f5",
    1617884968, "db2a2265aa012c16c7db9edda3d699c99f984efdd3f2e22a72a8ce7e9720f3a2",
    {"config.json": (1405, "c805eff43fc2a1d00d5cfa315e4b2230895f34994257c185959808a116e7c4f0"),
     "preprocessor_config.json": (357, "654cf18d3e163b948ceaf9766da56ce0b52de265d58673cf61c9376f126bd499"),
     "tokenizer.json": (2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
     "vocabulary.json": (1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1")})
# Tiny and fast. Used only to spot the wake phrase.
WAKE = Model(
    "whisper-wake", "Systran/faster-whisper-tiny.en", "0d3d19a32d3338f10357c0889762bd8d64bbdeba",
    75537502, "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a",
    {"config.json": (2317, "14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5"),
     "tokenizer.json": (2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
     "vocabulary.txt": (422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf")})
MODELS = (WAKE, HEBREW)
RATE = 16000

_model = None
_model_lock = threading.Lock()


_FULL = 3000  # Frames of 10 ms.
_hearing = threading.Lock()


def _url(model: Model, name: str) -> str:
    return f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{name}"


def _is_complete(model: Model, folder: Path) -> bool:
    try:
        return (folder / WEIGHTS).stat().st_size == model.size and all(
            (folder / name).exists() for name in model.files)
    except OSError:
        return False


def _own_folder(model: Model) -> Path:
    return data_dir() / "models" / model.folder


def find(model: Model = HEBREW) -> Path | None:
    home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    cache = home / "hub" / ("models--" + model.repo.replace("/", "--")) / "snapshots" / model.revision
    folders = (_own_folder(model), cache)
    return next((folder for folder in folders if _is_complete(model, folder)), None)


def installed() -> bool:
    return all(find(model) for model in MODELS)


def download(model: Model, on_bytes: Callable[[int], None]) -> None:
    folder = _own_folder(model)
    for name, (size, sha256) in model.files.items():
        downloads.fetch(_url(model, name), folder / name, size, sha256, lambda _have: None)
    downloads.fetch(_url(model, WEIGHTS), folder / WEIGHTS, model.size, model.sha256, on_bytes)


def _open(folder: Path, threads: int):
    # faster-whisper imports PyAV only to decode files. DEUS passes raw samples,
    # so an empty stand-in keeps 30 MB out of the executable.
    sys.modules.setdefault("av", types.ModuleType("av"))
    from faster_whisper import WhisperModel

    class ShortWindow(WhisperModel):
        """Whisper always works on 30 seconds, mostly silence that was added. This skips most of the silence."""
        frames = _FULL

        def encode(self, features):
            return super().encode(features[..., :self.frames])

    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    return ShortWindow(str(folder), device="cpu", compute_type="int8", cpu_threads=threads)


def _load():
    global _model
    with _model_lock:
        if _model is None:
            folder = find()
            if folder is None:
                raise DeusError("זיהוי הדיבור עוד לא הותקן. אפשר להוריד אותו בהגדרות.")
            _model = _open(folder, min(12, max(4, (os.cpu_count() or 8) // 2)))
            log.info("Local speech model loaded")
        return _model


def load_wake_model():
    folder = find(WAKE)
    if folder is None:
        raise DeusError("זיהוי הדיבור עוד לא הותקן. אפשר להוריד אותו בהגדרות.")
    return _open(folder, 4)


def hear_phrase(model, samples: np.ndarray) -> str:
    """Rough English spelling of the first words, for matching the wake phrase."""
    segments, _ = model.transcribe(
        samples.astype(np.float32) / 32768, language="en", beam_size=1, without_timestamps=True,
        condition_on_previous_text=False, max_new_tokens=12, hotwords="Hey Deus")
    return " ".join(segment.text.strip() for segment in segments)


def preload() -> None:
    """Load in the background, so the first question is not slower than the rest."""
    def work():
        try:
            _load()
        except Exception:
            log.exception("Local speech model could not be loaded")

    if find():
        threading.Thread(target=work, daemon=True).start()


def transcribe(wav: bytes) -> str:
    with wave.open(io.BytesIO(wav)) as file:
        if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("expected 16 kHz mono 16-bit audio")
        samples = np.frombuffer(file.readframes(file.getnframes()), np.int16)
    model = _load()
    with _hearing:
        model.frames = window(len(samples) / RATE)
        segments, _ = model.transcribe(
            samples.astype(np.float32) / 32768, language="he", beam_size=1,
            without_timestamps=True, condition_on_previous_text=False)
        # Whisper tends to hear a hesitant "thank you" in plain noise.
        return " ".join(
            s.text.strip() for s in segments
            if not (s.avg_logprob < -0.5 and s.text.strip(" .!") in ("תודה", "תודה רבה"))
        ).strip()


def window(seconds: float) -> int:
    """How much to work on. With less silence than this, short words come out repeated."""
    return min(_FULL, max(800, int(seconds * 100) + 200))
