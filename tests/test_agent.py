import threading
import time

import pytest

from src import agent as agent_module
from src.agent import Agent
from src.audio.recorder import BLOCK_SECONDS, SilenceDetector
from src.audio.tts import split_sentences
from src.errors import DeusError
from src.memory import Memory
from src.state import State


@pytest.fixture
def rig(config, tmp_path, monkeypatch):
    events = []
    memory = Memory(tmp_path / "h.db")
    agent = Agent(config, memory, lambda name, **data: events.append((name, data)))
    monkeypatch.setattr(agent_module.tts, "synthesize", lambda _config, text: text.encode())
    return agent, memory, events


def wait_for(condition):
    deadline = time.time() + 3
    while not condition():
        assert time.time() < deadline, "timed out"
        time.sleep(0.005)


def test_full_turn(rig, monkeypatch):
    agent, memory, events = rig
    monkeypatch.setattr(agent_module.brain, "think", lambda _c, _h, _t: "משפט ראשון ארוך מספיק לבדיקה. משפט שני.")
    agent.ask("שלום")
    wait_for(lambda: any(d.get("last") for _, d in events))
    names = [d["state"] if n == "state" else n for n, d in events]
    assert names == ["thinking", "message", "message", "speaking", "speech", "speech"]
    assert [m["role"] for m in memory.recent()] == ["user", "assistant"]
    agent.speech_finished(events[-1][1]["turn"])
    assert agent.state is State.IDLE


def test_cancelled_turn_leaves_no_trace(rig, monkeypatch):
    agent, memory, events = rig
    gate, started = threading.Event(), threading.Event()

    def slow(_config, _history, _on_text):
        started.set()
        gate.wait(3)
        return "מאוחר מדי."

    monkeypatch.setattr(agent_module.brain, "think", slow)
    agent.ask("שלום")
    assert started.wait(3)
    agent.cancel()
    gate.set()
    time.sleep(0.1)
    assert agent.state is State.IDLE
    assert memory.recent() == []
    assert events[-1] == ("state", {"state": "idle", "turn": 2})


def test_failure_raises_alert(rig, monkeypatch):
    agent, _, events = rig

    def fail(_config, _history, _on_text):
        raise DeusError("תקלה")

    monkeypatch.setattr(agent_module.brain, "think", fail)
    agent.ask("שלום")
    wait_for(lambda: events[-1][0] == "notice")
    assert agent.state is State.ALERT
    assert events[-1][1]["text"] == "תקלה"


def feed(detector, rms, seconds):
    return any([detector.feed(rms) for _ in range(int(seconds / BLOCK_SECONDS))])


def test_silence_detector():
    detector = SilenceDetector()
    assert not feed(detector, 0.002, 2)
    assert not feed(detector, 0.1, 1)
    assert not feed(detector, 0.002, 1)
    assert feed(detector, 0.002, 0.5)
    assert feed(SilenceDetector(), 0.002, 9)


def test_split_sentences():
    assert split_sentences("**כן.** אני רואה את הכול מכאן. סוף הדרך קרוב.") == [
        "כן. אני רואה את הכול מכאן.", "סוף הדרך קרוב."]
    assert split_sentences("... \n !") == []
    long = "אור השמש מכיל את כל הצבעים, והכחול מתפזר, ולכן השמיים כחולים. כך זה, תמיד, בכל יום."
    assert split_sentences(long) == [
        "אור השמש מכיל את כל הצבעים,", "והכחול מתפזר, ולכן השמיים כחולים.", "כך זה, תמיד, בכל יום."]
    # The beginning is cut the same way while the rest is still being written.
    assert all(split_sentences(long[:n])[:-1] == split_sentences(long)[:len(split_sentences(long[:n])) - 1]
               for n in range(1, len(long)))


def hear(agent, monkeypatch, text, sure):
    monkeypatch.setattr(agent_module.stt, "transcribe", lambda _c, _w: text)
    agent._run(agent._begin(State.THINKING), None, b"", True, sure)


def test_a_mention_of_the_name_is_dropped(rig, monkeypatch):
    agent, memory, events = rig
    returned = []
    agent._on_nothing = lambda: returned.append(True)
    monkeypatch.setattr(agent_module.brain, "think", lambda *_: pytest.fail("must not be sent"))
    hear(agent, monkeypatch, "דאוס היא סדרה מעולה", sure=False)
    assert returned and agent.state is State.IDLE and memory.recent() == []
    assert not [e for e in events if e[0] in ("message", "notice")]


def test_calling_without_a_request_gets_an_answer_and_an_open_ear(rig, monkeypatch):
    agent, _, events = rig
    listened = []
    monkeypatch.setattr(agent, "listen", lambda auto_stop, guarded: listened.append((auto_stop, guarded)))
    hear(agent, monkeypatch, "שלום דאוס", sure=False)
    assert events[-1][1]["text"] == agent_module.PRESENT
    agent.speech_finished(events[-1][1]["turn"])
    assert listened == [(True, True)]


def test_request_after_the_name_is_answered(rig, monkeypatch):
    agent, _, _ = rig
    asked = []
    monkeypatch.setattr(agent_module.brain, "think", lambda _c, history, _t: asked.append(history[-1]["content"]) or "בסדר.")
    hear(agent, monkeypatch, "דאוס, ספר לי בדיחה", sure=False)
    assert asked == ["ספר לי בדיחה"]
