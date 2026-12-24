"""Hebrew numbers from 0 to 100, as they are spoken with hours, minutes and percents."""

_ONES = ("אפס", "אחת", "שתיים", "שלוש", "ארבע", "חמש", "שש", "שבע", "שמונה", "תשע", "עשר", "אחת עשרה", "שתים עשרה",
         "שלוש עשרה", "ארבע עשרה", "חמש עשרה", "שש עשרה", "שבע עשרה", "שמונה עשרה", "תשע עשרה")
_TENS = {20: "עשרים", 30: "שלושים", 40: "ארבעים", 50: "חמישים", 60: "שישים", 70: "שבעים", 80: "שמונים", 90: "תשעים",
         100: "מאה"}


def say(number: int) -> str:
    if number < 20:
        return _ONES[number]
    tens, ones = number // 10 * 10, number % 10
    return f"{_TENS[tens]} ו{_ONES[ones]}" if ones and number < 100 else _TENS[number]


# Speech recognition also writes some of them in other ways.
_WORDS = {say(n): n for n in range(101)} | {
    "שתי": 2, "שתים": 2, "שניים": 2, "חמישה": 5, "עשרה": 10, "שתיים עשרה": 12, "חמישים אחוז": 50}


def read(text: str) -> int | None:
    """The number in digits or in words, or None."""
    text = " ".join(text.split())
    if text.isascii() and text.isdigit():
        return int(text) if len(text) < 5 else None
    return _WORDS.get(text)


def read_seconds(text: str) -> int | None:
    """A length of time, such as "עשר דקות", "חצי שעה" or "שעה וחצי"."""
    text = " ".join(text.split())
    fixed = {"דקה": 60, "דקה וחצי": 90, "דקותיים": 120, "חצי דקה": 30, "רבע שעה": 900, "חצי שעה": 1800, "שעה": 3600,
             "שעה ורבע": 4500, "שעה וחצי": 5400, "שעתיים": 7200, "שעתיים וחצי": 9000}
    if text in fixed:
        return fixed[text]
    number, _, unit = text.rpartition(" ")
    size = {"שניות": 1, "דקות": 60, "שעות": 3600}.get(unit)
    count = read(number)
    return size * count if size and count and size * count <= 24 * 3600 else None
