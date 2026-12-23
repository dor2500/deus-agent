"""Google Gemini through the Interactions API, stateless (store=false)."""

from src.brain import MAX_TOOL_ROUNDS
from src.config import Config
from src.errors import DeusError, post
from src.persona import system_prompt
from tools import registry, screen

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def interact(config: Config, body: dict) -> list[dict]:
    """Send one stateless interaction and return the model's steps."""
    headers = {"x-goog-api-key": config.api_key("gemini"), "Api-Revision": "2026-05-20"}
    data = post(URL, headers=headers, json={**body, "store": False})
    return data.get("steps") or []


def text_of(steps: list[dict]) -> str:
    return "".join(
        block.get("text", "")
        for step in steps
        if step.get("type") == "model_output"
        for block in step.get("content") or []
        if block.get("type") == "text"
    )


def _picture(seen: screen.Picture) -> dict:
    return {"type": "user_input", "content": [
        {"type": "image", "data": seen.base64, "mime_type": seen.mime}, {"type": "text", "text": screen.NOTE}]}


def reply(config: Config, history: list[dict], tools: list) -> str:
    steps = [
        {
            "type": "user_input" if m["role"] == "user" else "model_output",
            "content": [{"type": "text", "text": m["content"]}],
        }
        for m in history
    ]
    seen = screen.current()
    if seen:
        steps.insert(-1, _picture(seen))
    declarations = [
        {
            "type": "function",
            "name": t.name,
            "description": t.description,
            "parameters": {k: v for k, v in t.schema.items() if k != "additionalProperties"},
        }
        for t in tools
    ]
    for _ in range(MAX_TOOL_ROUNDS):
        output = interact(
            config,
            {
                "model": config["models"]["gemini"],
                "system_instruction": system_prompt(),
                "input": steps,
                "tools": declarations,
            },
        )
        calls = [s for s in output if s.get("type") == "function_call"]
        if not calls:
            return text_of(output)
        # Model steps must be returned unchanged, thought signatures included.
        steps += output
        for call in calls:
            result, _ = registry.run(call["name"], call.get("arguments") or {})
            steps.append(
                {
                    "type": "function_result",
                    "name": call["name"],
                    "call_id": call["id"],
                    "result": [{"type": "text", "text": result}],
                }
            )
        if screen.current() is not seen:
            seen = screen.current()
            steps.append(_picture(seen))
    raise DeusError("המשימה דרשה יותר מדי צעדים.")
