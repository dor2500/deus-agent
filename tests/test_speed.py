"""What makes DEUS answer sooner: an early draft, a waiting Claude, and speaking before the end."""

import sys
import threading
import time

import numpy as np
import pytest

from src import agent as agent_module
from src import brain
from src.agent import Agent
from src.audio import local_whisper, recorder
from src.audio.draft import Draft
from src.brain import claude_session, local_cli
from src.memory import Memory
from src.persona import system_prompt
from src.state import State
from tools import registry

# Repeats each question in two pieces, the way Claude Code reports an answer.
_CLAUDE = '''
import json, sys, time
for line in sys.stdin:
    text = json.loads(line)["message"]["content"][-1]["text"]
    if text == "end":
        sys.exit("please log in")
    if text == "hang":
        time.sleep(30)
    for piece in (text, " end."):
        print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
              "delta": {"type": "text_delta", "text": piece}}}), flush=True)
    print(json.dumps({"type": "result", "is_error": text == "bad", "result": text + " end."}), flush=True)
'''


@pytest.fixture
def session(tmp_path):
    opened = claude_session.Session([sys.executable, "-c", _CLAUDE], tmp_path, None)
    yield opened
    opened.close()


def say(text):
    return [{"type": "text", "text": text}]


def test_one_process_answers_several_messages(session):
    heard = []
    assert session.ask(say("first"), 10, heard.append) == "first end."
    assert heard == ["first", "first end."]
    assert session.ask(say("second"), 10) == "second end."


def test_a_failing_process_says_why(session):
    with pytest.raises(claude_session.SessionError, match="bad"):
        session.ask(say("bad"), 10)
    with pytest.raises(claude_session.SessionError, match="log in"):
        session.ask(say("end"), 10)


def test_a_silent_process_is_stopped(session):
    began = time.monotonic()
    with pytest.raises(claude_session.SessionTimeout):
        session.ask(say("hang"), 0.5)
    assert time.monotonic() - began < 5
    session._process.wait(5)


def test_the_waiting_process_is_used_once_and_only_when_it_fits(tmp_path):
    from importlib import reload

    fresh = reload(claude_session)  # The fixtures replaced its functions.
    command = [sys.executable, "-c", _CLAUDE]
    fresh.warm(command, tmp_path, None)
    waiting = fresh._spare
    taken = fresh.take(command, tmp_path, None)
    another = fresh.take(command, tmp_path, None)
    fresh.warm(command, tmp_path, None)
    unfit = fresh._spare
    other = fresh.take([*command, "x"], tmp_path, None)
    try:
        assert taken is waiting and another is not taken and other is not unfit
        unfit._process.wait(5)
    finally:
        for opened in (taken, another, other):
            opened.close()


@pytest.fixture
def rig(config, tmp_path, monkeypatch):
    events = []
    agent = Agent(config, Memory(tmp_path / "h.db"), lambda name, **data: events.append((name, data)))
    monkeypatch.setattr(agent_module.tts, "synthesize", lambda _config, text: text.encode())
    return agent, events


ANSWER = "המשפט הראשון ארוך מספיק. המשפט השני גם ארוך מספיק. וזה הסוף של התשובה."


def test_speaking_starts_before_the_answer_ends(rig, monkeypatch):
    agent, events = rig
    spoken = lambda: [d["text"] for n, d in events if n == "speech"]  # noqa: E731
    early = []

    def think(_config, _history, on_text):
        for size in range(1, len(ANSWER) + 1):
            on_text(ANSWER[:size])
        deadline = time.time() + 3
        while len(spoken()) < 2 and time.time() < deadline:
            time.sleep(0.005)
        early.extend(spoken())
        return ANSWER

    monkeypatch.setattr(agent_module.brain, "think", think)
    agent._run(agent._begin(State.THINKING), "שאלה", None)
    assert len(early) == 2 and agent.state is State.SPEAKING
    assert " ".join(spoken()) == ANSWER
    assert [d["last"] for n, d in events if n == "speech"] == [False, False, True]
    assert [d["text"] for n, d in events if n == "message"] == ["שאלה", ANSWER]


def test_an_action_request_is_never_spoken():
    heard = []
    listener = local_cli._only_speech(heard.append)
    for text in ('{"code": "c0de"', '```json\n{"actions"', " ", 'רגע אחד. {"actions": []}'):
        listener(text)
    assert heard == ["רגע אחד. "]


def test_a_started_answer_is_not_started_again_by_another_ai(config, monkeypatch):
    asked = []

    def ask(name, _config, _history, on_text):
        asked.append(name)
        on_text("התחלה")
        raise agent_module.DeusError("נפל")

    monkeypatch.setattr(brain, "candidates", lambda _c: ["claude", "codex"])
    monkeypatch.setattr(brain, "_ask", ask)
    with pytest.raises(agent_module.DeusError):
        brain.think(config, [{"role": "user", "content": "x"}], lambda _t: None)
    assert asked == ["claude"]


def test_draft_is_used_only_if_nothing_was_added():
    draft = Draft(lambda wav: wav.decode())
    draft.start(b"hello", 1.5)
    assert draft.text(1.5) == "hello"
    assert draft.text(2.0) is None
    broken = Draft(lambda _wav: 1 / 0)
    broken.start(b"", 1.0)
    assert broken.text(1.0) is None and Draft(str).text(0.0) is None


def test_recorder_offers_a_draft_at_each_pause(monkeypatch):
    class Stream:
        def close(self):
            pass

    monkeypatch.setattr(recorder, "open_stream", lambda *_: Stream())
    pauses, ended = [], threading.Event()
    rec = recorder.Recorder("", lambda _l: None, ended.set, on_pause=lambda wav, speech: pauses.append((len(wav), speech)))
    rec.auto_stop = True
    loud, quiet = np.full(recorder.BLOCK, 5000, np.int16), np.zeros(recorder.BLOCK, np.int16)

    def feed(block, seconds):
        for _ in range(int(seconds / recorder.BLOCK_SECONDS)):
            rec._on_block(block)

    feed(loud, 1), feed(quiet, 0.6)
    assert not ended.is_set()
    feed(loud, 1), feed(quiet, 1.1)
    assert ended.wait(3)
    deadline = time.time() + 3
    while len(pauses) < 2 and time.time() < deadline:
        time.sleep(0.005)
    assert len(pauses) == 2 and max(p[1] for p in pauses) == rec.speech


def test_window_covers_the_words():
    assert local_whisper.window(0.5) == 800
    assert local_whisper.window(10) == 1200
    assert local_whisper.window(29.5) == local_whisper.window(60) == 3000


def test_what_is_not_connected_is_not_offered(rig, config):
    names = lambda: {t.name for t in registry.load_all()}  # noqa: E731
    assert not names() & {"read_calendar", "read_mail", "send_mail", "home_devices", "control_home"}
    assert "היומן, המייל, מכשירי הבית" in system_prompt()
    config.update({"api_keys": {"calendar": "https://cal.example/x.ics"}})
    assert "read_calendar" in names() and "אין לך כלים עבורם: המייל, מכשירי הבית" in system_prompt()
