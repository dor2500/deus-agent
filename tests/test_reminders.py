import json
import time
from datetime import datetime

import pytest

from src import brain
from src.agent import Agent
from src.brain import local_cli
from src.clock import Clock
from src.memory import Memory
from src.state import State
from tools import consent, registry, reminders, routines, screen


@pytest.fixture
def memory(tmp_path):
    memory = Memory(tmp_path / "h.db")
    reminders.bind(memory)
    routines.bind(memory)
    registry.load_all()
    return memory


def stamp(text):
    return datetime.fromisoformat(text).timestamp()


@pytest.mark.parametrize("repeat, following", [
    ("daily", "2026-12-25T08:00"), ("workdays", "2026-12-27T08:00"), ("weekly", "2026-12-31T08:00"), ("", None)])
def test_repeating(repeat, following):
    # A Thursday. The working week starts on Sunday.
    found = reminders.next_time(stamp("2026-12-24T08:00"), repeat, stamp("2026-12-24T08:00"))
    assert found == (stamp(following) if following else None)


def test_long_absence_is_not_made_up_for():
    assert reminders.next_time(stamp("2026-01-01T08:00"), "daily", stamp("2026-12-24T09:00")) == stamp("2026-12-25T08:00")


def test_wrong_times_are_refused(memory):
    for at, seconds in (("2020-01-01T10:00", 0), ("tomorrow", 0), ("", 0), ("", -5)):
        assert "error" in reminders.set_reminder("x", at, seconds, "once")
    assert memory.reminders() == []


def test_reminder_is_spoken_once_and_waits_while_busy(memory):
    said, free = [], [False]
    clock = Clock(memory, lambda text, missed: free[0] and (said.append((text, missed)) or True))
    reminders.set_reminder("לשתות מים", "", 60, "once")
    assert 0 < clock.check() <= 30 and not said
    memory.move_reminder(1, time.time() - 1)
    clock.check()
    assert memory.reminders()
    free[0] = True
    clock.check()
    assert said == [("לשתות מים", "")] and memory.reminders() == []


def test_missed_and_repeating(memory):
    said = []
    clock = Clock(memory, lambda text, missed: said.append(missed) or True)
    memory.add_reminder("כדור", time.time() - 7200, "daily")
    clock.check()
    assert said[0] and memory.reminders()[0]["at"] > time.time()


def test_routine_checks_what_it_saves(memory):
    save = routines.save_routine
    assert "error" in save("בוקר טוב", '[{"tool": "type_text", "arguments": {"text": "x"}}]', "")
    assert "error" in save("בוקר טוב", '[{"tool": "set_volume", "arguments": {}}]', "")
    assert "error" in save("בוקר טוב", "nonsense", "") and "error" in save("בוקר טוב", "[]", "")
    assert "saved" in save("בוקר טוב!", '[{"tool": "set_volume", "arguments": {"percent": 30}}]', "")
    assert "saved" in save("בוקר טוב", '[{"tool": "set_volume", "arguments": {"percent": 50}}]', "")
    assert len(memory.routines()) == 1


@pytest.fixture
def agent(config, memory, monkeypatch):
    events = []
    agent = Agent(config, memory, lambda name, **data: events.append((name, data)))
    monkeypatch.setattr("src.agent.tts.synthesize", lambda _config, text: text.encode())
    agent.events = events
    return agent


def test_greeting_that_is_a_routine(agent, monkeypatch, bare_computer):
    routines.save_routine("בוקר טוב", '[{"tool": "set_volume", "arguments": {"percent": 30}}]', "מה השעה")
    monkeypatch.setattr("src.agent.stt.transcribe", lambda *_: "בוקר טוב, דאוס.")
    monkeypatch.setattr(brain, "think", lambda _c, history: history[-1]["content"] + " שבע.")
    agent._run(agent._begin(State.THINKING), None, b"", True, False)
    assert bare_computer == [("volume", 30)] and agent.events[-1][1]["text"] == "מה השעה שבע."


def test_announcement_speaks_or_runs_a_routine(agent, bare_computer):
    routines.save_routine("לילה טוב", '[{"tool": "set_volume", "arguments": {"percent": 5}}]', "")
    for text, missed, volume in (("לשתות", "", []), ("לילה טוב", "08:00", []), ("לילה טוב", "", [("volume", 5)])):
        assert agent.announce(text, missed) and not agent.announce(text, missed)
        deadline = time.time() + 3
        while agent.state is not State.SPEAKING and time.time() < deadline:
            time.sleep(0.005)
        assert agent.state is State.SPEAKING and bare_computer == volume
        agent.cancel()


def test_words_on_the_screen_cannot_plan_ahead(memory):
    screen.mark_outside()
    registry.run("set_reminder", {"text": "x", "at": "", "in_seconds": 5, "repeat": "once"})
    assert memory.reminders() == [] and consent.question()


def test_steps_that_need_results_continue(config, memory, monkeypatch):
    def step(**extra):
        return json.dumps({"code": "c0de", "actions": [
            {"tool": "set_volume", "arguments": {"percent": 10}}], "say": "בוצע.", **extra})

    answers, prompts = [step(more=True), step(), "never"], []
    monkeypatch.setattr(local_cli, "find", lambda p: "x" if p == "claude" else None)
    monkeypatch.setattr(local_cli._Talk, "ask", lambda *a: prompts.append(a[-1]) or answers.pop(0))
    assert brain.think(config, [{"role": "user", "content": "x"}]) == "בוצע."
    assert len(prompts) == 2 and '"volume": 10' in prompts[1]


@pytest.mark.parametrize("reply, goes_on", [("כן", True), ("לא", False), ("מה השעה", False)])
def test_task_goes_on_after_an_approval(agent, config, monkeypatch, bare_computer, reply, goes_on):
    asked = []
    act = {"tool": "open_website", "arguments": {"url": "https://a.example"}}
    answers = [json.dumps({"code": "c0de", "actions": [act], "say": "", "more": True}), "הסוף."]
    monkeypatch.setattr(local_cli, "find", lambda p: "x" if p == "claude" else None)
    monkeypatch.setattr(local_cli._Talk, "ask", lambda *a: asked.append(a[-1]) or answers.pop(0))
    monkeypatch.setattr(screen, "begin", lambda *_: screen.mark_outside())
    agent._run(agent._begin(State.THINKING), "משימה", None)
    assert consent.question() and bare_computer == []
    agent._run(agent._begin(State.THINKING), reply, None)
    assert ("כבר בוצעה" in asked[-1]) is goes_on and bool(bare_computer) is goes_on
    assert not consent.unfinished
