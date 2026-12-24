import http.client
import json
import socket
import ssl
import threading
import time

import pytest

from src import agent as agent_module
from src import phone
from src.agent import Agent
from src.brain import local_cli
from src.memory import Memory
from src.persona import system_prompt
from src.state import State
from tools import camera, consent, registry, screen

BATTERY = {"name": "phone_battery", "description": "The battery.", "properties": {}, "action": False}
OPEN = {"name": "open_on_phone", "description": "Open a page.", "properties": {"url": {"type": "string"}}}
CAMERA = {"name": "phone_camera", "description": "A picture.", "properties": {}}


@pytest.fixture
def link(config, tmp_path, monkeypatch):
    monkeypatch.setattr(phone.system_secrets, "encrypt", lambda text: text)
    monkeypatch.setattr(phone.system_secrets, "decrypt", lambda text: text)
    # Looking up this computer's name makes a Mac ask for permission, and nobody answers there.
    monkeypatch.setattr(phone, "addresses", lambda: ["192.168.1.5"])
    memory = Memory(tmp_path / "h.db")
    agent = Agent(config, memory, lambda *_a, **_k: None)
    config.update({"phone_link": True})
    link = phone.PhoneLink(config, agent, "9.9")
    link.port = 0
    link.follow_settings()
    link.memory, link.agent = memory, agent
    yield link
    link.stop()


def trusting():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    return context


def connect(link):
    return http.client.HTTPSConnection("127.0.0.1", link.port, context=trusting(), timeout=10)


def post(link, path, body=None, key=""):
    connection = connect(link)
    connection.request("POST", path, json.dumps(body or {}), {"Authorization": f"Bearer {key}"})
    answer = connection.getresponse()
    return answer.status, answer.read()


def pair(link):
    code = link.offer()["code"].split("|")
    status, data = post(link, "/pair", {"secret": code[4], "name": "Pixel"})
    assert status == 200
    return json.loads(data)["key"]


def ask(link, key, text, tools=(), answers=None):
    """Ask as the phone does, and run its tools. Returns the events."""
    connection = connect(link)
    connection.request("POST", "/ask", json.dumps({"text": text, "tools": list(tools)}),
                       {"Authorization": f"Bearer {key}"})
    events = []
    for line in connection.getresponse():
        event = json.loads(line)
        events.append(event)
        if "call" in event:
            post(link, "/result", {"call": event["call"], "value": dict(answers[event["name"]])}, key)
    return events


def test_strangers_are_refused(link):
    for path in ("/status", "/ask", "/speak", "/result", "/cancel", "/warm", "/nothing"):
        assert post(link, path)[0] == 401
        assert post(link, path, key="wrong")[0] == 401
    assert post(link, "/pair", {"secret": "None"})[0] == 403
    assert post(link, "/pair", {"secret": "x" * 5000})[0] == 413


def test_pairing_code_works_once_and_expires(link):
    offer = link.offer()
    secret = offer["code"].split("|")[4]
    assert set("".join(offer["rows"])) == {"0", "1"}
    assert post(link, "/pair", {"secret": "guess"})[0] == 403
    assert post(link, "/pair", {"secret": secret})[0] == 200
    assert post(link, "/pair", {"secret": secret})[0] == 403
    link.offer()
    late = link._offer[0]
    link._offer = (late, time.monotonic() - 1)
    assert post(link, "/pair", {"secret": late})[0] == 403


def test_a_removed_phone_is_a_stranger(link):
    key = pair(link)
    assert json.loads(post(link, "/status", key=key)[1])["version"] == "9.9"
    link.store.remove(link.store.phones()[0]["id"])
    assert post(link, "/status", key=key)[0] == 401


def test_the_code_names_the_real_certificate_and_it_survives_a_restart(link):
    with socket.create_connection(("127.0.0.1", link.port)) as plain:
        with trusting().wrap_socket(plain) as secure:
            der = secure.getpeercert(True)
    assert phone.hashlib.sha256(der).hexdigest() == link.offer()["code"].split("|")[3]
    assert link.store.certificate()[1] == link.fingerprint
    assert b"BEGIN ENCRYPTED PRIVATE KEY" in link.store._pem.read_bytes()


def test_keys_are_not_kept_as_they_are(link):
    key = pair(link)
    assert key not in link.store._path.read_text(encoding="utf-8")


def test_a_question_shares_the_memory_of_the_computer(link, monkeypatch):
    seen = {}

    def think(_config, history, on_text):
        seen.update(history=history, prompt=system_prompt(), tools={t.name for t in registry.load_all()})
        on_text("שלום.")
        return "שלום. מה שלומך?"

    monkeypatch.setattr(agent_module.brain, "think", think)
    link.memory.add_exchange("קודם", "כן")
    events = [e for e in ask(link, pair(link), "היי", [BATTERY, CAMERA]) if e]
    assert events == [{"text": "שלום."}, {"answer": "שלום. מה שלומך?", "expects": False}]
    assert [m["content"] for m in seen["history"]] == ["קודם", "כן", "היי"]
    assert "phone_battery" in seen["tools"] and "phone_camera" not in seen["tools"]
    assert phone.NOTE in seen["prompt"] and phone.NOTE not in system_prompt()
    assert "phone_battery" not in {t.name for t in registry.load_all()}
    assert [m["content"] for m in link.memory.recent(2)] == ["היי", "שלום. מה שלומך?"]
    assert link.agent.state is State.IDLE


def test_tools_run_on_the_phone(link, monkeypatch):
    monkeypatch.setattr(agent_module.brain, "think", lambda *_: registry.run("phone_battery", {})[0])
    events = ask(link, pair(link), "כמה סוללה", [BATTERY], {"phone_battery": {"percent": 71}})
    assert json.loads(events[-1]["answer"]) == {"percent": 71}


def test_words_of_others_ask_before_opening_a_page(link, monkeypatch):
    def think(*_):
        screen.mark_outside()
        registry.run("open_on_phone", {"url": "https://x.example"})
        return consent.question()

    monkeypatch.setattr(agent_module.brain, "think", think)
    key = pair(link)
    first = ask(link, key, "מה כתוב", [OPEN])
    assert first[-1]["expects"] and not any("call" in e for e in first)
    second = ask(link, key, "כן", [OPEN], {"open_on_phone": {"done": True}})
    assert [e["name"] for e in second if "call" in e] == ["open_on_phone"]
    assert second[-1]["answer"] == consent.DONE


def test_a_picture_from_the_phone_reaches_the_ai(link, monkeypatch):
    monkeypatch.setattr(local_cli, "find", lambda name: name if name == "claude" else None)
    monkeypatch.setattr(local_cli, "reply", lambda *_: repr(screen.current().data))
    events = ask(link, pair(link), "מה אני מחזיק", [CAMERA], {"phone_camera": {"picture": "YWJj"}})
    assert events[-1]["answer"] == "b'abc'"
    assert not camera.asked("מה אני מחזיק")


def test_a_busy_computer_is_not_interrupted(link):
    link.agent._begin(State.SPEAKING)
    assert "באמצע שיחה" in ask(link, pair(link), "היי")[-1]["error"]
    assert link.agent.state is State.SPEAKING


def test_cancel_from_the_phone(link, monkeypatch):
    started, gate = threading.Event(), threading.Event()

    def think(*_):
        started.set()
        gate.wait(5)
        return "מאוחר."

    monkeypatch.setattr(agent_module.brain, "think", think)
    key, events = pair(link), []
    asking = threading.Thread(target=lambda: events.extend(ask(link, key, "היי")))
    asking.start()
    assert started.wait(5)
    post(link, "/cancel", key=key)
    gate.set()
    asking.join(5)
    assert events[-1] == {"cancelled": True}
    assert link.memory.recent() == []


def test_only_near_addresses():
    assert phone._allowed("192.168.1.7") and phone._allowed("100.101.1.1") and phone._allowed("127.0.0.1")
    assert not phone._allowed("8.8.8.8") and not phone._allowed("x")


def test_a_lost_phone_finds_the_computer(link):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as search:
        search.settimeout(3)
        mark = link.fingerprint[:16].encode()
        search.sendto(b"DEUS? 0000000000000000", ("127.0.0.1", link.port))
        search.sendto(b"DEUS? " + mark, ("127.0.0.1", link.port))
        assert search.recvfrom(64)[0] == b"DEUS! " + mark


def test_switching_off_closes_the_door(link):
    key = pair(link)
    link._config.update({"phone_link": False})
    link.follow_settings()
    with pytest.raises(OSError):
        post(link, "/status", key=key)
