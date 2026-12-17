"""XENIO's voice on this Mac (2026-12-15, the user: "XENIO's TTS is lagging while speaking").

Measured that day: nabh.cloud's Kokoro sent audio at 0.13-0.19x real time (a 6-second sentence took 45 s to arrive), so speech
played as it streamed ran dry mid-sentence. The same Kokoro v1.0 model runs here through sherpa-onnx (already used for the wake
word), int8, about 2x real time on the CPU with no network: every sentence is ready before the one before it has finished.

``LocalKokoroTTS`` speaks what it can (English: its lexicon and espeak-ng); ``RoutedTTS`` sends English to it and anything else
(Hindi in Devanagari, which needs Nabh's Hindi front end) to the remote provider, and falls back to the remote one if the local
model is missing or fails. The voice is the configured one (``TTS_VOICE``), looked up in the model's own voice table.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import threading
import time
import unicodedata
import wave
from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np

from app.logging_setup import event
from app.voice.tts import TTSError, TTSProvider

log = logging.getLogger("xenio.voice.tts")

MODEL_DIR = "kokoro-int8-multi-lang-v1_0"
# Kokoro v1.0's voices in the model's own order (its metadata, "speaker2id"): the index is the speaker id
VOICES = ("af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky am_adam am_echo am_eric "
          "am_fenrir am_liam am_michael am_onyx am_puck am_santa bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george "
          "bm_lewis ef_dora em_alex ff_siwis hf_alpha hf_beta hm_omega hm_psi if_sara im_nicola jf_alpha jf_gongitsune jf_nezumi "
          "jf_tebukuro jm_kumo pf_dora pm_alex pm_santa zf_xiaobei zf_xiaoni zf_xiaoxiao zf_xiaoyi zm_yunjian zm_yunxi zm_yunxia "
          "zm_yunyang em_santa").split()
_LATIN_ONLY = re.compile(r"^[\x00-\x7F -ɏ‐-›€]*$")  # English and Latin text, punctuation, quotes, dashes
# 2026-12-16 ("still the old voice playing"): one ₹ or emoji sent a whole English sentence to the remote voice. Symbols are now
# said or dropped here; only letters of another script (Hindi, Chinese...) still go to the remote voice.
_SAID = {"₹": " rupees ", "£": " pounds ", "¥": " yen ", "°": " degrees ", "×": " times ", "→": ", ", "←": ", ", "•": ", ", "·": ", ", "…": "..."}


def cleaned(text: str) -> str:
    """The text with symbols said in words or dropped (emoji, pictographs, arrows): what Kokoro reads."""
    out = []
    for ch in text or "":
        if ch in _SAID:
            out.append(_SAID[ch])
        elif _LATIN_ONLY.match(ch) or unicodedata.category(ch)[0] in "LMN":  # letters of another script stay, so they are routed away
            out.append(ch)
        elif unicodedata.category(ch) == "Zs":
            out.append(" ")
        # anything else (emoji, symbols, marks) is not read aloud
    return re.sub(r"\s+([,.!?])", r"\1", re.sub(r"[ \t]{2,}", " ", "".join(out))).strip()
THREADS = 4  # measured: 2x real time from 4 threads up; more only takes cores from the rest of XENIO


def available(directory: Path) -> bool:
    """The model's files are all in ``directory``."""
    d = Path(directory)
    return all((d / f).exists() for f in ("model.int8.onnx", "voices.bin", "tokens.txt", "lexicon-us-en.txt", "espeak-ng-data"))


def wav_bytes(samples: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(np.ascontiguousarray(samples, dtype="<i2").tobytes())
    return out.getvalue()


class LocalKokoroTTS(TTSProvider):
    """Kokoro on this Mac. Loaded on first use (0.4 s); one sentence at a time (the engine is not re-entrant)."""

    def __init__(self, directory: Path, voice: str = "af_bella", speed: float = 1.0, engine=None):
        self._dir = Path(directory)
        self.voice = voice if voice in VOICES else "af_bella"
        self.speed = speed
        self._engine = engine  # tests give a fake: generate(text, sid, speed) -> object with .samples and .sample_rate
        self._lock = threading.Lock()

    def can_speak(self, text: str) -> bool:
        return bool(_LATIN_ONLY.match(cleaned(text)))

    def _load(self):
        if self._engine is None:
            import sherpa_onnx as so

            d = self._dir
            kokoro = so.OfflineTtsKokoroModelConfig(model=str(d / "model.int8.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"),
                                                    data_dir=str(d / "espeak-ng-data"), lexicon=str(d / "lexicon-us-en.txt"), lang="en-us")
            config = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=kokoro, num_threads=min(THREADS, os.cpu_count() or THREADS), provider="cpu"))
            started = time.monotonic()
            self._engine = so.OfflineTts(config)
            event(log, "Local voice loaded", ms=int((time.monotonic() - started) * 1000), voice=self.voice)
        return self._engine

    def _generate(self, text: str) -> tuple[np.ndarray, int]:
        with self._lock:
            engine = self._load()
            audio = engine.generate(text, sid=VOICES.index(self.voice), speed=self.speed)
        samples = np.asarray(audio.samples, dtype=np.float32)
        if not len(samples):
            raise TTSError("the local voice made no audio")
        return (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16), int(audio.sample_rate)

    async def _pcm(self, text: str) -> tuple[np.ndarray, int]:
        text = cleaned(text)
        if not text:
            raise TTSError("Nothing to synthesize")
        started = time.monotonic()
        try:
            pcm, rate = await asyncio.to_thread(self._generate, text)
        except TTSError:
            raise
        except Exception as exc:  # noqa: BLE001 - a broken model: the remote voice takes over
            raise TTSError(f"local voice failed: {type(exc).__name__}: {str(exc)[:120]}") from exc
        took = time.monotonic() - started
        event(log, "TTS local", chars=len(text), ms=int(took * 1000), audio_ms=int(len(pcm) / rate * 1000))
        return pcm, rate

    async def synthesize(self, text: str) -> bytes:
        pcm, rate = await self._pcm(text)
        return wav_bytes(pcm, rate)

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[int, np.ndarray]]:
        if not text.strip():
            return
        pcm, rate = await self._pcm(text)
        yield rate, pcm

    def warm(self) -> None:
        threading.Thread(target=self._warm, name="xenio-local-voice", daemon=True).start()

    def _warm(self) -> None:
        try:
            with self._lock:
                self._load().generate("Hi.", sid=VOICES.index(self.voice), speed=self.speed)
        except Exception:  # noqa: BLE001 - the first sentence will say what is wrong
            log.debug("Local voice warm-up failed", exc_info=True)


class RoutedTTS(TTSProvider):
    """English on this Mac, everything else (and anything the local voice fails on) by the remote provider."""

    def __init__(self, local: LocalKokoroTTS, remote: TTSProvider | None):
        self.local, self.remote = local, remote
        self._local_broken = False

    def _pick(self, text: str) -> TTSProvider:
        if not self._local_broken and self.local.can_speak(text):
            return self.local
        if self.remote is not None:
            return self.remote
        return self.local

    def can_speak(self, text: str) -> bool:
        if self.local.can_speak(text):
            return True
        can = getattr(self.remote, "can_speak", None)
        return bool(self.remote is not None and (can is None or can(text)))

    def voice_for(self, text: str) -> str | None:
        voice_for = getattr(self.remote, "voice_for", None)
        return self.local.voice if self._pick(text) is self.local or voice_for is None else voice_for(text)

    def _failed(self, exc: Exception) -> bool:
        """The local voice broke: from now on the remote one speaks (said once in the log)."""
        if self.remote is None:
            return False
        self._local_broken = True
        event(log, "Local voice failed, using the remote voice", logging.WARNING, error=str(exc)[:200])
        return True

    async def synthesize(self, text: str) -> bytes:
        provider = self._pick(text)
        if provider is self.local:
            try:
                return await self.local.synthesize(text)
            except TTSError as exc:
                if not self._failed(exc):
                    raise
                provider = self.remote
        return await provider.synthesize(text)

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[int, np.ndarray]]:
        provider = self._pick(text)
        if provider is self.local:
            try:
                pcm, rate = await self.local._pcm(text)
            except TTSError as exc:
                if not self._failed(exc):
                    raise
            else:
                yield rate, pcm
                return
            provider = self.remote
        async for piece in provider.synthesize_stream(text):
            yield piece

    def warm(self) -> None:
        self.local.warm()
        if self.remote is not None:
            self.remote.warm()

    async def aclose(self) -> None:
        if self.remote is not None:
            await self.remote.aclose()
