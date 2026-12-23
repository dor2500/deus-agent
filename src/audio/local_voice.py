"""Natural Hebrew speech on this computer, with BlueTTS v3 on ONNX Runtime.

Models: https://huggingface.co/notmax123/BlueV3-onnx (see README for licences).
Hebrew pronunciation uses the int8 version of the model in that bundle, a
quarter of its size: https://huggingface.co/notmax123/RenikudPlus
"""

import copy
import io
import logging
import os
import threading
import wave
from pathlib import Path
from typing import Callable

import numpy as np

from src import downloads
from src.audio import character
from src.config import LOCAL_VOICES, OWN_VOICE
from src.paths import data_dir

log = logging.getLogger(__name__)

_BUNDLE = "https://huggingface.co/notmax123/BlueV3-onnx/resolve/e9fbcd90b01e0f265c176ce00533bb14fc329944/"
_PRONUNCIATION = "frontend/renikud/model.onnx"
_PRONUNCIATION_URL = ("https://huggingface.co/notmax123/RenikudPlus/resolve/"
                      "679c56ca449d41873fb8ff7711ddf7563d28198f/model_int8.onnx")
_FILES = (
    ("frontend/polyg2p_data/LICENSE", 11357,
     "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"),
    ("frontend/polyg2p_data/NOTICE", 2734,
     "1a5544c762f18316b934e03db8ced24931f752f5332aa70c3bb15ca1ba92a114"),
    ("frontend/polyg2p_data/en-large.g2p", 4880559,
     "a119ddaabc98ceb2696f2d9af52cfc0733388286d489b175c43129365ea15c4b"),
    ("frontend/polyg2p_data/en.lex", 2759393,
     "713aaed9ce1891e111eab2d213df560f043947b9268c6411b26a8c756ea99d32"),
    ("frontend/renikud/model.onnx", 311605741,
     "0337468fad56eadf5ecc7becfdf21648a4d668de41de5bc27e860141b5afcadd"),
    ("onnx/duration_predictor_style.onnx", 1524267,
     "46197a2c10f06e151adc6dd109082889e6aaf903c46ce25d798eebaa7b07e313"),
    ("onnx/stats.npz", 1920,
     "22a0352b4e4bb60dd4c4a45788006150a097fb5cfc84313093a95ed43ecbffe9"),
    ("onnx/text_encoder.onnx", 27951369,
     "9dd84651a48048dce980d9d54c11fd3c04170602fb4f9e66957c08eeee2e55ba"),
    ("onnx/tts.json", 8654,
     "38c65e35451577954dd94eaf7fc619b8231cc37b3328ffb95556fa821983ef48"),
    ("onnx/uncond.npz", 104174,
     "54995402c6c88d93d54fbd8b48096dd675dff8c8d3e6112cede33f4d90047a71"),
    ("onnx/vector_estimator.int8.onnx", 66080072,
     "0f9ac63e1e501a1b4996d508b2c3b1aeb5d4ff4b4e91aa5e46fdbe9dc967f61e"),
    ("onnx/vocab.json", 3382,
     "9cf96e595f62ea8a36d3be6724b06fb821614c2938d0724852d1a25feff5bad5"),
    ("onnx/vocoder.onnx", 101428551,
     "054a700e9ef17d43de203212dca335fa2cd000cd9ca7701df49fcc544b49ccbe"),
    ("voices/adam.json", 288306,
     "6b296fe8cb515aca19c5e6accdfc755fe9450867cdd2c4a223414b8e7a734d03"),
    ("voices/david.json", 288731,
     "07a2f81ac84142602c1c90dcea254af5c8497c4f116f71b2aaa403764c795945"),
    ("voices/michael.json", 288321,
     "6ddf319b702b438cc500bee7b85be47cc42d1259282b91428679636e37b2cd91"),
    ("voices/noa.json", 287992,
     "34fea6e7746dc16399640604c8de87564bd759659ee91c536c1d30a3e9bab49d"),
)

_engine = None
_styles: dict = {}
_lock = threading.Lock()


def _folder() -> Path:
    return data_dir() / "models" / "voice"


def _missing() -> list[tuple[str, int, str]]:
    def complete(name: str, size: int) -> bool:
        try:
            return (_folder() / name).stat().st_size == size
        except OSError:
            return False

    return [entry for entry in _FILES if not complete(entry[0], entry[1])]


def installed() -> bool:
    return not _missing()


def missing_size() -> int:
    return sum(size for _, size, _ in _missing())


def download(on_bytes: Callable[[int], None]) -> None:
    done = 0
    for name, size, sha256 in _missing():
        url = _PRONUNCIATION_URL if name == _PRONUNCIATION else _BUNDLE + name
        downloads.fetch(url, _folder() / name, size, sha256, lambda have: on_bytes(done + have))
        done += size


def _load():
    global _engine
    if _engine is None:
        # Takes effect for the polyg2p English model used for Latin words.
        os.environ["POLYG2P_DATA"] = str(_folder() / "frontend" / "polyg2p_data")
        from blue_onnx import BlueTTS

        _engine = BlueTTS(
            onnx_dir=str(_folder() / "onnx"),
            style_json=str(_folder() / "voices" / f"{LOCAL_VOICES[0]}.json"))
        log.info("Local voice loaded")
    return _engine


def _style(speaker: str):
    if speaker not in _styles:
        from blue_onnx import load_voice_style

        _styles[speaker] = load_voice_style([str(_folder() / "voices" / f"{speaker}.json")])
    return _styles[speaker]


def _own_style():
    """A speaker between two others, who is neither of them."""
    if OWN_VOICE not in _styles:
        first, second = _style("michael"), _style("david")
        style, share = copy.copy(first), character.RECIPE.blend
        for part in ("ttl", "dp"):
            setattr(style, part, (share * getattr(first, part) + (1 - share) * getattr(second, part)).astype(np.float32))
        _styles[OWN_VOICE] = style
    return _styles[OWN_VOICE]


def synthesize(text: str, speaker: str, rate_pct: int = 0) -> bytes:
    """Return WAV bytes. One sentence at a time: each already uses many cores."""
    with _lock:
        engine, speed = _load(), 1 + rate_pct / 100
        if speaker == OWN_VOICE:
            samples, rate = engine.synthesize(
                text, lang="he", style=_own_style(), speed=speed * character.speed(character.RECIPE))
            samples = character.apply(samples, rate, character.RECIPE)
        else:
            samples, rate = engine.synthesize(text, lang="he", style=_style(speaker), speed=speed)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


def preload() -> None:
    """Load and warm up in the background, so the first answer is not slower."""
    def work():
        try:
            synthesize("שלום.", LOCAL_VOICES[0])
        except Exception:
            log.exception("Local voice could not be loaded")

    if installed():
        threading.Thread(target=work, daemon=True).start()
