import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows window")


def fit(*args):
    from native.windows.window import fit

    return fit(*args)


def test_a_big_screen_keeps_the_window_size_in_the_middle():
    # 1920x1080 at 100%, taskbar at the bottom.
    assert fit((0, 0, 1920, 1032), 1, 1280, 720) == (320, 156, 1280, 720)


def test_a_scaled_laptop_screen_shrinks_the_window_above_the_taskbar():
    # 1920x1080 at 150%: the page is as big as the whole screen, and the taskbar takes 72 pixels.
    left, top, width, height = fit((0, 0, 1920, 1008), 1.5, 1280, 720)
    assert top >= 0 and top + height <= 1008
    assert left >= 0 and left + width <= 1920
    assert height == 1008 and round(width / height, 2) == round(1280 / 720, 2)


def test_a_second_screen_keeps_its_own_position():
    left, top, width, height = fit((1920, -200, 3200, 600), 1.25, 1280, 720)
    assert 1920 <= left and left + width <= 3200
    assert -200 <= top and top + height <= 600
