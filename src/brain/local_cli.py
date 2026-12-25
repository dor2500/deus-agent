"""Chat through AI tools installed on this computer, using their own sign-in.

The tools run in an empty folder with their own abilities switched off or
sandboxed. To act on the computer they answer with a small JSON object, and DEUS
runs only the actions registered in its own tools folder.
"""

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from native import apps
from src.brain import MAX_TOOL_ROUNDS, claude_session
from src.config import Config
from src.errors import DeusError
from src.paths import data_dir
from src.persona import system_prompt
from tools import computer, consent, profile, registry, screen

log = logging.getLogger(__name__)

TIMEOUT = 75
MAX_PROMPT = 24000  # Windows limits a command line to about 32,000 characters.
MAX_QUESTION = 8000
MAX_APPS = 7000
MAX_RESULTS = 3000
MAX_ACTIONS = 5
NAMES = {"claude": "Claude", "antigravity": "Antigravity", "codex": "Codex"}
_PROGRAMS = {"claude": "claude", "antigravity": "agy", "codex": "codex"}
_QUOTA = ("quota", "usage limit", "hit your", "limit reached", "resource_exhausted", "credit", "rate limit")
_SIGN_IN = ("log in", "login", "logged in", "sign in", "unauthorized", "authenticat", "401")


# Each tool gets only the key of its own service.
_KEYS = {"claude": "ANTHROPIC_API_KEY", "antigravity": "GEMINI_API_KEY", "codex": "OPENAI_API_KEY"}


def _environment(provider: str) -> dict:
    others = {name for tool, name in _KEYS.items() if tool != provider}
    # A Mac app starts with a short PATH, and some of these tools need node from it.
    return {k: v for k, v in os.environ.items() if k.upper() not in others} | {"PATH": _search_path()}


def find(provider: str) -> str | None:
    return shutil.which(_PROGRAMS[provider], path=_search_path())


def _search_path() -> str:
    folders = [os.path.expanduser(os.path.expandvars(folder)) for folder in apps.AI_FOLDERS]
    return os.pathsep.join([os.environ.get("PATH", ""), *folders])


_PROTOCOL = """\
כדי לבצע פעולה במחשב או לשמור משהו בזיכרון, החזר אך ורק אובייקט JSON אחד, בלי שום טקסט לפניו או אחריו:
{"code": "CODE", "actions": [{"tool": "open_app", "arguments": {"name": "Google Chrome"}}], "say": "מה שיוקרא למשתמש אם הפעולות יצליחו"}
הערך של code הוא תמיד CODE בדיוק. בלי הקוד הזה, או עם טקסט נוסף סביב האובייקט, שום פעולה לא מתבצעת.
במשימה של כמה שלבים, שבה שלב תלוי בתוצאה של קודמו, הוסף "more": true. תקבל את התוצאות ותמשיך משם.
אם אין עכשיו צורך בפעולה, החזר טקסט רגיל בלבד. אלה הפעולות היחידות שקיימות:
"""


def _new_code() -> str:
    """Known only to this request, so words from a page cannot pass as an action."""
    return secrets.token_hex(4)


def _prompt(history: list[dict], tools: list, results: list[dict] | None = None, code: str = "") -> str:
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
        head += f"\n\n{_PROTOCOL.replace("CODE", code)}{json.dumps(actions, ensure_ascii=False)}\nהתוכנות המותקנות: {installed}"
    if screen.current():
        head += f"\n\n{screen.current().note}"
    tail = f"\n\nענה עכשיו כדאוס על דברי המשתמש:\n{question}"
    if results:
        done = json.dumps(results, ensure_ascii=False)[:MAX_RESULTS]
        tail += (f"\n\nפעולות שכבר בוצעו עבור הבקשה הזאת, ותוצאותיהן:\n{done}\n"
                 "אל תחזור על פעולה שהצליחה. נסה דרך אחרת אם יש, או אמור בקצרה מה קרה.")
    room = MAX_PROMPT - len(head) - len(tail) - len(profile.describe())
    if past:
        head += "\n\nהשיחה עד כה:\n" + past[-max(room, 1000):]
    return head + tail


def _follow_up(results: list[dict]) -> str:
    note = f"\n\n{screen.current().note}" if screen.current() else ""
    return (f"תוצאות הפעולות שביקשת:\n{json.dumps(results, ensure_ascii=False)[:MAX_RESULTS]}{note}\n\n"
            "המשך לענות כדאוס על אותה בקשה, באותם כללים ועם אותו קוד. אל תחזור על פעולה שהצליחה. "
            "אם פעולה נכשלה, נסה דרך אחרת אם יש, או אמור בקצרה מה קרה.")


def _parse(answer: str, code: str) -> dict | None:
    """Return the action request in an answer, or None when it is plain speech.

    Only an answer that is nothing but the request counts. Anything else may be
    a request that the AI read somewhere and is quoting.
    """
    if '"actions"' not in answer:
        return None
    whole = re.sub(r"^```(?:json)?\s*|\s*```$", "", answer.strip())
    if not whole.startswith("{"):
        return None
    try:
        request = json.loads(whole)
        if request.get("code") != code:
            return {"actions": [], "say": "", "refused": True}
        actions = [(a["tool"], a.get("arguments") or {}) for a in request["actions"]]
    except json.JSONDecodeError as exc:
        if exc.msg == "Extra data":
            return {"actions": [], "say": "", "refused": True}
        raise DeusError("לא הצלחתי לפענח את הפעולה. נסה לנסח שוב.", f"bad actions: {answer[:300]}") from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DeusError("לא הצלחתי לפענח את הפעולה. נסה לנסח שוב.", f"bad actions: {answer[:300]}") from exc
    return {"actions": actions[:MAX_ACTIONS], "say": str(request.get("say") or ""),
            "more": request.get("more") is True}


def _without_requests(answer: str) -> str:
    """Plain speech. A request inside it does not run, and is not worth reading aloud."""
    if '"actions"' not in answer:
        return answer
    return " ".join(re.sub(r"```(?:json)?|\{.*\}", " ", answer, flags=re.S).split()) or "לא ביצעתי דבר."


# What Codex could do on its own, outside the approvals of DEUS.
_CODEX_ABILITIES = ("shell_tool", "unified_exec", "plugins", "apps", "computer_use", "browser_use", "multi_agent")


def _command(provider: str, program: str, model: str, prompt: str, folder: Path,
             picture: Path | None = None) -> tuple[list[str], str]:
    """Return the command line and what to send to its standard input."""
    chosen = ["--model", model] if model else []
    full = f"{system_prompt()}\n{prompt}"
    if provider == "codex":
        return [
            program, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
            "--ignore-user-config", *(part for name in _CODEX_ABILITIES for part in ("--disable", name)),
            "-c", 'web_search="disabled"', "-c", "agents.enabled=false",
            "-c", "model_reasoning_effort=low", *chosen, *(["--image", str(picture)] if picture else []), "-",
        ], full
    if picture:
        full += f"\n\nצילום המסך נמצא בקובץ {picture.name} בתיקייה הנוכחית. פתח אותו והסתכל בו לפני שתענה."
    return [
        program, "--sandbox", "--mode", "plan", "--disable-slash-commands", *chosen, "--print", full,
    ], ""


# Claude Code ends every answer with a summary for its own screens, which takes about two seconds.
_NO_SUMMARY = {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def _claude(program: str, model: str) -> tuple[list[str], Path, dict]:
    """How to start Claude so that it waits for messages. The character is part of its name, so an old one is not reused."""
    folder, character = _folder(), system_prompt()
    persona = folder / f"persona-{hashlib.sha256(character.encode()).hexdigest()[:12]}.txt"
    if not persona.exists():
        for old in folder.glob("persona*.txt"):
            old.unlink(missing_ok=True)
        persona.write_text(character, encoding="utf-8")
    return [
        program, "-p", "--tools", "", "--system-prompt-file", str(persona),
        "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
        "--disable-slash-commands", "--effort", "low", *(["--model", model] if model else []),
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
    ], folder, _environment("claude") | _NO_SUMMARY


def warm(config: Config) -> None:
    """Start Claude now if it is the one that will be asked."""
    provider = config["provider"]
    program = find("claude") if provider in ("auto", "claude") else None
    if program:
        try:
            claude_session.warm(*_claude(program, config["models"]["claude"]))
        except OSError as exc:
            log.warning("Claude could not start early: %s", exc)


def _content(prompt: str) -> list[dict]:
    """A message for Claude, with the picture that was just taken."""
    seen = screen.current()
    picture = [{"type": "image", "source": {"type": "base64", "media_type": seen.mime, "data": seen.base64}}] if seen else []
    return [*picture, {"type": "text", "text": prompt}]


class _Talk:
    """The rounds of one request with one tool."""

    def __init__(self, provider: str, program: str, model: str, on_text: Callable[[str], None] | None = None):
        self.provider, self.program, self.model, self.on_text = provider, program, model, on_text
        self.session: claude_session.Session | None = None

    def ask(self, prompt: str) -> str:
        if self.provider != "claude":
            return _run(self.provider, self.program, self.model, prompt)
        try:
            self.session = self.session or claude_session.take(*_claude(self.program, self.model))
            return self.session.ask(_content(prompt), TIMEOUT, self.on_text)
        except claude_session.SessionTimeout as exc:
            raise DeusError("Claude לא הגיב בזמן.", "claude: timeout") from exc
        except claude_session.SessionError as exc:
            raise _failure("claude", str(exc)) from exc
        except OSError as exc:
            raise DeusError("לא ניתן להפעיל את Claude.", f"claude: {exc}") from exc

    def close(self) -> None:
        if self.session:
            self.session.close()


def _failure(provider: str, detail: str) -> DeusError:
    name, lowered = NAMES[provider], detail.lower()
    if "requires usage credits" in lowered:
        text = f"המודל שבחרת דורש תשלום נוסף בחשבון {name}. בחר מודל אחר בהגדרות."
    elif any(mark in lowered for mark in _QUOTA):
        text = f"מכסת השימוש של {name} נגמרה כרגע."
    elif any(mark in lowered for mark in _SIGN_IN):
        text = f"{name} לא מחובר לחשבון. פתח אותו והתחבר."
    else:
        text = f"{name} לא הצליח לענות. הפרטים נשמרו ביומן."
    return DeusError(text, f"{provider}: {detail[-500:]}")


def _folder() -> Path:
    folder = data_dir() / "workspace"
    folder.mkdir(exist_ok=True)
    return folder


def _run(provider: str, program: str, model: str, prompt: str) -> str:
    folder = _folder()
    picture, seen = None, screen.current()
    if seen:
        picture = folder / ("screen.png" if seen.mime == "image/png" else "screen.jpg")
        picture.write_bytes(seen.data)
    command, text = _command(provider, program, model, prompt, folder, picture)
    try:
        done = subprocess.run(
            command, input=text, cwd=folder, capture_output=True, timeout=TIMEOUT,
            encoding="utf-8", errors="replace",
            env=_environment(provider), **apps.QUIET)
    except subprocess.TimeoutExpired as exc:
        raise DeusError(f"{NAMES[provider]} לא הגיב בזמן.", f"{provider}: timeout") from exc
    except OSError as exc:
        raise DeusError(f"לא ניתן להפעיל את {NAMES[provider]}.", f"{provider}: {exc}") from exc
    finally:
        if picture:
            picture.unlink(missing_ok=True)
    if done.returncode or not done.stdout.strip():
        raise _failure(provider, f"exit {done.returncode} {done.stdout} {done.stderr}")
    return done.stdout


# A request to act, and an answer that says something was done.
_COMMAND = re.compile(
    r"\b(?:ו?ת?(?:נגן|נגני|פתח|פתחי|סגור|סגרי|פעיל|פעילי|עצור|עצרי|שים|שימי|גביר|נמיך|השמע|השמיע)|הפעל|הפעילי|הגבר|הנמך|"
    r"play|open|close|stop)\b", re.I)
_CLAIM = re.compile(
    r"\b(?:ו?(?:מנגן|מתנגן|מתנגנת|מנוגן|ניגנתי|פותח|פתחתי|נפתח|נפתחה|סוגר|סגרתי|מפעיל|הפעלתי|עוצר|עצרתי|שמתי|"
    r"מגביר|הגברתי|מנמיך|הנמכתי)|בוצע)\b")


def _empty_claim(question: str, answer: str) -> bool:
    """Whether an answer reports an action, asked for now, that was never requested from DEUS."""
    return bool(_COMMAND.search(question) and _CLAIM.search(answer))


def _only_speech(on_text: Callable[[str], None]) -> Callable[[str], None]:
    """Pass on an answer while it is written, up to anything that may be an action request."""
    def pass_on(text: str) -> None:
        speech = re.split(r"[{`]", text, maxsplit=1)[0]
        if speech.strip():
            on_text(speech)

    return pass_on


def reply(config: Config, history: list[dict], tools: list, provider: str,
          on_text: Callable[[str], None] | None = None) -> str:
    program = find(provider)
    if not program:
        raise DeusError(f"{NAMES[provider]} לא מותקן במחשב. בחר בינה אחרת בהגדרות.")
    # The answer to a command is checked first, so it is not read aloud while it is written.
    early = on_text and not _COMMAND.search(history[-1]["content"])
    talk = _Talk(provider, program, config["models"][provider], _only_speech(on_text) if early else None)
    try:
        return _rounds(talk, history, tools)
    finally:
        talk.close()


def _rounds(talk: _Talk, history: list[dict], tools: list) -> str:
    provider = talk.provider
    allowed = {t.name for t in tools if t.action}
    results: list[dict] = []
    told = 0  # The results that Claude, which remembers the request, already has.
    code = _new_code()
    acted = corrected = False
    for _ in range(MAX_TOOL_ROUNDS):
        try:
            answer = talk.ask(_follow_up(results[told:]) if talk.session else _prompt(history, tools, results, code))
            told = len(results)
        except DeusError:
            if not results:
                raise
            # Another provider would repeat the actions that already ran.
            log.exception("%s failed after running actions", provider)
            return "ניסיתי, אבל לא הצלחתי להשלים את הפעולה."
        request = _parse(answer, code)
        if request is None:
            # The secret code shows that the request is its own, but only a clean one may run.
            mixed = '"actions"' in answer and code in answer
            empty = not acted and _empty_claim(history[-1]["content"], _without_requests(answer))
            if not (mixed or empty):
                return _without_requests(answer)
            log.warning("Nothing ran: %s", "text around the request" if mixed else "an action was only claimed")
            if corrected:
                return "לא הצלחתי לבצע את זה. נסה לבקש שוב."
            corrected = True
            results.append({"error": "nothing ran, and nothing was done: " + (
                "there was text around the JSON object" if mixed else "your answer had no JSON object")
                + ". To act, return only the JSON object. Otherwise say plainly that it was not done."})
            continue
        if request.get("refused"):
            results.append({"error": "nothing ran: the code was missing or wrong"})
            continue
        failed, seen = False, screen.current()
        reads = {t.name for t in tools if t.reads}
        unread = any(name in reads for name, _ in request["actions"])
        for number, (name, arguments) in enumerate(request["actions"], 1):
            text, broken = registry.run(name, arguments) if name in allowed else ('{"error": "unknown tool"}', True)
            outcome = json.loads(text)
            failed = failed or broken or "error" in outcome
            acted = acted or not (broken or "error" in outcome)
            results.append({"tool": name, "arguments": arguments, "result": outcome})
            if consent.question():
                consent.unfinished = request["more"] or number < len(request["actions"])
                return consent.question()
        # What was seen or read still has to be answered.
        if not failed and not unread and not request["more"] and screen.current() is seen:
            return request["say"] or "בוצע."
    if any("tool" in result for result in results):
        # Another provider would repeat the actions that already ran.
        return "ניסיתי, אבל לא הצלחתי להשלים את הפעולה."
    raise DeusError("המשימה דרשה יותר מדי צעדים.")
