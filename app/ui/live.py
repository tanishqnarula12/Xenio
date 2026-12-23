"""The Mac's screen as live video, for a phone you allowed (app/ui/remote.py).

macOS itself makes the video: a small helper (native/live) takes the screen from ScreenCaptureKit and compresses it with the
Mac's own video chip, up to 30 pictures a second at about 50 KB/s for ordinary use, and sends nothing at all while the screen
stands still. Nothing is written to disk, and macOS shows its own screen-sharing mark while it runs.

What goes to the phone is a run of records: ``[1 byte kind][4 bytes length][data]``. Kinds: 0 settings (JSON), 1 a whole
picture, 2 a change to the one before, 3 nothing new (still here). When the way to the phone is too slow for all of it, the
old pictures are thrown away and a whole new one is asked for, smaller: late video is worse than less video.
"""

from __future__ import annotations

import collections
import logging
import shutil
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from app.logging_setup import event

log = logging.getLogger("xenio.live")

SOURCE = Path(__file__).resolve().parents[2] / "native" / "live" / "main.swift"
MAX_EDGE, FPS = 1920, 30
STILL_HERE = struct.pack(">BI", 3, 0)
MAX_RECORD = 16 * 1024 * 1024
WAITING_BYTES = 600_000  # more than this not yet taken by the phone: it is behind
BITS = (500_000, 4_000_000, 7_000_000)  # least, at first, most
_build_lock = threading.Lock()


class LiveError(Exception):
    pass


def build(data_dir: Path, run=subprocess.run) -> Path:
    """Compile the helper when it is missing or older than its source (about 2 s, once)."""
    out = Path(data_dir) / "live" / "xenio-live"
    if sys.platform != "darwin" or not SOURCE.exists():
        raise LiveError("Live video needs macOS.")
    with _build_lock:
        if out.exists() and out.stat().st_mtime >= SOURCE.stat().st_mtime:
            return out
        swiftc = shutil.which("swiftc") or "/usr/bin/swiftc"
        out.parent.mkdir(parents=True, exist_ok=True)
        new = out.with_suffix(".new")
        try:
            run([swiftc, "-O", "-swift-version", "5", str(SOURCE), "-o", str(new)], check=True, capture_output=True, timeout=240)
        except (OSError, subprocess.SubprocessError) as exc:
            raise LiveError("Live video could not be prepared on your Mac (it needs Apple's command line tools).") from exc
        new.replace(out)
        event(log, "Live video helper built")
        return out


class Live:
    """One phone watching. ``records()`` gives what to send; closing it ends the helper."""

    def __init__(self, binary: Path, popen=subprocess.Popen, clock=time.monotonic):
        self._clock = clock
        self._proc = popen([str(binary), str(MAX_EDGE), str(FPS)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._ready = threading.Condition()
        self._queue: collections.deque[bytes] = collections.deque()
        self._waiting = 0
        self._ended = False
        self._need_whole = False
        self._bits = BITS[1]
        self._behind_at = self._raised_at = clock()
        self.why = ""
        threading.Thread(target=self._read, name="xenio-live", daemon=True).start()

    def _order(self, line: str) -> None:
        try:
            self._proc.stdin.write(line.encode() + b"\n")
            self._proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def _exactly(self, n: int) -> bytes | None:
        parts, left = [], n
        while left:
            got = self._proc.stdout.read(left)
            if not got:
                return None
            parts.append(got)
            left -= len(got)
        return b"".join(parts)

    def _read(self) -> None:
        try:
            while (head := self._exactly(5)) is not None:
                kind, size = struct.unpack(">BI", head)
                if size > MAX_RECORD or (data := self._exactly(size)) is None:
                    break
                self._add(kind, head + data)
        except (OSError, ValueError):
            pass
        with self._ready:
            self._ended = True
            self._ready.notify_all()

    def _add(self, kind: int, record: bytes) -> None:
        behind = False
        with self._ready:
            if self._need_whole and kind == 2:
                return  # a change to a picture that was thrown away
            if kind == 1:
                self._need_whole = False
            if kind == 2 and self._waiting + len(record) > WAITING_BYTES:
                self._queue = collections.deque(r for r in self._queue if r[0] == 0)
                self._waiting = sum(map(len, self._queue))
                self._need_whole = behind = True
            else:
                self._queue.append(record)
                self._waiting += len(record)
                self._ready.notify()
        if behind:
            self.slower()

    def slower(self) -> None:
        """The phone is behind: a new whole picture, and less from now on."""
        self._bits = max(BITS[0], self._bits // 2)
        self._behind_at = self._clock()
        self._order(f"bits {self._bits}")
        self._order("key")

    def _faster(self) -> None:
        now = self._clock()
        if self._bits < BITS[2] and now - self._behind_at > 8 and now - self._raised_at > 4:
            self._raised_at = now
            self._bits = min(BITS[2], int(self._bits * 1.4))
            self._order(f"bits {self._bits}")

    def records(self, still: Callable[[], bool], every: float = 2.0) -> Iterator[bytes]:
        checked = self._clock()
        while True:
            with self._ready:
                if not self._queue and not self._ended:
                    self._ready.wait(every)
                got = b"".join(self._queue)
                self._queue.clear()
                self._waiting = 0
                ended = self._ended
            if not got and ended:
                return
            if self._clock() - checked >= every or not got:
                checked = self._clock()
                if not still():
                    return
            yield got or STILL_HERE
            self._faster()

    def close(self) -> str:
        """Ends the helper. Returns what it said, when it ended by itself."""
        try:
            self._proc.stdin.close()  # the helper ends when its input does
        except OSError:
            pass
        try:
            self._proc.wait(2)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait(2)
        try:
            self.why = (self._proc.stderr.read() or b"").decode("utf-8", "replace").strip()[:300]
        except (OSError, ValueError):
            pass
        return self.why
