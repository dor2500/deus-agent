"""Makes assets/terms.txt, shown in DEUS and in its installer, from TERMS.md and PRIVACY.md.

Change the date in TERMS.md whenever either text changes in a way users must agree to again.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _hebrew(name: str) -> str:
    text = (ROOT / name).read_text(encoding="utf-8")
    text = re.search(r'<div dir="rtl">\n(.*?)\n</div>', text, re.S)[1]
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*|`", "", text)
    return re.sub(r"^#+ ", "", text, flags=re.M).strip()


def build() -> str:
    date = re.search(r"\d{4}-\d{2}-\d{2}", (ROOT / "TERMS.md").read_text(encoding="utf-8"))[0]
    return f"תנאי השימוש של דאוס\n\nעודכן: {date}\n\n{_hebrew('TERMS.md')}\n\n\nמדיניות הפרטיות של דאוס\n\n{_hebrew('PRIVACY.md')}\n"


if __name__ == "__main__":
    # The installer recognises Hebrew by the byte order mark.
    (ROOT / "assets" / "terms.txt").write_text(build(), encoding="utf-8-sig", newline="\n")
