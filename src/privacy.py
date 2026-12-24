"""What DEUS keeps and where it sends things, as the current settings really make it."""

import shutil

from src import brain
from src.audio import local_voice, stt
from src.config import LOCAL_VOICES, SYSTEM_VOICE, Config
from src.errors import DeusError
from src.memory import Memory
from src.paths import data_dir

HERE = "נשאר במחשב הזה"
_NAMES = {"claude": "Anthropic, דרך Claude", "antigravity": "Google, דרך Antigravity (שומר היסטוריה משלו)", "codex": "OpenAI, דרך Codex",
          "gemini": "Google, דרך Gemini", "openai": "OpenAI, או השרת שהגדרת", "anthropic": "Anthropic"}


def _brain(config: Config) -> tuple[str, bool]:
    chosen = config["provider"]
    automatic = chosen == "auto" or config["local_only"] or (config["private"] and chosen in brain.KEEPS_HISTORY)
    names = brain.candidates(config) if automatic else [chosen]
    if not names:
        return "לשום מקום, כי לא נמצאה בינה", False
    here = brain.stays_here(config)
    # A model of Ollama's own cloud can only be ruled out when everything has to stay here.
    label = lambda name: _NAMES.get(name) or (HERE if config["local_only"] else
                                             "Ollama במחשב הזה" if here else "שרת ה-Ollama שהגדרת")
    outside = any(name != "ollama" or not here for name in names)
    first = label(names[0])
    return f"{first}. אם לא זמין: {', '.join(map(label, names[1:]))}" if names[1:] else first, outside


def _hearing(config: Config) -> tuple[str, bool]:
    try:
        provider = stt._provider(config)
    except DeusError:
        return "לשום מקום, כי זיהוי הדיבור לא הותקן", False
    return (HERE, False) if provider == "local" else (_NAMES[provider], True)


def _speaking(config: Config) -> tuple[str, bool]:
    speaker = config["speaker"]
    if config["local_only"] or speaker == SYSTEM_VOICE or (speaker in LOCAL_VOICES and local_voice.installed()):
        return HERE, False
    return "Microsoft, שירות הדיבור המקוון", True


def report(config: Config, memory: Memory, phones: int = 0) -> dict:
    thinking, thinks_outside = _brain(config)
    hearing, hears_outside = _hearing(config)
    speaking, speaks_outside = _speaking(config)
    connected = [name for key, name in (("calendar", "יומן"), ("mail", "מייל"), ("home", "מכשירי הבית"))
                 if config["api_keys"][key]]
    flows = [
        ("השיחה, וצילומים כשביקשת", thinking, thinks_outside),
        ("השם שלך ומה שדאוס זוכר", "לא נשלח, כי מצב פרטי פועל" if config["private"] else "יחד עם השיחה",
         thinks_outside and not config["private"]),
        ("הקול שלך", "המיקרופון מושתק" if config["muted"] else hearing, hears_outside and not config["muted"]),
        ("טקסט התשובות, להקראה", speaking, speaks_outside),
        ("מידע מהחיבורים", f"יחד עם השיחה, כשביקשת: {', '.join(connected)}" if connected else "אין חיבורים",
         bool(connected) and thinks_outside),
        ("השיחה עם הטלפון", "מוצפנת, ישירות לטלפון שחיברת" if config["phone_link"] and phones else "החיבור כבוי", False),
        ("בדיקת עדכונים", "GitHub, בלי מידע עליך מלבד כתובת הרשת", True),
    ]
    kept = [
        ("הודעות בשיחה", memory.count()),
        ("דברים שדאוס זוכר עליך", len(memory.facts())),
        ("תזכורות ושגרות", len(memory.reminders()) + len(memory.routines())),
        ("מפתחות וסיסמאות, מוצפנים", sum(bool(value) for name, value in config["api_keys"].items() if name != "voice")),
        ("טביעת הקול שלך, מוצפנת", int(bool(config["api_keys"]["voice"]))),
    ]
    if phones:
        kept.append(("טלפונים מחוברים", phones))
    return {
        "flows": [{"what": what, "where": where, "outside": outside} for what, where, outside in flows],
        "kept": [{"what": what, "count": count} for what, count in kept],
        "folder": str(data_dir()),
    }


def erase(config: Config, memory: Memory) -> None:
    """Back to a fresh DEUS. The speech models stay, as they hold nothing about the user."""
    memory.erase()
    config.reset()
    folder = data_dir()
    # The workspace holds the instructions for the AI tools, with the name and the facts in them.
    for name in ("updates", "workspace"):
        shutil.rmtree(folder / name, ignore_errors=True)
    for log in folder.glob("deus.log*"):
        # The current one is open, so it is emptied and not deleted.
        log.write_bytes(b"")
