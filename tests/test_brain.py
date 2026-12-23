import json
from types import SimpleNamespace

import pytest

from src import brain
from src.audio import stt
from src.brain import anthropic, gemini, local_cli, ollama, openai_compat
from src.errors import DeusError
from tools import registry

HISTORY = [{"role": "user", "content": "מה השעה?"}]


def scripted(monkeypatch, module, *responses):
    """Replace module.post, recording request bodies and replaying responses."""
    sent, queue = [], list(responses)

    def fake(url, **kwargs):
        sent.append(json.loads(json.dumps({"url": url, **{k: v for k, v in kwargs.items() if k != "files"}})))
        return queue.pop(0)

    monkeypatch.setattr(module, "post", fake)
    return sent


def test_missing_key_is_reported_in_hebrew(config):
    with pytest.raises(DeusError, match="לא נמצאה בינה"):
        brain.think(config, HISTORY)
    config.update({"provider": "gemini"})
    with pytest.raises(DeusError, match="מפתח"):
        brain.think(config, HISTORY)


def test_gemini_tool_loop_returns_steps_unchanged(config, monkeypatch):
    config.update({"api_keys": {"gemini": "k"}})
    thought = {"type": "thought", "signature": "sig"}
    call = {"type": "function_call", "id": "c1", "name": "get_current_time", "arguments": {}}
    final = {"type": "model_output", "content": [{"type": "text", "text": "חמש בדיוק."}]}
    sent = scripted(monkeypatch, gemini, {"steps": [thought, call]}, {"steps": [final]})
    assert brain.think(config, HISTORY) == "חמש בדיוק."
    second = sent[1]["json"]
    assert second["store"] is False
    assert second["input"][1:3] == [thought, call]
    assert second["input"][3]["call_id"] == "c1"
    assert "k" not in sent[0]["url"].split("/")


def test_openai_tool_loop(config, monkeypatch):
    config.update({"provider": "ollama"})
    monkeypatch.setattr(ollama, "_models", lambda _config: [{"name": "gemma3:latest", "capabilities": ["tools"]}])
    call = {"id": "c1", "type": "function", "function": {"name": "get_current_time", "arguments": "{}"}}
    sent = scripted(
        monkeypatch, openai_compat,
        {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [call]}}]},
        {"choices": [{"message": {"role": "assistant", "content": "כעת."}}]},
    )
    assert brain.think(config, HISTORY) == "כעת."
    assert sent[0]["url"] == "http://localhost:11434/v1/chat/completions"
    assert "iso" in sent[1]["json"]["messages"][-1]["content"]


def test_endless_tool_calls_stop(config, monkeypatch):
    config.update({"api_keys": {"gemini": "k"}})
    call = {"type": "function_call", "id": "c", "name": "get_current_time", "arguments": {}}
    scripted(monkeypatch, gemini, *[{"steps": [call]}] * brain.MAX_TOOL_ROUNDS)
    with pytest.raises(DeusError):
        brain.think(config, HISTORY)


def test_anthropic_tool_loop(config, monkeypatch):
    config.update({"provider": "anthropic", "api_keys": {"anthropic": "k"}})
    use = SimpleNamespace(type="tool_use", id="t1", name="get_current_time", input={})
    text = SimpleNamespace(type="text", text="כעת.")
    queue = [SimpleNamespace(stop_reason="tool_use", content=[use]),
             SimpleNamespace(stop_reason="end_turn", content=[text])]
    calls = []

    def create(**kwargs):
        calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return queue.pop(0)

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: client)
    assert brain.think(config, HISTORY) == "כעת."
    result = calls[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "t1" and result["is_error"] is False


def test_transcription_picks_the_provider_with_a_key(config, monkeypatch):
    with pytest.raises(DeusError):
        stt.transcribe(config, b"wav")
    config.update({"api_keys": {"openai": "k"}})
    sent = scripted(monkeypatch, stt, {"text": " שלום "})
    assert stt.transcribe(config, b"wav") == "שלום"
    assert sent[0]["data"] == {"model": "gpt-transcribe", "languages[]": "he"}


def test_gemini_silence_marker_is_empty_text(config, monkeypatch):
    config.update({"api_keys": {"gemini": "k"}})
    step = {"type": "model_output", "content": [{"type": "text", "text": "NO_SPEECH"}]}
    scripted(monkeypatch, gemini, {"steps": [step]})
    assert stt.transcribe(config, b"wav") == ""


def test_registry_never_raises():
    registry.load_all()
    assert registry.run("missing", {})[1] is True
    assert registry.run("get_current_time", {"x": 1})[1] is True
    assert registry.run("get_current_time", None)[1] is True
    assert registry.run("get_system_status", {})[1] is False
