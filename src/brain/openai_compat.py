"""Any OpenAI-compatible chat endpoint."""

import json

from src.brain import MAX_TOOL_ROUNDS
from src.config import Config
from src.errors import DeusError, post
from src.persona import system_prompt
from tools import registry, screen


def _picture(seen: screen.Picture) -> dict:
    return {"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:{seen.mime};base64,{seen.base64}"}},
        {"type": "text", "text": screen.NOTE}]}


def reply(
    config: Config, history: list[dict], tools: list, provider: str = "openai", model: str = ""
) -> str:
    model = model or config["models"][provider]
    key = config.api_key(provider)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    url = config["base_urls"][provider].rstrip("/") + "/chat/completions"
    messages = [{"role": "system", "content": system_prompt()}]
    messages += [{"role": m["role"], "content": m["content"]} for m in history]
    seen = screen.current()
    if seen:
        messages.insert(-1, _picture(seen))
    declarations = [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.schema},
        }
        for t in tools
    ]
    for _ in range(MAX_TOOL_ROUNDS):
        body = {"model": model, "messages": messages}
        if declarations:
            body["tools"] = declarations
        data = post(url, headers=headers, json=body)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DeusError("התקבלה תשובה לא תקינה מהשירות.", str(data)[:300]) from exc
        calls = message.get("tool_calls")
        if not calls:
            return message.get("content") or ""
        messages.append(message)
        for call in calls:
            try:
                arguments = json.loads(call["function"]["arguments"] or "{}")
            except ValueError:
                arguments = None
            result, _ = registry.run(call["function"]["name"], arguments)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if screen.current() is not seen:
            seen = screen.current()
            messages.append(_picture(seen))
    raise DeusError("המשימה דרשה יותר מדי צעדים.")
