"""The terms of use and privacy policy that the user agrees to before DEUS starts."""

import re

from src.config import Config
from src.paths import resource_root


def version() -> str:
    """The date of the bundled text. A new date asks every user again."""
    text = (resource_root() / "assets" / "terms.txt").read_text(encoding="utf-8-sig")
    return re.search(r"\d{4}-\d{2}-\d{2}", text)[0]


def accepted(config: Config) -> bool:
    return config["terms"] == version()
