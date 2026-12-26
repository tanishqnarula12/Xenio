"""XENIO's hands on Linux: windows, mouse, keyboard and the picture of the screen, through the X server's own libraries (libX11 and libXtst, which every desktop
has). Standard library only, because it runs inside Hermes' Python.

It speaks to the window manager the way a task bar does (EWMH), so it works on GNOME, KDE, Xfce, Cinnamon, MATE and most others. A desktop that runs on Wayland
shows a program only its own windows, on purpose, and there is no way around that: there XENIO opens apps and web pages, plays music and takes a picture of the
screen when the desktop has a tool for it, and says plainly why it cannot press things (``why_not``)."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from array import array
from pathlib import Path

from app.desktop.common import WindowError, WindowInfo, rank_windows
from app.desktop.common import wait_until as _wait
from app.desktop.input import Bounds, InputError

WAYLAND = ("this desktop runs on Wayland, which lets no program move or press things in other programs' windows. Log out, choose the \"Xorg\" or \"X11\" session "
           "with the gear on the login screen, and XENIO's hands work")
_WM_STATE_ADD, _WM_STATE_REMOVE = 1, 0
_XK = {0x08: 0xFF08, 0x09: 0xFF09, 0x0D: 0xFF0D, 0x10: 0xFFE1, 0x11: 0xFFE3, 0x12: 0xFFE9, 0x13: 0xFF13, 0x14: 0xFFE5, 0x1B: 0xFF1B, 0x20: 0x20, 0x21: 0xFF55, 0x22: 0xFF56,
       0x23: 0xFF57, 0x24: 0xFF50, 0x25: 0xFF51, 0x26: 0xFF52, 0x27: 0xFF53, 0x28: 0xFF54, 0x2C: 0xFF61, 0x2D: 0xFF63, 0x2E: 0xFFFF, 0x5B: 0xFFEB, 0x5D: 0xFF67, 0x90: 0xFF7F,
       0x91: 0xFF14, 0xAD: 0x1008FF12, 0xAE: 0x1008FF11, 0xAF: 0x1008FF13, 0xB0: 0x1008FF17, 0xB1: 0x1008FF16, 0xB2: 0x1008FF15, 0xB3: 0x1008FF14,
       0xBA: 0x3B, 0xBB: 0x3D, 0xBC: 0x2C, 0xBD: 0x2D, 0xBE: 0x2E, 0xBF: 0x2F, 0xC0: 0x60, 0xDB: 0x5B, 0xDC: 0x5C, 0xDD: 0x5D, 0xDE: 0x27,
       **{0x6F + i: 0xFFBD + i for i in range(1, 25)}, **{c: c for c in range(0x30, 0x3A)}, **{c: c + 0x20 for c in range(0x41, 0x5B)}}
_SHELLS = {"gnome-shell", "plasmashell", "xfce4-panel", "mate-panel", "cinnamon", "budgie-panel", "lxqt-panel", "polybar", "waybar", "xfdesktop", "nemo-desktop", "conky"}


# ---- the X server --------------------------------------------------------------------------------------------------------

_L, _P, _I, _U = ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint


class _ClientMessage(ctypes.Structure):
    _fields_ = [("type", _I), ("serial", _L), ("send_event", _I), ("display", _P), ("window", _L), ("message_type", _L), ("format", _I), ("data", ctypes.c_long * 5)]


class _Event(ctypes.Union):
    _fields_ = [("client", _ClientMessage), ("pad", ctypes.c_long * 24)]


class _Image(ctypes.Structure):
    _fields_ = [("width", _I), ("height", _I), ("xoffset", _I), ("format", _I), ("data", _P), ("byte_order", _I), ("bitmap_unit", _I), ("bitmap_bit_order", _I),
                ("bitmap_pad", _I), ("depth", _I), ("bytes_per_line", _I), ("bits_per_pixel", _I), ("red_mask", _L), ("green_mask", _L), ("blue_mask", _L)]


class X11:
    """One connection to the X server, one question at a time."""

    def __init__(self):
        try:
            self.x = x = ctypes.CDLL("libX11.so.6")
            self.t = ctypes.CDLL("libXtst.so.6")
        except OSError as exc:
            missing = "libxtst6" if "Xtst" in str(exc) else "libx11-6"
            raise WindowError(f"a library of the X server is missing: install {missing} (Fedora: {'libXtst' if 'tst' in missing else 'libX11'})") from None
        for name, back, args in (
                ("XOpenDisplay", _P, [ctypes.c_char_p]), ("XDefaultRootWindow", _L, [_P]), ("XInternAtom", _L, [_P, ctypes.c_char_p, _I]), ("XFree", _I, [_P]),
                ("XSync", _I, [_P, _I]), ("XFlush", _I, [_P]), ("XDefaultScreen", _I, [_P]),
                ("XGetWindowProperty", _I, [_P, _L, _L, ctypes.c_long, ctypes.c_long, _I, _L, ctypes.POINTER(_L), ctypes.POINTER(_I), ctypes.POINTER(_L), ctypes.POINTER(_L), ctypes.POINTER(_P)]),
                ("XGetGeometry", _I, [_P, _L, ctypes.POINTER(_L), ctypes.POINTER(_I), ctypes.POINTER(_I), ctypes.POINTER(_U), ctypes.POINTER(_U), ctypes.POINTER(_U), ctypes.POINTER(_U)]),
                ("XTranslateCoordinates", _I, [_P, _L, _L, _I, _I, ctypes.POINTER(_I), ctypes.POINTER(_I), ctypes.POINTER(_L)]),
                ("XSendEvent", _I, [_P, _L, _I, ctypes.c_long, ctypes.POINTER(_Event)]), ("XIconifyWindow", _I, [_P, _L, _I]), ("XMapRaised", _I, [_P, _L]),
                ("XSetInputFocus", _I, [_P, _L, _I, _L]), ("XQueryTree", _I, [_P, _L, ctypes.POINTER(_L), ctypes.POINTER(_L), ctypes.POINTER(ctypes.POINTER(_L)), ctypes.POINTER(_U)]),
                ("XKeysymToKeycode", ctypes.c_ubyte, [_P, _L]), ("XkbKeycodeToKeysym", _L, [_P, ctypes.c_ubyte, _I, _I]), ("XDisplayKeycodes", _I, [_P, ctypes.POINTER(_I), ctypes.POINTER(_I)]),
                ("XGetKeyboardMapping", ctypes.POINTER(_L), [_P, ctypes.c_ubyte, _I, ctypes.POINTER(_I)]), ("XChangeKeyboardMapping", _I, [_P, _I, _I, ctypes.POINTER(_L), _I]),
                ("XQueryKeymap", _I, [_P, ctypes.c_char * 32]), ("XGetImage", ctypes.POINTER(_Image), [_P, _L, _I, _I, _U, _U, _L, _I]), ("XDestroyImage", _I, [ctypes.POINTER(_Image)])):
            f = getattr(x, name)
            f.restype, f.argtypes = back, args
        for name, args in (("XTestFakeMotionEvent", [_P, _I, _I, _I, _L]), ("XTestFakeButtonEvent", [_P, _U, _I, _L]), ("XTestFakeKeyEvent", [_P, _U, _I, _L])):
            f = getattr(self.t, name)
            f.restype, f.argtypes = _I, args
        x.XInitThreads()
        # by itself Xlib ends the whole program when a window it asks about has just closed
        self._quiet = ctypes.CFUNCTYPE(_I, _P, _P)(lambda _d, _e: 0)
        x.XSetErrorHandler.argtypes = [_P]
        x.XSetErrorHandler.restype = _P
        x.XSetErrorHandler(ctypes.cast(self._quiet, _P))
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise WindowError("there is no desktop to work on here (no DISPLAY)")
        self.lock = threading.RLock()
        self.root = x.XDefaultRootWindow(self.d)
        self._atoms: dict[str, int] = {}
        self._mapped: dict[int, int] = {}  # keysym -> a key without a meaning that was lent to it
        self._spare: list[int] = []

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.x.XInternAtom(self.d, name.encode(), 0)
        return self._atoms[name]

    def property(self, window: int, name: str) -> bytes | list[int]:
        """Numbers for what holds numbers, bytes for text; empty when it is not there."""
        kind, form, count, left, data = _L(), _I(), _L(), _L(), _P()
        with self.lock:
            if self.x.XGetWindowProperty(self.d, window, self.atom(name), 0, 1 << 16, 0, 0, ctypes.byref(kind), ctypes.byref(form), ctypes.byref(count), ctypes.byref(left), ctypes.byref(data)) != 0 or not data:
                return []
            try:
                if form.value == 8:
                    return ctypes.string_at(data, count.value)
                return list(ctypes.cast(data, ctypes.POINTER(_L if form.value == 32 else ctypes.c_ushort))[:count.value])
            finally:
                self.x.XFree(data)

    def numbers(self, window: int, name: str) -> list[int]:
        got = self.property(window, name)
        return got if isinstance(got, list) else []

    def text(self, window: int, *names: str) -> str:
        for name in names:
            got = self.property(window, name)
            if isinstance(got, bytes) and got:
                return got.decode("utf-8", "replace")
        return ""

    def geometry(self, window: int) -> tuple[int, int, int, int] | None:
        """x, y, width, height on the whole desktop."""
        root, x, y, w, h, border, depth = _L(), _I(), _I(), _U(), _U(), _U(), _U()
        with self.lock:
            if not self.x.XGetGeometry(self.d, window, *(ctypes.byref(v) for v in (root, x, y, w, h, border, depth))):
                return None
            left, top, child = _I(), _I(), _L()
            self.x.XTranslateCoordinates(self.d, window, self.root, 0, 0, ctypes.byref(left), ctypes.byref(top), ctypes.byref(child))
        return left.value, top.value, w.value, h.value

    def tell(self, window: int, name: str, *data: int, to_root: bool = True) -> None:
        event = _Event()
        event.client.type, event.client.window, event.client.message_type, event.client.format = 33, window, self.atom(name), 32
        for i, value in enumerate(data[:5]):
            event.client.data[i] = value
        with self.lock:
            self.x.XSendEvent(self.d, self.root if to_root else window, 0, 0x180000 if to_root else 0, ctypes.byref(event))
            self.x.XSync(self.d, 0)

    def managed(self) -> bool:
        """A window manager that understands task bars is running."""
        return bool(self.numbers(self.root, "_NET_SUPPORTING_WM_CHECK"))

    # ---- keys ----

    def key_for(self, keysym: int) -> tuple[int, bool]:
        """(key, with Shift). A character that this keyboard does not have is lent to a key without a meaning."""
        code = self.x.XKeysymToKeycode(self.d, keysym)
        if code:
            if self.x.XkbKeycodeToKeysym(self.d, code, 0, 0) == keysym:
                return code, False
            if self.x.XkbKeycodeToKeysym(self.d, code, 0, 1) == keysym:
                return code, True
        if keysym in self._mapped:
            return self._mapped[keysym], False
        if not self._spare:
            self._spare = self._free_keys()
        if not self._spare:
            raise InputError("this keyboard layout has no free key to type that character with")
        code = self._spare.pop(0)
        self._mapped = {k: c for k, c in self._mapped.items() if c != code}
        self._spare.append(code)  # used again last
        self.lend(code, keysym)
        self._mapped[keysym] = code
        time.sleep(0.02)  # the programs hear of the new meaning before the key arrives
        return code, False

    def lend(self, code: int, keysym: int) -> None:
        self.x.XChangeKeyboardMapping(self.d, code, 2, (_L * 2)(keysym, keysym), 1)
        self.x.XSync(self.d, 0)

    def _free_keys(self) -> list[int]:
        low, high, each = _I(), _I(), _I()
        self.x.XDisplayKeycodes(self.d, ctypes.byref(low), ctypes.byref(high))
        table = self.x.XGetKeyboardMapping(self.d, low.value, high.value - low.value + 1, ctypes.byref(each))
        try:
            return [code for i, code in enumerate(range(low.value, high.value + 1)) if not any(table[i * each.value + j] for j in range(each.value))][-24:]
        finally:
            self.x.XFree(table)

    def give_back(self) -> None:
        with self.lock:
            for code in set(self._mapped.values()):
                self.lend(code, 0)
            self._mapped, self._spare = {}, []


_one: X11 | None = None
_one_lock = threading.Lock()


def why_not() -> str:
    """Why XENIO has no hands here, in words; "" when it has."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return "there is no desktop here (no DISPLAY): XENIO has nothing to press"
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return WAYLAND
    try:
        _x()
    except WindowError as exc:
        return str(exc)
    return ""


def _x() -> X11:
    global _one
    with _one_lock:
        if _one is None:
            _one = X11()
        return _one


def _hands() -> X11:
    """For everything that sees or moves other programs' windows."""
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        raise WindowError(WAYLAND)
    return _x()


# ---- windows -------------------------------------------------------------------------------------------------------------


def _process(x: X11, window: int, pid: int) -> str:
    """What the program calls itself ("firefox", "Google-chrome"), else the name of its file."""
    parts = x.text(window, "WM_CLASS").split("\0")
    name = next((p for p in reversed(parts) if p), "")
    if name:
        return name
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip() if pid else "?"
    except OSError:
        return "?"


def _info(x: X11, window: int, front: int) -> WindowInfo | None:
    box = x.geometry(window)
    if box is None:
        return None
    pid = (x.numbers(window, "_NET_WM_PID") or [0])[0]
    states = set(x.numbers(window, "_NET_WM_STATE"))
    left, top, wide, high = box
    frame = x.numbers(window, "_NET_FRAME_EXTENTS")
    if len(frame) == 4 and all(0 <= f < 200 for f in frame):
        left, wide, top, high = left - frame[0], wide + frame[0] + frame[1], top - frame[2], high + frame[2] + frame[3]
    return WindowInfo(window, x.text(window, "_NET_WM_NAME", "WM_NAME"), _process(x, window, pid), pid, (left, top, left + wide, top + high),
                      x.atom("_NET_WM_STATE_HIDDEN") in states, {x.atom("_NET_WM_STATE_MAXIMIZED_VERT"), x.atom("_NET_WM_STATE_MAXIMIZED_HORZ")} <= states, window == front)


def _front(x: X11) -> int:
    return (x.numbers(x.root, "_NET_ACTIVE_WINDOW") or [0])[0]


def list_windows() -> list[WindowInfo]:
    """Front to back, without panels and the desktop itself."""
    x = _hands()
    front = _front(x)
    skip = {x.atom(f"_NET_WM_WINDOW_TYPE_{t}") for t in ("DESKTOP", "DOCK", "TOOLBAR", "MENU", "SPLASH", "NOTIFICATION", "TOOLTIP")}
    out = []
    for window in reversed(x.numbers(x.root, "_NET_CLIENT_LIST_STACKING") or x.numbers(x.root, "_NET_CLIENT_LIST")):
        if skip & set(x.numbers(window, "_NET_WM_WINDOW_TYPE")):
            continue
        info = _info(x, window, front)
        if info is not None and info.process.lower() not in _SHELLS:
            out.append(info)
    return out


def session_locked() -> bool:
    """Asked of systemd, which every larger desktop tells."""
    session = os.environ.get("XDG_SESSION_ID")
    if not session or not shutil.which("loginctl"):
        return False
    try:
        return subprocess.run(["loginctl", "show-session", session, "-p", "LockedHint", "--value"], capture_output=True, text=True, timeout=3).stdout.strip() == "yes"
    except (OSError, subprocess.SubprocessError):
        return False


def list_hidden_windows() -> list[WindowInfo]:
    return []  # an app in the tray has no window that anybody else can see here


def foreground_window() -> WindowInfo | None:
    x = _hands()
    front = _front(x)
    return _info(x, front, front) if front else None


def active_app_window() -> WindowInfo | None:
    front = foreground_window()
    if front is not None and front.process.lower() not in _SHELLS:
        return front
    return next((w for w in list_windows() if not w.minimized), front)


def find_windows(query: str, windows: list[WindowInfo] | None = None) -> list[WindowInfo]:
    return rank_windows(query, list_windows() if windows is None else windows)


def _there(x: X11, window: int) -> bool:
    return x.geometry(window) is not None


def focus(hwnd: int, timeout: float = 2.0) -> bool:
    x = _hands()
    if not _there(x, hwnd):
        raise WindowError("that window no longer exists")
    if x.managed():
        x.tell(hwnd, "_NET_ACTIVE_WINDOW", 2, 0, 0)  # 2: a pager or task bar asks, so focus-stealing prevention does not apply
        return _wait(lambda: _front(x) == hwnd, timeout)
    with x.lock:
        x.x.XMapRaised(x.d, hwnd)
        x.x.XSync(x.d, 0)
        x.x.XSetInputFocus(x.d, hwnd, 1, 0)
        x.x.XSync(x.d, 0)
    return True


def show(hwnd: int) -> bool:
    return focus(hwnd)


def _is(x: X11, window: int, *names: str) -> bool:
    states = x.numbers(window, "_NET_WM_STATE")
    return all(x.atom(n) in states for n in names)


def minimize(hwnd: int) -> bool:
    x = _hands()
    with x.lock:
        x.x.XIconifyWindow(x.d, hwnd, x.x.XDefaultScreen(x.d))
        x.x.XSync(x.d, 0)
    return _wait(lambda: _is(x, hwnd, "_NET_WM_STATE_HIDDEN"))


_MAX = ("_NET_WM_STATE_MAXIMIZED_VERT", "_NET_WM_STATE_MAXIMIZED_HORZ")


def maximize(hwnd: int) -> bool:
    x = _hands()
    x.tell(hwnd, "_NET_WM_STATE", _WM_STATE_ADD, x.atom(_MAX[0]), x.atom(_MAX[1]), 2)
    return _wait(lambda: _is(x, hwnd, *_MAX))


def restore(hwnd: int) -> bool:
    x = _hands()
    x.tell(hwnd, "_NET_WM_STATE", _WM_STATE_REMOVE, x.atom(_MAX[0]), x.atom(_MAX[1]), 2)
    x.tell(hwnd, "_NET_ACTIVE_WINDOW", 2, 0, 0)
    return _wait(lambda: not _is(x, hwnd, "_NET_WM_STATE_HIDDEN") and not _is(x, hwnd, *_MAX))


def fullscreen(hwnd: int, on: bool | None = None) -> bool:
    x = _hands()
    if on is not None:
        x.tell(hwnd, "_NET_WM_STATE", _WM_STATE_ADD if on else _WM_STATE_REMOVE, x.atom("_NET_WM_STATE_FULLSCREEN"), 0, 2)
        _wait(lambda: _is(x, hwnd, "_NET_WM_STATE_FULLSCREEN") == on)
    return _is(x, hwnd, "_NET_WM_STATE_FULLSCREEN")


def close(hwnd: int, timeout: float = 3.0) -> str:
    """What the X of the window does: the app may still ask to save. Nothing is ever ended by force."""
    x = _hands()
    if x.managed():
        x.tell(hwnd, "_NET_CLOSE_WINDOW", 0, 2)
    else:
        x.tell(hwnd, "WM_PROTOCOLS", x.atom("WM_DELETE_WINDOW"), 0, to_root=False)
    gone = _wait(lambda: not _there(x, hwnd) or hwnd not in x.numbers(x.root, "_NET_CLIENT_LIST"), timeout)
    return "closed" if gone else "still open"


# ---- mouse and keyboard ------------------------------------------------------------------------------------------------------


class X11Backend:
    """Takes the same events as the Windows one (app/desktop/input.py)."""

    _MOUSE = {0x2: (1, 1), 0x4: (1, 0), 0x8: (3, 1), 0x10: (3, 0), 0x20: (2, 1), 0x40: (2, 0)}

    def __init__(self):
        try:
            self.x = _hands()
        except WindowError as exc:
            raise InputError(str(exc)) from None

    def bounds(self) -> Bounds:
        return Bounds(*(self.x.geometry(self.x.root) or (0, 0, 0, 0)))

    def move(self, x: int, y: int) -> None:
        with self.x.lock:
            if not self.x.t.XTestFakeMotionEvent(self.x.d, -1, x, y, 0):
                raise InputError("the mouse pointer could not be moved")
            self.x.x.XSync(self.x.d, 0)

    def mouse(self, flags: int, data: int = 0) -> None:
        with self.x.lock:
            if flags in (0x0800, 0x1000):  # a wheel is a button here: 4 up, 5 down, 6 left, 7 right
                button = (4 if data > 0 else 5) if flags == 0x0800 else (7 if data > 0 else 6)
                for down in (1, 0):
                    self.x.t.XTestFakeButtonEvent(self.x.d, button, down, 0)
            else:
                button, down = self._MOUSE[flags]
                if not self.x.t.XTestFakeButtonEvent(self.x.d, button, down, 0):
                    raise InputError("the X server refused the mouse input")
            self.x.x.XSync(self.x.d, 0)

    def _press(self, code: int, down: bool) -> None:
        if not self.x.t.XTestFakeKeyEvent(self.x.d, code, int(down), 0):
            raise InputError("the X server refused the keyboard input")

    def key(self, vk: int, up: bool) -> None:
        with self.x.lock:
            code = self.x.x.XKeysymToKeycode(self.x.d, _XK[vk]) if vk in _XK else 0
            if not code:
                raise InputError("this keyboard has no such key")
            self._press(code, not up)
            self.x.x.XSync(self.x.d, 0)

    def unicode_tap(self, code_units: list[int]) -> None:
        text = b"".join(u.to_bytes(2, "little") for u in code_units).decode("utf-16-le")
        with self.x.lock:
            for ch in text:
                code, shift = self.x.key_for(ord(ch) if 0x20 <= ord(ch) < 0x7F or 0xA0 <= ord(ch) < 0x100 else 0x01000000 | ord(ch))
                hold = self.x.x.XKeysymToKeycode(self.x.d, _XK[0x10]) if shift else 0
                if hold:
                    self._press(hold, True)
                try:
                    self._press(code, True)
                    self._press(code, False)
                finally:
                    if hold:
                        self._press(hold, False)
                self.x.x.XSync(self.x.d, 0)

    def double_click_time(self) -> float:
        return 0.4


def escape_down() -> bool:
    x = _hands()
    keys = (ctypes.c_char * 32)()
    with x.lock:
        x.x.XQueryKeymap(x.d, keys)
        code = x.x.XKeysymToKeycode(x.d, 0xFF1B)
    return bool(code) and bool(keys.raw[code // 8] >> (code % 8) & 1)


# ---- the picture of the screen ---------------------------------------------------------------------------------------------------


def grab(x: int, y: int, width: int, height: int) -> bytes:
    """The screen as rows of blue, green, red and an empty byte."""
    s = _hands()
    with s.lock:
        image = s.x.XGetImage(s.d, s.root, x, y, width, height, 0xFFFFFFFF, 2)
        if not image:
            raise WindowError("the X server did not give the picture of the screen")
        try:
            it = image.contents
            if it.bits_per_pixel != 32 or it.red_mask != 0xFF0000:
                raise WindowError(f"this screen's colours ({it.bits_per_pixel} bits) are not ones XENIO can read")
            raw = ctypes.string_at(it.data, it.bytes_per_line * it.height)
            wide = it.width * 4
            return raw if it.bytes_per_line == wide else b"".join(raw[r * it.bytes_per_line:r * it.bytes_per_line + wide] for r in range(it.height))
        finally:
            s.x.XDestroyImage(image)


def shrink(bgrx: bytes, width: int, height: int, edge: int) -> tuple[bytes, int, int]:
    """At most ``edge`` pixels on the longest side. Every second (or third) pixel, because there is no picture library here and a whole one more is sharper to
    read than an uneven step."""
    step = 1
    while max(width, height) // step > edge * 1.7:  # a screen of 1920 or 2560 goes as it is
        step += 1
    if step == 1:
        return bgrx, width, height
    pixels = array("I")
    pixels.frombytes(bgrx)
    out = array("I")
    for row in range(0, height - step + 1, step):
        out.extend(pixels[row * width:row * width + width - width % step:step])
    return out.tobytes(), width // step, height // step


_SHOOTERS = (("grim", ("{}",)), ("gnome-screenshot", ("-f", "{}")), ("spectacle", ("-b", "-n", "-o", "{}")), ("scrot", ("{}",)))


def wayland_picture(run=subprocess.run) -> bytes:
    """The whole screen as a PNG, from the desktop's own tool: the only way that Wayland has."""
    with tempfile.TemporaryDirectory(prefix="xenio-") as folder:
        out = Path(folder) / "screen.png"
        for name, args in _SHOOTERS:
            if not shutil.which(name):
                continue
            try:
                run([name, *(a.format(out) for a in args)], capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                continue
            if out.is_file() and out.stat().st_size > 100:
                return out.read_bytes()
    raise WindowError("this desktop runs on Wayland, and none of its tools for a picture of the screen is installed: grim, gnome-screenshot or spectacle")


# ---- the apps ----------------------------------------------------------------------------------------------------------------------


def app_folders() -> list[Path]:
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    system = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    also = [os.path.expanduser("~/.local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    return list(dict.fromkeys(Path(p) / "applications" for p in [home, *system, *also] if p))


def read_entry(path: Path) -> dict[str, str]:
    """The lines of a .desktop file's main part."""
    out: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    inside = False
    for line in lines:
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            name, _, value = line.partition("=")
            out.setdefault(name.strip(), value.strip())
    return out


def program_of(line: str) -> str:
    """The program in an Exec line, without what starts it ("env X=1 /opt/app/app %U", "flatpak run ... com.app")."""
    import shlex

    try:
        words = shlex.split(line)
    except ValueError:
        words = line.split()
    words = [w for w in words if not re.fullmatch(r"%[a-zA-Z]|@@u?", w)]
    if words and os.path.basename(words[0]) == "env":
        words = [w for w in words[1:] if "=" not in w and not w.startswith("-")]
    return words[0] if words else ""


def start(entry_file: str, run=subprocess.Popen) -> None:
    """An app the way that the menu starts it. ``gio`` and ``gtk-launch`` know all of the rules of a .desktop file; without them its own line is run."""
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "start_new_session": True}
    if shutil.which("gio"):
        run(["gio", "launch", entry_file], **quiet)
        return
    if shutil.which("gtk-launch"):
        run(["gtk-launch", os.path.basename(entry_file)], **quiet)
        return
    import shlex

    line = read_entry(Path(entry_file)).get("Exec", "")
    words = [w for w in shlex.split(line) if not re.fullmatch(r"%[a-zA-Z]|@@u?", w)]
    if not words:
        raise OSError(f"{entry_file} does not say how to start the app")
    run(words, **quiet)


def default_browser(run=subprocess.run) -> str:
    try:
        said = run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return ""
    return next((word for mark, word in (("firefox", "firefox"), ("chromium", "chromium"), ("chrome", "chrome"), ("edge", "edge"), ("brave", "brave"), ("opera", "opera"), ("vivaldi", "vivaldi")) if mark in said), "")
