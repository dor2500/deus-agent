import pytest

from src.agent import Agent
from src.memory import Memory
from src.persona import system_prompt
from tools import registry


@pytest.fixture
def memory(config, tmp_path):
    memory = Memory(tmp_path / "facts.db")
    Agent(config, memory, lambda *_args, **_kw: None)
    registry.load_all()
    return memory


def test_name_and_facts_reach_the_prompt(config, memory):
    assert "אינך יודע את שם המשתמש" in system_prompt()
    registry.run("set_user_name", {"name": "  נועם \n לוי "})
    registry.run("remember", {"fact": "אוהב קפה שחור."})
    registry.run("remember", {"fact": "אוהב קפה שחור."})
    assert config["user_name"] == "נועם לוי"
    assert [f["content"] for f in memory.facts()] == ["אוהב קפה שחור."]
    assert "נועם לוי" in system_prompt() and "אוהב קפה שחור." in system_prompt()


def test_facts_survive_clearing_history_and_can_be_forgotten(memory):
    registry.run("remember", {"fact": "יש לו כלב."})
    memory.clear()
    assert len(memory.facts()) == 1
    assert "no such fact" in registry.run("forget", {"fact": "משהו אחר"})[0]
    registry.run("forget", {"fact": "יש לו כלב."})
    assert memory.facts() == []


def test_memory_has_a_limit(memory, monkeypatch):
    monkeypatch.setattr("tools.profile.MAX_FACTS", 1)
    registry.run("remember", {"fact": "א" * 900})
    assert "error" in registry.run("remember", {"fact": "ב"})[0]
    assert len(memory.facts()[0]["content"]) == 150
