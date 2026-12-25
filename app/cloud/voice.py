"""XENIO's own voice on your server, so that your phone hears the XENIO you know and not the phone's own voice.

Two halves. ``python -m app.cloud.voice <model folder>`` is a process of its own (server/voice.sh sets it up): it only listens on 127.0.0.1, knows nothing of your
mail, takes one piece of text and gives back its sound. The model needs half a gigabyte, so it goes away when nothing was said for a while. ``Voice`` is what XENIO
Cloud uses: it keeps the last sounds, so a note is spoken the moment it arrives. A small server makes the voice at half the speed that it is spoken (0.53, 2026-12-23), so
while your Mac is on, the Mac makes it (app/cloud/lend.py). While it is off, Nabh is asked too, which has the same speakers: whoever is first wins, and both sound the same.
The phone's own voice is only for when there is none of them: XENIO changed its voice in the middle of an answer before (2026-12-25)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import logging
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.voice import kokoro

log = logging.getLogger("xenio.cloud")

PORT = 8771
VOICE, HINDI = "af_heart", "hf_alpha"  # the same two as on your Mac
LONGEST = 700  # characters in one piece
KEEP = 400  # sounds, some 15 kB each: what XENIO often says is there at once
IDLE = 240.0  # seconds after which the model leaves the memory
LIVE = 1.0  # as fast as it is spoken: then a talk, which is made sentence by sentence, never runs dry
MAC, MAC_WAIT = 1.6, 25.0  # how fast a Mac is at least, and how long it waits for something to say before it asks again
HEAD = 2.5  # seconds that Nabh has before this server begins too
RESTS = 600.0  # seconds without Nabh after it said no: no key, no money, the month's limit
GAP = 0.5  # the longest pause between two sentences
LOUD = 0.25  # how strong the voice is while it speaks (1 is the most there is). The model gives 0.07: hard to hear from a phone on the table


# ---- the process that speaks ----

def louder(samples):
    """As loud as music and calls are. The few peaks that would not fit are bent softly, never cut."""
    import numpy as np

    x = np.asarray(samples, dtype=np.float32)
    if len(x) < 480:
        return x
    parts = np.sqrt((x[:len(x) // 480 * 480].reshape(-1, 480) ** 2).mean(axis=1))  # 20 ms each
    speaks = parts[parts > max(0.005, parts.max() * 0.15)]  # the pauses do not count
    if not len(speaks):
        return x
    x = x * min(8.0, LOUD / float(np.sqrt((speaks ** 2).mean())))
    size, bend = np.abs(x), 0.6
    return np.where(size > bend, np.sign(x) * (bend + (1 - bend) * np.tanh((size - bend) / (1 - bend))), x)


def loud(samples, rate: int) -> str:
    """How loud it is, twenty times a second, each as one digit of 36: it travels inside the sound, and the orb on your phone moves with it (Loud.java)."""
    import numpy as np

    step = max(1, rate // 20)
    parts = [float(np.sqrt((samples[at:at + step] ** 2).mean())) for at in range(0, len(samples), step)]
    most = max([0.02, *parts])
    return "".join("0123456789abcdefghijklmnopqrstuvwxyz"[round(x / most * 35)] for x in parts)


def sound(samples, rate: int) -> tuple[bytes, str]:
    """As small as speech can be, 3 to 4 KB a second (your phone may be on mobile data): Opus on the server, AAC on a Mac; a plain WAV without either."""
    import numpy as np

    x = louder(samples)
    pcm, out = (np.clip(x, -1.0, 1.0) * 32767).astype("<i2").tobytes(), io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(pcm)
    mark = f"loud={loud(x, rate)}."
    try:
        return subprocess.run(["opusenc", "--quiet", "--speech", "--bitrate", "28", "--comment", mark, "-", "-"], input=out.getvalue(), capture_output=True, timeout=30, check=True).stdout, "audio/ogg"
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        with tempfile.TemporaryDirectory() as folder:  # afconvert only works on files
            wav, m4a = Path(folder) / "a.wav", Path(folder) / "a.m4a"
            wav.write_bytes(out.getvalue())
            subprocess.run(["/usr/bin/afconvert", "-f", "m4af", "-d", "aac", "-b", "32000", str(wav), str(m4a)], capture_output=True, timeout=30, check=True)
            return m4a.read_bytes() + (8 + len(mark)).to_bytes(4, "big") + b"free" + mark.encode(), "audio/mp4"  # a box that every player skips
    except (OSError, subprocess.SubprocessError):
        return out.getvalue(), "audio/wav"


def unpacked(data: bytes):
    """What Nabh sent (Ogg Opus) as samples and their rate."""
    import numpy as np

    with tempfile.TemporaryDirectory() as folder:
        opus, wav = Path(folder) / "a.opus", Path(folder) / "a.wav"
        opus.write_bytes(data)
        subprocess.run(["opusdec", "--quiet", "--rate", "24000", "--force-wav", str(opus), str(wav)], capture_output=True, timeout=30, check=True)
        with wave.open(str(wav), "rb") as f:
            rate, channels = f.getframerate(), f.getnchannels()
            return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")[::channels].astype(np.float32) / 32768, rate


def closer(samples, rate: int):
    """Without silence at its ends, and with the pauses that XENIO makes itself: Nabh's are twice as long."""
    import numpy as np

    x, step = np.asarray(samples, dtype=np.float32), max(1, rate // 100)
    parts = np.abs(x[:len(x) // step * step].reshape(-1, step)).max(axis=1) if len(x) >= step else np.zeros(0)
    speaks = np.nonzero(parts > max(0.004, float(parts.max(initial=0)) * 0.02))[0]
    if not len(speaks):
        return x
    keep, most = [], round(GAP * 100)
    for a, b in zip(speaks, [*speaks[1:], None]):
        keep.append((a, b if b is not None and b - a <= most else a + (most if b is not None else 12)))
    return np.concatenate([x[a * step:b * step] for a, b in keep])


def kind_of(data: bytes) -> str:
    return "audio/ogg" if data[:4] == b"OggS" else "audio/mp4" if data[4:8] == b"ftyp" else "audio/wav" if data[:4] == b"RIFF" else ""


class Speaker:
    def __init__(self, folder: Path, load=kokoro.engine, clock=time.monotonic):
        self.folder, self._load, self.clock = Path(folder), load, clock
        self._engine = None
        self._lock = threading.Lock()
        self.used = clock()
        self.speed = 0.0  # seconds of speech made in one second

    def _ready(self):
        if self._engine is None:
            self._engine = self._load(self.folder, max(1, min(4, os.cpu_count() or 1)))
        return self._engine

    def wake(self) -> None:
        """You two begin to talk: the model is in the memory by the time there is an answer."""
        with self._lock:
            self._ready()
            self.used = self.clock()

    def say(self, text: str, voice: str) -> tuple[bytes, str]:
        with self._lock:
            engine, started = self._ready(), self.clock()
            made = engine.generate(kokoro.cleaned(text), sid=kokoro.VOICES.index(voice if voice in kokoro.VOICES else VOICE), speed=1.0)
            took, self.used = max(0.001, self.clock() - started), self.clock()
        long = len(made.samples) / made.sample_rate
        if long > 1.5:
            self.speed = round(long / took if not self.speed else 0.7 * self.speed + 0.3 * long / took, 2)
        return sound(made.samples, made.sample_rate)

    def finish(self, data: bytes) -> tuple[bytes, str]:
        """A sound that Nabh made, as loud, as close together and as small as the ones made here."""
        self.used = self.clock()
        samples, rate = unpacked(data)
        return sound(closer(samples, rate), rate)

    def idle(self) -> bool:
        return self._engine is not None and self.clock() - self.used > IDLE and not self._lock.locked()


def serve(speaker: Speaker, port: int = PORT) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args):  # what is said stays out of the log
            pass

        def _answer(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._answer(200, json.dumps({"ok": True, "speed": speaker.speed}).encode())

        def do_POST(self) -> None:
            try:
                asked = json.loads(self.rfile.read(min(3_000_000, int(self.headers.get("Content-Length") or 0))))
                if asked.get("wake"):
                    speaker.wake()
                    return self._answer(200, b"{}")
                if asked.get("finish"):
                    return self._answer(200, *speaker.finish(base64.b64decode(asked["finish"])))
                self._answer(200, *speaker.say(str(asked["text"])[:LONGEST], str(asked.get("voice") or VOICE)))
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # noqa: BLE001 - the phone then uses its own voice
                log.warning("Not spoken: %s", type(exc).__name__)
                self._answer(500, b"{}")

    class Server(ThreadingHTTPServer):
        daemon_threads = True

    return Server(("127.0.0.1", port), Handler)


# ---- what XENIO Cloud does with it ----

class Voice:
    def __init__(self, folder: Path, name=lambda: VOICE, *, url: str = f"http://127.0.0.1:{PORT}", clock=time.monotonic,
                 hosted: Callable[[str, str, float], bytes | None] | None = None, may: Callable[[], bool] = lambda: True):
        """``hosted(text, voice, seconds)``: the sound from Nabh, None when it did not come this time. It raises PermissionError when it is no use to ask again soon.
        ``may()``: there is a key for it."""
        self.folder, self.name, self.url, self.clock = Path(folder) / "voice", name, url, clock
        self._hosted, self._may, self._rests = hosted, may, -1e9
        self._lock = threading.Lock()
        self._making: dict[str, threading.Event] = {}
        self._asked, self._speed = -1e9, None  # None: there is none
        self._work = threading.Condition()
        self._jobs: list[dict] = []  # for your Mac
        self._waits, self._mac_seen = 0, -1e9

    def _look(self) -> float | None:
        if self.clock() - self._asked > (60 if self._speed is not None else 20):
            self._asked = self.clock()
            try:
                with urllib.request.urlopen(self.url + "/", timeout=2) as r:
                    self._speed = float(json.load(r).get("speed") or 0) or self._speed or 0.0
            except (OSError, ValueError):
                self._speed = None
        return self._speed

    @property
    def mac(self) -> bool:
        """Your Mac makes the voice now: it waits for something to say, or has just been given something."""
        return self._waits > 0 or self.clock() - self._mac_seen < 12

    @property
    def nabh(self) -> bool:
        return self._hosted is not None and self.clock() > self._rests and self._may()

    @property
    def on(self) -> bool:
        return self.mac or self.nabh or self._look() is not None

    @property
    def live(self) -> bool:
        """Fast enough for a talk."""
        return self.mac or self.nabh or (self._look() or 0) >= LIVE

    def state(self) -> dict:
        speed = self._look()
        return {"on": speed is not None, "speed": speed or 0, "live": self.nabh or (speed or 0) >= LIVE, "helps": True}  # helps: your Mac may make sounds for it

    def wake(self) -> None:
        """You begin to talk: without your Mac, the model here has to be in the memory soon."""
        def go() -> None:
            if self.mac or self._look() is None:
                return
            try:
                urllib.request.urlopen(urllib.request.Request(self.url + "/", b'{"wake": true}', {"Content-Type": "application/json"}), timeout=40).close()
            except (OSError, urllib.error.URLError):
                pass

        threading.Thread(target=go, name="xenio-voice", daemon=True).start()

    # ---- your Mac makes them ----

    def lend(self, done: list, wait: float = MAC_WAIT) -> dict:
        """From your Mac, again and again: what it made, and back comes the next thing to say, as soon as there is one."""
        with self._work:
            for d in done:
                job = next((j for j in self._jobs if isinstance(d, dict) and j["id"] == d.get("id")), None)
                if job is not None:
                    try:
                        job["sound"] = base64.b64decode(str(d.get("sound") or ""), validate=True)
                    except (binascii.Error, ValueError):
                        job["sound"] = b""
                    job["over"].set()
            self._waits += 1
            try:
                self._work.wait_for(lambda: any(not j["given"] for j in self._jobs), max(0.0, min(wait, MAC_WAIT)))
            finally:
                self._waits -= 1
            self._mac_seen = self.clock()
            job = next((j for j in self._jobs if not j["given"]), None)
            if job is None:
                return {"say": None}
            job["given"] = True
            return {"say": {k: job[k] for k in ("id", "text", "voice")}}

    def _by_mac(self, text: str, name: str, wait: float) -> bytes | None:
        """None when it does not come in time: a Mac that was closed a moment ago looks as if it were there."""
        if not self.mac:
            return None
        job = {"id": secrets.token_hex(8), "text": text, "voice": name, "given": False, "sound": b"", "over": threading.Event()}
        with self._work:
            self._jobs.append(job)
            self._work.notify_all()
        came = job["over"].wait(min(wait, 3.0 + len(text) * 0.05))
        with self._work:
            self._jobs.remove(job)
            if not came:
                self._mac_seen = -1e9
        return job["sound"] if kind_of(job["sound"]) else None

    def get(self, text: str, wait: float = 40.0) -> tuple[bytes, str] | None:
        """The sound of ``text`` and what kind it is. None when the phone should read it with its own voice: letters that XENIO has no voice for, or nothing here that speaks."""
        text = " ".join(str(text or "").split())
        if not text or len(text) > LONGEST or not kokoro.cleaned(text):
            return None
        name = self.name()
        if not kokoro.can_speak(text):
            if not self.nabh or not hindi(text):
                return None
            name = HINDI  # only Nabh can say it, as for your Mac
        file = self.folder / hashlib.sha256(f"2\n{name}\n{text}".encode()).hexdigest()[:40]
        with self._lock:
            making = self._making.get(file.name)
            mine = making is None
            if making is None:
                making = self._making[file.name] = threading.Event()
        if not mine:  # it is being made for the note that is on its way
            making.wait(wait)
            return self._kept(file)
        try:
            return self._kept(file) or (self._make(file, text, name, wait) if self.on else None)
        finally:
            with self._lock:
                self._making.pop(file.name, None)
            making.set()

    def _kept(self, file: Path) -> tuple[bytes, str] | None:
        try:
            data = file.read_bytes()
            os.utime(file)
        except OSError:
            return None
        return data, kind_of(data) or "audio/wav"

    def _make(self, file: Path, text: str, name: str, wait: float) -> tuple[bytes, str] | None:
        until = self.clock() + wait
        data = (self._by_mac(text, name, wait) if name != HINDI else None) or self._first(text, name, until - self.clock())
        if data is None:
            return None
        try:
            self.folder.mkdir(mode=0o700, exist_ok=True)
            new = file.with_suffix(".new")
            new.write_bytes(data)
            new.replace(file)
            for old in sorted((f for f in self.folder.iterdir() if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)[KEEP:]:
                old.unlink(missing_ok=True)
        except OSError:
            log.info("A sound could not be kept")
        return data, kind_of(data) or "audio/wav"

    def _first(self, text: str, name: str, wait: float) -> bytes | None:
        """From Nabh or from this server, whichever has it first: Nabh is mostly quicker, and sometimes takes a minute."""
        mine = name != HINDI and self._look() is not None
        if not self.nabh:
            return self._by_server(text, name, wait) if mine else None
        came: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        until, asked = self.clock() + wait, 1
        threading.Thread(target=lambda: came.put(self._by_nabh(text, name, wait)), name="xenio-voice", daemon=True).start()
        try:
            made = came.get(timeout=min(HEAD, wait) if mine else wait)
        except queue.Empty:
            made = None
        else:
            asked -= 1
        if made or not mine:
            return made
        threading.Thread(target=lambda: came.put(self._by_server(text, name, max(1.0, until - self.clock()))), name="xenio-voice", daemon=True).start()
        asked += 1
        while asked and not made:
            try:
                made, asked = came.get(timeout=max(0.05, until - self.clock())), asked - 1
            except queue.Empty:
                break
        return made

    def _by_nabh(self, text: str, name: str, wait: float) -> bytes | None:
        try:
            made = self._hosted(kokoro.cleaned(text), name, max(2.0, wait)) if self._hosted else None
        except PermissionError as exc:
            log.info("No voice from Nabh for a while: %s", exc)
            self._rests = self.clock() + RESTS
            return None
        except Exception as exc:  # noqa: BLE001 - this server makes it then
            log.info("The voice from Nabh: %s", type(exc).__name__)
            return None
        if not made:
            return None
        ask = urllib.request.Request(self.url + "/", json.dumps({"finish": base64.b64encode(made).decode()}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(ask, timeout=15) as r:
                return r.read()
        except (OSError, urllib.error.URLError):
            return made  # quieter than it should be, but XENIO's voice

    def _by_server(self, text: str, name: str, wait: float) -> bytes | None:
        if self._look() is None:
            return None
        ask = urllib.request.Request(self.url + "/", json.dumps({"text": text, "voice": name}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(ask, timeout=max(1.0, wait)) as r:
                return r.read()
        except (OSError, urllib.error.URLError) as exc:
            log.info("XENIO's voice: %s", type(exc).__name__)
            return None

    def ahead(self, parts: list[str], wait: float) -> None:
        """Makes these sounds now, before the phone asks for them. Comes back as soon as so much is there that the rest is made while the phone speaks, or after ``wait`` seconds."""
        enough, long = threading.Event(), [len(p) for p in parts]
        many = not self.mac and self.nabh  # Nabh makes two at a time
        fast = 0.9 * (MAC if self.mac else 1.3 if many else self._speed or 0.4)
        # so many first: then each later one is made before the ones ahead of it have been read
        need = next((n for n in range(1, len(parts)) if all(sum(long[n:k]) <= fast * sum(long[:k - 1]) for k in range(n + 1, len(parts) + 1))), len(parts))

        def make() -> None:
            with ThreadPoolExecutor(2 if many else 1, "xenio-ahead") as pool:
                for n, _ in enumerate(pool.map(lambda part: self.get(part, 90), parts), 1):
                    if n >= need:
                        enough.set()
            enough.set()

        threading.Thread(target=make, name="xenio-voice", daemon=True).start()
        if wait > 0:
            enough.wait(wait)


def hindi(text: str) -> bool:
    return sum("\u0900" <= c <= "\u097f" for c in text) > len(text) / 4


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    folder = Path(sys.argv[1])
    if not kokoro.available(folder):
        log.error("The voice is not here")
        return 1
    speaker = Speaker(folder)
    try:
        speaker.speed = float((Path(sys.argv[2]) if len(sys.argv) > 2 else folder / "speed").read_text())
    except (OSError, ValueError):
        pass
    server = serve(speaker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while not speaker.idle():
        time.sleep(5)
    if len(sys.argv) > 2 and speaker.speed:
        Path(sys.argv[2]).write_text(str(speaker.speed))
    return 0  # systemd starts it again, without the model in the memory


if __name__ == "__main__":
    raise SystemExit(main())
