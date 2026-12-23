"""Music plays in the program that was asked for, and never on YouTube instead."""

import pytest

from native.control import Control
from src.persona import system_prompt
from tools import computer, player, pointer

BOX = (0, 0, 100, 40)


@pytest.fixture
def program(monkeypatch, bare_computer):
    done = []
    controls = [Control("חיפוש שירים", "", BOX, True)]
    results = [Control("Yesterday (cover) Someone", "", BOX), Control("Yesterday The Beatles", "", BOX),
               Control("Buy Yesterday Beatles", "", BOX)]
    monkeypatch.setattr(computer, "apps", lambda: {"MixMind DJ": "mix", "Spotify": "spot", "VLC media player": "vlc"})
    monkeypatch.setattr(computer, "_find_files", lambda _q: [])
    monkeypatch.setattr(pointer, "_top_window", lambda: (7, "MixMind", "MixMind DJ"))
    monkeypatch.setattr(pointer, "_controls", lambda *_a, **_k: controls)
    monkeypatch.setattr(pointer, "_focus", lambda _w: True)
    monkeypatch.setattr(pointer, "_focused_field", lambda: (False, "חיפוש"))
    monkeypatch.setattr(pointer, "_mouse", lambda _w, control, how="left": done.append((how, control.name)))
    monkeypatch.setattr(pointer, "_write", lambda _w, text: done.append(("text", text)) or True)

    def strike(names):
        if names == ["enter"]:
            controls.extend(results)
    monkeypatch.setattr(pointer, "_strike", strike)
    monkeypatch.setattr(player.time, "sleep", lambda _s: None)
    for name in ("_WINDOW_SECONDS", "_FIELD_SECONDS", "_RESULT_SECONDS"):
        monkeypatch.setattr(player, name, 0.05)
    return done, controls, results, bare_computer


def test_searches_inside_the_program(program):
    done, _, _, opened = program
    assert player.play_in_app("mixmind dj", "Yesterday", "Beatles")["double_clicked"] == "Yesterday"
    assert done == [("left", "חיפוש שירים"), ("text", "Yesterday Beatles"), ("double", "Yesterday The Beatles")]
    assert len(opened) == 1 and "youtube" not in str(opened)


def test_name_alone_is_tried_when_both_find_nothing(program, monkeypatch):
    done, controls, _, _ = program

    def strike(names):
        if names == ["enter"] and done[-1] == ("text", "Yesterday"):
            controls.append(Control("Yesterday", "", BOX))
    monkeypatch.setattr(pointer, "_strike", strike)
    assert "error" not in player.play_in_app("MixMind DJ", "Yesterday", "Beatles")
    assert done[-1] == ("double", "Yesterday")


def test_play_button_is_clicked_once(program):
    program[2].append(Control("Play Yesterday by The Beatles", "", BOX))
    player.play_in_app("MixMind DJ", "Yesterday", "Beatles")
    assert program[0][-1] == ("left", "Play Yesterday by The Beatles")


def test_own_file_opens_in_the_named_program(program, monkeypatch, tmp_path):
    song = tmp_path / "Beatles - Yesterday.mp3"
    song.write_bytes(b"")
    monkeypatch.setattr(computer, "_find_files", lambda _q: [tmp_path / "Yesterday Beatles.pdf", song])
    monkeypatch.setattr(player.system, "open_with", lambda name, path: name == "VLC media player" and path == song)
    assert player.play_in_app("VLC media player", "Yesterday", "Beatles")["playing_file"] == song.name
    assert program[3] == []


@pytest.mark.parametrize("app, controls", [("Winamp", None), ("MixMind DJ", [])])
def test_failure_never_moves_to_youtube(program, app, controls):
    if controls is not None:
        program[1][:] = controls
    assert "Do not play it on YouTube" in player.play_in_app(app, "Yesterday", "Beatles")["error"]
    assert "youtube" not in str(program[3]) and program[0] == []


def test_no_matching_result_is_not_clicked(program):
    program[2][:] = [Control("Something else", "", BOX)]
    assert "error" in player.play_in_app("MixMind DJ", "Yesterday", "Beatles")
    assert program[0][-1][0] == "text"


def test_character_keeps_to_the_program_that_was_named():
    assert "play_in_app" in system_prompt()
