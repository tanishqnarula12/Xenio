"""Phase 1: the meeting's sound, captured on this Mac with the user's say-so.

Two sources, each labelled for what it is, never guessed:
  * ``meeting``: the sound of the app the meeting runs in (the browser with Google Meet), captured by XENIO Orb with
    ScreenCaptureKit (native/orb/MeetingTap.swift) and streamed here over a local socket only XENIO and the user can open;
  * ``mic``: the user's own microphone (Meet does not play the user's own voice back, so it is not in ``meeting``).

The session is a small state machine (idle, starting, capturing, paused, reconnecting, stopped, error). Pause stops both
sources: no sound at all is taken until resume. Stop ends it for good: nothing carries on after. One session at a time: a
second start is refused, a reconnection of the same session is not a second one. Sound waits in a bounded queue: when the
listener falls behind, the oldest chunks go and the gap is counted and said. Raw sound is never written to disk here.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from app.logging_setup import event

log = logging.getLogger("xenio.meetings.capture")

SOCKET_NAME = "meeting-audio.sock"
QUEUE_SECONDS = 40.0      # sound waiting for the listener, at most: beyond that the oldest goes and the gap is said
RECONNECT_TRIES = 5
RATE = 16_000


@dataclass
class Chunk:
    source: str      # "meeting" | "mic"
    session: str
    seq: int
    t: float         # seconds on the source's own clock (for ordering within a source)
    received: float  # time.time() when it arrived here
    rate: int
    pcm: bytes       # 16-bit little-endian mono

    @property
    def seconds(self) -> float:
        return len(self.pcm) / 2 / self.rate if self.rate else 0.0


@dataclass
class SourceStats:
    chunks: int = 0
    seconds: float = 0.0
    level: float = 0.0       # 0..1, the last chunk's loudness, for the meter
    gaps: int = 0            # chunks known to be missing (sequence jumps, the helper's own drops)
    dropped: int = 0         # chunks dropped here because the listener fell behind
    last: float = 0.0        # time.time() of the last chunk
    last_seq: int = 0
    peak: float = 0.0        # the loudest chunk so far, 0..1: "was anything said at all?"
    voiced: float = 0.0      # seconds louder than talk-level (0.35 on the meter): roughly, how much speech there was


@dataclass
class CaptureState:
    session: str = ""
    state: str = "idle"      # idle | starting | capturing | paused | reconnecting | stopped | error
    started: float = 0.0
    paused_seconds: float = 0.0
    paused_at: float = 0.0
    app: str = ""
    error: str = ""
    sources: dict = field(default_factory=lambda: {"meeting": SourceStats(), "mic": SourceStats()})

    def public(self) -> dict:
        now = time.time()
        live = (now - self.started - self.paused_seconds - ((now - self.paused_at) if self.paused_at else 0)) if self.started else 0
        return {"session": self.session, "state": self.state, "app": self.app, "error": self.error,
                "seconds": round(max(0.0, live), 1), "started": self.started or None,
                "sources": {k: {"chunks": v.chunks, "seconds": round(v.seconds, 1), "level": round(v.level, 3), "gaps": v.gaps,
                                "dropped": v.dropped, "fresh": bool(v.last and now - v.last < 2.0)}
                            for k, v in self.sources.items()}}


def level_of(pcm: bytes) -> float:
    """Loudness 0..1 of 16-bit samples (-48 dB and below is silence, -6 dB is full), for the meter only."""
    import array
    import math

    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if not samples:
        return 0.0
    step = max(1, len(samples) // 800)
    picked = samples[::step]
    rms = math.sqrt(sum(s * s for s in picked) / len(picked)) / 32768
    return max(0.0, min(1.0, (20 * math.log10(rms + 1e-9) + 48) / 42))


class MeetingCapture:
    """``send_command(dict)`` reaches XENIO Orb (app/overlay.py ``OrbHelper.send``); ``on_event(type, data)`` tells the rest of
    XENIO (the meeting service, Mission Control); ``mic`` makes the microphone source (None: meeting sound only)."""

    def __init__(self, data_dir: Path, send_command, on_event=None, mic=None, clock=time.time, sleep=asyncio.sleep):
        self.data_dir = Path(data_dir)
        self._send = send_command
        self._on_event = on_event or (lambda kind, data: None)
        self._mic_factory = mic
        self._clock = clock
        self._sleep = sleep
        self.st = CaptureState()
        self._server: asyncio.AbstractServer | None = None
        self._reader_task: asyncio.Task | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._mic = None
        self._queue: deque[Chunk] = deque()
        self._ready = asyncio.Event()
        self._queued_seconds = 0.0
        self._wanted_app = None
        self._reconnects = 0

    @property
    def socket_path(self) -> Path:
        """In XENIO's data folder; a socket's path is limited to about 104 characters, so a deep folder falls back to a
        folder of the user's own (0700) in the system's temporary folder."""
        path = self.data_dir / SOCKET_NAME
        if len(str(path)) < 100 or not hasattr(os, "getuid"):
            return path
        import tempfile

        own = Path(tempfile.gettempdir()) / f"xenio-{os.getuid()}"
        own.mkdir(mode=0o700, exist_ok=True)
        os.chmod(own, 0o700)
        return own / SOCKET_NAME

    def status(self) -> dict:
        return self.st.public()

    def _emit(self, kind: str, **data) -> None:
        try:
            self._on_event(kind, {"session": self.st.session, **data})
        except Exception:  # noqa: BLE001 - telling others is never worth stopping the capture
            log.debug("meeting event not delivered", exc_info=True)

    def _set(self, state: str, error: str = "") -> None:
        if state == self.st.state and error == self.st.error:
            return
        self.st.state, self.st.error = state, error
        event(log, "Meeting capture", state=state, session=self.st.session, error=error[:120])
        self._emit("audio.capture.state", state=state, error=error)

    # ---- the user's controls ----------------------------------------------------------------------------------------

    async def start(self, app_bundle: str | None = None, with_mic: bool = True) -> dict:
        if self.st.state in ("starting", "capturing", "paused", "reconnecting"):
            raise CaptureError("a meeting is already being captured: stop it first")
        if not hasattr(asyncio, "start_unix_server"):
            raise CaptureError("XENIO can listen to a meeting's sound only on a Mac so far")
        self.st = CaptureState(session=uuid.uuid4().hex[:12], state="starting", started=self._clock())
        self._wanted_app = app_bundle
        self._queue.clear()
        self._queued_seconds = 0.0
        self._reconnects = 0
        await self._listen()
        if not self._command({"type": "meetingCapture", "action": "start", "session": self.st.session,
                              "socket": str(self.socket_path), "app": app_bundle or ""}):
            await self._close_server()
            self._set("error", "XENIO Orb is not running, and it captures the meeting's sound")
            return self.status()
        if with_mic and self._mic_factory is not None:
            self._start_mic()
        self._emit("audio.capture.started", app=app_bundle or "")
        return self.status()

    async def pause(self) -> dict:
        if self.st.state not in ("capturing", "reconnecting", "starting"):
            return self.status()
        self._command({"type": "meetingCapture", "action": "pause", "session": self.st.session})
        self._stop_mic()
        self.st.paused_at = self._clock()
        self._set("paused")
        self._emit("audio.capture.paused")
        return self.status()

    async def resume(self) -> dict:
        if self.st.state != "paused":
            return self.status()
        self._command({"type": "meetingCapture", "action": "resume", "session": self.st.session})
        if self._mic_factory is not None:
            self._start_mic()
        self.st.paused_seconds += self._clock() - self.st.paused_at
        self.st.paused_at = 0.0
        self._set("capturing")
        self._emit("audio.capture.resumed")
        return self.status()

    async def stop(self, why: str = "stopped by you") -> dict:
        if self.st.state in ("idle", "stopped"):
            return self.status()
        self._command({"type": "meetingCapture", "action": "stop", "session": self.st.session})
        self._stop_mic()
        if self.st.paused_at:
            self.st.paused_seconds += self._clock() - self.st.paused_at
            self.st.paused_at = 0.0
        await self._close_server()
        m, mic = self.st.sources["meeting"], self.st.sources["mic"]
        event(log, "Meeting capture totals", session=self.st.session, meeting_s=round(m.seconds, 1), meeting_chunks=m.chunks,
              meeting_gaps=m.gaps, meeting_dropped=m.dropped, meeting_peak=round(m.peak, 2), meeting_voiced_s=round(m.voiced, 1),
              mic_s=round(mic.seconds, 1), mic_chunks=mic.chunks, mic_peak=round(mic.peak, 2), mic_voiced_s=round(mic.voiced, 1),
              app=self.st.app)
        self._set("stopped", "" if why == "stopped by you" else why)
        self._emit("audio.capture.stopped", why=why)
        self._ready.set()  # whoever waits for sound wakes up and sees it is over
        return self.status()

    def _command(self, command: dict) -> bool:
        try:
            return bool(self._send(command))
        except Exception as exc:  # noqa: BLE001
            log.warning("Meeting capture command not delivered: %s", exc)
            return False

    # ---- the sound ---------------------------------------------------------------------------------------------------

    async def chunks(self):
        """Every chunk, in arrival order, until the session stops. Never blocks the capture: it waits on a bounded queue."""
        while True:
            while self._queue:
                chunk = self._queue.popleft()
                self._queued_seconds -= chunk.seconds
                yield chunk
            if self.st.state in ("stopped", "error", "idle"):
                return
            self._ready.clear()
            await self._ready.wait()

    def _take(self, chunk: Chunk) -> None:
        if self.st.state == "paused":
            return  # nothing is kept while paused, whatever arrives late
        src = self.st.sources.setdefault(chunk.source, SourceStats())
        if src.last_seq and chunk.seq > src.last_seq + 1:
            src.gaps += chunk.seq - src.last_seq - 1
            self._emit("audio.gap", source=chunk.source, missing=chunk.seq - src.last_seq - 1)
        src.last_seq = max(src.last_seq, chunk.seq)
        src.chunks += 1
        src.seconds += chunk.seconds
        src.level = level_of(chunk.pcm)
        src.peak = max(src.peak, src.level)
        if src.level >= 0.35:
            src.voiced += chunk.seconds
        src.last = chunk.received
        self._queue.append(chunk)
        self._queued_seconds += chunk.seconds
        while self._queued_seconds > QUEUE_SECONDS and self._queue:  # the listener is behind: the oldest goes, and it is said
            old = self._queue.popleft()
            self._queued_seconds -= old.seconds
            self.st.sources[old.source].dropped += 1
        self._ready.set()

    # ---- the socket XENIO Orb writes to -----------------------------------------------------------------------------

    async def _listen(self) -> None:
        await self._close_server()
        path = self.socket_path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        old = os.umask(0o177)  # the socket is the user's alone
        try:
            self._server = await asyncio.start_unix_server(self._connected, path=str(path), limit=4 * 1024 * 1024)
        finally:
            os.umask(old)

    async def _close_server(self) -> None:
        if self._writer is not None:
            self._writer.close()
            self._writer = None
        if self._server is not None:
            self._server.close()
            self._server = None
        try:
            self.socket_path.unlink()
        except FileNotFoundError:
            pass

    async def _connected(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._writer is not None:  # the same session, reconnected: the newer connection replaces the older one
            self._writer.close()
        self._writer = writer
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict) or msg.get("session") != self.st.session:
                    continue  # another session's leftovers: never mixed in
                if msg.get("type") == "audio":
                    try:
                        pcm = base64.b64decode(msg.get("pcm") or "")
                    except ValueError:
                        continue
                    self._take(Chunk("meeting", self.st.session, int(msg.get("seq") or 0), float(msg.get("t") or 0),
                                     self._clock(), int(msg.get("rate") or RATE), pcm))
                elif msg.get("type") == "status":
                    self._helper_status(msg)
        finally:
            if self._writer is writer:
                self._writer = None
                if self.st.state in ("capturing", "starting"):
                    asyncio.ensure_future(self._reconnect())

    def _helper_status(self, msg: dict) -> None:
        state = str(msg.get("state") or "")
        if state == "capturing":
            self.st.app = str(msg.get("app") or self.st.app)
            if self.st.state in ("starting", "reconnecting"):
                self._reconnects = 0
                self._set("capturing")
        elif state == "behind":
            self.st.sources["meeting"].gaps = max(self.st.sources["meeting"].gaps, int(msg.get("dropped") or 0))
        elif state == "interrupted" and self.st.state == "capturing":
            asyncio.ensure_future(self._reconnect(str(msg.get("error") or "macOS interrupted the capture")))
        elif state == "error":
            self._set("error", str(msg.get("error") or "the capture failed"))

    async def _reconnect(self, why: str = "the connection to XENIO Orb was lost") -> None:
        if self.st.state in ("stopped", "paused", "error", "idle"):
            return
        self._set("reconnecting", why)
        while self._reconnects < RECONNECT_TRIES and self.st.state == "reconnecting":
            self._reconnects += 1
            await self._sleep(min(4.0, 0.5 * 2 ** self._reconnects))
            if self.st.state != "reconnecting":
                return
            if self._server is None:
                await self._listen()
            self._command({"type": "meetingCapture", "action": "start", "session": self.st.session,
                           "socket": str(self.socket_path), "app": self._wanted_app or ""})
            for _ in range(20):
                await self._sleep(0.1)
                if self.st.state != "reconnecting":
                    return
        if self.st.state == "reconnecting":
            self._set("error", f"the capture could not be resumed ({why})")

    # ---- the microphone ----------------------------------------------------------------------------------------------

    def _start_mic(self) -> None:
        if self._mic is not None:
            return
        loop = asyncio.get_running_loop()
        seq = {"n": self.st.sources["mic"].last_seq}

        def heard(pcm: bytes) -> None:
            seq["n"] += 1
            chunk = Chunk("mic", self.st.session, seq["n"], time.monotonic(), self._clock(), RATE, pcm)
            loop.call_soon_threadsafe(self._take, chunk)

        try:
            self._mic = self._mic_factory(heard)
        except Exception as exc:  # noqa: BLE001 - the meeting's own sound still comes; the user is told
            self._mic = None
            log.warning("Meeting microphone did not start: %s", exc)
            self._emit("audio.mic.unavailable", error=str(exc)[:160])

    def _stop_mic(self) -> None:
        mic, self._mic = self._mic, None
        if mic is not None:
            try:
                mic.close()
            except Exception:  # noqa: BLE001
                pass


class CaptureError(Exception):
    pass


def sounddevice_mic(heard):
    """The user's microphone as 100 ms chunks of 16-bit mono (the Mac's own mic when Bluetooth earbuds would drop to call
    quality: app/voice/audio.py). Returns something with ``close()``."""
    from app.voice.audio import resolve_input_device, tap_microphone

    shared = tap_microphone(heard)  # XENIO's voice already has the microphone open: hear the same stream
    if shared is not None:
        return shared
    import sounddevice as sd

    device, extra = resolve_input_device(None)

    def callback(indata, _frames, _time, _status):
        heard(bytes(indata))

    stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=RATE // 10, device=device,
                               extra_settings=extra, callback=callback)
    stream.start()
    return stream


__all__ = ["MeetingCapture", "CaptureError", "Chunk", "level_of", "sounddevice_mic", "SOCKET_NAME"]
