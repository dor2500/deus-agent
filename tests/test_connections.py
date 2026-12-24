import hashlib
import hmac
import json
from datetime import datetime
from email.message import EmailMessage

import pytest

from src.errors import DeusError
from tools import agenda, consent, home, mailbox, registry, screen


@pytest.fixture(autouse=True)
def connected(config):
    config.update({"mail_address": "me@gmail.com", "home_id": "fake-access-id",
                   "api_keys": {"calendar": "https://cal.example/secret-part.ics", "mail": "abcd efgh", "home": "fake-secret"}})
    registry.load_all()
    for connection in (agenda, mailbox, home):
        connection.bind(config)
    return config


# -- Calendar ----------------------------------------------------------------

ICS = "\r\n".join("""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:1
DTSTART;TZID=Asia/Jerusalem:20261201T090000
DTEND;TZID=Asia/Jerusalem:20261201T093000
RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20270101T000000Z
EXDATE;TZID=Asia/Jerusalem:20261224T090000
SUMMARY:ישיבת צוות\\, שבועית
BEGIN:VALARM
SUMMARY:not this
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:1
RECURRENCE-ID;TZID=Asia/Jerusalem:20261229T090000
DTSTART;TZID=Asia/Jerusalem:20261229T110000
DTEND;TZID=Asia/Jerusalem:20261229T113000
SUMMARY:ישיבה שהוזז
 ה
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261225
SUMMARY:יום הולדת
END:VEVENT
BEGIN:VEVENT
UID:3
STATUS:CANCELLED
DTSTART:20261225T100000Z
SUMMARY:בוטל
END:VEVENT
BEGIN:VEVENT
UID:4
DTSTART:nonsense
SUMMARY:שבור
END:VEVENT
END:VCALENDAR""".split("\n"))


def test_calendar_repetitions_and_changes():
    found = agenda.events(ICS, datetime(2026, 12, 22), datetime(2026, 12, 31))
    local = lambda *t: agenda._moment("%04d%02d%02dT%02d0000" % t, {"TZID": "Asia/Jerusalem"})  # noqa: E731
    assert [(e["title"], e["start"]) for e in found] == [
        ("ישיבת צוות, שבועית", local(2026, 12, 22, 9)), ("יום הולדת", datetime(2026, 12, 25)),
        ("ישיבה שהוזזה", local(2026, 12, 29, 11))]


def test_calendar_marks_words_of_others_and_keeps_its_address(monkeypatch, caplog):
    monkeypatch.setattr(agenda, "_download", lambda _address: ICS)
    text, broken = registry.run("read_calendar", {"from_date": "2026-12-25", "days": 1})
    assert not broken and [e["title"] for e in json.loads(text)["events"]] == ["יום הולדת"] and screen.outside()
    monkeypatch.undo()

    def fail(address, **_):
        raise agenda.requests.ConnectionError(f"cannot reach {address}")

    monkeypatch.setattr(agenda.requests, "get", fail)
    text, broken = registry.run("read_calendar", {"from_date": "2026-12-25", "days": 1})
    assert broken and "secret-part" not in text + caplog.text


def test_calendar_address_must_be_encrypted(connected):
    connected.update({"api_keys": {"calendar": "http://cal.example/a.ics"}})
    with pytest.raises(DeusError):
        agenda.check()


# -- Mail --------------------------------------------------------------------

@pytest.fixture
def inbox(monkeypatch):
    letter = EmailMessage()
    letter["From"], letter["Subject"] = "דנה <dana@example.com>", "פגישה מחר"
    letter["Date"] = "Thu, 24 Dec 2026 08:00:00 +0200"
    letter.set_content("<style>x{}</style><p>נפגש <b>בעשר</b></p>", subtype="html")
    calls = []

    class Box:
        error = mailbox.imaplib.IMAP4.error
        literal = None

        def __init__(self, host, **_):
            calls.append(host)

        def login(self, *who):
            calls.append(who)

        def select(self, name, readonly=False):
            assert readonly
            return "OK", []

        def uid(self, command, *rest):
            calls.append((command, *rest))
            if command == "SEARCH":
                return "OK", [b"4 7"]
            assert "PEEK" in rest[1]
            return "OK", [(b"7 (BODY[] {9}", letter.as_bytes()), b")"]

        def logout(self):
            calls.append("logout")

    monkeypatch.setattr(mailbox.imaplib, "IMAP4_SSL", Box)
    return calls


def test_mail_is_read_without_changing_it(inbox):
    text, broken = registry.run("read_mail", {"unread_only": True, "words": "", "count": 1})
    assert not broken and json.loads(text)["found"] == 2 and "פגישה מחר" in text and screen.outside()
    assert inbox[:2] == ["imap.gmail.com", ("me@gmail.com", "abcdefgh")] and inbox[-1] == "logout"
    letter = json.loads(registry.run("read_message", {"id": "7"})[0])
    assert letter["text"] == "נפגש בעשר"
    assert "error" in registry.run("read_message", {"id": "7 (FLAGS)"})[0]


def test_sending_waits_for_a_written_yes(monkeypatch):
    sent = []
    monkeypatch.setattr(mailbox, "_send", lambda *mail: sent.append(mail) or {"done": True})
    registry.run("send_mail", {"to": "dana@example.com", "subject": "מחר", "body": "אגיע בעשר."})
    assert "dana@example.com" in consent.question() and "אגיע בעשר." in consent.question()
    assert consent.answer("כן", spoken=True) == consent.BY_HAND and not sent
    assert consent.answer("כן") == consent.DONE and sent == [("dana@example.com", "מחר", "אגיע בעשר.")]
    for to in ("dana", "a@b.com, c@d.com", "a@b.com\nBcc: c@d.com"):
        assert "error" in registry.run("send_mail", {"to": to, "subject": "", "body": "x"})[0]


# -- Home --------------------------------------------------------------------

LIGHT = [{"code": "switch_led", "type": "Boolean", "values": "{}"},
         {"code": "work_mode", "type": "Enum", "values": '{"range": ["white", "colour"]}'},
         {"code": "colour_data_v2", "type": "Json", "values": "{}"},
         {"code": "temp_set", "type": "Integer", "values": '{"min": 160, "max": 300, "scale": 1, "unit": "C"}'}]


@pytest.fixture
def tuya(monkeypatch):
    """A pretend cloud that checks signatures and knows the account on its second server only."""
    commands = []

    def request(method, url, headers, data, timeout):
        host, path = url.removeprefix("https://").split("/", 1)
        path = "/" + path
        text = (headers["client_id"] + headers.get("access_token", "") + headers["t"] + headers["nonce"] + method + "\n"
                + hashlib.sha256(data).hexdigest() + "\n\n" + path)
        good = hmac.new(b"fake-secret", text.encode(), hashlib.sha256).hexdigest().upper() == headers["sign"]
        if host != home.HOSTS[1]:
            result = {"success": False, "code": 1005, "msg": "clientId is invalid"}
        elif not good:
            result = {"success": False, "code": 1004, "msg": "sign invalid"}
        elif "/token" in path:
            result = {"success": True, "result": {"access_token": "t0", "expire_time": 7200}}
        elif "/commands" in path:
            commands.append((path.split("/")[4], json.loads(data)["commands"]))
            result = {"success": True, "result": True}
        elif "/specification" in path:
            result = {"success": True, "result": {"functions": LIGHT}}
        else:
            page = "last_row_key" in path
            devices = [{"id": "b", "name": "שער הכניסה", "online": True, "category": "cz", "status": []}] if page else [
                {"id": "a", "name": "סלון", "online": True, "category": "dj", "status": [{"code": "switch_led", "value": False}]}]
            result = {"success": True, "result": {"devices": devices, "has_more": not page, "last_row_key": "k/1"}}
        return type("Answer", (), {"json": lambda self: result, "status_code": 200})()

    monkeypatch.setattr(home.requests, "request", request)
    return commands


def act(device, control, value):
    return json.loads(registry.run("control_home", {"device": device, "control": control, "value": value})[0])


def test_home_lists_and_controls(tuya):
    listed = json.loads(registry.run("home_devices", {})[0])["devices"]
    assert [d["name"] for d in listed] == ["סלון", "שער הכניסה"] and listed[0]["controls"]["temp_set"] == "16 to 30 C"
    assert act("סלון", "switch_led", "on") == {"done": True}
    act("סלון", "temp_set", "22.5")
    act("סלון", "colour_data_v2", "#ff0000")
    assert tuya == [("a", [{"code": "switch_led", "value": True}]), ("a", [{"code": "temp_set", "value": 225}]),
                    ("a", [{"code": "work_mode", "value": "colour"},
                           {"code": "colour_data_v2", "value": {"h": 0, "s": 1000, "v": 1000}}])]
    for wrong in (("מטבח", "switch_led", "on"), ("סלון", "nope", "on"), ("סלון", "temp_set", "90"), ("סלון", "switch_led", "x")):
        assert "error" in act(*wrong)


def test_gates_wait_for_a_written_yes(tuya):
    act("שער הכניסה", "switch_led", "on")
    assert tuya == [] and consent.answer("כן", spoken=True) == consent.BY_HAND
    assert consent.answer("כן") == consent.DONE and len(tuya) == 1


def test_words_of_others_cannot_control_the_home(tuya):
    screen.mark_outside()
    act("סלון", "switch_led", "on")
    assert tuya == [] and consent.question()


def test_wrong_secret_is_explained(tuya, connected):
    connected.update({"api_keys": {"home": "other"}})
    with pytest.raises(DeusError, match="Access Secret"):
        home.check()


def test_secrets_are_encrypted_and_never_reach_the_page(connected):
    stored = connected.path.read_text(encoding="utf-8")
    shown = json.dumps(connected.public())
    for secret in ("secret-part", "abcd efgh", "fake-secret"):
        assert secret not in stored and secret not in shown
    assert connected.public()["has_key"]["mail"]
