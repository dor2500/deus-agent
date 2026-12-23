"""DEUS's own voice: an original character made here, not a copy of any person.

It starts from a blend of two synthetic speakers. This module lowers the blend and
gives it the body of a machine: a second, deeper layer, a metal resonance, a slow
beat, and a small dark room. The recipes differ only in how far they go.
"""

from dataclasses import dataclass

import numpy as np

_GRAIN_SECONDS = 0.045


@dataclass(frozen=True)
class Recipe:
    blend: float       # Share of the first speaker in the mix of the two.
    depth: float       # Semitones the whole voice goes down, throat included.
    pace: float        # Speaking speed that is heard in the end.
    under: float       # Level of the layer an octave below.
    twin: float        # Level of a slightly detuned second voice.
    metal: float       # Level of the short metallic resonance.
    beat: float        # Depth of the machine-like modulation.
    room: float        # Level of the reverberation.


RECIPES = {
    "calm": Recipe(0.55, 1.6, 0.93, 0.16, 0.22, 0.12, 0.00, 0.10),
    "machine": Recipe(0.45, 1.8, 0.92, 0.20, 0.34, 0.30, 0.14, 0.13),
    "vast": Recipe(0.35, 2.8, 0.90, 0.34, 0.26, 0.18, 0.05, 0.22),
}


RECIPE = RECIPES["machine"]


def ratio(recipe: Recipe) -> float:
    return 2 ** (-recipe.depth / 12)


def speed(recipe: Recipe) -> float:
    """How fast to speak before the voice is lowered, which slows it down."""
    return recipe.pace / ratio(recipe)


def _slower(x: np.ndarray, factor: float) -> np.ndarray:
    """Play slower by the factor (below 1), which also lowers the voice. Band-limited."""
    size = len(x)
    longer = round(size / factor)
    spectrum = np.fft.rfft(x)
    out = np.zeros(longer // 2 + 1, complex)
    out[:len(spectrum)] = spectrum
    return np.fft.irfft(out, longer) * longer / size


def _shift(x: np.ndarray, rate: int, semitones: float) -> np.ndarray:
    """Move the pitch and keep the length, with two crossfading moving taps."""
    grain = _GRAIN_SECONDS * rate
    n = np.arange(len(x))
    phase = (n * (1 - 2 ** (semitones / 12)) / grain) % 1
    out = np.zeros(len(x))
    for tap in (phase, (phase + 0.5) % 1):
        out += np.interp(n - tap * grain, n, x, left=0) * np.sin(np.pi * tap) ** 2
    return out


def _filter(x: np.ndarray, rate: int, low: float, high: float) -> np.ndarray:
    size = 1 << (len(x) + rate // 10).bit_length()
    f = np.fft.rfftfreq(size, 1 / rate)
    gain = 1 / np.sqrt((1 + (low / np.maximum(f, 1)) ** 4) * (1 + (f / high) ** 4))
    return np.fft.irfft(np.fft.rfft(x, size) * gain, size)[:len(x)]


def _convolve(x: np.ndarray, response: np.ndarray) -> np.ndarray:
    size = 1 << (len(x) + len(response)).bit_length()
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(response, size), size)[:len(x)]


def _metal(rate: int) -> np.ndarray:
    response = np.zeros(int(0.12 * rate))
    for seconds, level in ((0.0071, 0.55), (0.0113, 0.5)):
        for echo in range(1, 9):
            response[int(seconds * echo * rate)] += level ** echo
    return response


def _room(rate: int) -> np.ndarray:
    n = np.arange(int(0.5 * rate))
    noise = np.random.default_rng(7).normal(size=len(n)) * np.exp(-n / (0.11 * rate))
    noise[:int(0.012 * rate)] = 0
    noise = _filter(noise, rate, 220, 2600)
    return noise / np.sqrt((noise ** 2).sum())


def apply(samples: np.ndarray, rate: int, recipe: Recipe) -> np.ndarray:
    x = _slower(np.asarray(samples, float).ravel(), ratio(recipe))
    x = np.concatenate([x, np.zeros(int(0.35 * rate))])  # Lets the room fade out.
    loudness = np.sqrt((x ** 2).mean()) or 1
    under = _filter(_shift(x, rate, -12), rate, 45, 420)
    twin = _shift(x, rate, -0.22)
    voice = x + recipe.under * 1.6 * under + recipe.twin * twin
    voice *= 1 - recipe.beat * (0.5 + 0.5 * np.sin(2 * np.pi * 52 * np.arange(len(x)) / rate))
    voice += recipe.metal * _filter(_convolve(voice, _metal(rate)), rate, 300, 5200)
    voice += recipe.room * _convolve(voice, _room(rate))
    voice = _filter(voice, rate, 60, 11000)
    voice *= loudness / (np.sqrt((voice ** 2).mean()) or 1)
    return np.tanh(voice * 1.15) / 1.15
