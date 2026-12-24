"""Hebrew text-to-speech: on this computer, or online through edge-tts."""

import asyncio
import logging
import re
import time

import aiohttp
import edge_tts
from edge_tts.exceptions import EdgeTTSException

from native import MAC, voice
from src.audio import local_voice
from src.config import LOCAL_VOICES, ONLINE_VOICES, SYSTEM_VOICE, Config
from src.errors import DeusError

log = logging.getLogger(__name__)

HEDGE_SECONDS = 2.5
GIVE_UP_SECONDS = 5.5
# After a failure, stay on the system voice for a while instead of mixing voices.
PAUSE_SECONDS = 60
_online_again_at = 0.0
_MARKUP = re.compile(r"[*_`#>|~]+")
_URL = re.compile(r"https?://\S+")


def split_sentences(text: str, minimum: int = 24) -> list[str]:
    """Split a reply into chunks, so the first one can play while others load."""
    clean = _MARKUP.sub("", _URL.sub("", text)).lstrip()
    # A long first sentence starts at its first comma, so DEUS begins to speak sooner.
    clean = re.sub(rf"^([^.!?…\n]{{{minimum},}}?,)\s+", r"\1\n", clean)
    pieces = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", clean)]
    chunks: list[str] = []
    for piece in pieces:
        if not re.search(r"\w", piece):
            continue
        if chunks and len(chunks[-1]) < minimum:
            chunks[-1] += " " + piece
        else:
            chunks.append(piece)
    return chunks


async def _synthesize(text: str, voice: str, rate: str, pitch: str) -> bytes:
    audio = bytearray()
    async for part in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
        if part["type"] == "audio":
            audio += part["data"]
    return bytes(audio)


async def _hedged(*args: str) -> bytes:
    """Start a second request if the first stalls, and use whichever ends first.

    The service usually answers in about a second but occasionally hangs.
    """
    tasks = [asyncio.create_task(_synthesize(*args))]
    try:
        await asyncio.wait(tasks, timeout=HEDGE_SECONDS)
        if not tasks[0].done():
            tasks.append(asyncio.create_task(_synthesize(*args)))
        pending = set(tasks)
        while True:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task.exception() is None or not pending:
                    return task.result()
    finally:
        for task in tasks:
            task.cancel()


def synthesize(config: Config, text: str) -> bytes:
    """Return MP3 or WAV bytes: local voice first, then online, then the system's own."""
    global _online_again_at
    speaker, rate = config["speaker"], config["speech_rate"]
    if speaker in LOCAL_VOICES:
        if local_voice.installed():
            try:
                return local_voice.synthesize(text, speaker, rate)
            except Exception:
                log.exception("Local voice failed")
        speaker = ONLINE_VOICES[0]
    if config["local_only"]:
        speaker = SYSTEM_VOICE
    if speaker == SYSTEM_VOICE or time.monotonic() < _online_again_at:
        audio = voice.synthesize(text, round(rate / 10))
        if audio:
            return audio
        if speaker == SYSTEM_VOICE:
            raise DeusError(f"ב-{'Mac' if MAC else 'Windows'} לא מותקן קול עברי. בחר קול אחר בתחתית החלון.")
    try:
        return asyncio.run(
            asyncio.wait_for(_hedged(text, speaker, f"{rate:+d}%", "+0Hz"), GIVE_UP_SECONDS))
    except (EdgeTTSException, aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
        log.warning("Online voice failed: %r", exc)
        audio = voice.synthesize(text, round(rate / 10))
        if audio:
            _online_again_at = time.monotonic() + PAUSE_SECONDS
            return audio
        raise DeusError("הקול אינו זמין כרגע. התשובה מוצגת בכתב.", repr(exc)) from exc
