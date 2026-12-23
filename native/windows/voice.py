"""Hebrew speech from the voice built into Windows. Works offline."""

import io
import logging
import wave

import comtypes
import comtypes.client

log = logging.getLogger(__name__)

HEBREW = "40D"
RATE = 22050
_FORMAT = 22  # SAFT22kHz16BitMono
_CATEGORIES = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices",
)


def _create(name: str):
    return comtypes.client.CreateObject(name, dynamic=True)


def _hebrew_voice():
    for path in _CATEGORIES:
        category = _create("SAPI.SpObjectTokenCategory")
        try:
            category.SetId(path, False)
            tokens = category.EnumerateTokens()
            for index in range(tokens.Count):
                token = tokens.Item(index)
                if HEBREW in token.GetAttribute("Language").upper().split(";"):
                    return token
        except comtypes.COMError:
            continue
    return None


def is_installed() -> bool:
    comtypes.CoInitialize()
    try:
        return _hebrew_voice() is not None
    except OSError:
        return False
    finally:
        comtypes.CoUninitialize()


def _speak(text: str, rate: int) -> bytes | None:
    # A separate function, so every COM object is released before CoUninitialize.
    voice_token = _hebrew_voice()
    if voice_token is None:
        return None
    stream = _create("SAPI.SpMemoryStream")
    stream.Format.Type = _FORMAT
    voice = _create("SAPI.SpVoice")
    voice.Voice = voice_token
    voice.AudioOutputStream = stream
    voice.Rate = rate
    voice.Speak(text, 16)  # SVSFIsNotXML
    return bytes(bytearray(stream.GetData()))


def synthesize(text: str, rate: int = 0) -> bytes | None:
    """Return WAV bytes, or None when Windows has no Hebrew voice."""
    comtypes.CoInitialize()
    try:
        samples = _speak(text, rate)
    except (comtypes.COMError, OSError):
        log.exception("Windows voice failed")
        return None
    finally:
        comtypes.CoUninitialize()
    if not samples:
        return None
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples)
    return buffer.getvalue()
