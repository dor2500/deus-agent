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
    monkeypatch.setattr(agent_module.brain, "think", lambda _c, _h: "משפט ראשון ארוך מספיק לבדיקה. משפט שני.")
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

    def slow(_config, _history):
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

    def fail(_config, _history):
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
