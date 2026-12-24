import base64

import numpy as np
import pytest

from src.agent import Agent
from src.audio import interrupt
from src.audio.recorder import BLOCK
from src.memory import Memory
from src.state import State

OWN = "אני דאוס, תוכנה שחיה בתוך המחשב שלך. מזג האוויר בחיפה נעים היום"


@pytest.mark.parametrize("text, wanted", [
    ("דאוס, עצור.", ""), ("עצור!", ""), ("די", ""), ("די, מספיק", ""), ("רגע רגע", ""), ("שקט", ""), ("דאוס", ""),
    ("דאוס, מה השעה?", "מה השעה?"), ("היי דאוס, תפתח כרום", "תפתח כרום"), ("אמא, איפה המפתחות", None),
    ("די נחמד פה היום", None), ("אני דאוס תוכנה שחיה", None), ("מזג האוויר בחיפה נעים", None), ("", None)])
def test_only_words_for_him_stop_him(text, wanted):
    assert interrupt.request(text, OWN) == wanted


def test_speech_is_noticed_and_checked_once(monkeypatch):
    noticed, asked = [], []
    monkeypatch.setattr(interrupt.threading.Thread, "start", lambda _self: None)
    monkeypatch.setattr(interrupt.local_whisper, "transcribe", lambda wav: asked.append(len(wav)) or "סתם דיבור")
    ears = interrupt.Interrupter(noticed.append, lambda *_: pytest.fail("not a request"))
    random = np.random.default_rng(1)
    for level, count in ((30, 40), (3000, 30), (30, 40)):
        for _ in range(count):
            ears._feed(1, random.normal(0, level, BLOCK).astype(np.int16))
    assert noticed == [True, False] and len(asked) == 1


def test_stops_only_the_answer_that_was_playing(config, tmp_path, monkeypatch):
    agent = Agent(config, Memory(tmp_path / "h.db"), lambda *_a, **_k: None)
    turn = agent._begin(State.SPEAKING)
    assert not agent._interrupt(turn - 1, "") and agent.state is State.SPEAKING
    assert agent._interrupt(turn, "") and agent.state is State.IDLE
    fed = []
    monkeypatch.setattr(agent._interrupter, "hear", lambda *a: fed.append(a))
    agent.hear(turn, base64.b64encode(b"00").decode())
    assert fed == []
