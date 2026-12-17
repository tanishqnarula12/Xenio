"""XENIO's live ears for hands mode: Apple's on-device speech recognizer (native/hear, a tiny Swift helper) fed the
microphone frames XENIO already has, answering with the words while the user is still speaking.

Why (measured 2026-12-17): the cloud Whisper transcript arrived 1-6 s after the user stopped, before anything could
start. On-device recognition gives the words as they are said (the screen agent plans from them at once) and the final
text the moment the user stops. When the helper is missing, not allowed or returns nothing, the cloud path is used.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.logging_setup import event

log = logging.getLogger("xenio.voice.hear")

SOURCE = Path(__file__).resolve().parents[2] / "native" / "hear"


def binary_path(data_dir: Path) -> Path:
    return Path(data_dir) / "hear" / "xenio-hear"


def build(data_dir: Path) -> Path | None:
    """Compile the helper when it is missing or older than its source (about 10 s, once). None when it cannot be."""
    out = binary_path(data_dir)
    src, plist = SOURCE / "main.swift", SOURCE / "Info.plist"
    if sys.platform != "darwin" or not src.exists():
        return None
    if out.exists() and out.stat().st_mtime >= max(src.stat().st_mtime, plist.stat().st_mtime):
        return out
    swiftc = shutil.which("swiftc") or "/usr/bin/swiftc"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".new")
    started = time.monotonic()
    try:
        subprocess.run([swiftc, "-O", str(src), "-o", str(tmp), "-Xlinker", "-sectcreate", "-Xlinker", "__TEXT",
                        "-Xlinker", "__info_plist", "-Xlinker", str(plist)], check=True, capture_output=True, timeout=240)
    except (OSError, subprocess.SubprocessError) as exc:
        event(log, "Live hearing could not be built", logging.WARNING, error=str(exc)[:200])
        return None
    tmp.replace(out)
    event(log, "Live hearing built", ms=int((time.monotonic() - started) * 1000))
    return out


class LiveHear:
    """One helper process, kept running; one utterance at a time (begin, feed..., end)."""

    def __init__(self, data_dir: Path, locale: str = "en-IN", on_partial: Callable[[str], None] | None = None):
        self.data_dir = Path(data_dir)
        self.locale = locale
        self.on_partial = on_partial or (lambda text: None)
        self.proc: asyncio.subprocess.Process | None = None
        self.ready = False
        self.failed = ""
        self._reader: asyncio.Task | None = None
        self._id = 0
        self._active: str | None = None
        self._finals: dict[str, asyncio.Future] = {}
        self.partial = ""
        self.partial_at = 0.0
        self._starting = False

    # ---- process ------------------------------------------------------------------------------------------------------

    def prepare(self) -> None:
        """Build (in a thread) and start the helper; safe to call again."""
        if self.ready or self._starting or self.failed:
            return
        self._starting = True
        loop = asyncio.get_running_loop()

        def work():
            path = build(self.data_dir)
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._start(path)))

        threading.Thread(target=work, daemon=True, name="xenio-hear-build").start()

    async def _start(self, path: Path | None) -> None:
        try:
            if path is None:
                self.failed = "the live-hearing helper could not be built"
                return
            self.proc = await asyncio.create_subprocess_exec(str(path), self.locale, stdin=asyncio.subprocess.PIPE,
                                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            self._reader = asyncio.ensure_future(self._read())
        finally:
            self._starting = False

    async def _read(self) -> None:
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            kind = msg.get("type")
            if kind == "ready":
                self.ready = True
                event(log, "Live hearing ready", on_device=bool(msg.get("onDevice")), locale=msg.get("locale"))
            elif kind == "error":
                self.failed = str(msg.get("error") or "failed")[:160]
                event(log, "Live hearing unavailable", logging.WARNING, error=self.failed)
            elif kind == "partial" and msg.get("id") == self._active:
                self.partial, self.partial_at = str(msg.get("text") or ""), time.monotonic()
                try:
                    self.on_partial(self.partial)
                except Exception:  # noqa: BLE001
                    log.debug("partial handler failed", exc_info=True)
            elif kind == "final":
                fut = self._finals.pop(str(msg.get("id")), None)
                if fut is not None and not fut.done():
                    fut.set_result(str(msg.get("text") or ""))
        self.ready = False
        if not self.failed:
            self.failed = "the live-hearing helper stopped"

    def _send(self, line: str) -> bool:
        proc = self.proc
        if proc is None or proc.stdin is None or proc.returncode is not None:
            return False
        try:
            proc.stdin.write((line + "\n").encode("ascii"))
            return True
        except (BrokenPipeError, ConnectionResetError, RuntimeError):
            self.ready = False
            return False

    # ---- one utterance ------------------------------------------------------------------------------------------------

    @property
    def hearing(self) -> bool:
        return self._active is not None

    def begin(self) -> bool:
        if not self.ready:
            return False
        if self._active is not None:
            self._send("C")
        self._id += 1
        self._active = str(self._id)
        self.partial, self.partial_at = "", 0.0
        self._finals[self._active] = asyncio.get_running_loop().create_future()
        return self._send(f"S {self._active}")

    def feed(self, frame: np.ndarray) -> None:
        if self._active is None:
            return
        pcm = np.asarray(frame, dtype=np.int16).reshape(-1).tobytes()
        self._send("A " + base64.b64encode(pcm).decode("ascii"))

    async def end(self, timeout: float = 0.9) -> str:
        """The final words of this utterance (the last partial if the final is late; "" when nothing was heard)."""
        uid, self._active = self._active, None
        if uid is None:
            return ""
        fut = self._finals.get(uid)
        self._send("E")
        if fut is None:
            return self.partial
        try:
            text = await asyncio.wait_for(asyncio.shield(fut), timeout)
        except asyncio.TimeoutError:
            text = ""
        self._finals.pop(uid, None)
        return text or self.partial

    def cancel(self) -> None:
        if self._active is not None:
            self._finals.pop(self._active, None)
            self._active = None
            self._send("C")

    async def aclose(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            self.proc.kill()
