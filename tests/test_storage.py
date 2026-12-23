import json
from pathlib import Path

from src import config as config_module
from src.config import Config
from src.memory import Memory


def test_keys_are_encrypted_on_disk_and_hidden_from_the_ui(config):
    config.update({"api_keys": {"gemini": " secret-123 "}})
    assert "secret-123" not in config.path.read_text(encoding="utf-8")
    assert Config(config.path).api_key("gemini") == "secret-123"
    public = config.public()
    assert public["has_key"]["gemini"] is True
    assert "secret-123" not in json.dumps(public)


def test_plain_key_in_file_is_encrypted_on_load(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"api_keys": {"openai": "sk-plain"}}), encoding="utf-8")
    assert Config(path).api_key("openai") == "sk-plain"
    assert "sk-plain" not in path.read_text(encoding="utf-8")


def test_invalid_values_are_rejected(config):
    config.update({"provider": "nope", "volume": 9, "metallic": "yes", "junk": 1,
                   "models": {"gemini": ""}, "speech_rate": -3.7})
    assert config["provider"] == "auto"
    assert config["volume"] == 1
    assert config["metallic"] is False
    assert config["models"]["gemini"] == "gemini-flash-latest"
    assert config["speech_rate"] == -3


def test_broken_file_is_kept(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{oops", encoding="utf-8")
    assert Config(path)["provider"] == "auto"
    assert (tmp_path / "config.broken.json").read_text(encoding="utf-8") == "{oops"


def test_example_config_matches_defaults():
    example = Path(__file__).resolve().parent.parent / "config.example.json"
    assert json.loads(example.read_text(encoding="utf-8")) == config_module.DEFAULTS


def test_memory_keeps_order_and_persists(tmp_path):
    memory = Memory(tmp_path / "h.db")
    memory.add_exchange("a", "b")
    memory.add_exchange("c", "d")
    assert [m["content"] for m in memory.recent(2)] == ["c", "d"]
    assert [m["content"] for m in Memory(tmp_path / "h.db").recent()] == ["a", "b", "c", "d"]
    memory.clear()
    assert memory.recent() == []


def test_voice_from_an_older_version_gives_way_to_the_new_one(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"voice": "windows", "robotic": True, "volume": 0.4}), encoding="utf-8")
    config = Config(path)
    assert (config["speaker"], config["metallic"], config["volume"]) == ("david", False, 0.4)
