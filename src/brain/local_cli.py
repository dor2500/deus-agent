"""Chat through AI tools installed on this computer, using their own sign-in.

The tools run in an empty folder with their own abilities switched off or
sandboxed. To act on the computer they answer with a small JSON object, and DEUS
runs only the actions registered in its own tools folder.
"""

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from src.brain import MAX_TOOL_ROUNDS
from src.config import Config
from src.errors import DeusError
from src.paths import data_dir
from src.persona import system_prompt
from tools import computer, consent, profile, registry

log = logging.getLogger(__name__)

TIMEOUT = 75
MAX_PROMPT = 24000  # Windows limits a command line to about 32,000 characters.
MAX_QUESTION = 8000
MAX_APPS = 7000
MAX_RESULTS = 3000
MAX_ACTIONS = 5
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


_PROTOCOL = """\
כדי לבצע פעולה במחשב או לשמור משהו בזיכרון, החזר אך ורק אובייקט JSON אחד, בלי שום טקסט לפניו או אחריו:
{"actions": [{"tool": "open_app", "arguments": {"name": "Google Chrome"}}], "say": "מה שיוקרא למשתמש אם הפעולות יצליחו"}
אם אין עכשיו צורך בפעולה, החזר טקסט רגיל בלבד. אלה הפעולות היחידות שקיימות:
"""


def _prompt(history: list[dict], tools: list, results: list[dict] | None = None) -> str:
    """Conversation as text. Read-only tools without parameters are run up front."""
    facts = {
        t.name: json.loads(registry.run(t.name, {})[0])
        for t in tools if not t.action and not t.schema["properties"]
    }
    actions = [
        {"tool": t.name, "description": t.description, "arguments": t.schema["properties"]}
        for t in tools if t.action
    ]
    names = {"user": "משתמש", "assistant": "דאוס"}
    past = "\n".join(f"{names[m['role']]}: {m['content']}" for m in history[:-1])
    question = history[-1]["content"][:MAX_QUESTION]
    head = "נתונים עדכניים מהמחשב, לשימוש רק אם השאלה נוגעת להם:\n" + json.dumps(facts, ensure_ascii=False)
    if actions:
        installed = ", ".join(sorted(computer.apps()))[:MAX_APPS]
        head += f"\n\n{_PROTOCOL}{json.dumps(actions, ensure_ascii=False)}\nהתוכנות המותקנות: {installed}"
    tail = f"\n\nענה עכשיו כדאוס על דברי המשתמש:\n{question}"
    if results:
        done = json.dumps(results, ensure_ascii=False)[:MAX_RESULTS]
        tail += (f"\n\nפעולות שכבר בוצעו עבור הבקשה הזאת, ותוצאותיהן:\n{done}\n"
                 "אל תחזור על פעולה שהצליחה. נסה דרך אחרת אם יש, או אמור בקצרה מה קרה.")
    room = MAX_PROMPT - len(head) - len(tail) - len(profile.describe())
    if past:
        head += "\n\nהשיחה עד כה:\n" + past[-max(room, 1000):]
    return head + tail


def _parse(answer: str) -> dict | None:
    """Return the action request in an answer, or None when it is plain speech."""
    start, end = answer.find("{"), answer.rfind("}")
    if '"actions"' not in answer or start < 0:
        return None
    try:
        request = json.loads(answer[start : end + 1])
        actions = [(a["tool"], a.get("arguments") or {}) for a in request["actions"]]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DeusError("לא הצלחתי לפענח את הפעולה. נסה לנסח שוב.", f"bad actions: {answer[:300]}") from exc
    return {"actions": actions[:MAX_ACTIONS], "say": str(request.get("say") or "")}


def _command(provider: str, program: str, model: str, prompt: str, folder: Path) -> tuple[list[str], str]:
    """Return the command line and what to send to its standard input."""
    chosen = ["--model", model] if model else []
    if provider == "claude":
        persona = folder / "persona.txt"
        persona.write_text(system_prompt(), encoding="utf-8")
        return [
            program, "-p", "--tools", "", "--system-prompt-file", str(persona),
            "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
            "--disable-slash-commands", "--effort", "low", *chosen,
        ], prompt
    full = f"{system_prompt()}\n{prompt}"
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


def _run(provider: str, program: str, model: str, prompt: str) -> str:
    folder = data_dir() / "workspace"
    folder.mkdir(exist_ok=True)
    command, text = _command(provider, program, model, prompt, folder)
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


def reply(config: Config, history: list[dict], tools: list, provider: str) -> str:
    program = find(provider)
    if not program:
        raise DeusError(f"{NAMES[provider]} לא מותקן במחשב. בחר בינה אחרת בהגדרות.")
    allowed = {t.name for t in tools if t.action}
    results: list[dict] = []
    for _ in range(MAX_TOOL_ROUNDS):
        try:
            answer = _run(
                provider, program, config["models"][provider], _prompt(history, tools, results))
        except DeusError:
            if not results:
                raise
            # Another provider would repeat the actions that already ran.
            log.exception("%s failed after running actions", provider)
            return "ניסיתי, אבל לא הצלחתי להשלים את הפעולה."
        request = _parse(answer)
        if request is None:
            return answer
        failed = False
        for name, arguments in request["actions"]:
            text, broken = registry.run(name, arguments) if name in allowed else ('{"error": "unknown tool"}', True)
            outcome = json.loads(text)
            failed = failed or broken or "error" in outcome
            results.append({"tool": name, "arguments": arguments, "result": outcome})
            if consent.question():
                return consent.question()
        if not failed:
            return request["say"] or "בוצע."
    raise DeusError("המשימה דרשה יותר מדי צעדים.")
