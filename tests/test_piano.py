"""An open music program is preferred to YouTube, and Klidim is played like a piano."""

import json
import struct
from pathlib import Path

import pytest

from src.persona import system_prompt
from tools import computer, piano, player, pointer, registry, routines

KLIDIM = (5, "קלידים", "Klidim")


@pytest.fixture
def desk(monkeypatch, tmp_path):
    windows, told = [KLIDIM], []
    monkeypatch.setattr(piano, "MAC", False)
    monkeypatch.setattr(computer, "_windows", lambda: windows)
    monkeypatch.setattr(computer, "_find_files", lambda _q: [])
    monkeypatch.setattr(computer, "apps", lambda: {"קלידים": "app.klidim", "VLC media player": "vlc"})
    monkeypatch.setattr(piano.system, "program_file", lambda _w: Path("C:/Klidim/Klidim.exe"), raising=False)
    monkeypatch.setattr(piano.system, "file_version", lambda _p: (2, 1), raising=False)
    monkeypatch.setattr(piano, "_tell", lambda _program, request: told.append(request))
    monkeypatch.setattr(piano.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(piano, "_WINDOW_SECONDS", 0.05)
    monkeypatch.setattr(player, "turned_back", "")
    return windows, told


def test_open_programs_are_recognised(desk):
    desk[0][:] = [(1, "song - VLC", "vlc"), (2, "Downloads", "explorer"), KLIDIM, (3, "x", "MusicStudioInstaller")]
    assert player.open_music_programs() == {"open": ["VLC media player", "קלידים"]}


def test_youtube_gives_way_to_the_open_program_once(desk, bare_computer, monkeypatch):
    assert "play_on_piano" in pointer.play_song("Yesterday Beatles")["error"]
    assert bare_computer == []
    monkeypatch.setattr(pointer.hands, "blocked", lambda: "stop here")
    pointer.play_song("Yesterday Beatles")
    assert "youtube" in str(bare_computer)
    assert "play_on_piano" in pointer.play_song("Yesterday Beatles")["error"]


def test_a_routine_keeps_the_youtube_that_was_chosen(desk, bare_computer, monkeypatch):
    registry.load_all()
    monkeypatch.setattr(pointer.hands, "blocked", lambda: "stop here")
    routines.run({"actions": [{"tool": "play_song", "arguments": {"song_and_artist": " Yesterday "}}], "question": ""})
    assert "youtube" in str(bare_computer)


def test_built_in_song(desk):
    assert piano.play_on_piano("התקווה", "hatikvah", 100, "", "")["playing"] == "התקווה"
    assert desk[1] == ["--play=hatikvah"]


def test_written_notes_become_a_midi_file(desk):
    piano.play_on_piano("Yesterday: The/Beatles", "", 120, "G4:0.5 F4:0.5 F4:2 -:1", "F2+C3:4")
    file = Path(desk[1][0])
    data = file.read_bytes()
    assert file.name == "Yesterday The Beatles.mid"
    assert struct.unpack(">IHHH", data[4:14]) == (6, 1, 3, 480)
    assert data.count(b"MTrk") == 3 and bytes([0x90, 67, 100]) in data and bytes([0x90, 41, 64]) in data


def test_a_file_of_the_user_wins(desk, monkeypatch, tmp_path):
    song = tmp_path / "Yesterday.mid"
    song.write_bytes(b"x")
    monkeypatch.setattr(computer, "_find_files", lambda _q: [tmp_path / "Yesterday.mp3", song])
    assert piano.play_on_piano("Yesterday", "", 100, "", "")["playing_file"] == "Yesterday.mid"
    assert desk[1] == [str(song)]


@pytest.mark.parametrize("melody", ["", "-:4", "C4 H4", "--stop", "C4:x"])
def test_bad_notes_are_sent_back(desk, melody):
    assert "error" in piano.play_on_piano("x y", "", 100, melody, "")
    assert desk[1] == []


def test_an_old_klidim_is_not_started_again(desk, monkeypatch):
    monkeypatch.setattr(piano.system, "file_version", lambda _p: (2, 0), raising=False)
    assert "update" in piano.play_on_piano("", "ode", 100, "", "")["error"]
    assert desk[1] == []


def test_a_closed_klidim_is_opened_only_to_play(desk, bare_computer):
    desk[0].clear()
    assert "not open" in piano.stop_piano()["error"] and bare_computer == []
    assert "error" in piano.play_on_piano("", "ode", 100, "", "")
    assert len(bare_computer) == 1


def test_the_ai_sees_what_is_open_and_how_to_play_there(desk):
    offered = {tool.name for tool in registry.load_all()}
    assert {"play_on_piano", "stop_piano", "open_music_programs"} <= offered
    assert json.loads(registry.run("open_music_programs", {})[0]) == {"open": ["קלידים"]}
    assert "open_music_programs" in system_prompt()
