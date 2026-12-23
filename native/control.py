"""A clickable thing on the screen, and how a search field is recognised."""

import re
from dataclasses import dataclass

SEARCH_FIELD = re.compile(r"search|address|url|חיפוש|חפש|כתובת", re.I)


@dataclass(frozen=True)
class Control:
    name: str
    link: str
    box: tuple[int, int, int, int]  # left, top, right, bottom in screen coordinates
    field: bool = False  # Whether text can be typed into it.
