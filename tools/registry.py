"""Tool registration and execution.

To add a tool, create a module in this folder with a decorated function:

    @tool("tool_name", "What it does and when to use it.", {"city": {"type": "string"}})
    def tool_name(city: str) -> dict: ...

All parameters are required. Return anything JSON-serializable. Pass action=True
when the tool changes something, so it runs only when the model asks for it.
Add reads=True when its result is the answer, so the model sees it before it speaks.
ready says whether the tool can work now. One that cannot is not offered, which saves a useless round.
"""

import importlib
import json
import logging
import pkgutil
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable

import tools
from tools import consent

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    function: Callable
    action: bool = False
    reads: bool = False
    ready: Callable[[], bool] = lambda: True


_registry: dict[str, Tool] = {}
_visit = threading.local()  # The tools that a phone brings to its own request, and a note about it.


@contextmanager
def visiting(tools: list[Tool], note: str):
    """Add tools for the requests of this thread. One with a known name takes its place."""
    _visit.tools, _visit.note = {tool.name: tool for tool in tools}, note
    try:
        yield
    finally:
        _visit.tools, _visit.note = {}, ""


def visitor_tools() -> dict[str, Tool]:
    return getattr(_visit, "tools", {})


def visitor_note() -> str:
    return getattr(_visit, "note", "")


def tool(name: str, description: str, properties: dict | None = None, action: bool = False,
         reads: bool = False, ready: Callable[[], bool] = lambda: True):
    properties = properties or {}
    schema = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }

    def register(function: Callable) -> Callable:
        _registry[name] = Tool(name, description, schema, function, action, reads, ready)
        return function

    return register


def load_all() -> list[Tool]:
    for module in pkgutil.iter_modules(tools.__path__):
        if module.name != "registry":
            try:
                importlib.import_module(f"tools.{module.name}")
            except Exception:
                log.exception("Tool module %s failed to load", module.name)
    found = _registry | visitor_tools()
    return [found[name] for name in sorted(found) if found[name].ready()]


def run(name: str, arguments: dict) -> tuple[str, bool]:
    """Execute a tool. Returns (JSON text, is_error); never raises."""
    entry = visitor_tools().get(name) or _registry.get(name)
    if entry is None:
        return json.dumps({"error": f"unknown tool {name}"}), True
    wanted = set(entry.schema["properties"])
    if not isinstance(arguments, dict) or set(arguments) != wanted:
        log.warning("Tool %s did not run: its arguments do not match", name)
        return json.dumps({"error": f"nothing ran: arguments do not match the schema. Give exactly {sorted(wanted)}"}), True
    if entry.action and consent.question():
        return json.dumps({"error": "nothing else runs until the user approves or refuses"}), True
    log.info("Running tool %s", name)
    try:
        from tools import screen

        if name in screen.GUARDED and screen.outside():
            value = " ".join(str(v) for v in arguments.values())
            return json.dumps(consent.ask(
                screen.GUARDED[name].format(value), lambda: entry.function(**arguments))), False
        return json.dumps(entry.function(**arguments), ensure_ascii=False), False
    except Exception as exc:
        log.exception("Tool %s failed", name)
        return json.dumps({"error": str(exc)}, ensure_ascii=False), True
