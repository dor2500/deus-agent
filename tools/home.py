"""Tuya and Smart Life devices at home, through the user's own project in the Tuya cloud."""

import colorsys
import hashlib
import hmac
import json
import re
import threading
import time
import uuid
from urllib.parse import quote

import requests

from src.errors import DeusError
from tools import consent, screen
from tools.registry import tool

MISSING = "no home devices are connected. The user can connect them in DEUS settings, under \"חיבורים\""
# Central Europe is first because accounts from Israel are kept there.
HOSTS = ("openapi.tuyaeu.com", "openapi-weaz.tuyaeu.com", "openapi.tuyaus.com", "openapi-ueaz.tuyaus.com",
         "openapi-sg.iotbing.com", "openapi.tuyain.com")
# Locks, garage doors, gates and alarms, by Tuya's category or by the name the user gave.
_SENSITIVE = {"ms", "jtmspro", "jtmsbh", "mk", "videolock", "photolock", "bxx", "gyms", "hotelms", "ckmkzq", "mal"}
_SENSITIVE_NAME = re.compile(r"מנעול|דלת|שער|חניה|אזעקה|כספת|lock|door|gate|garage|alarm|safe", re.I)
_REASONS = {
    1004: "ה-Access Secret לא מתאים ל-Access ID.", 1005: "ה-Access ID לא מוכר.",
    1106: "לפרויקט ב-Tuya אין הרשאה. ודא ש-IoT Core מופעל בו.",
    28841105: "לפרויקט ב-Tuya אין הרשאה. ודא ש-IoT Core מופעל בו.",
    28841101: "לפרויקט ב-Tuya אין הרשאה. ודא ש-IoT Core מופעל בו.",
    28841002: "המנוי ל-IoT Core ב-Tuya הסתיים. אפשר לחדש אותו בדף הפרויקט.",
    28841004: "המכסה של IoT Core ב-Tuya נגמרה. אפשר לחדש אותה בדף הפרויקט.",
}
_LIST_SECONDS = 20

_config = None
_lock = threading.Lock()
_session: dict = {}  # The keys in use, their server and token, and what is known about the devices.


class CloudError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def bind(config) -> None:
    global _config
    _config = config
    _session.clear()


def sign(access_id: str, secret: str, token: str, at: str, nonce: str, method: str, body: str, path: str) -> str:
    text = f"{access_id}{token}{at}{nonce}{method}\n{hashlib.sha256(body.encode()).hexdigest()}\n\n{path}"
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest().upper()


def _call(host: str, method: str, path: str, body: str = "", token: str = ""):
    access_id, secret = _config["home_id"], _config.api_key("home")
    at, nonce = str(int(time.time() * 1000)), uuid.uuid4().hex
    headers = {"client_id": access_id, "sign": sign(access_id, secret, token, at, nonce, method, body, path),
               "sign_method": "HMAC-SHA256", "t": at, "nonce": nonce, "Content-Type": "application/json"}
    if token:
        headers["access_token"] = token
    answer = requests.request(method, f"https://{host}{path}", headers=headers, data=body.encode(), timeout=10)
    try:
        data = answer.json()
    except ValueError:
        raise CloudError(answer.status_code, "unexpected reply") from None
    if not data.get("success"):
        raise CloudError(int(data.get("code") or 0), str(data.get("msg")))
    return data.get("result")


def _cloud(method: str, path: str, body: str = ""):
    for attempt in range(2):
        if time.time() > _session.get("expires", 0):
            result = _call(_session["host"], "GET", "/v1.0/token?grant_type=1")
            _session.update(token=result["access_token"], expires=time.time() + result.get("expire_time", 3600) - 60)
        try:
            return _call(_session["host"], method, path, body, _session["token"])
        except CloudError as exc:
            if exc.code not in (1010, 1011) or attempt:  # The token was replaced.
                raise
            _session["expires"] = 0


def _list() -> list[dict]:
    devices, after = [], ""
    while True:
        # The signature needs the parameters in alphabetical order.
        row = f"last_row_key={quote(after, safe='')}&" if after else ""
        result = _cloud("GET", f"/v1.0/iot-01/associated-users/devices?{row}size=50") or {}
        devices += result.get("devices") or []
        after = str(result.get("last_row_key") or "") if result.get("has_more") else ""
        if not after:
            return devices


def _devices() -> list[dict]:
    """Every linked device. Finds the account's server the first time."""
    keys = _config["home_id"], _config.api_key("home")
    if _session.get("keys") != keys:
        _session.clear()
    if time.time() - _session.get("listed", 0) < _LIST_SECONDS:
        return _session["devices"]
    problem = None
    for host in [_session["host"]] if "host" in _session else HOSTS:
        _session.update(host=host, expires=_session.get("expires", 0) if "keys" in _session else 0)
        try:
            devices = _list()
        except CloudError as exc:
            # A wrong secret says more than "unknown on this server".
            problem = exc if problem is None or problem.code == 1005 else problem
            continue
        except requests.RequestException as exc:
            problem = problem or CloudError(-2, type(exc).__name__)
            continue
        if devices or "keys" in _session:
            _session.update(keys=keys, devices=devices, listed=time.time())
            return devices
        problem = CloudError(-1, "nothing is linked")
    if "keys" not in _session:
        _session.clear()
    if problem.code == -1:
        raise DeusError("המפתחות תקינים, אבל אין מכשירים שמקושרים לפרויקט ב-Tuya.")
    if problem.code == -2:
        raise DeusError("אין חיבור לשירות של Tuya. בדוק את הרשת.")
    raise DeusError(_REASONS.get(problem.code, f"Tuya החזירה שגיאה {problem.code}."), str(problem))


def _controls(device: dict) -> dict[str, dict]:
    """What the device accepts, by code: its type and range."""
    known = _session.setdefault("controls", {})
    if device["id"] not in known:
        try:
            result = _cloud("GET", f"/v1.0/iot-03/devices/{device['id']}/specification") or {}
        except CloudError:
            result = {}
        known[device["id"]] = {}
        for item in result.get("functions") or []:
            try:
                known[device["id"]][item["code"]] = {"type": str(item["type"]).lower(), **json.loads(item.get("values") or "{}")}
            except (ValueError, KeyError, TypeError):
                continue
    return known[device["id"]]


def _describe(control: dict) -> str | None:
    if control["type"] == "boolean":
        return "on or off"
    if control["type"] == "enum":
        return " | ".join(control.get("range", []))
    if control["type"] == "integer":
        scale = 10 ** control.get("scale", 0)
        return f"{control.get('min', 0) / scale:g} to {control.get('max', 100) / scale:g} {control.get('unit', '')}".strip()
    return None


def _value(code: str, control: dict, text: str):
    """The value in Tuya's format, or None when it does not fit."""
    text = text.strip().lower()
    if code.startswith("colour_data"):
        found = re.fullmatch(r"#?([0-9a-f]{6})", text)
        if not found:
            return None
        h, s, v = colorsys.rgb_to_hsv(*(int(found[1][i:i + 2], 16) / 255 for i in (0, 2, 4)))
        top = 1000 if code.endswith("_v2") else 255
        return {"h": round(h * 360), "s": round(s * top), "v": round(v * top)}
    if control["type"] == "boolean":
        return {"on": True, "true": True, "off": False, "false": False}.get(text)
    if control["type"] == "enum":
        return next((o for o in control.get("range", []) if o.lower() == text), None)
    try:
        number = round(float(text.rstrip("%")) * 10 ** control.get("scale", 0))
    except (ValueError, OverflowError):
        return None
    return number if control.get("min", 0) <= number <= control.get("max", 100) else None


def check() -> str:
    with _lock:
        _session.clear()
        return f"הבית מחובר. מכשירים: {len(_devices())}."


def connected() -> bool:
    return bool(_config and _config["home_id"] and _config.api_key("home"))


@tool("home_devices", "The user's smart home devices: lights, plugs, air conditioners, boilers, shutters and sensors, with "
      "their state and what each accepts. Use it before control_home, to learn the exact name and control.",
      action=True, reads=True, ready=connected)
def home_devices() -> dict:
    if not connected():
        return {"error": MISSING}
    with _lock:
        return {"devices": [{
            "name": d.get("name", ""), "online": bool(d.get("online")),
            "state": {s["code"]: s["value"] for s in d.get("status") or [] if len(str(s.get("value"))) < 60},
            "controls": {**{c: _describe(o) for c, o in _controls(d).items() if _describe(o)},
                         **{c: "a colour such as #ff8800" for c in _controls(d) if c.startswith("colour_data")}},
        } for d in _devices()[:60]]}


@tool("control_home", "Change one thing in one home device. device is its exact name and control its exact code, both from "
      "home_devices. value is on, off, a number in the listed range, one of the listed words, or a colour like #ff8800.",
      {"device": {"type": "string"}, "control": {"type": "string"}, "value": {"type": "string"}}, action=True, ready=connected)
def control_home(device: str, control: str, value: str) -> dict:
    if not connected():
        return {"error": MISSING}
    with _lock:
        same = [d for d in _devices() if d.get("name", "").strip() == device.strip()]
        if len(same) != 1:
            return {"error": "no such device" if not same else "several devices have this name",
                    "names": [d.get("name", "") for d in _devices()]}
        target = same[0]
        controls = _controls(target)
        if control not in controls:
            return {"error": "no such control", "controls": list(controls)}
        ready = _value(control, controls[control], value)
        if ready is None:
            return {"error": "the value does not fit", "accepts": _describe(controls[control]) or "a colour such as #ff8800"}
        if not target.get("online"):
            return {"error": "the device is not connected right now"}
    act = lambda: _command(target["id"], controls, control, ready)  # noqa: E731
    if target.get("category") in _SENSITIVE or _SENSITIVE_NAME.search(device):
        return consent.ask(f"לשנות את {device}: {control} ל-{value}?", act, by_hand=True)
    if screen.outside():
        return consent.ask(f"לשנות את {device}: {control} ל-{value}?", act)
    return act()


def _command(number: str, controls: dict, control: str, value) -> dict:
    commands = [{"code": control, "value": value}]
    if control.startswith("colour_data") and "colour" in controls.get("work_mode", {}).get("range", []):
        commands.insert(0, {"code": "work_mode", "value": "colour"})
    with _lock:
        try:
            _cloud("POST", f"/v1.0/iot-03/devices/{number}/commands", json.dumps({"commands": commands}))
        except CloudError as exc:
            return {"error": f"Tuya refused: {exc}"}
        except requests.RequestException as exc:
            return {"error": f"Tuya did not answer: {type(exc).__name__}"}
        _session["listed"] = 0
    return {"done": True}
