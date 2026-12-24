"""Hearing without any key: Apple's own on-device speech recognition (native/hear), so a person who has just installed XENIO can talk to it for free and
nothing they say leaves the Mac. It knows accents by region (en-IN, en-GB, en-US...), which the small open model (Moonshine, app/voice/local_stt.py) does
not: with a real Indian voice that one wrote nonsense. Moonshine stays the backup, for a Mac where Apple's is switched off or not allowed.
With a speech key set, the hosted Whisper is used instead (XENIO_STT_ENGINE)."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from app.logging_setup import event
from app.voice.audio import decode_wav, resample
from app.voice.stt import STTError, STTProvider

log = logging.getLogger("xenio.voice.mac_ears")

REGIONS = ("IN", "US", "GB", "AU", "CA", "IE", "NZ", "SG", "ZA", "PH")  # the English ones Apple knows
READY_WAIT = 4.0   # seconds for the helper to come up (it asks for the permission the first time, and that takes as long as the person takes)
FINAL_WAIT = 8.0   # seconds for the words after the last sound
CHUNK = 16_000     # one second of sound in each line to the helper
NOT_ALLOWED = "macOS has not allowed XENIO to recognise speech: System Settings > Privacy & Security > Speech Recognition"


def locale_for(language: str = "", run=subprocess.run) -> str:
    """The recogniser to use: English as it is spoken where this Mac is set to be, or the language that was asked for."""
    region = ""
    try:
        said = run(["/usr/bin/defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=5).stdout.strip()
        region = said.split("@")[0].replace("-", "_").rpartition("_")[2].upper()
    except (OSError, subprocess.SubprocessError):
        pass
    if language and language.lower() != "en":
        return {"hi": "hi-IN", "de": "de-DE"}.get(language.lower(), language)
    return f"en-{region if region in REGIONS else 'US'}"


class AppleSTT(STTProvider):
    """One recording at a time through the helper; ``transcribe`` takes the same WAV bytes as the hosted one."""

    def __init__(self, data_dir: Path, locale: str, hear=None):
        from app.voice.live_hear import LiveHear

        self._hear = hear or LiveHear(Path(data_dir), locale)
        self._turn: asyncio.Lock | None = None

    @property
    def refused(self) -> bool:
        return bool(self._hear.failed)

    def warm(self) -> None:
        self._hear.prepare()

    async def _ready(self) -> None:
        self._hear.prepare()
        until = time.monotonic() + READY_WAIT
        while not self._hear.ready:
            if self._hear.failed:
                raise STTError(NOT_ALLOWED if "speech recognition:" in self._hear.failed else self._hear.failed)
            if time.monotonic() > until:
                raise STTError("macOS is asking whether XENIO may recognise speech: allow it, then say it again")
            await asyncio.sleep(0.05)

    async def transcribe(self, audio_data: bytes, *, filename: str = "audio.wav", content_type: str = "audio/wav",
                         prompt: str | None = None) -> str:
        if not audio_data:
            raise STTError("No audio to transcribe")
        if "wav" not in content_type and not audio_data.startswith(b"RIFF"):
            raise STTError("This recording is not WAV, which is what the Mac's own speech recognition reads")
        try:
            pcm, rate = decode_wav(audio_data)
        except Exception as exc:
            raise STTError(f"The recording could not be read: {exc}") from exc
        mono = pcm[:, 0] if pcm.ndim == 2 else pcm
        if rate != 16_000:
            mono = resample(mono.reshape(-1, 1), rate, 16_000)[:, 0]
        if self._turn is None:  # made here: a lock belongs to the loop it is used in
            self._turn = asyncio.Lock()
        started = time.monotonic()
        async with self._turn:
            await self._ready()
            if not self._hear.begin():
                raise STTError("the Mac's speech recognition stopped")
            for i in range(0, len(mono), CHUNK):
                self._hear.feed(np.asarray(mono[i:i + CHUNK], dtype=np.int16))
            text = await self._hear.end(timeout=FINAL_WAIT)
        event(log, "Apple speech recognition finished", ms=int((time.monotonic() - started) * 1000), chars=len(text))
        return text.strip()

    async def aclose(self) -> None:
        await self._hear.aclose()


class MacEars(STTProvider):
    """Apple's recogniser, and Moonshine for whatever it cannot do. ``spare()`` gives Moonshine (fetched the first time it is needed), or None."""

    def __init__(self, apple: STTProvider | None, spare):
        self._apple, self._spare_maker = apple, spare
        self._spare: STTProvider | None = None
        self._making: asyncio.Task | None = None

    def warm(self) -> None:
        if self._apple is not None:
            self._apple.warm()

    async def _backup(self) -> STTProvider | None:
        if self._spare is None:
            if self._making is None or self._making.done():
                self._making = asyncio.ensure_future(asyncio.to_thread(self._spare_maker))
            done, _ = await asyncio.wait({self._making}, timeout=20)  # it may be a 106 MB download: this turn does not wait for all of it
            if done:
                self._spare = self._making.result()
        return self._spare

    async def transcribe(self, audio_data: bytes, *, filename: str = "audio.wav", content_type: str = "audio/wav",
                         prompt: str | None = None) -> str:
        why = "speech recognition is not ready on this Mac"
        if self._apple is not None:
            try:
                return await self._apple.transcribe(audio_data, filename=filename, content_type=content_type, prompt=prompt)
            except STTError as exc:
                why = str(exc)
                event(log, "Apple speech recognition did not answer; using the backup", logging.WARNING, error=why[:200])
        backup = await self._backup()
        if backup is None:
            raise STTError(why)
        return await backup.transcribe(audio_data, filename=filename, content_type=content_type, prompt=prompt)

    async def aclose(self) -> None:
        for one in (self._apple, self._spare):
            if one is not None:
                await one.aclose()


def create_mac_ears(settings) -> STTProvider | None:
    """The ears that need no key; None when this Mac can give none."""
    from app.voice.live_hear import build
    from app.voice.local_stt import create_local_stt

    apple = None
    if sys.platform == "darwin" and build(settings.data_dir) is not None:
        apple = AppleSTT(settings.data_dir, locale_for(settings.stt.language))
    if apple is None:
        return create_local_stt(settings.models_dir)
    return MacEars(apple, lambda: create_local_stt(settings.models_dir))
