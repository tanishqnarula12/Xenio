"""Voice ID: XENIO acts on spoken requests and spoken approvals only in its owner's voice.

A voiceprint is 192 numbers from Nabh's speaker model (speechbrain ECAPA, ``/audio/speaker/embed``), made from a few phrases
the owner reads once. Each spoken request is then embedded too (about 0.4 s, alongside speech recognition) and compared
here with a cosine score. The voiceprint is kept only in XENIO's data folder (owner-only file), never in the AI's memory
and never sent anywhere; the audio goes to Nabh, as it already does for speech recognition.

Measured on 2026-12-11 with macOS voices as stand-in speakers (4 enrolled, 5 tried):
    the same voice, a 1.5-3 s request      0.66 - 0.83
    another voice                           -0.07 - 0.25, and 0.54 for a voice of the same accent and engine
    "yes" alone (0.6-0.8 s)                 0.37 - 0.40 for the right voice: too short to tell; under 0.5 s Nabh refuses
So a request is "you" from 0.60 (lowered for an owner whose own phrases agree less, never under 0.45), and anything under
1.0 s is "unsure": too short to tell, so it is not trusted.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import numpy as np

from app.logging_setup import event

log = logging.getLogger("xenio.voice.id")

DEFAULT_THRESHOLD = 0.60
LOWEST_THRESHOLD = 0.45
MIN_SECONDS = 1.0  # shorter than this cannot be told apart reliably
ENROL_SAMPLES = 3
TIMEOUT = 4.0
PHRASES = (
    "Hey XENIO, open my practice page and show me today's problem.",
    "Remind me tomorrow at six in the evening to call home and check my emails.",
    "What is on my calendar this week, and which re-solves are due today?",
)


class VoiceIdError(Exception):
    """Words fit to show: never the key, never the audio."""


@dataclass(frozen=True)
class Verdict:
    kind: str  # "you" | "not_you" | "unsure" (too short) | "error" (could not check) | "off"
    score: float | None = None
    why: str = ""

    @property
    def trusted(self) -> bool:
        return self.kind in ("you", "off")

    def as_dict(self) -> dict:
        return {"kind": self.kind, "score": None if self.score is None else round(self.score, 3), "why": self.why}


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(a))
    if not np.isfinite(n) or n == 0:
        raise VoiceIdError("the speaker model sent back an empty voiceprint")
    return a / n


def threshold_for(samples: list[np.ndarray]) -> float:
    """0.60, or 0.1 under how well the owner's own phrases agree when that is lower (a quiet or varied voice)."""
    units = [_unit(s) for s in samples]
    pairs = [float(a @ b) for i, a in enumerate(units) for b in units[i + 1:]]
    if not pairs:
        return DEFAULT_THRESHOLD
    return round(max(LOWEST_THRESHOLD, min(DEFAULT_THRESHOLD, min(pairs) - 0.10)), 3)


class SpeakerModel:
    """Nabh's ``/audio/speaker/embed``: WAV in, 192 numbers out."""

    def __init__(self, api_key: str, base_url: str, transport: httpx.AsyncBaseTransport | None = None):
        self._key = api_key
        self._url = base_url.rstrip("/") + "/audio/speaker/embed"
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT, connect=3.0), transport=transport)

    @property
    def configured(self) -> bool:
        return bool(self._key)

    async def embed(self, wav: bytes) -> tuple[np.ndarray, float]:
        if not self._key:
            raise VoiceIdError("Voice ID needs XENIO's Nabh key (the one speech recognition uses)")
        try:
            r = await self._client.post(self._url, headers={"Authorization": f"Bearer {self._key}"},
                                        files={"file": ("speech.wav", wav, "audio/wav")})
        except httpx.TimeoutException:
            raise VoiceIdError("the speaker model did not answer in time") from None
        except httpx.HTTPError:
            raise VoiceIdError("the speaker model could not be reached") from None
        if r.status_code == 400:
            raise VoiceIdError("that was too short or too quiet to make a voiceprint from: say the whole phrase")
        if r.status_code in (401, 403):
            raise VoiceIdError("Nabh refused XENIO's key for the speaker model")
        if r.status_code != 200:
            raise VoiceIdError(f"the speaker model answered {r.status_code}")
        try:
            body = r.json()
            vector = np.asarray(body["embedding"], dtype=float)
            seconds = float(body.get("duration_s") or 0)
        except (ValueError, KeyError, TypeError):
            raise VoiceIdError("the speaker model sent back something unexpected") from None
        if vector.ndim != 1 or vector.size < 16:
            raise VoiceIdError("the speaker model sent back something unexpected")
        return vector, seconds

    async def aclose(self) -> None:
        await self._client.aclose()


class VoiceId:
    """The owner's voiceprint (data_dir/voiceid.json) and the check of one recording against it."""

    def __init__(self, data_dir: Path, model: SpeakerModel | None):
        self.path = Path(data_dir) / "voiceid.json"
        self.model = model
        self._pending: list[np.ndarray] = []
        self._print: np.ndarray | None = None
        self.threshold = DEFAULT_THRESHOLD
        self.enabled = False
        self.enrolled_at = ""
        self._load()

    # ---- the saved voiceprint ----------------------------------------------------------------------------------------

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._print = _unit(data["voiceprint"])
            self.threshold = min(DEFAULT_THRESHOLD, max(LOWEST_THRESHOLD, float(data.get("threshold", DEFAULT_THRESHOLD))))
            self.enabled = bool(data.get("enabled", True))
            self.enrolled_at = str(data.get("enrolled_at") or "")
        except FileNotFoundError:
            return
        except (ValueError, KeyError, TypeError, VoiceIdError):
            event(log, "Voice ID file unreadable: starting without a voiceprint", logging.WARNING)
            self._print = None

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = {"version": 1, "model": "speechbrain/spkrec-ecapa-voxceleb", "voiceprint": [round(float(x), 6) for x in self._print],
                "threshold": self.threshold, "enabled": self.enabled, "enrolled_at": self.enrolled_at}
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # the owner only: it is a biometric
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f)
        os.replace(tmp, self.path)

    @property
    def enrolled(self) -> bool:
        return self._print is not None

    @property
    def active(self) -> bool:
        return self.enabled and self._print is not None

    def status(self) -> dict:
        return {"enrolled": self.enrolled, "enabled": self.active, "threshold": self.threshold, "enrolled_at": self.enrolled_at,
                "configured": bool(self.model and self.model.configured), "samples": len(self._pending),
                "needed": ENROL_SAMPLES, "phrases": list(PHRASES), "min_seconds": MIN_SECONDS}

    def set_enabled(self, on: bool) -> dict:
        if on and self._print is None:
            raise VoiceIdError("set up Voice ID first: read the three phrases")
        self.enabled = bool(on)
        self._save()
        return self.status()

    def forget(self) -> dict:
        self._print, self._pending, self.enabled, self.enrolled_at = None, [], False, ""
        self.threshold = DEFAULT_THRESHOLD
        self.path.unlink(missing_ok=True)
        return self.status()

    # ---- setting it up -----------------------------------------------------------------------------------------------

    def restart_enrolment(self) -> None:
        self._pending = []

    async def add_sample(self, wav: bytes, seconds: float) -> dict:
        """One phrase read aloud. Returns how it agrees with the phrases before it (1.0 = the same voice exactly)."""
        if seconds < 2.0:
            raise VoiceIdError("that was too short: read the whole phrase")
        vector, _ = await self._embed(wav)
        agree = [round(float(_unit(vector) @ _unit(p)), 3) for p in self._pending]
        self._pending.append(vector)
        return {"samples": len(self._pending), "needed": ENROL_SAMPLES, "agree": agree}

    def finish_enrolment(self) -> dict:
        if len(self._pending) < ENROL_SAMPLES:
            raise VoiceIdError(f"read all {ENROL_SAMPLES} phrases first ({len(self._pending)} so far)")
        threshold = threshold_for(self._pending)
        units = [_unit(p) for p in self._pending]
        if min(float(a @ b) for i, a in enumerate(units) for b in units[i + 1:]) < 0.35:
            self._pending = []
            raise VoiceIdError("the phrases did not sound like one voice (someone else, or a lot of noise): try again somewhere quiet")
        self._print = _unit(np.sum(units, axis=0))
        self.threshold, self.enabled = threshold, True
        self.enrolled_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        self._pending = []
        self._save()
        event(log, "Voice ID set up", threshold=threshold)
        return self.status()

    # ---- checking a request ------------------------------------------------------------------------------------------

    async def _embed(self, wav: bytes) -> tuple[np.ndarray, float]:
        if self.model is None:
            raise VoiceIdError("Voice ID needs XENIO's Nabh key (the one speech recognition uses)")
        return await self.model.embed(wav)

    def score(self, vector) -> float:
        if self._print is None:
            raise VoiceIdError("no voiceprint yet")
        return float(_unit(vector) @ self._print)

    async def check(self, wav: bytes, seconds: float, *, force: bool = False) -> Verdict:
        """Is this the owner? ``force``: check even while Voice ID is off (the page's Test)."""
        if not force and not self.active:
            return Verdict("off")
        if self._print is None:
            return Verdict("error", why="no voiceprint yet")
        if seconds < MIN_SECONDS:
            return Verdict("unsure", why="too short to tell whose voice it was")
        try:
            vector, _ = await self._embed(wav)
        except VoiceIdError as exc:
            return Verdict("error", why=str(exc))
        s = self.score(vector)
        return Verdict("you" if s >= self.threshold else "not_you", s,
                       "" if s >= self.threshold else "the voice did not match the owner's voiceprint")

    async def aclose(self) -> None:
        if self.model is not None:
            await self.model.aclose()


def create_voice_id(settings) -> VoiceId:
    # the Nabh settings live under settings.hermes (app/config.py); a bare .nabh is accepted for callers that pass it directly
    nabh = getattr(getattr(settings, "hermes", None), "nabh", None) or getattr(settings, "nabh", None)
    key = nabh.api_key.reveal() if nabh is not None else ""
    model = SpeakerModel(key, nabh.base_url) if key else None
    return VoiceId(settings.data_dir, model)
