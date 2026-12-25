"""Plays music inside the program that the user named or already has open, and nowhere else."""

import re
import time
from urllib.parse import quote

from native import apps as system
from native.control import SEARCH_FIELD, Control
from tools import computer, piano, pointer
from tools.registry import tool

_MEDIA = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".mp4", ".mkv", ".mov", ".avi", ".webm"}
_WINDOW_SECONDS = 20
_FIELD_SECONDS = 8
_RESULT_SECONDS = 7
_PLAY = re.compile(r"^(play|נגן|נגני|הפעל|הפעלת|ניגון|השמע)\b", re.I)
_STAY = "Tell the user. Do not play it on YouTube or in another program unless the user agrees."
# Process names, or window titles of store apps, without spaces and signs.
_PLAYERS = re.compile(
    r"klidim|spotify|vlc|mixminddj|virtualdj|winamp|foobar2000|musicbee|aimp|itunes|applemusic|music|"
    r"wmplayer|mediaplayer|נגןהמדיה|נגןמדיה|potplayer\w*|mpchc\d*|tidal|deezer|amazonmusic|youtubemusic|ytmdesktop")
# The song that was last turned away from YouTube. Asking for it again means that the user wants it there.
turned_back = ""


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{2,}", text.casefold()))


def _window_of(app: str) -> tuple[int, str, str] | None:
    """The program's window, once it is the one in front."""
    squeezed = re.sub(r"\W", "", app.casefold())
    deadline = time.monotonic() + _WINDOW_SECONDS
    while time.monotonic() < deadline:
        window = pointer._top_window()
        if window:
            program = re.sub(r"\W", "", window[2].casefold())
            if program and (program in squeezed or squeezed in program) or app.casefold() in window[1].casefold():
                return window
        time.sleep(0.3)
    return None


def _search_field(window: int) -> Control | None:
    deadline = time.monotonic() + _FIELD_SECONDS
    while time.monotonic() < deadline:
        found = pointer._controls(window)
        fields = [c for c in found if c.field]
        named = [c for c in fields if SEARCH_FIELD.search(c.name)]
        if named or len(fields) == 1:
            return (named or fields)[0]
        time.sleep(0.5)
    return None


def _result(window: int, song: str, artist: str) -> Control | None:
    """The control that names the song best. A play button wins over a plain row."""
    title, asked = _words(song), f"{song} {artist}".casefold()

    def score(control: Control) -> float:
        name = control.name.casefold()
        other = any(word not in asked for word in pointer._VERSIONS.findall(name))
        return (len(title & _words(name)) / len(title) + 0.3 * bool(_words(artist) & _words(name))
                + 0.3 * bool(_PLAY.search(name)) - 0.5 * other)

    # Most of the song name has to appear, and never on a button that buys or deletes.
    options = [c for c in pointer._controls(window) if not c.field and len(title & _words(c.name)) * 2 > len(title)
               and not (len(c.name) < 40 and pointer._RISKY.search(c.name))]
    return max(options, key=score, default=None)


def _click_result(window: int, song: str, artist: str) -> dict | None:
    """Wait for a result and play it. None when there is no result."""
    deadline, error = time.monotonic() + _RESULT_SECONDS, None
    while time.monotonic() < deadline:
        time.sleep(0.8)
        if not _result(window, song, artist):
            continue
        time.sleep(0.6)  # Results shift while they load, so look again.
        result = _result(window, song, artist)
        if not result:
            continue
        button = _PLAY.search(result.name)
        error = pointer._mouse(window, result, "left" if button else "double")
        if not error:
            return {"clicked_play": song} if button else {
                "double_clicked": song, "note": "a DJ program may only have loaded it and still need its play button"}
        if "user" in error["error"]:
            return error
    return error


def _play_file(app: str, song: str) -> str | None:
    """Play a file of this song from the user's folders. Returns its name."""
    files = [path for path in computer._find_files(" ".join(re.findall(r"\w+", song))) if path.suffix.lower() in _MEDIA]
    if files:
        newest = max(files, key=lambda path: path.stat().st_mtime)
        if system.open_with(app, newest):
            return newest.name
    return None


def _shown_name(program: str) -> str:
    if program.casefold() == piano.PROGRAM.casefold():
        return "קלידים"
    return computer._match(program, list(computer.apps())) or program


@tool("open_music_programs", "The music programs that are open now, the front one first.")
def open_music_programs() -> dict:
    found = [w[2] for w in computer._windows() if _PLAYERS.fullmatch(re.sub(r"[\W_]", "", w[2].casefold()))]
    return {"open": list(dict.fromkeys(map(_shown_name, found)))}


def elsewhere(song: str) -> dict | None:
    """Point a song at an open music program, once, instead of YouTube."""
    global turned_back
    if turned_back == song:
        turned_back = ""
        return None
    programs = open_music_programs()["open"]
    if not programs:
        return None
    turned_back = song
    way = "play_on_piano" if programs[0] == "קלידים" else "play_in_app"
    return {"error": f"nothing was played, because {programs[0]} is open. Play the song there with {way}. Only if the "
                     "user asked for YouTube or agreed to it, call play_song again with the same text."}


@tool("play_in_app", "Play a song or video inside the installed program that the user named or that open_music_programs "
      "shows, such as Spotify, VLC or a DJ program. It plays a matching file from the user's folders, or searches inside the program and clicks the "
      "result. app is the exact name from the installed programs list. Give the original song name, and the artist "
      "or an empty text.",
      {"app": {"type": "string"}, "song": {"type": "string"}, "artist": {"type": "string"}}, action=True)
@pointer._needs_hands
def play_in_app(app: str, song: str, artist: str) -> dict:
    song, artist = " ".join(song.split())[:100], " ".join(artist.split())[:60]
    if not _words(song):
        return {"error": "a song name is needed"}
    if re.sub(r"\W", "", app.casefold()) in ("קלידים", "klidim"):
        return {"error": "use play_on_piano for this program"}
    installed = computer.apps()
    match = computer._match(app, list(installed))
    if not match:
        return {"error": f"{app!r} is not installed. {_STAY}"}
    both = f"{song} {artist}".strip()
    file = _play_file(match, both) or _play_file(match, song)
    if file:
        return {"playing_file": file, "in": match}

    spotify = match.casefold() == "spotify"
    computer._open("spotify:search:" + quote(both) if spotify else system.app_target(installed[match]))
    window = _window_of(match)
    if not window:
        return {"error": f"{match} was opened, but its window did not come to the front. {_STAY}"}
    if pointer.runs_commands(window):
        return {"error": f"{match} is not a music program. {_STAY}"}
    with pointer._real_pixels():
        # Some programs filter by the exact text, so the name alone is tried too.
        for query in [""] if spotify else dict.fromkeys((both, song)):
            if query:
                error = _search(window[0], query, match)
                if error:
                    return error
            done = _click_result(window[0], song, artist)
            if done:
                return done if "error" in done else {**done, "in": match}
    return {"error": f"{match} is open on the search, but shows no result for this song. "
                     f"Look at the screen, and use click_on if it is there. {_STAY}"}


def _search(window: int, query: str, app: str) -> dict | None:
    """Write in the program's search field. Returns an error, or None."""
    field = _search_field(window)
    if not field:
        return {"error": f"{app} is open, but no search field was found in it, and there is no file of this song in "
                         f"the user's folders. Look at the screen, and use click_on if you see a way. {_STAY}"}
    error = pointer._mouse(window, field)
    if error:
        return error
    pointer._strike([pointer.hands.MODIFIERS[0], "a"])
    typed = pointer._type(window, query)
    if "error" in typed:
        return typed
    pointer._strike(["enter"])
    return None
