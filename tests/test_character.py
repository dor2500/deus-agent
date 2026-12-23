import numpy as np
import pytest

from src.audio import character

RATE = 44100


@pytest.mark.parametrize("name", character.RECIPES)
def test_voice_gets_deeper_slower_and_stays_clean(name):
    recipe = character.RECIPES[name]
    n = np.arange(RATE)
    tone = 0.2 * np.sin(2 * np.pi * 150 * n / RATE)
    out = character.apply(tone, RATE, recipe)
    assert np.isfinite(out).all() and np.abs(out).max() < 1
    assert len(out) / RATE == pytest.approx(1 / character.ratio(recipe) + 0.35, abs=0.01)
    spectrum = np.abs(np.fft.rfft(out))
    spectrum[:round(100 * len(out) / RATE)] = 0
    assert np.argmax(spectrum) * RATE / len(out) == pytest.approx(150 * character.ratio(recipe), abs=4)


def test_silence_stays_silent():
    assert not character.apply(np.zeros(2000), RATE, character.RECIPE).any()
