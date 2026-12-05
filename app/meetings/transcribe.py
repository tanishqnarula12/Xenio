"""Phase 2: the meeting's words, as they are said.

Nabh's Whisper (app/voice/stt.py) takes one request per piece of sound, so "live" is built here: each source's sound is cut
into segments at pauses (a loudness gate whose noise floor follows the room), and

  * while someone keeps talking, a **partial** line every ~2.5 s (the segment so far; at most one request in flight per
    source, so a slow answer never piles up requests);
  * when they pause, the **final** line for the segment, under the same id (a partial is corrected, never duplicated).

Speakers are what the sources say, never guessed: ``meeting`` is **Others**, ``mic`` is **You**. Whisper's well-known
inventions in silence ("thanks for watching", "subtitles by...") are dropped, and so is a line the microphone heard that
the meeting's own sound already said (speakers instead of headphones): it is Others', not the user's.
Every line keeps where it came from: source, times from the meeting's start, and the session.
"""

from __future__ import annotations

import array
import asyncio
import logging
import math
import re
import time
import uuid
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from app.logging_setup import event

log = logging.getLogger("xenio.meetings.transcribe")

SPEAKER = {"meeting": "Others", "mic": "You"}
FRAME_S = 0.03
END_SILENCE_S = 0.7       # a pause this long ends what someone was saying
MAX_SEGMENT_S = 14.0      # a longer stretch is cut here and carries on as a new line
MIN_SPEECH_S = 0.35       # shorter bursts (a cough, a click) are not sent
PARTIAL_EVERY_S = 2.5
ECHO_WINDOW_S = 4.0
_INVENTED = re.compile(r"^(thanks? (you )?for watching.*|please subscribe.*|subtitles? (by|from).*|transcri(bed|ption) by.*|"
                       r"amara\.org.*|\[?(music|applause|silence|blank_audio|inaudible|laughter)\]?|you|thank you\.?|bye\.?)$", re.I)


def rms(pcm: bytes) -> float:
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def invented(text: str) -> bool:
    words = " ".join(re.sub(r"[^\w\s.\[\]]", " ", text.lower()).split()).strip(" .")
    return not words or bool(_INVENTED.match(words))


@dataclass
class Segment:
    id: str
    source: str
    start: float           # seconds from the meeting's start
    pcm: bytearray = field(default_factory=bytearray)
    speech_s: float = 0.0
    last_voice: float = 0.0
    last_partial: float = 0.0
    partial_busy: bool = False
    text: str = ""

    @property
    def seconds(self) -> float:
        return len(self.pcm) / 2 / 16000


class SourceGate:
    """Cuts one source's sound into what someone said, at pauses. The noise floor follows the room."""

    def __init__(self, source: str, rate: int = 16000):
        self.source = source
        self.rate = rate
        self.floor = 120.0
        self.current: Segment | None = None
        self._buf = bytearray()

    def feed(self, pcm: bytes, at: float):
        """Yields ("start" | "voice" | "end", segment) as frames go by. ``at``: seconds from the meeting's start of this chunk."""
        frame = int(self.rate * FRAME_S) * 2
        self._buf.extend(pcm)
        t = at
        while len(self._buf) >= frame:
            chunk, self._buf = bytes(self._buf[:frame]), self._buf[frame:]
            level = rms(chunk)
            voiced = level > max(self.floor * 3.0, 260.0)
            if not voiced:
                self.floor += (level - self.floor) * (0.05 if level < self.floor * 3 else 0.005)
            seg = self.current
            if seg is None and voiced:
                seg = self.current = Segment(uuid.uuid4().hex[:12], self.source, max(0.0, t - 0.2))
                yield "start", seg
            if seg is not None:
                seg.pcm.extend(chunk)
                if voiced:
                    seg.speech_s += FRAME_S
                    seg.last_voice = t
                    yield "voice", seg
                if (t - seg.last_voice >= END_SILENCE_S) or seg.seconds >= MAX_SEGMENT_S:
                    self.current = None
                    yield "end", seg
            t += FRAME_S


class LiveTranscriber:
    """``stt`` is app/voice/stt.py's provider; ``emit(kind, segment_dict)`` publishes each partial and final line;
    ``on_final(segment_dict)`` is for what comes after (the notes and decisions, Phase 3)."""

    def __init__(self, stt, emit, on_final=None, clock=time.time, encode=None, language: str | None = None):
        self.stt = stt
        self._emit = emit
        self._on_final = on_final or (lambda seg: None)
        self._clock = clock
        self._encode = encode
        self._language = language
        self.gates: dict[str, SourceGate] = {}
        self.started = 0.0
        self.seq = 0
        self.finals: list[dict] = []
        self.tasks: set[asyncio.Task] = set()
        self.stats = {"requests": 0, "failed": 0, "dropped_invented": 0, "dropped_echo": 0, "latency_ms": []}

    def start(self, at: float | None = None) -> None:
        self.started = at if at is not None else self._clock()

    async def feed(self, chunk) -> None:
        """One chunk of sound (app/meetings/capture.py Chunk). Never waits for Whisper: requests run beside it."""
        if not self.started:
            self.start(chunk.received - chunk.seconds)
        gate = self.gates.setdefault(chunk.source, SourceGate(chunk.source, chunk.rate))
        at = max(0.0, chunk.received - chunk.seconds - self.started)
        for kind, seg in gate.feed(chunk.pcm, at):
            if kind == "voice" and not seg.partial_busy and seg.speech_s >= 1.0 and at - seg.last_partial >= PARTIAL_EVERY_S:
                seg.last_partial = at
                self._spawn(self._transcribe(seg, final=False))
            elif kind == "end":
                if seg.speech_s >= MIN_SPEECH_S:
                    self._spawn(self._transcribe(seg, final=True))

    async def flush(self) -> None:
        """The meeting stopped: what was still being said is finished, and every request answered."""
        for gate in self.gates.values():
            seg, gate.current = gate.current, None
            if seg is not None and seg.speech_s >= MIN_SPEECH_S:
                self._spawn(self._transcribe(seg, final=True))
        while self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)

    def _spawn(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _transcribe(self, seg: Segment, final: bool) -> None:
        pcm = bytes(seg.pcm)
        if not final:
            seg.partial_busy = True
        started = time.monotonic()
        try:
            wav = self._encode(pcm) if self._encode else _wav(pcm)
            self.stats["requests"] += 1
            text = (await self.stt.transcribe(wav, prompt=None)).strip()
        except Exception as exc:  # noqa: BLE001 - a failed piece is said, never invented
            self.stats["failed"] += 1
            if final:
                self._emit("transcript.gap", {"id": seg.id, "source": seg.source, "start_ms": int(seg.start * 1000),
                                              "end_ms": int((seg.start + seg.seconds) * 1000), "error": str(exc)[:160]})
            log.warning("Meeting transcription failed: %s", exc)
            return
        finally:
            if not final:
                seg.partial_busy = False
        self.stats["latency_ms"].append(int((time.monotonic() - started) * 1000))
        self.stats["latency_ms"] = self.stats["latency_ms"][-200:]
        if invented(text):
            if final:
                self.stats["dropped_invented"] += 1
                if seg.text:  # an earlier partial is taken back
                    self._emit("transcript.segment.retracted", {"id": seg.id})
            return
        if final and seg.source == "mic" and self._echo(text, seg.start):
            self.stats["dropped_echo"] += 1
            if seg.text:
                self._emit("transcript.segment.retracted", {"id": seg.id})
            return
        seg.text = text
        self.seq += 1
        line = {"id": seg.id, "seq": self.seq, "source": seg.source, "speaker": SPEAKER.get(seg.source, "Unknown"),
                "start_ms": int(seg.start * 1000), "end_ms": int((seg.start + seg.seconds) * 1000), "text": text, "final": final,
                "language": getattr(self.stt, "last_language", "") or ""}
        self._emit("transcript.segment.final" if final else "transcript.segment.partial", line)
        if final:
            self.finals.append(line)
            self.finals = self.finals[-400:]
            self._on_final(line)

    def _echo(self, text: str, start: float) -> bool:
        """The microphone heard the meeting's own sound (speakers): the same words, at about the same time, from Others."""
        mine = _words(text)
        if len(mine) < 8:
            return False
        for other in reversed(self.finals[-12:]):
            if other["source"] != "meeting" or abs(other["start_ms"] / 1000 - start) > ECHO_WINDOW_S:
                continue
            if SequenceMatcher(None, mine, _words(other["text"])).ratio() > 0.6:
                return True
        return False

    def summary(self) -> dict:
        lat = sorted(self.stats["latency_ms"])
        mid = lat[len(lat) // 2] if lat else None
        return {**{k: v for k, v in self.stats.items() if k != "latency_ms"}, "median_ms": mid, "lines": len(self.finals)}


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def _wav(pcm: bytes, rate: int = 16000) -> bytes:
    import io
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


__all__ = ["LiveTranscriber", "SourceGate", "invented", "rms", "SPEAKER"]
