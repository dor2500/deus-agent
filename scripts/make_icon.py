"""Builds the icon and the installer artwork from assets/deus_eye_hd.webp."""

from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BUILD = ASSETS.parent / "build"
SCALE = 4
CENTER = (176 * SCALE, 322 * SCALE)  # Iris centre in the image
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def crop(radius: int, size: int) -> Image.Image:
    """Square crop around the iris with a smooth circular edge."""
    x, y = CENTER
    radius *= SCALE
    image = Image.open(ASSETS / "deus_eye_hd.webp").convert("RGB")
    image = image.crop((x - radius, y - radius, x + radius, y + radius))
    image = image.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4))
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    image.putalpha(mask.resize((size, size), Image.LANCZOS))
    return image


def installer_art(width: int, height: int, eye: int) -> Image.Image:
    """The eye centred on the dark background of the app window."""
    image = Image.new("RGB", (width, height), "#03080c")
    art = crop(150, eye)
    image.paste(art, ((width - eye) // 2, (height - eye) // 2), art)
    return image


def mac_icon() -> Image.Image:
    """The eye on a dark rounded tile, with the margins macOS expects."""
    size, tile, scale = 1024, 824, 4
    mask = Image.new("L", (tile * scale, tile * scale))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile * scale - 1, tile * scale - 1), 186 * scale, fill=255)
    image = Image.new("RGBA", (size, size))
    edge = (size - tile) // 2
    image.paste(installer_art(tile, tile, 700), (edge, edge), mask.resize((tile, tile), Image.LANCZOS))
    return image


def main() -> None:
    # Small sizes drop the splash and show only the iris, so they stay legible.
    frames = [crop(56 if size <= 32 else 82, size) for size in SIZES]
    frames[-1].save(
        ASSETS / "deus_eye.ico", sizes=[(s, s) for s in SIZES], append_images=frames[:-1]
    )

    BUILD.mkdir(exist_ok=True)
    installer_art(410, 797, 380).save(BUILD / "setup_large.png")
    crop(82, 147).save(BUILD / "setup_small.png")
    mac_icon().save(BUILD / "deus_eye.icns")


if __name__ == "__main__":
    main()
