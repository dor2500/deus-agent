"""Builds assets/deus_eye_hd.webp from an enlarged copy of assets/deus_eye.png.

Usage: make_eye.py <enlarged.png>, four times the size of the original. It was made with
    realesrgan-ncnn-vulkan -i deus_eye.png -o enlarged.png -n realesrgan-x4plus-anime -s 4
The original iris is only a hundred pixels wide, too small to enlarge, so it is
painted again here: new fibres, with the colours of the original at each place.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SCALE = 4
CENTRE = (176, 322.5)    # Iris centre in the original image
IRIS, PUPIL = 50.5, 12.0  # Radii in the original image
FINE = 3                 # Drawn larger, and then reduced
random = np.random.default_rng(11)


def smooth(low, high, value):
    part = np.clip((value - low) / (high - low), 0, 1)
    return part * part * (3 - 2 * part)


def noise(turn, depth, around, along):
    """Smooth noise in polar space that joins up after a full turn."""
    grid = random.random((along + 2, around))
    x, y = (turn % 1) * around, np.clip(depth, 0, 1) * along
    i, j = x.astype(int), y.astype(int)
    fx, fy = smooth(0, 1, x - i), smooth(0, 1, y - j)
    top = grid[j, i % around] * (1 - fx) + grid[j, (i + 1) % around] * fx
    low = grid[j + 1, i % around] * (1 - fx) + grid[j + 1, (i + 1) % around] * fx
    return top * (1 - fy) + low * fy


def ridges(value):
    return 1 - np.abs(value * 2 - 1)


def palette(original: Image.Image, r, turn):
    """Colours of the original by distance and angle, without its broken detail."""
    source = np.asarray(original.convert("RGB"), dtype=float) / 255
    depths, turns = np.linspace(17, 49, 40), np.arange(180) / 180
    angle = turns * 2 * np.pi
    x = (CENTRE[0] + depths[:, None] * np.cos(angle)).round().astype(int)
    y = (CENTRE[1] + depths[:, None] * np.sin(angle)).round().astype(int)
    colours = source[y, x]
    kernel = np.exp(-0.5 * (np.arange(-24, 25) / 9) ** 2)
    colours = np.stack([np.apply_along_axis(
        lambda row: np.convolve(np.concatenate([row[-24:], row, row[:24]]), kernel / kernel.sum(), "valid"),
        1, colours[..., c]) for c in range(3)], -1)
    at = np.clip((r - 17) / 32, 0, 1) * 38.999
    side = (turn % 1) * 180
    j, i = at.astype(int), side.astype(int) % 180
    fy, fx = (at - j)[..., None], (side - np.floor(side))[..., None]
    k = (i + 1) % 180
    return (colours[j, i] * (1 - fx) + colours[j, k] * fx) * (1 - fy) + (
        colours[j + 1, i] * (1 - fx) + colours[j + 1, k] * fx) * fy


def iris(original: Image.Image) -> tuple[Image.Image, Image.Image, tuple[int, int]]:
    """The painted iris, its mask and its place in the enlarged image."""
    half = 56
    side = half * 2 * SCALE * FINE
    line = (np.arange(side) + 0.5) / (SCALE * FINE) - half
    x, y = np.meshgrid(line, line)
    r, turn = np.hypot(x, y), np.arctan2(y, x) / (2 * np.pi)
    depth = np.clip((r - PUPIL) / (IRIS - PUPIL), 0, 1)

    # Fibres run outwards, bend a little, and split towards the rim.
    bend = turn + 0.012 * (noise(turn, depth, 26, 5) - 0.5) + 0.0022 * (noise(turn, depth, 90, 5) - 0.5)
    broad = ridges(noise(bend, depth, 70, 3))
    middle = ridges(noise(bend + 0.3, depth, 170, 4)) ** 1.6
    fine = ridges(noise(bend + 0.6, depth, 380, 6)) ** 2.2
    fibres = 0.36 * broad + 0.40 * middle + 0.34 * fine

    # The wavy border between the inner and the outer part.
    border = 0.33 + 0.07 * (noise(turn, depth * 0, 34, 1) - 0.5) + 0.05 * (noise(turn, depth * 0, 11, 1) - 0.5)
    inner = 1 - smooth(border - 0.05, border + 0.05, depth)
    collar = np.exp(-((depth - border) / 0.035) ** 2)
    # Dark gaps between the fibres, mostly around that border.
    gaps = smooth(0.62, 0.86, noise(bend, depth, 60, 3)) * np.exp(-((depth - 0.47) / 0.2) ** 2)

    colour = palette(original, r, turn)
    grey = colour.mean(-1, keepdims=True)
    colour = np.clip(grey + (colour - grey) * 1.45, 0, 1)
    gold = np.array([0.86, 0.62, 0.20])
    warm = inner * (0.30 + 0.45 * noise(turn, depth, 18, 2))
    colour = colour * (1 - warm[..., None] * 0.62) + gold * warm[..., None] * 0.62 * (0.45 + grey)
    light = 0.30 + 1.05 * fibres + 0.30 * collar - 0.34 * gaps
    # Depth: the outer part catches light from below, and the lid shades the top.
    light *= 0.96 + 0.20 * smooth(-40, 45, y)
    colour = colour * light[..., None]
    colour += (0.34 * np.clip(fibres - 0.70, 0, 1) * smooth(0.25, 0.6, depth))[..., None] * np.array([0.85, 0.97, 1.0])

    colour *= (1 - 0.93 * smooth(IRIS - 9, IRIS, r))[..., None]                     # Dark ring at the rim
    colour *= smooth(PUPIL - 0.5, PUPIL + 3.2 + 1.2 * middle, r)[..., None]        # Soft edge of the pupil
    mask = 1 - smooth(IRIS - 1.5, IRIS + 1.5, r)
    size = side // FINE
    picture = Image.fromarray((np.clip(colour, 0, 1) ** 0.94 * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    cover = Image.fromarray((mask * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    return picture, cover, tuple(round((c - half) * SCALE) for c in CENTRE)


def main() -> None:
    original = Image.open(ASSETS / "deus_eye.png")
    image = Image.open(sys.argv[1]).convert("RGB")
    if image.size != tuple(n * SCALE for n in original.size):
        raise SystemExit(f"The enlarged image must be {SCALE} times the original")
    # The enlargement draws outlines a little hard. Some of the original softness goes back in.
    soft = original.convert("RGB").resize(image.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(1))
    image = Image.blend(image, soft, 0.22)
    picture, cover, place = iris(original)
    image.paste(picture, place, cover)
    image.save(ASSETS / "deus_eye_hd.webp", quality=93, method=6)


if __name__ == "__main__":
    main()
