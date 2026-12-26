"""How loud the speakers are, on Windows (its own Core Audio, asked through ctypes) and on Linux (PipeWire's wpctl or PulseAudio's pactl). The Mac has its own way
in app/media.py. What is given back was read again afterwards."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys


class VolumeError(Exception):
    pass


def change(what: str, step: int = 10) -> dict:
    """up | down | mute | unmute | "0".."100"."""
    if what not in ("up", "down", "mute", "unmute") and not what.isdigit():
        raise VolumeError(f"unknown volume change {what!r}")
    level, muted = (_windows if sys.platform == "win32" else _linux)(what, step)
    return {"volume": level, "muted": muted, "verified": True}


def _target(what: str, step: int, now: int) -> int | None:
    return max(0, min(100, int(what) if what.isdigit() else now + step if what == "up" else now - step)) if what not in ("mute", "unmute") else None


# ---- Linux -----------------------------------------------------------------------------------------------------------------


def _linux(what: str, step: int, run=subprocess.run) -> tuple[int, bool]:
    def ask(*args: str) -> str:
        try:
            done = run(args, capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise VolumeError(f"the volume could not be changed ({type(exc).__name__})") from None
        if done.returncode != 0:
            raise VolumeError(f"the volume could not be changed ({(done.stderr or done.stdout).strip()[:120] or args[0]})")
        return done.stdout

    if shutil.which("wpctl"):
        def read() -> tuple[int, bool]:
            said = ask("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
            found = re.search(r"([\d.]+)", said)
            if not found:
                raise VolumeError("the speakers did not say how loud they are")
            return round(float(found[1]) * 100), "MUTED" in said

        put = lambda n: ask("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{n}%")  # noqa: E731
        quiet = lambda on: ask("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if on else "0")  # noqa: E731
    elif shutil.which("pactl"):
        def read() -> tuple[int, bool]:
            found = re.search(r"(\d+)%", ask("pactl", "get-sink-volume", "@DEFAULT_SINK@"))
            if not found:
                raise VolumeError("the speakers did not say how loud they are")
            return int(found[1]), "yes" in ask("env", "LC_ALL=C", "pactl", "get-sink-mute", "@DEFAULT_SINK@")

        put = lambda n: ask("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{n}%")  # noqa: E731
        quiet = lambda on: ask("pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if on else "0")  # noqa: E731
    else:
        raise VolumeError("neither wpctl nor pactl is installed, so XENIO cannot change the volume")
    if what in ("mute", "unmute"):
        quiet(what == "mute")
    else:
        put(_target(what, step, read()[0]))
        if what != "down":
            quiet(False)
    return read()


# ---- Windows ---------------------------------------------------------------------------------------------------------------


def _windows(what: str, step: int) -> tuple[int, bool]:
    import ctypes
    import uuid

    P, HR = ctypes.c_void_p, ctypes.c_long

    def guid(text: str):
        return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def call(it, index: int, *args, kinds=()):
        table = ctypes.cast(ctypes.cast(it, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        code = ctypes.WINFUNCTYPE(HR, P, *kinds)(table[index])(it, *args)  # type: ignore[attr-defined]
        if code < 0:
            raise VolumeError(f"Windows did not let XENIO change the volume (0x{code & 0xFFFFFFFF:08x})")

    ole = ctypes.WinDLL("ole32")  # type: ignore[attr-defined]
    started = ole.CoInitializeEx(None, 0)
    made: list = []
    try:
        lister, device, ends = P(), P(), P()
        ole.CoCreateInstance.argtypes = [P, P, ctypes.c_ulong, P, P]
        if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23, guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(lister)) < 0:
            raise VolumeError("Windows did not say which speakers there are")
        made.append(lister)
        call(lister, 4, 0, 1, ctypes.byref(device), kinds=(ctypes.c_int, ctypes.c_int, P))  # GetDefaultAudioEndpoint(eRender, eMultimedia)
        made.append(device)
        call(device, 3, guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 23, None, ctypes.byref(ends), kinds=(P, ctypes.c_ulong, P, P))  # Activate(IAudioEndpointVolume)
        made.append(ends)

        def read() -> tuple[int, bool]:
            level, quiet = ctypes.c_float(), ctypes.c_int()
            call(ends, 9, ctypes.byref(level), kinds=(P,))  # GetMasterVolumeLevelScalar
            call(ends, 15, ctypes.byref(quiet), kinds=(P,))  # GetMute
            return round(level.value * 100), bool(quiet.value)

        wanted = _target(what, step, read()[0])
        if wanted is not None:
            call(ends, 7, ctypes.c_float(wanted / 100), None, kinds=(ctypes.c_float, P))  # SetMasterVolumeLevelScalar
        if what != "down":
            call(ends, 14, int(what == "mute"), None, kinds=(ctypes.c_int, P))  # SetMute
        return read()
    finally:
        for it in reversed(made):
            if it:
                table = ctypes.cast(ctypes.cast(it, ctypes.POINTER(P))[0], ctypes.POINTER(P))
                ctypes.WINFUNCTYPE(ctypes.c_ulong, P)(table[2])(it)  # type: ignore[attr-defined] - Release
        if started >= 0:
            ole.CoUninitialize()
