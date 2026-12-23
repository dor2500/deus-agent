import pytest

from src import brain
from src.brain import openai_compat
from tools import camera, registry, screen


@pytest.fixture
def shots(monkeypatch):
    taken = []
    monkeypatch.setattr(screen, "_monitors", lambda _w: ("front", []))
    monkeypatch.setattr(screen, "_capture", lambda _box: taken.append("screen") or (b"screen", "image/png"))
    monkeypatch.setattr(screen, "_picture", None)
    monkeypatch.setattr(screen, "on_look", lambda: None)
    monkeypatch.setattr(camera, "is_on", lambda: True)
    monkeypatch.setattr(camera, "_take", lambda: taken.append("camera") or b"room", raising=False)
    registry.load_all()
    return taken


@pytest.mark.parametrize("text, taken", [
    ("מה אתה רואה?", ["camera"]), ("תסתכל במצלמה ותגיד מה יש שם", ["camera"]), ("איך אני נראה היום", ["camera"]),
    ("מה אני מחזיק ביד", ["camera"]), ("תסתכל עליי", ["camera"]), ("מה אתה רואה על המסך", ["screen"]),
    ("מה כתוב פה", ["screen"]), ("מה השעה", []), ("תסתכל על יומן הפגישות", []), ("מה יש לי ביומן", [])])
def test_camera_or_screen(shots, text, taken):
    screen.begin(text)
    assert shots == taken


def test_nothing_is_taken_while_the_camera_is_off(shots, monkeypatch):
    monkeypatch.setattr(camera, "is_on", lambda: False)
    answer, failed = registry.run("look_through_camera", {})
    assert "camera is off" in answer and not failed and shots == [] and screen.current() is None
    screen.begin("מה אתה רואה?")
    assert shots == ["screen"]


def test_camera_is_off_until_the_user_turns_it_on(config):
    assert config["camera"] is False


def test_picture_is_explained_to_the_ai_and_forgotten(shots, config, monkeypatch):
    seen = []
    monkeypatch.setattr(brain, "_think", lambda *_: seen.append(openai_compat._picture(screen.current())) or "ok")
    brain.think(config, [{"role": "user", "content": "מה אתה רואה"}])
    assert camera.NOTE in str(seen) and "image/jpeg" in str(seen) and screen.current() is None


def test_a_camera_problem_does_not_stop_the_answer(shots, config, monkeypatch):
    def busy():
        raise OSError("the camera is busy")

    monkeypatch.setattr(camera, "_take", busy)
    monkeypatch.setattr(brain, "_think", lambda *_: "ok")
    assert brain.think(config, [{"role": "user", "content": "מה אתה רואה"}]) == "ok"
    assert "busy" in registry.run("look_through_camera", {})[0]
