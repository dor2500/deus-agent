"""Anthropic Claude through the official SDK."""

from anthropic import Anthropic, APIConnectionError, APIStatusError

from src.brain import MAX_TOOL_ROUNDS
from src.config import Config
from src.errors import DeusError, error_for_status
from src.persona import system_prompt
from tools import registry, screen


def _picture(seen: screen.Picture) -> list[dict]:
    source = {"type": "base64", "media_type": seen.mime, "data": seen.base64}
    return [{"type": "image", "source": source}, {"type": "text", "text": screen.NOTE}]


def reply(config: Config, history: list[dict], tools: list) -> str:
    client = Anthropic(api_key=config.api_key("anthropic"), timeout=90.0)
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    seen = screen.current()
    if seen:
        messages[-1]["content"] = [*_picture(seen), {"type": "text", "text": messages[-1]["content"]}]
    declarations = [
        {"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools
    ]
    model = config["models"]["anthropic"]
    # Low effort keeps spoken replies fast. Haiku has no server-side fallback.
    options = {"output_config": {"effort": "low"}}
    if "haiku" not in model:
        options |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            response = client.beta.messages.create(
                model=model,
                max_tokens=16000,
                system=system_prompt(),
                messages=messages,
                tools=declarations,
                **options,
            )
            if response.stop_reason == "refusal":
                raise DeusError("על כך לא אוכל להשיב.", "refusal")
            if response.stop_reason != "tool_use":
                return "".join(b.text for b in response.content if b.type == "text")
            messages.append({"role": "assistant", "content": response.content})
            results = []
            for block in response.content:
                if block.type == "tool_use":
                    text, failed = registry.run(block.name, block.input)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": text,
                            "is_error": failed,
                        }
                    )
            if screen.current() is not seen:
                seen = screen.current()
                results += _picture(seen)
            messages.append({"role": "user", "content": results})
    except APIStatusError as exc:
        raise error_for_status(exc.status_code, exc.message) from exc
    except APIConnectionError as exc:
        raise DeusError("אין חיבור לשירות. בדוק את הרשת.", type(exc).__name__) from exc
    raise DeusError("המשימה דרשה יותר מדי צעדים.")
