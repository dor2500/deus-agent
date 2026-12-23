"""Chat through AI tools installed on this computer, using their own sign-in.

The tools run in an empty folder with their own abilities switched off or
sandboxed: DEUS only wants a spoken answer, never changes to the computer.
"""

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from src.config import Config
from src.errors import DeusError
from src.paths import data_dir
from src.persona import SYSTEM_PROMPT
from tools import registry

log = logging.getLogger(__name__)

TIMEOUT = 75
MAX_PROMPT = 20000  # Windows limits a command line to about 32,000 characters.
NAMES = {"claude": "Claude", "antigravity": "Antigravity", "codex": "Codex"}
_PROGRAMS = {"claude": "claude", "antigravity": "agy", "codex": "codex"}
# Default install folders, for when PATH was changed after sign-in.
_FOLDERS = (
    r"%USERPROFILE%\.local\bin",
    r"%LOCALAPPDATA%\agy\bin",
    r"%LOCALAPPDATA%\Programs\OpenAI\Codex\bin",
    r"%APPDATA%\npm",
)
_QUOTA = ("quota", "usage limit", "hit your", "limit reached", "resource_exhausted", "credit", "rate limit")
_SIGN_IN = ("log in", "login", "logged in", "sign in", "unauthorized", "authenticat", "401")


def find(provider: str) -> str | None:
    folders = [os.path.expandvars(folder) for folder in _FOLDERS]
    path = os.pathsep.join([os.environ.get("PATH", ""), *folders])
    return shutil.which(_PROGRAMS[provider], path=path)


def _prompt(history: list[dict], tools: list) -> str:
    """Conversation as text. Tools without parameters are run up front."""
    facts = {t.name: json.loads(registry.run(t.name, {})[0]) for t in tools if not t.schema["properties"]}
    names = {"user": "משתמש", "assistant": "דאוס"}
    past = "\n".join(f"{names[m['role']]}: {m['content']}" for m in history[:-1])
    question = history[-1]["content"][: MAX_PROMPT // 2]
    head = "נתונים עדכניים מהמחשב, לשימוש רק אם השאלה נוגעת להם:\n" + json.dumps(facts, ensure_ascii=False)
    room = MAX_PROMPT - len(head) - len(question)
    if past:
        head += "\n\nהשיחה עד כה:\n" + past[-max(room, 1000):]
    return f"{head}\n\nענה עכשיו כדאוס, בטקסט המוקרא בלבד, על דברי המשתמש:\n{question}"


def _command(provider: str, program: str, model: str, prompt: str, folder: Path) -> tuple[list[str], str]:
    """Return the command line and what to send to its standard input."""
    chosen = ["--model", model] if model else []
    if provider == "claude":
        persona = folder / "persona.txt"
        persona.write_text(SYSTEM_PROMPT, encoding="utf-8")
        return [
            program, "-p", "--tools", "", "--system-prompt-file", str(persona),
            "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
            "--disable-slash-commands", "--effort", "low", *chosen,
        ], prompt
    full = f"{SYSTEM_PROMPT}\n{prompt}"
    if provider == "codex":
        return [
            program, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
            "-c", "model_reasoning_effort=low", *chosen, "-",
        ], full
    return [
        program, "--sandbox", "--mode", "plan", "--disable-slash-commands", *chosen, "--print", full,
    ], ""


def _failure(provider: str, detail: str) -> DeusError:
    name, lowered = NAMES[provider], detail.lower()
    if any(mark in lowered for mark in _QUOTA):
        text = f"מכסת השימוש של {name} נגמרה כרגע."
    elif any(mark in lowered for mark in _SIGN_IN):
        text = f"{name} לא מחובר לחשבון. פתח אותו והתחבר."
    else:
        text = f"{name} לא הצליח לענות. הפרטים נשמרו ביומן."
    return DeusError(text, f"{provider}: {detail[-500:]}")


def reply(config: Config, history: list[dict], tools: list, provider: str) -> str:
    program = find(provider)
    if not program:
        raise DeusError(f"{NAMES[provider]} לא מותקן במחשב. בחר בינה אחרת בהגדרות.")
    folder = data_dir() / "workspace"
    folder.mkdir(exist_ok=True)
    command, text = _command(
        provider, program, config["models"][provider], _prompt(history, tools), folder)
    try:
        done = subprocess.run(
            command, input=text, cwd=folder, capture_output=True, timeout=TIMEOUT,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise DeusError(f"{NAMES[provider]} לא הגיב בזמן.", f"{provider}: timeout") from exc
    except OSError as exc:
        raise DeusError(f"לא ניתן להפעיל את {NAMES[provider]}.", f"{provider}: {exc}") from exc
    if done.returncode or not done.stdout.strip():
        raise _failure(provider, f"exit {done.returncode} {done.stdout} {done.stderr}")
    return done.stdout
