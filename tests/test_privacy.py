import pytest

from src import brain, bridge, privacy
from src.agent import Agent
from src.audio import local_whisper, stt, tts
from src.brain import ollama
from src.errors import DeusError
from src.memory import Memory
from src.paths import data_dir
from src.persona import system_prompt
from src.state import State
from tools import registry


@pytest.fixture
def memory(tmp_path):
    return Memory(tmp_path / "history.db")


@pytest.fixture
def events():
    return []


@pytest.fixture
def agent(config, memory, events):
    registry.load_all()
    return Agent(config, memory, lambda name, **values: events.append((name, values)))


def talk(agent, monkeypatch, text, answer="תשובה."):
    seen = []
    monkeypatch.setattr(brain, "think", lambda _config, history, *_: seen.append([m["content"] for m in history]) or answer)
    monkeypatch.setattr(tts, "synthesize", lambda *_: b"sound")
    agent._run(agent._begin(State.THINKING), text, None)
    return seen[0]


def test_private_mode_writes_nothing_and_uses_nothing_saved(agent, config, memory, monkeypatch):
    memory.add_exchange("שאלה ישנה", "תשובה ישנה")
    memory.add_fact("גר בחיפה.")
    config.update({"private": True, "user_name": "נועם"})
    assert "נועם" not in system_prompt() and "גר בחיפה" not in system_prompt()
    assert "private mode" in registry.run("remember", {"fact": "אוהב תה."})[0]
    assert "private mode" in registry.run("set_user_name", {"name": "דנה"})[0]

    assert talk(agent, monkeypatch, "סוד אחד") == ["סוד אחד"]
    # The private conversation itself still goes on.
    assert talk(agent, monkeypatch, "המשך") == ["סוד אחד", "תשובה.", "המשך"]
    assert memory.count() == 2 and len(memory.facts()) == 1

    config.update({"private": False})
    agent.apply_privacy()
    assert talk(agent, monkeypatch, "שוב רגיל") == ["שאלה ישנה", "תשובה ישנה", "שוב רגיל"]
    assert memory.count() == 4


def test_muted_microphone_never_opens(agent, config, events, monkeypatch):
    opened = []
    monkeypatch.setattr("src.agent.Recorder", lambda *_a, **_k: opened.append("recorder"))
    monkeypatch.setattr("src.agent.WakeListener", lambda *_a: opened.append("wake"))
    monkeypatch.setattr(local_whisper, "installed", lambda: True)
    config.update({"muted": True, "wake_word": True})
    agent.update_wake_listener()
    agent.listen(True)
    assert opened == [] and agent.state is State.IDLE
    assert any(name == "notice" and "מושתק" in values["text"] for name, values in events)


def test_everything_stays_here(config, monkeypatch):
    config.update({"local_only": True, "provider": "openai", "stt_provider": "openai",
                   "api_keys": {"openai": "key", "gemini": "key"}})
    with pytest.raises(DeusError):
        brain.think(config, [{"role": "user", "content": "שלום"}])
    with pytest.raises(DeusError):
        stt.check(config)
    monkeypatch.setattr(ollama, "is_installed", lambda: True)
    assert brain.candidates(config) == ["ollama"]
    config.update({"base_urls": {"ollama": "http://example.com:11434/v1"}})
    assert brain.candidates(config) == [], "an Ollama on another computer is not here"

    started = []
    monkeypatch.setattr("src.brain.local_cli.warm", started.append)
    brain.warm(config)
    assert started == []


def test_the_voice_stays_here(config, monkeypatch):
    config.update({"local_only": True, "speaker": "he-IL-HilaNeural"})
    monkeypatch.setattr(tts, "_hedged", lambda *_: pytest.fail("went online"))
    monkeypatch.setattr(tts.voice, "synthesize", lambda *_: b"system")
    assert tts.synthesize(config, "שלום") == b"system"
    config.update({"speaker": "deus"})
    monkeypatch.setattr(tts.local_voice, "installed", lambda: False)
    assert tts.synthesize(config, "שלום") == b"system"


def test_ollama_cloud_models_are_left_out(config, monkeypatch):
    class Answer:
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: {"models": [{"name": "big:120b-cloud"}, {"name": "x", "remote_host": "https://ollama.com"}, {"name": "gemma3"}]})

    monkeypatch.setattr(ollama.requests, "get", lambda *_a, **_k: Answer)
    assert len(ollama._models(config)) == 3
    config.update({"local_only": True})
    assert [m["name"] for m in ollama._models(config)] == ["gemma3"]


def test_the_report_follows_the_settings(config, memory, monkeypatch):
    monkeypatch.setattr(ollama, "is_installed", lambda: True)
    monkeypatch.setattr(privacy.local_voice, "installed", lambda: True)
    config.update({"api_keys": {"gemini": "key", "mail": "pass"}, "provider": "gemini", "stt_provider": "gemini"})
    flows = {flow["what"]: flow for flow in privacy.report(config, memory)["flows"]}
    assert "Google" in flows["השיחה, וצילומים כשביקשת"]["where"] and flows["הקול שלך"]["outside"]
    assert "מייל" in flows["מידע מהחיבורים"]["where"]

    monkeypatch.setattr(local_whisper, "find", lambda *_: "here")
    config.update({"local_only": True})
    report = privacy.report(config, memory)
    assert [flow["what"] for flow in report["flows"] if flow["outside"]] == ["בדיקת עדכונים"]
    assert "key" not in str(report) and "pass" not in str(report)


def test_private_mode_passes_over_a_tool_that_keeps_history(config, monkeypatch, caplog):
    asked = []
    monkeypatch.setattr(brain, "installed", lambda: {"claude": True, "antigravity": True, "ollama": False})

    def answer(name, *_):
        asked.append(name)
        raise DeusError("תקלה", "quoted secret")

    monkeypatch.setattr(brain, "_ask", answer)
    config.update({"private": True, "provider": "antigravity"})
    with pytest.raises(DeusError):
        brain.think(config, [{"role": "user", "content": "שלום"}])
    assert asked == ["claude"] and "quoted secret" not in caplog.text
    monkeypatch.setattr(brain, "installed", lambda: {"antigravity": True, "ollama": False})
    assert not brain.ready(config)
    with pytest.raises(DeusError, match="Antigravity"):
        brain.think(config, [{"role": "user", "content": "שלום"}])


def test_old_messages_go(memory):
    memory.add_exchange("ישן", "ישן")
    memory._db.execute("UPDATE messages SET created = created - 8 * 86400")
    memory.add_exchange("חדש", "חדש")
    memory.drop_older(0)
    assert memory.count() == 4
    memory.drop_older(7)
    assert [m["content"] for m in memory.recent()] == ["חדש", "חדש"]


def test_erasing_leaves_nothing(config, tmp_path):
    memory = Memory(tmp_path / "history.db")
    memory.add_exchange("milat-sod", "תשובה")
    memory.add_fact("milat-sod")
    memory.add_reminder("milat-sod", 9e9, "")
    memory.save_routine("milat-sod", [], "")
    config.update({"user_name": "נועם", "api_keys": {"openai": "sk-1"}, "terms": "2026-12-24"})
    workspace = data_dir() / "workspace"
    workspace.mkdir(exist_ok=True)
    (workspace / "persona-1.txt").write_text("milat-sod")
    (data_dir() / "deus.log").write_text("milat-sod", encoding="utf-8")
    config.path.with_name("config.broken.json").write_text("sk-old")

    privacy.erase(config, memory)
    assert b"milat-sod" not in (tmp_path / "history.db").read_bytes()
    assert (data_dir() / "deus.log").read_bytes() == b""
    assert not workspace.exists()
    assert not config.path.with_name("config.broken.json").exists()
    again = type(config)(config.path)
    assert again["user_name"] == "" and again.api_key("openai") == "" and again["terms"] == ""
    assert memory.count() == 0 and not memory.facts() + memory.reminders() + memory.routines()


def test_settings_before_the_terms_do_not_open_the_microphone(config, memory, monkeypatch):
    opened = []
    monkeypatch.setattr(Agent, "update_wake_listener", lambda _self: opened.append(1))
    api = bridge.Api(config, memory, bridge.EventBus())
    api.save_settings({"wake_word": False})
    assert opened == []


def test_keep_days_takes_only_offered_values(config):
    config.update({"keep_days": 7})
    config.update({"keep_days": 3})
    config.update({"keep_days": True})
    assert config["keep_days"] == 7
