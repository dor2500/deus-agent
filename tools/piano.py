"""Plays songs on Klidim, the piano program, through its command line.

Klidim opens a MIDI file or one of its own songs and plays it. For any other song the AI writes the notes, and they
become a MIDI file here.
"""

import re
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from native import MAC
from native import apps as system
from tools import computer
from tools.registry import tool

PROGRAM = "Klidim"
_APP_ID = "app.klidim"
_OLDEST = (2, 1)  # Earlier versions open a second window and play nothing.
_WINDOW_SECONDS = 20
_MIDI = {".mid", ".midi"}
SONGS = {
    "yonatan": "יונתן הקטן", "twinkle": "כוכב קטן", "hatikvah": "התקווה", "hava": "הבה נגילה",
    "ode": "אודה לשמחה", "minuet": "מינואט בסול", "canon": "קנון ברה", "elise": "לאליזה",
}

_TICKS = 480  # In one beat.
_MAX_NOTES = 2000
_MAX_BEATS = 1200
_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SOUND = re.compile(r"([A-G])([#b]?)([0-8])")
_TOKEN = re.compile(r"(-|[A-G][#b]?[0-8](?:\+[A-G][#b]?[0-8])*)(?::(\d{1,2}(?:\.\d{1,4})?))?")


def _events(line: str, loudness: int) -> list[tuple[int, int, int, int]]:
    """Notes such as "C4:1 D#4:0.5 -:1 C3+G3:2" as (tick, status, pitch, loudness)."""
    events, now = [], 0
    for token in line.split()[:_MAX_NOTES]:
        found = _TOKEN.fullmatch(token)
        if not found:
            raise ValueError(f"{token[:20]!r} is not a note")
        length = round(float(found[2] or 1) * _TICKS)
        if found[1] != "-" and length:
            for letter, sign, octave in _SOUND.findall(found[1]):
                pitch = (int(octave) + 1) * 12 + _STEPS[letter] + {"#": 1, "b": -1, "": 0}[sign]
                events += [(now, 0x90, pitch, loudness), (now + max(1, length * 19 // 20), 0x80, pitch, 0)]
        now += length
        if now > _MAX_BEATS * _TICKS:
            break
    return sorted(events)  # At the same moment a note ends (0x80) before the next begins (0x90).


def _number(value: int) -> bytes:
    """The variable length that MIDI files use for time."""
    parts = [value & 0x7F]
    while value := value >> 7:
        parts.append(value & 0x7F | 0x80)
    return bytes(reversed(parts))


def _track(events: list[tuple[int, int, int, int]], start: bytes = b"") -> bytes:
    data, before = start, 0
    for tick, *message in events:
        data += _number(tick - before) + bytes(message)
        before = tick
    data += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def midi(melody: str, bass: str, beats_per_minute: int) -> bytes:
    hands = [events for events in (_events(melody, 100), _events(bass, 64)) if events]
    if not hands:
        raise ValueError("there are no notes")
    tempo = b"\x00\xff\x51\x03" + (60_000_000 // min(240, max(30, beats_per_minute))).to_bytes(3, "big")
    tracks = [_track([], tempo), *map(_track, hands)]
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), _TICKS) + b"".join(tracks)


def _write(song: str, data: bytes) -> Path:
    """Klidim shows the file name as the name of the song. Only the last one is kept."""
    folder = Path(tempfile.gettempdir()) / "DEUS-piano"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.mid"):
        old.unlink(missing_ok=True)
    name = " ".join(re.sub(r"[^\w\s'-]", " ", song).split())[:80] or "DEUS"
    path = folder / f"{name}.mid"
    path.write_bytes(data)
    return path


def _own_file(song: str) -> Path | None:
    words = " ".join(re.findall(r"\w+", song))
    files = [p for p in computer._find_files(words) if p.suffix.lower() in _MIDI] if len(words) > 1 else []
    return max(files, key=lambda path: path.stat().st_mtime, default=None)


def _window() -> int | None:
    return next((w[0] for w in computer._windows() if w[2].casefold() == PROGRAM.casefold()), None)


def _installed() -> bool:
    return _APP_ID in computer.apps().values()


def _program(open_it: bool) -> Path | dict:
    """The program file of the open Klidim, or an error."""
    window = _window()
    if not window and open_it and _installed():
        computer._open(system.app_target(_APP_ID))
        deadline = time.monotonic() + _WINDOW_SECONDS
        while not (window := _window()) and time.monotonic() < deadline:
            time.sleep(0.3)
    if not window:
        return {"error": "Klidim (קלידים) is not open"}
    path = system.program_file(window)
    if not path:
        return {"error": "Klidim (קלידים) could not be reached"}
    if system.file_version(path) < _OLDEST:
        return {"error": "this version of Klidim (קלידים) cannot be played from outside. Tell the user to update it to "
                         "2.1 or later with its updates button. Do not play on YouTube unless the user agrees."}
    return path


def _tell(program: Path, request: str) -> None:
    subprocess.Popen([str(program), request], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, cwd=program.parent)


@tool("play_on_piano", "Play a song on the piano in the program Klidim (קלידים), which opens if needed. built_in is one "
      "of its own songs: " + ", ".join(f"{key} = {name}" for key, name in SONGS.items()) + "; for any other song it is "
      "an empty text, and you write the notes from memory, at least a full verse and chorus, true to the real melody "
      "and rhythm. melody is the right hand and bass is the left hand, both from the first beat and of the same "
      "length. Notes are separated by spaces, with the length in beats after a colon, - for a rest and + between "
      "notes of a chord: 'E4:1 F#4:0.5 -:0.5 C4+E4:2'. Keep the melody between C4 and C6 and the bass between C2 and "
      "B3. A MIDI file of the song in the user's folders is played instead of your notes; if the user says there is "
      "one, leave melody and bass empty. If you do not really know the melody, say so instead of inventing one.",
      {"song": {"type": "string"}, "built_in": {"type": "string", "enum": ["", *SONGS]},
       "beats_per_minute": {"type": "integer"}, "melody": {"type": "string"}, "bass": {"type": "string"}},
      action=True, ready=lambda: not MAC and bool(_window() or _installed()))
def play_on_piano(song: str, built_in: str, beats_per_minute: int, melody: str, bass: str) -> dict:
    if built_in and built_in not in SONGS:
        return {"error": "unknown built-in song", "songs": SONGS}
    file = None if built_in else _own_file(song)
    written = b""
    if not built_in and not file:
        try:
            written = midi(melody, bass, int(beats_per_minute))
        except ValueError as exc:
            return {"error": f"{exc}. No MIDI file of this song was found, so write its notes in melody and bass"}
    program = _program(open_it=True)
    if isinstance(program, dict):
        return program
    if built_in:
        _tell(program, f"--play={built_in}")
        return {"playing": SONGS[built_in], "in": "קלידים"}
    _tell(program, str(file or _write(song, written)))
    return {"playing_file": file.name, "in": "קלידים"} if file else {
        "playing": song, "in": "קלידים", "note": "your own arrangement from memory, which may differ from the original"}


@tool("stop_piano", "Stop the song that plays in Klidim (קלידים). The media keys do not reach it.",
      action=True, ready=lambda: not MAC and bool(_window()))
def stop_piano() -> dict:
    program = _program(open_it=False)
    if isinstance(program, dict):
        return program
    _tell(program, "--stop")
    return {"done": True}
