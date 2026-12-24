import base64
import time

import numpy as np
import pytest

from src.agent import Agent
from src.audio import interrupt
from src.audio.echo import EchoCanceller
from src.audio.recorder import BLOCK
from src.memory import Memory
from src.state import State

OWN = "אני דאוס, תוכנה שחיה בתוך המחשב שלך. מזג האוויר בחיפה נעים היום"


@pytest.mark.parametrize("text, wanted", [
    ("דאוס, עצור.", ""), ("עצור!", ""), ("די", ""), ("די, מספיק", ""), ("רגע רגע", ""), ("שקט", ""), ("דאוס", ""),
    ("דאוס, מה השעה?", "מה השעה?"), ("היי דאוס, תפתח כרום", "תפתח כרום"), ("אמא, איפה המפתחות", None),
    ("היה. דאוס, עצור.", ""), ("די נחמד פה היום", None), ("אני דאוס תוכנה שחיה", None), ("מזג האוויר בחיפה נעים", None), ("", None)])
def test_only_words_for_him_stop_him(text, wanted):
    assert interrupt.request(text, OWN) == wanted


@pytest.mark.parametrize("rough, levels, checked", [
    ("the keys", [0.25, 1], 0), ("Shake it", [0.25], 1), ("Dows At Soon", [0.25, 0], 1)])
def test_speech_is_noticed_and_checked_once(monkeypatch, rough, levels, checked):
    noticed = []
    monkeypatch.setattr(interrupt.local_whisper, "hear_phrase", lambda _m, _s: rough)
    monkeypatch.setattr(interrupt.threading.Thread, "start", lambda _self: None)
    ears = interrupt.Interrupter(noticed.append, lambda *_: True)
    ears._turn, ears._learned = 1, 9
    random = np.random.default_rng(1)
    for level, count in ((30, 40), (3000, 30), (30, 40)):
        for _ in range(count):
            heard = random.normal(0, level, BLOCK).astype(np.int16)
            ears._feed(1, np.concatenate([heard, np.zeros(BLOCK, np.int16)]))
    assert noticed == levels and ears._calls.qsize() == checked


@pytest.mark.parametrize("text, levels", [("סתם דיבור", [1]), ("דאוס, עצור", [])])
def test_full_model_decides(monkeypatch, text, levels):
    noticed, asked = [], []
    monkeypatch.setattr(interrupt.local_whisper, "transcribe", lambda _wav: text)
    ears = interrupt.Interrupter(noticed.append, lambda turn, wanted, _wav: asked.append((turn, wanted)) or True)
    ears._calls.put((3, np.zeros(BLOCK, np.int16)))
    deadline = time.time() + 3
    while not (noticed or asked) and time.time() < deadline:
        time.sleep(0.005)
    assert noticed == levels and asked == ([] if levels else [(3, "")])


def test_stops_only_the_answer_that_was_playing(config, tmp_path, monkeypatch):
    agent = Agent(config, Memory(tmp_path / "h.db"), lambda *_a, **_k: None)
    turn = agent._begin(State.SPEAKING)
    assert not agent._interrupt(turn - 1, "", b"") and agent.state is State.SPEAKING
    assert agent._interrupt(turn, "", b"") and agent.state is State.IDLE
    fed = []
    monkeypatch.setattr(agent._interrupter, "hear", lambda *a: fed.append(a))
    agent.hear(turn, [base64.b64encode(b"00").decode()])
    assert fed == []


def test_own_voice_is_removed_and_the_user_stays():
    random = np.random.default_rng(2)
    played = random.normal(0, 0.1, BLOCK * 200)
    room = np.zeros(2000)
    room[900], room[1300] = 0.6, 0.2
    echo = np.convolve(played, room)[:len(played)]
    user = np.zeros_like(played)
    user[-BLOCK * 20:] = random.normal(0, 0.05, BLOCK * 20)
    canceller = EchoCanceller(BLOCK)
    left = np.concatenate([canceller.process(a, b)[0] for a, b in zip(
        (echo + user).reshape(-1, BLOCK), played.reshape(-1, BLOCK))])
    before = slice(-BLOCK * 60, -BLOCK * 20)
    assert left[before].std() < 0.1 * echo[before].std()
    during = slice(-BLOCK * 20, None)
    assert np.corrcoef(left[during], user[during])[0, 1] > 0.9
