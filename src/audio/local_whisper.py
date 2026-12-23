"""Hebrew speech recognition on this computer, with ivrit-ai's Whisper model.

A copy already in the Hugging Face cache is used as is. Otherwise the model is
downloaded once, when the user asks for it.
"""

import hashlib
import io
import logging
import os
import shutil
import sys
import threading
import types
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import requests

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
    files: tuple[str, ...]


HEBREW = Model(
    "whisper-he", "ivrit-ai/whisper-large-v3-turbo-ct2", "72ad623a37947395efcc3933132353790e5a12f5",
    1617884968, "db2a2265aa012c16c7db9edda3d699c99f984efdd3f2e22a72a8ce7e9720f3a2",
    ("config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"))
# Tiny and fast. Used only to spot the wake phrase.
WAKE = Model(
    "whisper-wake", "Systran/faster-whisper-tiny.en", "0d3d19a32d3338f10357c0889762bd8d64bbdeba",
    75537502, "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a",
    ("config.json", "tokenizer.json", "vocabulary.txt"))
MODELS = (WAKE, HEBREW)
RATE = 16000

_model = None
_model_lock = threading.Lock()
_download_lock = threading.Lock()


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


def download(on_progress: Callable[[int], None]) -> None:
    """Fetch missing models, resuming partial files. on_progress gets a percentage."""
    if not _download_lock.acquire(blocking=False):
        return
    try:
        for model in MODELS:
            if not find(model):
                _download_model(model, on_progress if model is HEBREW else lambda _percent: None)
    except (requests.RequestException, OSError) as exc:
        raise DeusError("ההורדה נקטעה. לחיצה נוספת תמשיך מאותה נקודה.", repr(exc)) from exc
    finally:
        _download_lock.release()


def _download_model(model: Model, on_progress: Callable[[int], None]) -> None:
    folder = _own_folder(model)
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (WEIGHTS + ".part")
    have = partial.stat().st_size if partial.exists() else 0
    if shutil.disk_usage(folder).free < model.size - have + 500_000_000:
        raise DeusError("אין מספיק מקום פנוי בדיסק. נדרשים כשני ג'יגה-בייט.")
    for name in model.files:
        response = requests.get(_url(model, name), timeout=30)
        response.raise_for_status()
        (folder / name).write_bytes(response.content)
    if have < model.size:
        _download_weights(model, partial, have, on_progress)
    with partial.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    if digest != model.sha256:
        partial.unlink()
        raise DeusError("הקובץ שירד פגום. נסה להוריד שוב.", f"sha256 {digest}")
    partial.replace(folder / WEIGHTS)


def _download_weights(
    model: Model, partial: Path, have: int, on_progress: Callable[[int], None]
) -> None:
    headers = {"Range": f"bytes={have}-"} if have else {}
    with requests.get(_url(model, WEIGHTS), headers=headers, stream=True, timeout=30) as response:
        response.raise_for_status()
        if response.status_code != 206:
            have = 0
        shown = -1
        with partial.open("ab" if have else "wb") as file:
            for block in response.iter_content(1 << 20):
                file.write(block)
                have += len(block)
                percent = min(99, have * 100 // model.size)
                if percent != shown:
                    on_progress(percent)
                    shown = percent


def _open(folder: Path, threads: int):
    # faster-whisper imports PyAV only to decode files. DEUS passes raw samples,
    # so an empty stand-in keeps 30 MB out of the executable.
    sys.modules.setdefault("av", types.ModuleType("av"))
    from faster_whisper import WhisperModel

    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    return WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=threads)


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
    segments, _ = _load().transcribe(
        samples.astype(np.float32) / 32768, language="he", beam_size=1,
        without_timestamps=True, condition_on_previous_text=False)
    # Whisper tends to hear a hesitant "thank you" in plain noise.
    return " ".join(
        s.text.strip() for s in segments
        if not (s.avg_logprob < -0.5 and s.text.strip(" .!") in ("תודה", "תודה רבה"))
    ).strip()
