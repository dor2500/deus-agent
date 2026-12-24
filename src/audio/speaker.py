"""Tells the user's voice from other voices, entirely on this computer.

A small network turns speech into 256 numbers that depend on who speaks and hardly on
what is said. The average of a few sentences is the user's voiceprint. The recordings
themselves are dropped, and the voiceprint is stored encrypted, like a password.

Model: https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM (see README for the licence).
"""

import base64
import functools
import io
import logging
import threading
import wave

import numpy as np

from src import downloads
from src.audio.recorder import RATE
from src.config import Config
from src.paths import data_dir

log = logging.getLogger(__name__)

SIZE = 26530309
_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
_URL = ("https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/"
        "f0c48c298fd835726c27956a5d617bad7115627e/voxceleb_resnet34_LM.onnx")
_FRAME, _STEP, _FFT, _BANDS = 400, 160, 512, 80  # 25 ms, 10 ms
_LONGEST = 800  # Frames. More speech than this only takes longer.

# Read aloud to teach DEUS the voice.
SENTENCES = (
    "היי דאוס, מה השעה עכשיו ומה מחכה לי היום?",
    "דאוס, תפתח לי את הדפדפן ותחפש מתכון לעוגת שוקולד.",
    "בוקר טוב דאוס, איך מזג האוויר בחוץ הבוקר?",
    "כן, תעשה את זה, ואחר כך תזכיר לי להתקשר הביתה.",
)
_ENOUGH = 150  # Frames of speech in each sentence.
_SAME_VOICE = 0.35  # How alike the sentences must be to each other.
# The least likeness to the voiceprint, for 0.4 and for 1.5 seconds of speech. Short words say
# little about the speaker, so the first pair rather lets a stranger in than ignores the user.
_USUAL, _STRICT = (0.12, 0.35), (0.22, 0.42)
_ONLY_A_CALL = 70  # Frames. Just the name asks for nothing, and the request after it is checked too.

_session = None
_lock = threading.Lock()


def _file():
    return data_dir() / "models" / "speaker" / "voxceleb_resnet34_LM.onnx"


def installed() -> bool:
    try:
        return _file().stat().st_size == SIZE
    except OSError:
        return False


def download(on_bytes) -> None:
    downloads.fetch(_URL, _file(), SIZE, _SHA256, on_bytes)


@functools.cache
def _filters() -> np.ndarray:
    """Triangles, evenly spaced on the mel scale, from 20 Hz up."""
    mel = lambda hertz: 1127 * np.log1p(np.asarray(hertz) / 700)
    edges = np.linspace(mel(20), mel(RATE / 2), _BANDS + 2)
    bins = mel(np.arange(_FFT // 2) * RATE / _FFT)
    low, middle, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0, np.minimum((bins - low) / (middle - low), (high - bins) / (high - middle)))


def _features(samples: np.ndarray) -> np.ndarray:
    """The log mel energies the network was trained on (Kaldi's fbank), of the frames with speech."""
    frames = np.lib.stride_tricks.sliding_window_view(samples.astype(np.float64), _FRAME)[::_STEP]
    frames = frames - frames.mean(axis=1, keepdims=True)
    power = (frames ** 2).mean(axis=1)
    frames = frames[power > power.max() * 1e-3]
    frames = np.concatenate([frames[:, :1] * 0.03, frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1)
    spectrum = np.abs(np.fft.rfft(frames * np.hamming(_FRAME), _FFT)[:, :-1]) ** 2
    bands = np.log(np.maximum(spectrum @ _filters().T, np.finfo(np.float32).eps))
    return (bands - bands.mean(axis=0)).astype(np.float32)


def _samples(wav: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(wav)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), np.int16)


def _load():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 4
            _session = onnxruntime.InferenceSession(str(_file()), options, providers=["CPUExecutionProvider"])
        return _session


def embed(wav: bytes) -> tuple[np.ndarray, int]:
    """The direction of this voice, as a vector of length one, and how many frames had speech."""
    features = _features(_samples(wav))
    session = _load()
    found = session.run(None, {session.get_inputs()[0].name: features[None, :_LONGEST]})[0][0]
    return found / np.linalg.norm(found), len(features)


def preload(config: Config) -> None:
    if active(config) and installed():
        threading.Thread(target=_load, daemon=True).start()


# -- The user's voiceprint ---------------------------------------------------

def problem(takes: list[np.ndarray], take: np.ndarray, frames: int) -> str | None:
    """Why this sentence cannot be learned from, in words for the user."""
    if frames < _ENOUGH:
        return "זה היה קצר מדי. קרא את כל המשפט."
    if takes and float(np.mean(takes, axis=0) @ take) < _SAME_VOICE:
        return "זה נשמע שונה מהמשפטים הקודמים. נסה שוב, קרוב למיקרופון ובלי רעש ברקע."
    return None


def save(config: Config, takes: list[np.ndarray]) -> None:
    text = base64.b64encode(np.mean(takes, axis=0).astype("<f2").tobytes()).decode()
    config.update({"api_keys": {"voice": text}, "only_me": True})


def _voiceprint(config: Config) -> np.ndarray | None:
    try:
        saved = np.frombuffer(base64.b64decode(config["api_keys"]["voice"]), "<f2").astype(np.float32)
    except ValueError:
        return None
    return saved / np.linalg.norm(saved) if len(saved) == 256 and np.any(saved) else None


def active(config: Config) -> bool:
    return config["only_me"] and _voiceprint(config) is not None


def is_user(config: Config, wav: bytes, strict: bool = False) -> bool:
    """Whether the user is the one speaking. Always true when DEUS answers everybody.

    strict is for approvals: then a doubt, or a missing model, means no.
    """
    if not active(config):
        return True
    try:
        voice, frames = embed(wav)
        if frames < _ONLY_A_CALL and not strict:
            return True
        alike = float(voice @ _voiceprint(config))
    except Exception:
        log.exception("Could not check who is speaking")
        return not strict
    needed = float(np.interp(frames / 100, (0.4, 1.5), _STRICT if strict else _USUAL))
    log.info("Likeness to the user: %.2f of %.2f, %.1f s", alike, needed, frames / 100)
    return alike >= needed
