"""What this Mac is playing out loud. A video on the speakers reaches the microphone and reads like a person talking (2026-12-27: after an answer XENIO took
one line of a video after another as the user's replies). macOS knows which apps play sound; asking needs no permission and records nothing.

``playing()``  the app whose sound comes out of the speakers now, or "". Headphones, a muted Mac and XENIO's own voice do not count.
``duck()``     turns the Mac's sound down while XENIO listens to the user, ``restore()`` puts it back, unless the user moved it meanwhile.
What it was is written down first: a XENIO that is killed while it listens puts it back the next time it starts, and a low volume is never lowered again.

Only on a Mac; elsewhere nothing is ever playing, and the loudness of the room decides alone (VoiceAssistant.room_is_loud)."""

from __future__ import annotations

import atexit
import ctypes
import json
import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.logging_setup import event

log = logging.getLogger("xenio.voice.mac_sound")

SYSTEM = 1               # kAudioObjectSystemObject
DUCK_TO = 0.3            # of the volume it had
QUIET = 0.12             # already as low as that: left alone
OWN = ("XenioOrb",)      # XENIO's window: its own sounds
HEADPHONES = ("hdpn",)   # the built-in output's source when something is plugged in
WIRELESS = ("blue", "blea")


def _code(name: str) -> int:
    return int.from_bytes(name.encode("ascii"), "big")


def _name(code: int | None) -> str:
    return (code or 0).to_bytes(4, "big").decode("latin-1")


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


class CoreAudio:
    """The few questions asked of macOS, each answered with None when it cannot say."""

    def __init__(self) -> None:
        self._ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        self._system = ctypes.CDLL("/usr/lib/libSystem.dylib")
        self._proc = ctypes.CDLL("/usr/lib/libproc.dylib")

    def _read(self, thing: int, selector: str, kind=ctypes.c_uint32, scope: str = "glob") -> list:
        address, size = _Address(_code(selector), _code(scope), 0), ctypes.c_uint32()
        if self._ca.AudioObjectGetPropertyDataSize(thing, ctypes.byref(address), 0, None, ctypes.byref(size)) or not size.value:
            return []
        found = (kind * (size.value // ctypes.sizeof(kind)))()
        if self._ca.AudioObjectGetPropertyData(thing, ctypes.byref(address), 0, None, ctypes.byref(size), found):
            return []
        return list(found)[:size.value // ctypes.sizeof(kind)]

    def _one(self, *args, **kwargs):
        found = self._read(*args, **kwargs)
        return found[0] if found else None

    def players(self) -> list[int]:
        """The processes that play sound now (macOS 14.2 and later)."""
        pids = [self._one(p, "ppid", ctypes.c_int32) for p in self._read(SYSTEM, "prs#") if self._one(p, "piro")]
        return [p for p in pids if p]

    def app_of(self, pid: int) -> str:
        """The app behind a process: a web page plays through a helper of Safari's."""
        try:
            ask = self._system.responsibility_get_pid_responsible_for_pid
            ask.argtypes, ask.restype = [ctypes.c_int], ctypes.c_int
            owner = ask(pid)
        except AttributeError:
            owner = pid
        path = ctypes.create_string_buffer(4096)
        self._proc.proc_pidpath(owner if owner > 0 else pid, path, 4096)
        return path.value.decode("utf-8", "replace").rsplit("/", 1)[-1] or "an app"

    def output(self) -> dict:
        """Where sound goes: {"id", "way", "source", "mic", "muted", "volume"}."""
        device = self._one(SYSTEM, "dOut")
        if not device:
            return {}
        return {"id": device, "way": _name(self._one(device, "tran")), "source": _name(self._one(device, "ssrc", scope="outp")),
                "mic": bool(self._read(device, "stm#", scope="inpt")), "muted": bool(self._one(device, "mute", scope="outp")),
                "volume": self._one(device, "vmvc", ctypes.c_float, scope="outp")}

    def set_volume(self, device: int, volume: float) -> bool:
        address, value = _Address(_code("vmvc"), _code("outp"), 0), ctypes.c_float(volume)
        return self._ca.AudioObjectSetPropertyData(device, ctypes.byref(address), 0, None, ctypes.sizeof(value), ctypes.byref(value)) == 0


class MacSound:
    def __init__(self, core=None, folder: Path | None = None):
        if core is None and sys.platform == "darwin":
            try:
                core = CoreAudio()
            except (OSError, AttributeError):  # an older macOS
                log.warning("This Mac cannot say which apps play sound", exc_info=True)
        self._core = core
        self._lock = threading.Lock()
        self._ducked: tuple[int, float, float] | None = None  # device, the volume it had, the one it was given
        self._hand: ThreadPoolExecutor | None = None  # one thread, so down and up again happen in that order
        self._note = Path(folder) / "sound_was.json" if folder else None  # the volume to go back to, for a XENIO that ended in between
        if self._core is not None and self._note is not None and self._note.exists():
            self.recover()

    def playing(self) -> str:
        """The app heard from the speakers now ("Safari"), or ""."""
        if self._core is None:
            return ""
        try:
            pids = [p for p in self._core.players() if p != os.getpid()]
            if not pids or not self._heard(self._core.output()):
                return ""
            return next((name for name in map(self._core.app_of, pids) if name not in OWN), "")
        except Exception:  # noqa: BLE001 - not knowing must not cost the user a word
            log.warning("Could not ask what this Mac plays", exc_info=True)
            return ""

    @staticmethod
    def _heard(out: dict) -> bool:
        """Whether this output reaches the microphone: not from headphones, nor when it is silent."""
        if not out or out["muted"] or out["source"] in HEADPHONES or (out["way"] in WIRELESS and out["mic"]):
            return False
        return out["volume"] is None or out["volume"] > 0.02

    def recover(self) -> None:
        """The last XENIO ended with the sound turned down: up again, if it is still where it was left."""
        try:
            device, was, low = json.loads(self._note.read_text(encoding="utf-8"))
            self._ducked = (int(device), float(was), float(low))
        except (OSError, ValueError, TypeError):
            self._forget()
            return
        self.restore()

    def _forget(self) -> None:
        if self._note is not None:
            self._note.unlink(missing_ok=True)

    def _down(self) -> None:
        with self._lock:
            if self._ducked is not None or not (app := self.playing()):
                return
            out = self._core.output()
            was = out.get("volume")
            if was is None or was <= QUIET:  # a screen or an amplifier with a knob of its own; or quiet as it is
                return
            low = round(max(QUIET, was * DUCK_TO), 3)
            if self._note is not None:
                self._note.write_text(json.dumps([out["id"], was, low]), encoding="utf-8")
            if self._core.set_volume(out["id"], low):
                self._ducked = (out["id"], was, low)
                event(log, "The Mac's sound is turned down while listening", app=app)

    def _up(self) -> None:
        with self._lock:
            ducked, self._ducked = self._ducked, None
            if ducked is None:
                return
            device, was, low = ducked
            now = self._core.output()
            moved = now.get("id") == device and now.get("volume") is not None and abs(now["volume"] - low) > 0.03
            if not moved:  # moved by the user while XENIO listened: theirs counts
                self._core.set_volume(device, was)
            self._forget()

    def _later(self, work) -> None:
        def safely() -> None:
            try:
                work()
            except Exception:  # noqa: BLE001
                log.warning("The Mac's volume could not be changed", exc_info=True)

        if self._core is None:
            return
        if self._hand is None:
            self._hand = ThreadPoolExecutor(1, thread_name_prefix="xenio-mac-sound")
            atexit.register(self._at_the_end)
        self._hand.submit(safely)

    def duck(self) -> None:
        self._later(self._down)

    def restore(self) -> None:
        self._later(self._up)

    def _at_the_end(self) -> None:
        if self._ducked is not None:
            self._up()

    def close(self) -> None:
        """XENIO ends: whatever it turned down is up again before it is gone."""
        if self._core is None:
            return
        self.restore()
        if self._hand is not None:
            self._hand.shutdown(wait=True)
            self._hand = None
            atexit.unregister(self._at_the_end)
