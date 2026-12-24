import io
import wave

import numpy as np
import pytest

from src import brain, privacy
from src.agent import DOUBT, Agent
from src.audio import speaker, stt, tts
from src.config import Config
from src.memory import Memory
from src.state import State
from tools import consent, registry

USER, STRANGER = np.eye(256, dtype=np.float32)[:2]


def sound(seconds=2.0):
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        time = np.arange(int(seconds * 16000)) / 16000
        file.writeframes((np.sin(time * 1400) * 8000).astype("<i2").tobytes())
    return output.getvalue()


class Microphone:
    """A recorder that hears whatever the test says."""
    heard = sound()

    def __init__(self, _device, on_level, on_end, **_):
        self.end = on_end

    def stop(self):
        return self.heard


@pytest.fixture
def voice(monkeypatch):
    """Whose voice the network finds next, and in how many frames."""
    now = {"who": USER, "frames": 200}
    monkeypatch.setattr(speaker, "embed", lambda _wav: (now["who"], now["frames"]))
    return now


@pytest.fixture
def events():
    return []


@pytest.fixture
def agent(config, tmp_path, monkeypatch, events, voice):
    registry.load_all()
    monkeypatch.setattr(brain, "think", lambda *_: "תשובה.")
    monkeypatch.setattr(tts, "synthesize", lambda *_: b"sound")
    monkeypatch.setattr("src.agent.Recorder", Microphone)
    nothing = []
    agent = Agent(config, Memory(tmp_path / "history.db"), lambda name, **values: events.append((name, values)),
                  on_nothing=lambda: nothing.append(1))
    agent.nothing = nothing
    return agent


def say(agent, monkeypatch, text, **options):
    monkeypatch.setattr(stt, "transcribe", lambda *_: text)
    agent._run(agent._begin(State.THINKING), None, sound(), **options)


def said(events):
    return [values["text"] for name, values in events if name == "message"]


def test_features_are_kaldi_like():
    features = speaker._features(speaker._samples(sound(1.0)))
    assert features.shape == (98, 80) and features.dtype == np.float32
    assert np.allclose(features.mean(axis=0), 0, atol=1e-4)
    # Silence between words is left out.
    quiet = np.concatenate([speaker._samples(sound(1.0)), np.zeros(16000, np.int16)])
    assert len(speaker._features(quiet)) < 105


def test_everybody_is_answered_until_a_voice_is_learned(config, voice):
    voice["who"] = STRANGER
    assert speaker.is_user(config, sound(), strict=True)
    speaker.save(config, [USER] * 4)
    assert speaker.active(config) and not speaker.is_user(config, sound())
    config.update({"only_me": False})
    assert speaker.is_user(config, sound())


def test_the_voiceprint_is_encrypted_and_goes_away(config):
    speaker.save(config, [USER] * 4)
    plain = config["api_keys"]["voice"]
    assert plain and plain not in config.path.read_text(encoding="utf-8")
    assert "voice" in config.public()["has_key"] and plain not in str(config.public())
    assert np.allclose(speaker._voiceprint(Config(config.path)), USER)
    config.update({"api_keys": {"voice": ""}, "only_me": False})
    assert not speaker.active(Config(config.path))
    config.update({"api_keys": {"voice": "not a voiceprint"}, "only_me": True})
    assert not speaker.active(config)


def test_short_words_are_judged_mildly_and_approvals_strictly(config, voice):
    speaker.save(config, [USER] * 4)
    voice.update(who=np.concatenate([[0.2, np.sqrt(0.96)], np.zeros(254)]), frames=40)
    assert speaker.is_user(config, sound()) and not speaker.is_user(config, sound(), strict=True)
    voice["frames"] = 300
    assert not speaker.is_user(config, sound())


def test_a_missing_model_blocks_only_approvals(config, monkeypatch):
    speaker.save(config, [USER] * 4)
    monkeypatch.setattr(speaker, "_load", lambda: 1 / 0)
    assert speaker.is_user(config, sound()) and not speaker.is_user(config, sound(), strict=True)


def test_a_stranger_who_calls_is_not_written_down(agent, config, voice, events, monkeypatch):
    speaker.save(config, [USER] * 4)
    voice["who"] = STRANGER
    say(agent, monkeypatch, "דאוס, מה השעה", woken=True, guarded=True, draft=lambda: pytest.fail("written down"))
    assert agent.state is State.IDLE and said(events) == [] and agent.nothing
    # The eye was pressed by hand, so whoever speaks is already at the computer.
    say(agent, monkeypatch, "שלום לך")
    assert said(events)
    events.clear()
    voice["who"] = USER
    say(agent, monkeypatch, "דאוס, ספר לי בדיחה", woken=True, guarded=True)
    assert said(events) == ["ספר לי בדיחה", "תשובה."]


def test_a_stranger_cannot_approve(agent, config, voice, events, monkeypatch):
    speaker.save(config, [USER] * 4)
    voice["who"] = STRANGER
    done = []
    consent.ask("למחוק?", lambda: done.append(1) or {})
    say(agent, monkeypatch, "כן")
    assert not done and consent.question()
    assert [values["text"] for name, values in events if name == "speech"] == tts.split_sentences(DOUBT)
    say(agent, monkeypatch, "כן")  # Not repeated aloud forever.
    assert not done and agent.state is State.IDLE and consent.question()
    assert not agent._interrupt(agent._turn, "כן", sound())
    voice["who"] = USER
    say(agent, monkeypatch, "כן")
    assert done == [1]


def test_only_the_user_can_ask_mid_speech_but_anybody_can_stop_him(agent, config, voice):
    speaker.save(config, [USER] * 4)
    voice["who"] = STRANGER
    turn = agent._begin(State.SPEAKING)
    assert not agent._interrupt(turn, "מה השעה", sound())
    assert agent.state is State.SPEAKING
    assert agent._interrupt(turn, "", sound()) and agent.state is State.IDLE


def test_learning_a_voice(agent, config, voice, events):
    agent.learn_voice(True)
    agent._recorder.end()
    voice["frames"] = 60
    agent._recorder.end()
    assert "קצר" in events[-1][1]["error"] and agent.state is State.IDLE
    voice["frames"] = 200
    agent.learn_voice(False)
    voice["who"] = STRANGER
    agent._recorder.end()
    assert "שונה" in events[-1][1]["error"]
    voice["who"] = USER
    agent.learn_voice(False)
    for _ in range(3):
        assert not speaker.active(config)
        agent._recorder.end()
    steps = [values["step"] for name, values in events if name == "voiceprint" and "step" in values]
    assert steps == [1, 2, 2, 2, 3, 4]
    assert events[-1][0] == "voiceprint" and events[-1][1]["done"]
    assert speaker.active(config) and agent.state is State.IDLE


def test_cancelled_learning_keeps_nothing(agent, config):
    agent.learn_voice(True)
    end = agent._recorder.end
    agent.cancel()
    end()
    assert agent._takes == [] and not speaker.active(config)


def test_the_privacy_report_counts_the_voiceprint_apart(config, tmp_path):
    speaker.save(config, [USER] * 4)
    kept = {row["what"]: row["count"] for row in privacy.report(config, Memory(tmp_path / "h.db"))["kept"]}
    assert kept["מפתחות וסיסמאות, מוצפנים"] == 0 and kept["טביעת הקול שלך, מוצפנת"] == 1


def test_a_microphone_whose_name_was_cut_after_a_space_is_found(config, monkeypatch):
    from src.audio import recorder
    devices = [{"name": "Other", "hostapi": 0, "max_input_channels": 1},
               {"name": "CABLE Output (VB-Audio Virtual ", "hostapi": 0, "max_input_channels": 2}]
    monkeypatch.setattr(recorder.sd, "query_devices", lambda **_: devices)
    config.update({"microphone": recorder.list_microphones()[1]})
    assert recorder._find_device(config["microphone"]) == 1
