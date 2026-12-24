"""Tries the macOS side on a real Mac, for CI. Usage: mac_check.py <output folder>

It opens TextEdit and the built DEUS.app, types, takes pictures and replaces the
app the way an update does. Do not run it on a Mac that is in use. Checks that
need a permission the machine did not give are reported as skipped.
"""

import os
import shutil
import subprocess
import sys
import time
import traceback
import wave
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from native import apps, eyes, hands, secrets, status, voice, window  # noqa: E402

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
HOME = OUT / "home"
failed = []


class Skip(Exception):
    pass


def check(function):
    try:
        print(f"ok    {function.__name__}: {function()}", flush=True)
    except Skip as reason:
        print(f"SKIP  {function.__name__}: {reason}", flush=True)
    except Exception:
        failed.append(function.__name__)
        print(f"FAIL  {function.__name__}\n{traceback.format_exc()}", flush=True)


def wait_for(program: str, seconds: float = 25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = next((w for w in apps.windows() if w[2] == program), None)
        if found:
            return found
        time.sleep(0.3)
    raise AssertionError(f"no {program} window among {apps.windows()}")


def picture(name: str) -> None:
    subprocess.run(["/usr/sbin/screencapture", "-x", str(OUT / f"{name}.png")], timeout=20)


@check
def system_status():
    result = status.read()
    assert 0 < result["memory_used_percent"] < 101 and result["macos"]
    return result


@check
def keychain():
    stored = secrets.encrypt("test-value-1")
    assert "test-value" not in stored and secrets.decrypt(stored) == "test-value-1"
    assert secrets.encrypt("test-value-1") == stored and secrets.decrypt(secrets.PREFIX + "missing") == ""
    secrets.delete("test-value-1")
    assert secrets.decrypt(stored) == "", "an erased key is still in the Keychain"


@check
def hebrew_voice():
    if not voice.is_installed():
        raise Skip("no Hebrew voice on this Mac")
    # An app opened from Finder has no language settings in its environment.
    sound = wave.open(BytesIO(voice.synthesize("שלום, אני דאוס.")))
    seconds = sound.getnframes() / sound.getframerate()
    assert 0.8 < seconds < 8, seconds
    return f"{seconds:.1f} seconds"


@check
def volume():
    try:
        apps.set_volume(40)
        apps.media("up")
        level = apps._script("output volume of (get volume settings)")
    except OSError as exc:
        raise Skip(exc) from exc
    if not level.isdigit():
        raise Skip("no sound output")
    assert int(level) == 50, level


@check
def media_keys():
    apps.media("play_pause")


@check
def programs():
    names = {entry["Name"] for entry in apps.installed()}
    assert {"Safari", "TextEdit", "Finder", "Calculator"} <= names
    return len(names)


@check
def lock_function_exists():
    import ctypes

    login = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login")
    assert login.SACLockScreenImmediate


note = OUT / "deus note.txt"
note.write_text("")
apps.start(str(note))


@check
def text_edit_window():
    return wait_for("TextEdit")


@check
def open_with():
    assert not apps.open_with("Calculator", note)
    assert apps.open_with("TextEdit", note)


@check
def keyboard_and_controls():
    if hands.blocked():
        raise Skip("no Accessibility permission")
    number, title, _ = wait_for("TextEdit")
    assert hands.focus(number), "no focus"
    found = hands.controls(number)
    assert any(c.field for c in found), found
    assert hands.write(number, "Hi שלום 1"), "typing stopped"
    time.sleep(0.5)
    hands.strike(["cmd", "s"])
    time.sleep(1.5)
    assert note.read_text() == "Hi שלום 1", repr(note.read_text())
    return title, hands.focused_field()


@check
def mouse_and_web_page():
    if hands.blocked():
        raise Skip("no Accessibility permission")
    page = OUT / "page.html"
    page.write_text(
        '<title>Before</title><input aria-label="Search songs" style="display:block">'
        '<button style="margin:60px;padding:20px" onclick="document.title=\'Clicked\'">Play Blue by Someone</button>')
    subprocess.run(["/usr/bin/open", "-a", "Safari", str(page)], check=True)
    number = wait_for("Safari")[0]
    button = None
    for _ in range(20):
        time.sleep(0.7)
        button = next((c for c in hands.controls(number) if c.name.startswith("Play Blue")), None)
        if button:
            break
    picture("safari")
    assert button, [c.name for c in hands.controls(number)]
    assert any(c.field and "Search songs" in c.name for c in hands.controls(number))
    assert any(address.endswith("page.html") for address in hands.addresses(number)), hands.addresses(number)
    problem = hands.mouse(number, button)
    time.sleep(0.8)
    title = next(w[1] for w in apps.windows() if w[0] == number)
    assert not problem and "Clicked" in title, (problem, title)


@check
def screen_capture():
    if eyes.blocked():
        raise Skip("no Screen Recording permission")
    front, others = eyes.monitors(None)
    data, mime = eyes.capture(front)
    (OUT / f"capture.{mime.split('/')[1]}").write_bytes(data)
    return front, others, mime, len(data)


@check
def closing():
    apps.close([w[0] for w in apps.closable() if w[2] in ("TextEdit", "Safari")])
    time.sleep(3)
    left = [w[2] for w in apps.closable()]
    assert "TextEdit" not in left, left


_SOUND = """
import sys, time, webview
def look(window):
    time.sleep(2)
    window.evaluate_js("window.c = new AudioContext(); c.resume(); 1")
    time.sleep(1)
    print("state", window.evaluate_js("c.state"), flush=True)
    window.destroy()
window = webview.create_window("Sound", html="<p>sound</p>", frameless=True)
webview.start(look, window)
"""


@check
def sound_needs_no_click():
    done = subprocess.run([sys.executable, "-c", _SOUND], capture_output=True, text=True, timeout=60)
    assert "state running" in done.stdout, (done.stdout, done.stderr[-800:])


_TRAY = """
import sys, time
from pathlib import Path
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
import AppKit, webview
from webview.platforms.cocoa import BrowserView
from native.mac import tray, window as window_system
from src.server import serve
seen, asked = [], []

def look(window):
    app = AppKit.NSApplication.sharedApplication()
    time.sleep(2)
    icon = tray.Tray(window, str(root / "assets" / "deus_eye.ico"), lambda: None, lambda: None, lambda: None, seen.append)
    time.sleep(1)
    print("icon", icon._item.button().image() is not None, flush=True)
    icon.hide("")
    time.sleep(2)
    print("hidden", bool(app.isHidden()), flush=True)
    print("page alive", window.evaluate_js("1 + 1"), flush=True)
    icon.show(False)
    time.sleep(2)
    print("back", not app.isHidden(), bool(window.native.isVisible()), seen, flush=True)
    window.evaluate_js("window.r = 'waiting'; navigator.mediaDevices ? navigator.mediaDevices.getUserMedia({video: true})"
                       ".then(() => { r = 'video'; }, (e) => { r = e.name; }) : r = 'no mediaDevices'; 1")
    time.sleep(4)
    print("camera", window.evaluate_js("isSecureContext + ' ' + r"), "asked", asked, flush=True)
    window.destroy()

address = serve(root)
window = webview.create_window("Tray", address + "/ui/js/camera.js", frameless=True)
window_system.allow_devices(window, address, lambda: asked.append(1) or True, lambda: False)
print("delegate", BrowserView.BrowserDelegate.instancesRespondToSelector_(
    b"webView:requestMediaCapturePermissionForOrigin:initiatedByFrame:type:decisionHandler:"), flush=True)
webview.start(look, window)
"""


@check
def menu_bar_and_camera():
    done = subprocess.run([sys.executable, "-c", _TRAY, str(ROOT)], capture_output=True, text=True, timeout=90)
    out = done.stdout
    for expected in ("delegate True", "icon True", "hidden True", "page alive 2", "back True True [False, True]", "camera true"):
        assert expected in out, (expected, out, done.stderr[-1500:])
    assert "no mediaDevices" not in out, out
    return out.splitlines()[-1]


# The packaged app, opened with an almost empty environment as Finder does.
place = OUT / "place" / "DEUS.app"
shutil.rmtree(place.parent, ignore_errors=True)
place.parent.mkdir()
subprocess.run(["/usr/bin/ditto", str(ROOT / "dist" / "DEUS.app"), str(place)], check=True)
program = place / "Contents" / "MacOS" / "DEUS"
plain = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "TMPDIR": os.environ["TMPDIR"], "DEUS_HOME": str(HOME)}
HOME.mkdir(exist_ok=True)


def launch() -> subprocess.Popen:
    with open(OUT / "deus-errors.txt", "a") as errors:
        return subprocess.Popen([str(program)], env=plain, cwd="/", stdout=errors, stderr=errors)


deus = launch()


@check
def app_opens():
    started = time.monotonic()
    try:
        found = wait_for("DEUS")
    except AssertionError:
        # What it shows and does instead.
        picture("no-window")
        print((OUT / "deus-errors.txt").read_text(errors="replace")[-3000:], flush=True)
        stuck = subprocess.run(["/usr/bin/sample", str(deus.pid), "2", "-mayDie"], capture_output=True, text=True, timeout=60)
        print(stuck.stdout[:9000], flush=True)
        raise
    took = time.monotonic() - started
    time.sleep(8)
    picture("deus")
    log = (HOME / "deus.log").read_text(encoding="utf-8")
    assert deus.poll() is None, log
    assert "Traceback" not in log, log
    return found, f"{took:.1f} seconds"


@check
def second_copy_steps_aside():
    second = launch()
    assert second.wait(timeout=20) == 0 and deus.poll() is None


@check
def update_replaces_the_app():
    (place / "Contents" / "old-marker").write_text("")
    before = place.stat().st_ino
    image = OUT / "update.dmg"
    shutil.copy(ROOT / "dist" / "DEUS-mac.dmg", image)
    # The replacement waits for the process that asked for it, which is this one here.
    script = window._REPLACE.replace('open "$app"', 'echo replaced')
    done = subprocess.run(
        ["/bin/bash", "-c", script, "deus-update", str(image), str(place), str(2**22)],
        capture_output=True, text=True, timeout=120)
    assert "replaced" in done.stdout and place.stat().st_ino != before, done
    assert not (place / "Contents" / "old-marker").exists()
    assert [p.name for p in place.parent.iterdir()] == ["DEUS.app"]
    assert window.is_installed(program)
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", str(place)], check=True)
    image.unlink()


deus.terminate()
log_file = HOME / "deus.log"
if log_file.exists():
    print("--- deus.log\n" + log_file.read_text(encoding="utf-8"))
shutil.rmtree(place.parent, ignore_errors=True)
sys.exit(f"Failed: {', '.join(failed)}" if failed else 0)
