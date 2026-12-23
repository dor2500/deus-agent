"""Hebrew text-to-speech through edge-tts."""

import asyncio
import re

import aiohttp
import edge_tts
from edge_tts.exceptions import EdgeTTSException

from src.config import Config
from src.errors import DeusError

HEDGE_SECONDS = 2.5
_MARKUP = re.compile(r"[*_`#>|~]+")
_URL = re.compile(r"https?://\S+")


def split_sentences(text: str, minimum: int = 24) -> list[str]:
    """Split a reply into chunks, so the first one can play while others load."""
    clean = _MARKUP.sub("", _URL.sub("", text))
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
    """Return MP3 bytes."""
    rate = f"{config['voice_rate_pct']:+d}%"
    pitch = f"{config['voice_pitch_hz']:+d}Hz"
    try:
        return asyncio.run(_hedged(text, config["voice"], rate, pitch))
    except (EdgeTTSException, aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
        raise DeusError("הקול אינו זמין כרגע. התשובה מוצגת בכתב.", repr(exc)) from exc
