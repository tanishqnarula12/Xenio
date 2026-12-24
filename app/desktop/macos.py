"""macOS desktop backend (V5.5 on Mac): CoreGraphics, the Accessibility API and a little AppKit, through ctypes.

Hermes' Python has no pyobjc, so (like the Windows backend) this is the standard library plus ctypes against the
system frameworks. Two halves:

* **in-process primitives** that are plain C calls with fixed signatures: synthetic mouse/keyboard events
  (``post_*``), the physical Esc key state, display bounds, "is the screen locked", the window server's window list,
  in-memory screen capture with ImageIO encoding;
* **accessibility work** (reading a window's controls, focusing/minimizing/closing windows) talks to other apps over
  IPC and can hang on a busy app, so it runs in a persistent helper process (``python -m app.desktop.macos serve``)
  that answers one JSON line per request. A hang or crash costs one failed lookup and a restart, never the Hermes
  process, and the helper stays warm, so a lookup takes milliseconds instead of a new interpreter per call.

Permissions (granted by the user to the app XENIO runs in, e.g. Terminal; macOS asks once):
**Accessibility** (read controls, control windows, send mouse/keyboard) and **Screen & System Audio Recording**
(screenshots, window titles). Without them every call says exactly which permission is missing.

Coordinates are global display points with the origin at the top-left of the main display, the same space the
Accessibility API and CGEvents use; Retina pixels are only used inside a capture.
"""

from __future__ import annotations

import ctypes
import json
import os
import plistlib
import select
import struct
import subprocess
import sys
import threading
import time

# ---- frameworks ---------------------------------------------------------------------------------------------------

_P = ctypes.c_void_p
_FW = "/System/Library/Frameworks/{0}.framework/{0}"
_UTF8 = 0x08000100


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


class MacError(Exception):
    pass


def host_app(pid: int | None = None) -> str:
    """The app XENIO was started from (Terminal, iTerm, an IDE...): macOS grants Accessibility, Screen Recording and
    Automation to that app, not to Python. XENIO passes it on to Hermes (XENIO_HOST_APP): a detached Hermes gateway
    can no longer see its parents. "" when unknown."""
    if pid is None and os.environ.get("XENIO_HOST_APP"):
        return os.environ["XENIO_HOST_APP"]
    pid = pid or os.getpid()
    for _ in range(12):
        try:
            out = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        ppid, _, comm = out.stdout.strip().partition(" ")
        if ".app/" in comm:
            return os.path.basename(comm[:comm.index(".app/")])  # the outermost bundle, not its "Helper" app
        if not ppid.strip().isdigit() or int(ppid) <= 1:
            return ""
        pid = int(ppid)
    return ""


_PRIVACY_PANES = {"accessibility": "Privacy_Accessibility", "screen": "Privacy_ScreenCapture",
                  "automation": "Privacy_Automation"}
_opened_panes: dict[str, float] = {}


def open_privacy_settings(kind: str, runner=subprocess.run, clock=time.monotonic) -> bool:
    """Show System Settings > Privacy & Security at the page the user must switch on (accessibility | screen |
    automation): only the page - granting is the user's own click, XENIO never changes a permission. At most once per
    5 minutes per page, so repeated failures do not keep pulling the window up."""
    if sys.platform != "darwin" or kind not in _PRIVACY_PANES or clock() - _opened_panes.get(kind, -1e9) < 300:
        return False
    _opened_panes[kind] = clock()
    url = f"x-apple.systempreferences:com.apple.preference.security?{_PRIVACY_PANES[kind]}"
    try:
        return runner(["/usr/bin/open", url], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


_HOST = host_app() if sys.platform == "darwin" else ""
_HOST_WORDS = f"the app XENIO runs in ({_HOST})" if _HOST else "the app XENIO runs in (Terminal, iTerm or your IDE)"
ACCESSIBILITY_STEP = ("macOS has not given XENIO Accessibility access. Open System Settings > Privacy & Security > "
                      f"Accessibility and switch on {_HOST_WORDS}, then restart XENIO.")
SCREEN_STEP = ("macOS has not given XENIO screen access. Open System Settings > Privacy & Security > Screen & System "
               f"Audio Recording and switch on {_HOST_WORDS}, then restart XENIO.")


class _Lib:
    """All bindings, with explicit argument/return types (64-bit pointers must never be truncated)."""

    def __init__(self):
        if sys.platform != "darwin":
            raise ImportError("the macOS desktop backend runs on macOS only")
        load = ctypes.cdll.LoadLibrary
        self.cf = cf = load(_FW.format("CoreFoundation"))
        self.cg = cg = load(_FW.format("CoreGraphics"))
        self.ax = ax = load(_FW.format("ApplicationServices"))
        self.io = io = load(_FW.format("ImageIO"))
        self.ct = ct = load(_FW.format("CoreText"))
        self.proc = load("/usr/lib/libproc.dylib")
        self.objc = objc = load("/usr/lib/libobjc.A.dylib")
        load(_FW.format("AppKit"))  # registers NSScreen / NSEvent with the runtime

        def sig(lib, name, restype, *argtypes):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, list(argtypes)
            return fn

        # CoreFoundation
        sig(cf, "CFRelease", None, _P)
        sig(cf, "CFRetain", _P, _P)
        sig(cf, "CFEqual", ctypes.c_bool, _P, _P)
        sig(cf, "CFGetTypeID", ctypes.c_ulong, _P)
        for name in ("CFStringGetTypeID", "CFNumberGetTypeID", "CFBooleanGetTypeID", "CFArrayGetTypeID",
                     "CFDictionaryGetTypeID"):
            sig(cf, name, ctypes.c_ulong)
        sig(cf, "CFStringCreateWithCString", _P, _P, ctypes.c_char_p, ctypes.c_uint32)
        sig(cf, "CFStringGetLength", ctypes.c_long, _P)
        sig(cf, "CFStringGetMaximumSizeForEncoding", ctypes.c_long, ctypes.c_long, ctypes.c_uint32)
        sig(cf, "CFStringGetCString", ctypes.c_bool, _P, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32)
        sig(cf, "CFNumberIsFloatType", ctypes.c_bool, _P)
        sig(cf, "CFNumberGetValue", ctypes.c_bool, _P, ctypes.c_int, _P)
        sig(cf, "CFNumberCreate", _P, _P, ctypes.c_int, _P)
        sig(cf, "CFBooleanGetValue", ctypes.c_bool, _P)
        sig(cf, "CFArrayGetCount", ctypes.c_long, _P)
        sig(cf, "CFArrayGetValueAtIndex", _P, _P, ctypes.c_long)
        sig(cf, "CFArrayCreate", _P, _P, ctypes.POINTER(_P), ctypes.c_long, _P)
        sig(cf, "CFDictionaryGetValue", _P, _P, _P)
        sig(cf, "CFDictionaryCreate", _P, _P, ctypes.POINTER(_P), ctypes.POINTER(_P), ctypes.c_long, _P, _P)
        sig(cf, "CFDataCreateMutable", _P, _P, ctypes.c_long)
        sig(cf, "CFDataGetLength", ctypes.c_long, _P)
        sig(cf, "CFDataGetBytePtr", _P, _P)
        sig(cf, "CFAttributedStringCreate", _P, _P, _P, _P)
        self.k_true = _P.in_dll(cf, "kCFBooleanTrue").value
        self.k_false = _P.in_dll(cf, "kCFBooleanFalse").value
        self.array_callbacks = ctypes.addressof(_P.in_dll(cf, "kCFTypeArrayCallBacks"))
        self.dict_key_callbacks = ctypes.addressof(_P.in_dll(cf, "kCFTypeDictionaryKeyCallBacks"))
        self.dict_value_callbacks = ctypes.addressof(_P.in_dll(cf, "kCFTypeDictionaryValueCallBacks"))
        self.t_string, self.t_number = cf.CFStringGetTypeID(), cf.CFNumberGetTypeID()
        self.t_bool, self.t_array, self.t_dict = cf.CFBooleanGetTypeID(), cf.CFArrayGetTypeID(), cf.CFDictionaryGetTypeID()

        # CoreGraphics: displays, window list, session, events, images
        sig(cg, "CGMainDisplayID", ctypes.c_uint32)
        sig(cg, "CGGetActiveDisplayList", ctypes.c_int32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32))
        sig(cg, "CGDisplayBounds", CGRect, ctypes.c_uint32)
        sig(cg, "CGWindowListCopyWindowInfo", _P, ctypes.c_uint32, ctypes.c_uint32)
        sig(cg, "CGSessionCopyCurrentDictionary", _P)
        sig(cg, "CGEventSourceKeyState", ctypes.c_bool, ctypes.c_int32, ctypes.c_uint16)
        sig(cg, "CGEventSourceSecondsSinceLastEventType", ctypes.c_double, ctypes.c_int32, ctypes.c_uint32)
        sig(cg, "CGEventCreateMouseEvent", _P, _P, ctypes.c_uint32, CGPoint, ctypes.c_uint32)
        sig(cg, "CGEventCreateKeyboardEvent", _P, _P, ctypes.c_uint16, ctypes.c_bool)
        sig(cg, "CGEventCreateScrollWheelEvent2", _P, _P, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32,
            ctypes.c_int32, ctypes.c_int32)
        sig(cg, "CGEventKeyboardSetUnicodeString", None, _P, ctypes.c_ulong, ctypes.POINTER(ctypes.c_uint16))
        sig(cg, "CGEventKeyboardGetUnicodeString", None, _P, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_uint16))
        sig(cg, "CGEventSetFlags", None, _P, ctypes.c_uint64)
        sig(cg, "CGEventGetFlags", ctypes.c_uint64, _P)
        sig(cg, "CGEventSetIntegerValueField", None, _P, ctypes.c_uint32, ctypes.c_int64)
        sig(cg, "CGEventGetIntegerValueField", ctypes.c_int64, _P, ctypes.c_uint32)
        sig(cg, "CGEventGetLocation", CGPoint, _P)
        sig(cg, "CGEventGetType", ctypes.c_uint32, _P)
        sig(cg, "CGEventPost", None, ctypes.c_uint32, _P)
        sig(cg, "CGEventCreate", _P, _P)
        for name in ("CGPreflightScreenCaptureAccess", "CGRequestScreenCaptureAccess", "CGPreflightPostEventAccess",
                     "CGRequestPostEventAccess"):
            sig(cg, name, ctypes.c_bool)
        sig(cg, "CGDisplayCreateImageForRect", _P, ctypes.c_uint32, CGRect)
        sig(cg, "CGWindowListCreateImage", _P, CGRect, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32)
        sig(cg, "CGImageGetWidth", ctypes.c_size_t, _P)
        sig(cg, "CGImageGetHeight", ctypes.c_size_t, _P)
        sig(cg, "CGImageRelease", None, _P)
        sig(cg, "CGColorSpaceCreateDeviceRGB", _P)
        sig(cg, "CGColorSpaceCreateDeviceGray", _P)
        sig(cg, "CGColorSpaceRelease", None, _P)
        sig(cg, "CGBitmapContextCreate", _P, _P, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t,
            _P, ctypes.c_uint32)
        sig(cg, "CGBitmapContextGetData", _P, _P)
        sig(cg, "CGBitmapContextGetBytesPerRow", ctypes.c_size_t, _P)
        sig(cg, "CGBitmapContextCreateImage", _P, _P)
        sig(cg, "CGContextSetInterpolationQuality", None, _P, ctypes.c_int32)
        sig(cg, "CGContextDrawImage", None, _P, CGRect, _P)
        sig(cg, "CGContextSetRGBFillColor", None, _P, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double)
        sig(cg, "CGContextFillRect", None, _P, CGRect)
        sig(cg, "CGContextSetTextPosition", None, _P, ctypes.c_double, ctypes.c_double)
        sig(cg, "CGContextRelease", None, _P)
        sig(cg, "CGColorCreateGenericRGB", _P, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double)

        # ImageIO / CoreText (capture encoding, the vision test card)
        sig(io, "CGImageDestinationCreateWithData", _P, _P, _P, ctypes.c_size_t, _P)
        sig(io, "CGImageDestinationAddImage", None, _P, _P, _P)
        sig(io, "CGImageDestinationFinalize", ctypes.c_bool, _P)
        sig(ct, "CTFontCreateWithName", _P, _P, ctypes.c_double, _P)
        sig(ct, "CTLineCreateWithAttributedString", _P, _P)
        sig(ct, "CTLineDraw", None, _P, _P)
        self.k_font_attr = _P.in_dll(ct, "kCTFontAttributeName").value
        self.k_color_attr = _P.in_dll(ct, "kCTForegroundColorAttributeName").value
        self.k_lossy = _P.in_dll(io, "kCGImageDestinationLossyCompressionQuality").value

        # Accessibility (HIServices)
        sig(ax, "AXIsProcessTrusted", ctypes.c_bool)
        sig(ax, "AXIsProcessTrustedWithOptions", ctypes.c_bool, _P)
        sig(ax, "AXUIElementCreateSystemWide", _P)
        sig(ax, "AXUIElementCreateApplication", _P, ctypes.c_int32)
        sig(ax, "AXUIElementCopyAttributeValue", ctypes.c_int32, _P, _P, ctypes.POINTER(_P))
        sig(ax, "AXUIElementCopyMultipleAttributeValues", ctypes.c_int32, _P, _P, ctypes.c_uint32, ctypes.POINTER(_P))
        sig(ax, "AXUIElementSetAttributeValue", ctypes.c_int32, _P, _P, _P)
        sig(ax, "AXUIElementPerformAction", ctypes.c_int32, _P, _P)
        sig(ax, "AXUIElementCopyElementAtPosition", ctypes.c_int32, _P, ctypes.c_float, ctypes.c_float, ctypes.POINTER(_P))
        sig(ax, "AXUIElementGetPid", ctypes.c_int32, _P, ctypes.POINTER(ctypes.c_int32))
        sig(ax, "AXUIElementSetMessagingTimeout", ctypes.c_int32, _P, ctypes.c_float)
        sig(ax, "AXUIElementGetTypeID", ctypes.c_ulong)
        sig(ax, "AXValueGetTypeID", ctypes.c_ulong)
        sig(ax, "AXValueGetType", ctypes.c_uint32, _P)
        sig(ax, "AXValueGetValue", ctypes.c_bool, _P, ctypes.c_uint32, _P)
        sig(ax, "AXValueCreate", _P, ctypes.c_uint32, _P)
        try:  # private but stable since 10.x (used by every window manager): AX window -> CGWindowID
            self.ax_window_id = sig(ax, "_AXUIElementGetWindow", ctypes.c_int32, _P, ctypes.POINTER(ctypes.c_uint32))
        except AttributeError:
            self.ax_window_id = None
        sig(ax, "AXUIElementCopyActionNames", ctypes.c_int32, _P, ctypes.POINTER(_P))
        self.t_ax_element, self.t_ax_value = ax.AXUIElementGetTypeID(), ax.AXValueGetTypeID()
        sig(self.cf, "CFURLGetTypeID", ctypes.c_ulong)
        sig(self.cf, "CFURLGetString", _P, _P)
        self.t_url = self.cf.CFURLGetTypeID()

        sig(self.proc, "proc_pidpath", ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32)
        sig(objc, "objc_getClass", _P, ctypes.c_char_p)
        sig(objc, "sel_registerName", _P, ctypes.c_char_p)
        sig(objc, "objc_autoreleasePoolPush", _P)
        sig(objc, "objc_autoreleasePoolPop", None, _P)
        self._msg_send = ctypes.cast(objc.objc_msgSend, _P).value
        self._protos: dict = {}
        self._strings: dict[str, int] = {}

    # ---- CoreFoundation helpers ---------------------------------------------------------------------------------

    def cfstr(self, text: str) -> int:
        """A CFString constant for attribute/action names (cached for the life of the process, never released)."""
        ref = self._strings.get(text)
        if ref is None:
            ref = self._strings[text] = self.cf.CFStringCreateWithCString(None, text.encode("utf-8"), _UTF8)
        return ref

    def new_cfstr(self, text: str) -> int:
        """A CFString the caller must release."""
        return self.cf.CFStringCreateWithCString(None, text.encode("utf-8"), _UTF8)

    def release(self, ref) -> None:
        if ref:
            self.cf.CFRelease(ref)

    def string(self, ref) -> str:
        n = self.cf.CFStringGetLength(ref)
        size = self.cf.CFStringGetMaximumSizeForEncoding(n, _UTF8) + 1
        buf = ctypes.create_string_buffer(size)
        return buf.value.decode("utf-8", "replace") if self.cf.CFStringGetCString(ref, buf, size, _UTF8) else ""

    def to_py(self, ref, keep_elements: bool = False):
        """CF value -> Python. AX elements come back as retained ints only with ``keep_elements`` (caller releases)."""
        if not ref:
            return None
        tid = self.cf.CFGetTypeID(ref)
        if tid == self.t_string:
            return self.string(ref)
        if tid == self.t_bool:
            return bool(self.cf.CFBooleanGetValue(ref))
        if tid == self.t_number:
            if self.cf.CFNumberIsFloatType(ref):
                out = ctypes.c_double()
                self.cf.CFNumberGetValue(ref, 13, ctypes.byref(out))  # kCFNumberDoubleType
            else:
                out = ctypes.c_int64()
                self.cf.CFNumberGetValue(ref, 4, ctypes.byref(out))  # kCFNumberSInt64Type
            return out.value
        if tid == self.t_array:
            return [self.to_py(self.cf.CFArrayGetValueAtIndex(ref, i), keep_elements)
                    for i in range(self.cf.CFArrayGetCount(ref))]
        if tid == self.t_ax_value:
            kind = self.ax.AXValueGetType(ref)
            if kind == 1:
                p = CGPoint()
                return (p.x, p.y) if self.ax.AXValueGetValue(ref, 1, ctypes.byref(p)) else None
            if kind == 2:
                s = CGSize()
                return (s.width, s.height) if self.ax.AXValueGetValue(ref, 2, ctypes.byref(s)) else None
            return None  # ranges, and kAXValueAXErrorType for attributes an element does not have
        if tid == self.t_ax_element:
            return self.cf.CFRetain(ref) if keep_elements else None
        if tid == self.t_url:
            return self.string(self.cf.CFURLGetString(ref))
        return None

    def dict_get(self, d, key: str):
        return self.to_py(self.cf.CFDictionaryGetValue(d, self.cfstr(key)))

    def cf_array(self, refs: list[int]) -> int:
        items = (_P * len(refs))(*refs)
        return self.cf.CFArrayCreate(None, items, len(refs), self.array_callbacks)

    def cf_dict(self, pairs: list[tuple[int, int]]) -> int:
        keys = (_P * len(pairs))(*[k for k, _ in pairs])
        values = (_P * len(pairs))(*[v for _, v in pairs])
        return self.cf.CFDictionaryCreate(None, keys, values, len(pairs), self.dict_key_callbacks,
                                          self.dict_value_callbacks)

    # ---- Objective-C (two class methods only: NSScreen frames, the double-click interval) -----------------------

    def send(self, obj, selector: str, restype=_P, *args, argtypes=()):
        key = (restype, tuple(argtypes))
        fn = self._protos.get(key)
        if fn is None:
            fn = self._protos[key] = ctypes.CFUNCTYPE(restype, _P, _P, *argtypes)(self._msg_send)
        return fn(obj, self.objc.sel_registerName(selector.encode()), *args)

    def cls(self, name: str) -> int:
        return self.objc.objc_getClass(name.encode())


_lib: _Lib | None = None
_lib_lock = threading.Lock()


def lib() -> _Lib:
    global _lib
    with _lib_lock:
        if _lib is None:
            _lib = _Lib()
        return _lib


# ---- displays, session, key state (in-process) ----------------------------------------------------------------

def displays() -> list[tuple[int, int, int, int]]:
    """Every active display as (x, y, width, height) in global points; the main display first."""
    L = lib()
    ids = (ctypes.c_uint32 * 16)()
    count = ctypes.c_uint32()
    if L.cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count)) != 0 or not count.value:
        ids, count = (ctypes.c_uint32 * 1)(L.cg.CGMainDisplayID()), ctypes.c_uint32(1)
    main = L.cg.CGMainDisplayID()
    order = sorted(ids[:count.value], key=lambda d: d != main)
    out = []
    for display in order:
        r = L.cg.CGDisplayBounds(display)
        out.append((int(r.origin.x), int(r.origin.y), int(r.size.width), int(r.size.height)))
    return out


def desktop_bounds() -> tuple[int, int, int, int]:
    """The rectangle around all displays (x, y, width, height), for checking click targets."""
    rects = displays()
    left, top = min(r[0] for r in rects), min(r[1] for r in rects)
    right, bottom = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
    return left, top, right - left, bottom - top


def session_locked() -> bool:
    """True while the lock screen (or another user's session) is in front: input would go to the login window."""
    L = lib()
    d = L.cg.CGSessionCopyCurrentDictionary()
    if not d:
        return True  # no window-server session at all (e.g. over SSH): nothing on screen may be touched
    try:
        if L.dict_get(d, "CGSSessionScreenIsLocked"):
            return True
        return L.dict_get(d, "kCGSSessionOnConsoleKey") is False
    finally:
        L.release(d)


KVK_ESCAPE = 0x35
KVK_SPACE = 0x31


def key_down(keycode: int) -> bool:
    """Is this physical key held right now (HID state: real keyboards, not apps)?"""
    return bool(lib().cg.CGEventSourceKeyState(1, keycode))  # kCGEventSourceStateHIDSystemState


def seconds_since_user_input() -> tuple[float, float]:
    """(seconds since the last mouse event, since the last key event) at the HID level: what the real-time agent compares
    with its own last input to notice the user taking over (Skydive: "take control at any time by moving your mouse")."""
    f = lib().cg.CGEventSourceSecondsSinceLastEventType
    mouse = min(f(1, t) for t in (5, 1, 3, 6, 22))  # moved, left down, right down, left dragged, scroll wheel
    keys = min(f(1, t) for t in (10, 12))  # key down, flags changed
    return mouse, keys


def trusted(prompt: bool = False) -> bool:
    """Accessibility permission for this process (``prompt`` shows macOS' own request dialog once)."""
    L = lib()
    if not prompt:
        return bool(L.ax.AXIsProcessTrusted())
    options = L.cf_dict([(L.cfstr("AXTrustedCheckOptionPrompt"), L.k_true)])
    try:
        return bool(L.ax.AXIsProcessTrustedWithOptions(options))
    finally:
        L.release(options)


def screen_access(request: bool = False) -> bool:
    L = lib()
    return bool(L.cg.CGRequestScreenCaptureAccess() if request else L.cg.CGPreflightScreenCaptureAccess())


def safari_scripting(runner=subprocess.run) -> str:
    """Whether this process may drive Safari through Safari's own scripting: "" if it may, else what is missing.

    It only counts windows, and only if Safari is already open: nothing is opened and no page is touched. The first time,
    macOS itself asks the person whether XENIO may control Safari."""
    try:
        done = runner(["osascript", "-e", 'if application "Safari" is running then tell application "Safari" to count windows'],
                      capture_output=True, text=True, timeout=8)
    except subprocess.TimeoutExpired:
        return "your yes to macOS's question whether XENIO may control Safari"
    except OSError:
        return "osascript, which comes with macOS"
    if done.returncode == 0:
        return ""
    if "-1743" in (done.stderr or ""):
        return "permission for XENIO to control Safari, in System Settings, Privacy & Security, Automation"
    return "Safari answering XENIO: " + " ".join((done.stderr or "no answer").split())[:120]


def double_click_interval() -> float:
    try:
        L = lib()
        value = L.send(L.cls("NSEvent"), "doubleClickInterval", ctypes.c_double)
        return float(value) if 0.1 <= value <= 5 else 0.5
    except Exception:  # noqa: BLE001
        return 0.5


# ---- the window server's list (in-process, no permission needed except for titles) -----------------------------

_LIST_ALL, _LIST_ON_SCREEN, _EXCLUDE_DESKTOP = 0, 1, 16


_APP_KIND: dict[int, bool] = {}


def regular_app(pid: int) -> bool:
    """A normal app with a Dock icon, which can have the keyboard - not a menu-bar or overlay (UIElement) app or a
    background process. Asked of LaunchServices once per process (lsappinfo); unknown counts as regular."""
    if pid not in _APP_KIND:
        try:
            asn = subprocess.run(["/usr/bin/lsappinfo", "find", f"pid={pid}"], capture_output=True, text=True,
                                 timeout=3).stdout.strip()
            kind = subprocess.run(["/usr/bin/lsappinfo", "info", "-only", "ApplicationType", asn], capture_output=True,
                                  text=True, timeout=3).stdout if asn else ""
            _APP_KIND[pid] = not ('"UIElement"' in kind or '"BackgroundOnly"' in kind)
        except (OSError, subprocess.SubprocessError):
            return True
    return _APP_KIND[pid]


def cg_windows(on_screen_only: bool = False) -> list[dict]:
    """Windows front to back: id, pid, owner (app name), title (needs screen access), bounds, layer, on_screen."""
    L = lib()
    arr = L.cg.CGWindowListCopyWindowInfo((_LIST_ON_SCREEN if on_screen_only else _LIST_ALL) | _EXCLUDE_DESKTOP, 0)
    if not arr:
        return []
    out = []
    try:
        for i in range(L.cf.CFArrayGetCount(arr)):
            d = L.cf.CFArrayGetValueAtIndex(arr, i)
            bounds = L.cf.CFDictionaryGetValue(d, L.cfstr("kCGWindowBounds"))
            b = {k: L.dict_get(bounds, k) or 0 for k in ("X", "Y", "Width", "Height")} if bounds else {}
            out.append({"id": int(L.dict_get(d, "kCGWindowNumber") or 0), "pid": int(L.dict_get(d, "kCGWindowOwnerPID") or 0),
                        "owner": L.dict_get(d, "kCGWindowOwnerName") or "", "title": L.dict_get(d, "kCGWindowName") or "",
                        "layer": int(L.dict_get(d, "kCGWindowLayer") or 0), "on_screen": bool(L.dict_get(d, "kCGWindowIsOnscreen")),
                        "alpha": float(L.dict_get(d, "kCGWindowAlpha") or 0),
                        "rect": (int(b.get("X", 0)), int(b.get("Y", 0)), int(b.get("X", 0) + b.get("Width", 0)),
                                 int(b.get("Y", 0) + b.get("Height", 0)))})
    finally:
        L.release(arr)
    return out


_bundles: dict[int, tuple[str, str]] = {}


def app_bundle(pid: int) -> tuple[str, str]:
    """(bundle path, bundle id) of a running process ("" when it is not an app bundle)."""
    if pid in _bundles:
        return _bundles[pid]
    buf = ctypes.create_string_buffer(4096)
    path = buf.value.decode("utf-8", "replace") if lib().proc.proc_pidpath(pid, buf, 4096) > 0 else ""
    bundle, ident = "", ""
    marker = path.rfind(".app/Contents/")
    if marker > 0:
        bundle = path[:marker + 4]
        try:
            with open(os.path.join(bundle, "Contents", "Info.plist"), "rb") as fh:
                ident = str(plistlib.load(fh).get("CFBundleIdentifier") or "")
        except (OSError, ValueError, plistlib.InvalidFileException):
            pass
    if len(_bundles) > 512:
        _bundles.clear()
    _bundles[pid] = (bundle, ident)
    return bundle, ident


# ---- synthetic input (in-process) ---------------------------------------------------------------------------------

EV_LEFT_DOWN, EV_LEFT_UP, EV_RIGHT_DOWN, EV_RIGHT_UP, EV_MOVED = 1, 2, 3, 4, 5
EV_LEFT_DRAGGED, EV_RIGHT_DRAGGED, EV_OTHER_DOWN, EV_OTHER_UP, EV_OTHER_DRAGGED = 6, 7, 25, 26, 27
FIELD_CLICK_STATE = 1
FLAG_SHIFT, FLAG_CONTROL, FLAG_OPTION, FLAG_COMMAND = 0x20000, 0x40000, 0x80000, 0x100000
_HID_TAP = 0  # kCGHIDEventTap: the events enter where real hardware events do


def _post(event) -> None:
    L = lib()
    if not event:
        raise MacError("macOS could not create the input event")
    try:
        L.cg.CGEventPost(_HID_TAP, event)
    finally:
        L.release(event)


def mouse_event(kind: int, x: float, y: float, button: int = 0, clicks: int = 1, flags: int = 0) -> int:
    """A mouse event (owned by the caller: post it or release it)."""
    L = lib()
    event = L.cg.CGEventCreateMouseEvent(None, kind, CGPoint(x, y), button)
    if event and clicks > 1:
        L.cg.CGEventSetIntegerValueField(event, FIELD_CLICK_STATE, clicks)
    if event and flags:
        L.cg.CGEventSetFlags(event, flags)
    return event


def key_event(keycode: int, down: bool, flags: int = 0) -> int:
    L = lib()
    event = L.cg.CGEventCreateKeyboardEvent(None, keycode, down)
    if event:
        L.cg.CGEventSetFlags(event, flags)
    return event


def unicode_event(units: list[int], down: bool) -> int:
    """A key event that carries text instead of a key: the app receives exactly these characters, whatever the
    keyboard layout (Hindi, German, emoji). Modifier flags are cleared so a held key cannot turn it into a shortcut."""
    L = lib()
    event = L.cg.CGEventCreateKeyboardEvent(None, 0, down)
    if event:
        buf = (ctypes.c_uint16 * len(units))(*units)
        L.cg.CGEventKeyboardSetUnicodeString(event, len(units), buf)
        L.cg.CGEventSetFlags(event, 0)
    return event


def scroll_event(lines_y: int, lines_x: int = 0) -> int:
    return lib().cg.CGEventCreateScrollWheelEvent2(None, 1, 2, lines_y, lines_x, 0)  # kCGScrollEventUnitLine


def post(event) -> None:
    _post(event)


# Media and volume keys are "system defined" events on a Mac (what the F7-F12 keys send), not key codes; every player
# that reacts to the keyboard's play/next keys reacts to these (Spotify, Music, YouTube in a browser...).
NX_SOUND_UP, NX_SOUND_DOWN, NX_MUTE, NX_PLAY, NX_NEXT, NX_PREVIOUS = 0, 1, 7, 16, 17, 18
_NS_SYSTEM_DEFINED, _NX_SUBTYPE_AUX_CONTROL = 14, 8


def media_event(code: int, down: bool) -> int:
    """A CGEvent for a media key press or release (owned by the caller: post it or release it)."""
    L = lib()
    state = 0xA if down else 0xB
    pool = L.objc.objc_autoreleasePoolPush()
    try:
        event = L.send(L.cls("NSEvent"), "otherEventWithType:location:modifierFlags:timestamp:windowNumber:context:"
                       "subtype:data1:data2:", _P, _NS_SYSTEM_DEFINED, CGPoint(0, 0), state << 8, 0.0, 0, None,
                       _NX_SUBTYPE_AUX_CONTROL, (code << 16) | (state << 8), -1,
                       argtypes=(ctypes.c_ulong, CGPoint, ctypes.c_ulong, ctypes.c_double, ctypes.c_long, _P,
                                 ctypes.c_short, ctypes.c_long, ctypes.c_long))
        cg = L.send(event, "CGEvent") if event else None
        return L.cf.CFRetain(cg) if cg else None  # outlives the autorelease pool
    finally:
        L.objc.objc_autoreleasePoolPop(pool)


def press_media_key(code: int) -> None:
    post(media_event(code, True))
    post(media_event(code, False))


def quit_app(pid: int, timeout: float = 4.0) -> str:
    """Quit an app the way Cmd+Q does (it may ask to save; nothing is forced). "closed" | "still open" | "not running".
    NSRunningApplication.terminate needs no permission."""
    L = lib()
    pool = L.objc.objc_autoreleasePoolPush()
    try:
        app = L.send(L.cls("NSRunningApplication"), "runningApplicationWithProcessIdentifier:", _P, pid,
                     argtypes=(ctypes.c_int32,))
        if not app:
            return "not running"
        L.send(app, "terminate", ctypes.c_bool)
    finally:
        L.objc.objc_autoreleasePoolPop(pool)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return "closed"
        except PermissionError:
            pass
        time.sleep(0.05)
    return "still open"


def can_post_events() -> bool:
    return bool(lib().cg.CGPreflightPostEventAccess())


def mouse_location() -> tuple[float, float]:
    L = lib()
    event = L.cg.CGEventCreate(None)
    try:
        p = L.cg.CGEventGetLocation(event)
        return p.x, p.y
    finally:
        L.release(event)


# ---- capture (in-process, in memory) ------------------------------------------------------------------------------

_IMAGE_ON_SCREEN_ONLY, _IMAGE_INCLUDING_WINDOW = 1, 8
_IMAGE_BOUNDS_IGNORE_FRAMING, _IMAGE_NOMINAL_RESOLUTION = 1, 16
_BGRX = 6 | (2 << 12)  # kCGImageAlphaNoneSkipFirst | kCGBitmapByteOrder32Little: bytes B, G, R, X


def capture_rect(x: float, y: float, width: float, height: float, window_id: int = 0) -> int:
    """A CGImage of a screen area (global points) or of one window, at native (Retina) resolution. Caller releases."""
    L = lib()
    rect = CGRect(CGPoint(x, y), CGSize(width, height))
    if window_id:
        return L.cg.CGWindowListCreateImage(CGRect(CGPoint(0, 0), CGSize(0, 0)), _IMAGE_INCLUDING_WINDOW, window_id,
                                            _IMAGE_BOUNDS_IGNORE_FRAMING)
    return L.cg.CGWindowListCreateImage(rect, _IMAGE_ON_SCREEN_ONLY, 0, 0)


def image_size(image) -> tuple[int, int]:
    L = lib()
    return int(L.cg.CGImageGetWidth(image)), int(L.cg.CGImageGetHeight(image))


def scale_image(image, width: int, height: int) -> tuple[int, bytes]:
    """Draw ``image`` into a width x height bitmap (high-quality scaling). Returns (CGImage of it, its BGRX bytes)."""
    L = lib()
    space = L.cg.CGColorSpaceCreateDeviceRGB()
    ctx = L.cg.CGBitmapContextCreate(None, width, height, 8, width * 4, space, _BGRX)
    L.cg.CGColorSpaceRelease(space)
    if not ctx:
        raise MacError(f"could not allocate a {width}x{height} image")
    try:
        L.cg.CGContextSetInterpolationQuality(ctx, 3)  # kCGInterpolationHigh
        L.cg.CGContextDrawImage(ctx, CGRect(CGPoint(0, 0), CGSize(width, height)), image)
        stride = L.cg.CGBitmapContextGetBytesPerRow(ctx)
        raw = ctypes.string_at(L.cg.CGBitmapContextGetData(ctx), stride * height)
        if stride != width * 4:
            raw = b"".join(raw[r * stride:r * stride + width * 4] for r in range(height))
        return L.cg.CGBitmapContextCreateImage(ctx), raw
    finally:
        L.cg.CGContextRelease(ctx)


def encode_image(image, kind: str = "public.jpeg", quality: float = 0.82) -> bytes:
    """CGImage -> JPEG/PNG bytes with ImageIO, entirely in memory."""
    L = lib()
    data = L.cf.CFDataCreateMutable(None, 0)
    kind_ref = L.new_cfstr(kind)
    options = number = dest = None
    try:
        dest = L.io.CGImageDestinationCreateWithData(data, kind_ref, 1, None)
        if not dest:
            raise MacError("ImageIO could not create an encoder")
        if kind == "public.jpeg":
            q = ctypes.c_double(quality)
            number = L.cf.CFNumberCreate(None, 13, ctypes.byref(q))
            options = L.cf_dict([(L.k_lossy, number)])
        L.io.CGImageDestinationAddImage(dest, image, options)
        if not L.io.CGImageDestinationFinalize(dest):
            raise MacError("ImageIO could not encode the image")
        return ctypes.string_at(L.cf.CFDataGetBytePtr(data), L.cf.CFDataGetLength(data))
    finally:
        for ref in (dest, options, number, kind_ref, data):
            L.release(ref)


def render_text(lines: list[str], width: int, height: int, font_px: int) -> tuple[int, bytes]:
    """A test card (light text on a dark background) drawn with CoreText. Returns (CGImage, BGRX bytes)."""
    L = lib()
    space = L.cg.CGColorSpaceCreateDeviceRGB()
    ctx = L.cg.CGBitmapContextCreate(None, width, height, 8, width * 4, space, _BGRX)
    L.cg.CGColorSpaceRelease(space)
    font_name = L.new_cfstr("Menlo")
    font = L.ct.CTFontCreateWithName(font_name, float(font_px), None)
    color = L.cg.CGColorCreateGenericRGB(0.9, 0.9, 0.9, 1.0)
    attrs = L.cf_dict([(L.k_font_attr, font), (L.k_color_attr, color)])
    try:
        L.cg.CGContextSetRGBFillColor(ctx, 0.125, 0.125, 0.125, 1.0)
        L.cg.CGContextFillRect(ctx, CGRect(CGPoint(0, 0), CGSize(width, height)))
        for i, line in enumerate(lines):
            text = L.new_cfstr(line)
            attributed = L.cf.CFAttributedStringCreate(None, text, attrs)
            ct_line = L.ct.CTLineCreateWithAttributedString(attributed)
            L.cg.CGContextSetTextPosition(ctx, 40.0, float(height - 40 - font_px - i * int(font_px * 1.5)))
            L.ct.CTLineDraw(ct_line, ctx)
            for ref in (ct_line, attributed, text):
                L.release(ref)
        raw = ctypes.string_at(L.cg.CGBitmapContextGetData(ctx), width * 4 * height)
        return L.cg.CGBitmapContextCreateImage(ctx), raw
    finally:
        for ref in (attrs, color, font, font_name):
            L.release(ref)
        L.cg.CGContextRelease(ctx)


# =================================================================================================================
# Accessibility (runs in the helper process)
# =================================================================================================================

AX_OK = 0
_AX_API_DISABLED = -25211
AX_TIMEOUT = 0.6  # seconds an app may take to answer one accessibility question

# AX role -> the control type names XENIO's policy already knows from Windows (button, edit, listitem, ...)
ROLES = {
    "AXButton": "button", "AXMenuButton": "button", "AXDisclosureTriangle": "button", "AXColorWell": "button",
    "AXPopUpButton": "combobox", "AXComboBox": "combobox", "AXTextField": "edit", "AXTextArea": "edit",
    "AXSearchField": "edit", "AXStaticText": "text", "AXHeading": "text", "AXLink": "link", "AXImage": "image",
    "AXCheckBox": "checkbox", "AXRadioButton": "radiobutton", "AXTabGroup": "tab", "AXRow": "listitem",
    "AXCell": "dataitem", "AXMenuItem": "menuitem", "AXMenuBarItem": "menuitem", "AXMenu": "menu",
    "AXMenuBar": "menubar", "AXList": "list", "AXTable": "table", "AXOutline": "tree", "AXWebArea": "document",
    "AXGroup": "group", "AXScrollArea": "pane", "AXSplitGroup": "pane", "AXToolbar": "toolbar", "AXWindow": "window",
    "AXSheet": "window", "AXDialog": "window", "AXSlider": "slider", "AXProgressIndicator": "progressbar",
    "AXIncrementor": "spinner", "AXScrollBar": "scrollbar", "AXTabButton": "tabitem", "AXLayoutArea": "pane",
}
_SUBROLES = {"AXTabButton": "tabitem", "AXOutlineRow": "treeitem", "AXSearchField": "edit",
             "AXSecureTextField": "edit", "AXTableRow": "listitem", "AXContentList": "list"}
_TEXT_ROLES = {"AXStaticText", "AXHeading", "AXLink", "AXCell", "AXMenuItem"}
_FIELD_ROLES = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"}
_NODE_ATTRS = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXPosition",
               "AXSize", "AXEnabled", "AXFocused", "AXChildren", "AXIdentifier")
_WINDOW_ATTRS = ("AXTitle", "AXPosition", "AXSize", "AXMinimized", "AXMain", "AXSubrole", "AXFullScreen")
# a window's text (app.desktop.pagetext): web content names its CSS classes, which is how code editors are recognised
_SNAP_ATTRS = ("AXRole", "AXSubrole", "AXValue", "AXTitle", "AXDescription", "AXPosition", "AXSize", "AXFocused",
               "AXDOMClassList", "AXChildren")
# a form's controls (app.autofill.forms): the label comes from the page's own <label> or aria-label (AXTitle), its type from
# what the browser calls it (AXRoleDescription: "email field", "telephone number field")
_FORM_ATTRS = ("AXRole", "AXSubrole", "AXRoleDescription", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue",
               "AXDOMIdentifier", "AXPosition", "AXSize", "AXEnabled", "AXRequired", "AXInvalid", "AXFocused", "AXChildren")
_FORM_CONTROLS = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField", "AXPopUpButton", "AXCheckBox", "AXRadioButton",
                  "AXDateTimeArea", "AXDateField", "AXTimeField", "AXButton", "AXLink"}
# Chromium/Electron apps (Chrome, Discord, Slack, VS Code, WhatsApp...) build their full accessibility tree only
# when an assistive app asks for it, like VoiceOver does.
_CHROMIUM = ("com.google.chrome", "com.microsoft.edgemac", "com.brave.browser", "company.thebrowser.browser",
             "com.vivaldi.vivaldi", "com.operasoftware.opera", "org.chromium.chromium")


_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"))


def _clean_marks(text: str) -> str:
    """Invisible direction marks (WhatsApp for Mac puts U+200E in every label): they only cost tokens and break matching."""
    return text.translate(_MARKS)


class AX:
    """One accessibility session (inside the helper)."""

    def __init__(self):
        self.L = lib()
        self.system = self.L.ax.AXUIElementCreateSystemWide()
        self.L.ax.AXUIElementSetMessagingTimeout(self.system, AX_TIMEOUT)
        self._apps: dict[int, int] = {}
        self._enhanced: set[int] = set()
        self._frames: dict[int, tuple] = {}  # window id -> frame before XENIO maximized it (for "restore")
        self._names = self.L.cf_array([self.L.cfstr(a) for a in _NODE_ATTRS])
        self._window_names = self.L.cf_array([self.L.cfstr(a) for a in _WINDOW_ATTRS])
        self._snap_names = self.L.cf_array([self.L.cfstr(a) for a in _SNAP_ATTRS])
        self._form_names = self.L.cf_array([self.L.cfstr(a) for a in _FORM_ATTRS])
        self._form_refs: dict[int, int] = {}  # the controls of the last form read: index -> element (retained)
        self._form_token = 0

    def require(self) -> None:
        if not self.L.ax.AXIsProcessTrusted():
            raise MacError(ACCESSIBILITY_STEP)

    # ---- raw attribute access --------------------------------------------------------------------------------

    def copy(self, el, name: str):
        out = _P()
        err = self.L.ax.AXUIElementCopyAttributeValue(el, self.L.cfstr(name), ctypes.byref(out))
        if err == _AX_API_DISABLED:
            raise MacError(ACCESSIBILITY_STEP)
        return out.value if err == AX_OK else None

    def get(self, el, name: str, keep_elements: bool = False):
        ref = self.copy(el, name)
        try:
            return self.L.to_py(ref, keep_elements)
        finally:
            self.L.release(ref)

    def get_many(self, el, names_array, names: tuple[str, ...], keep_elements: bool = False) -> dict:
        out = _P()
        if self.L.ax.AXUIElementCopyMultipleAttributeValues(el, names_array, 0, ctypes.byref(out)) != AX_OK or not out:
            return {}
        try:
            values = self.L.to_py(out.value, keep_elements) or []
        finally:
            self.L.release(out.value)
        return dict(zip(names, values))

    def set(self, el, name: str, value) -> bool:
        L = self.L
        if isinstance(value, bool):
            ref, owned = (L.k_true if value else L.k_false), False
        elif isinstance(value, tuple) and len(value) == 2 and name == "AXPosition":
            p = CGPoint(*value)
            ref, owned = L.ax.AXValueCreate(1, ctypes.byref(p)), True
        elif isinstance(value, tuple) and len(value) == 2 and name == "AXSize":
            s = CGSize(*value)
            ref, owned = L.ax.AXValueCreate(2, ctypes.byref(s)), True
        elif isinstance(value, str):
            ref, owned = L.new_cfstr(value), True
        else:
            raise MacError(f"unsupported value for {name}")
        try:
            return L.ax.AXUIElementSetAttributeValue(el, L.cfstr(name), ref) == AX_OK
        finally:
            if owned:
                L.release(ref)

    def act(self, el, action: str) -> bool:
        return self.L.ax.AXUIElementPerformAction(el, self.L.cfstr(action)) == AX_OK

    def app(self, pid: int) -> int:
        el = self._apps.get(pid)
        if el is None:
            el = self._apps[pid] = self.L.ax.AXUIElementCreateApplication(pid)
            self.L.ax.AXUIElementSetMessagingTimeout(el, AX_TIMEOUT)
        return el

    def window_id(self, el) -> int:
        if self.L.ax_window_id is None:
            return 0
        out = ctypes.c_uint32()
        return int(out.value) if self.L.ax_window_id(el, ctypes.byref(out)) == AX_OK else 0

    def pid_of(self, el) -> int:
        out = ctypes.c_int32()
        return int(out.value) if self.L.ax.AXUIElementGetPid(el, ctypes.byref(out)) == AX_OK else 0

    # ---- windows ---------------------------------------------------------------------------------------------

    def frontmost(self) -> tuple[int, int]:
        """(pid, window id) of the app and window the user is working in."""
        focused = self.copy(self.system, "AXFocusedApplication")
        pid = 0
        if focused:
            try:
                pid = self.pid_of(focused)
            finally:
                self.L.release(focused)
        if not pid:
            # measured on macOS 26: the system-wide AXFocusedApplication answers nothing to a background process (XENIO
            # inside Hermes), so every "is it in front now?" check failed. The window server's front-to-back order
            # does answer: the first normal window on screen belongs to the active app.
            # ...skipping windows of menu-bar and overlay apps (measured: a "Dynamic Island" notch app's window came
            # first while Safari kept the keyboard, and stopped XENIO's typing as if another app had taken over)
            front = next((w for w in cg_windows(on_screen_only=True) if w["layer"] == 0 and regular_app(int(w["pid"]))),
                         None)
            if front is None:
                return 0, 0
            pid = int(front["pid"])
        app = self.app(pid)  # cached, not released here
        window = self.copy(app, "AXFocusedWindow") or self.copy(app, "AXMainWindow")
        try:
            return pid, (self.window_id(window) if window else 0)
        finally:
            self.L.release(window)

    def app_windows(self, pid: int) -> list[tuple[int, dict]]:
        """[(retained AX window, facts)] for one app's standard windows and dialogs."""
        windows = self.get(self.app(pid), "AXWindows", keep_elements=True) or []
        out = []
        for el in windows:
            if not el:
                continue
            facts = self.get_many(el, self._window_names, _WINDOW_ATTRS)
            if facts.get("AXSubrole") not in (None, "AXStandardWindow", "AXDialog", "AXSystemDialog", "AXFloatingWindow"):
                self.L.release(el)
                continue
            facts["id"] = self.window_id(el)
            out.append((el, facts))
        return out

    def list_windows(self, include_hidden: bool = False) -> list[dict]:
        cg = [w for w in cg_windows() if w["layer"] == 0 and w["pid"] > 0]
        order = {w["id"]: i for i, w in enumerate(cg)}
        owners = {w["pid"]: w["owner"] for w in cg}
        front_pid, front_id = self.frontmost()
        out = []
        for pid, owner in owners.items():
            if pid == os.getpid():
                continue
            hidden = bool(self.get(self.app(pid), "AXHidden"))
            if hidden != include_hidden:
                continue
            bundle, ident = app_bundle(pid)
            for el, f in self.app_windows(pid):
                self.L.release(el)
                pos, size = f.get("AXPosition") or (0, 0), f.get("AXSize") or (0, 0)
                rect = (int(pos[0]), int(pos[1]), int(pos[0] + size[0]), int(pos[1] + size[1]))
                out.append({"id": f["id"], "title": f.get("AXTitle") or "", "app": owner, "pid": pid, "rect": rect,
                            "minimized": bool(f.get("AXMinimized")),
                            "maximized": bool(f.get("AXFullScreen")) or self._fills_screen(rect),
                            "foreground": pid == front_pid and f["id"] == front_id and not hidden,
                            "bundle_id": ident, "bundle": bundle})
        out.sort(key=lambda w: (w["minimized"], order.get(w["id"], 10 ** 6)))
        return out

    def _find_window(self, wid: int, pid: int = 0) -> tuple[int, int]:
        """(pid, retained AX window) for a CGWindowID."""
        pids = [pid] if pid else sorted({w["pid"] for w in cg_windows() if w["id"] == wid}) or \
            sorted({w["pid"] for w in cg_windows() if w["layer"] == 0})
        for p in pids:
            found = 0
            for el, f in self.app_windows(p):
                if f["id"] == wid and not found:
                    found = el
                else:
                    self.L.release(el)
            if found:
                return p, found
        raise MacError("that window no longer exists")

    def focus(self, wid: int, pid: int = 0, timeout: float = 2.0) -> bool:
        pid, el = self._find_window(wid, pid)
        try:
            app = self.app(pid)
            if self.get(app, "AXHidden"):
                self.set(app, "AXHidden", False)
            if self.get(el, "AXMinimized"):
                self.set(el, "AXMinimized", False)
            self.set(app, "AXFrontmost", True)
            self.act(el, "AXRaise")
            self.set(el, "AXMain", True)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self._is_in_front(pid, wid):
                    return True
                time.sleep(0.03)
            return self._is_in_front(pid, wid)
        finally:
            self.L.release(el)

    def _is_in_front(self, pid: int, wid: int) -> bool:
        """The window is in front. A panel that holds the keyboard without activating its app (XENIO's quick chat) moves what
        Accessibility calls front but not the window itself: measured 2026-11-02, every focus failed after 4 s while it was open."""
        if self.frontmost() == (pid, wid):
            return True
        first = next((w for w in cg_windows(on_screen_only=True) if w["layer"] == 0 and regular_app(int(w["pid"]))), None)
        return first is not None and int(first["id"]) == int(wid)

    def minimize(self, wid: int, pid: int = 0) -> bool:
        pid, el = self._find_window(wid, pid)
        try:
            self.set(el, "AXMinimized", True)
            return _poll(lambda: bool(self.get(el, "AXMinimized")))
        finally:
            self.L.release(el)

    def maximize(self, wid: int, pid: int = 0) -> bool:
        """Fill the screen the window is on (minus menu bar and Dock), like a double-click on its title bar."""
        pid, el = self._find_window(wid, pid)
        try:
            pos, size = self.get(el, "AXPosition"), self.get(el, "AXSize")
            if not pos or not size:
                return False
            frame = visible_frame((pos[0] + size[0] / 2, pos[1] + size[1] / 2))
            self._frames.setdefault(wid, (pos, size))
            self.set(el, "AXPosition", (frame[0], frame[1]))
            self.set(el, "AXSize", (frame[2], frame[3]))
            return _poll(lambda: self._fills_screen(self._rect(el)))
        finally:
            self.L.release(el)

    def restore(self, wid: int, pid: int = 0) -> bool:
        pid, el = self._find_window(wid, pid)
        try:
            if self.get(el, "AXMinimized"):
                self.set(el, "AXMinimized", False)
            if self.get(el, "AXFullScreen"):
                self.set(el, "AXFullScreen", False)
            previous = self._frames.pop(wid, None)
            if previous:
                self.set(el, "AXPosition", tuple(previous[0]))
                self.set(el, "AXSize", tuple(previous[1]))
            return _poll(lambda: not self.get(el, "AXMinimized") and not self.get(el, "AXFullScreen"))
        finally:
            self.L.release(el)

    def close(self, wid: int, pid: int = 0, timeout: float = 3.0) -> str:
        """Press the window's close button (exactly what a click on the red button does): the app may ask to save."""
        pid, el = self._find_window(wid, pid)
        try:
            button = self.copy(el, "AXCloseButton")
            if not button:
                return "still open"
            try:
                self.act(button, "AXPress")
            finally:
                self.L.release(button)
        finally:
            self.L.release(el)
        gone = _poll(lambda: wid not in self._window_ids(pid), timeout)
        return "closed" if gone else "still open"

    def unhide(self, pid: int) -> bool:
        app = self.app(pid)
        self.set(app, "AXHidden", False)
        return _poll(lambda: not self.get(app, "AXHidden"))

    def fullscreen(self, wid: int, pid: int = 0, set_to: bool | None = None, timeout: float = 3.0) -> dict:
        """Whether the window is in full screen: the system's own full screen (its own Space), or a page's full screen
        that covers a whole display. ``set_to`` enters or leaves the system's full screen and waits for it.
        Measured in Safari: an Esc the page does not use (no completion list open) ends full screen."""
        pid, el = self._find_window(wid, pid)
        try:
            def state() -> bool:
                if self.get(el, "AXFullScreen"):
                    return True
                if not self.get(el, "AXTitle"):
                    return False  # Finder's desktop also covers the display (measured): a page is a titled window
                x1, y1, x2, y2 = self._rect(el)
                return any(abs(x1 - dx) <= 2 and abs(y1 - dy) <= 2 and abs(x2 - (dx + dw)) <= 2 and abs(y2 - (dy + dh)) <= 2
                           for dx, dy, dw, dh in displays())

            if set_to is not None and state() != set_to:
                self.set(el, "AXFullScreen", bool(set_to))
                if _poll(lambda: state() == set_to, timeout):
                    time.sleep(0.8)  # the Space animation: keys sent during it are lost
            system = bool(self.get(el, "AXFullScreen"))
            return {"fullscreen": state(), "kind": "system" if system else "page" if state() else None}
        finally:
            self.L.release(el)

    def press(self, wid: int, name: str, max_nodes: int = 4000, budget: float = 3.0) -> dict:
        """Press the enabled button named exactly ``name`` the way VoiceOver does (AXPress): it works wherever the
        button is - scrolled out of view, or under the Dock when the window is not in full screen (measured: Compile &
        Run sat at y=933 of a 956-point screen)."""
        want = " ".join(str(name or "").lower().split())
        pid, root = self._find_window(wid)
        queue, seen = [root], 0
        deadline = time.monotonic() + budget
        try:
            while queue and seen < max_nodes and time.monotonic() < deadline:
                el = queue.pop(0)
                seen += 1
                f = self.get_many(el, self._names, _NODE_ATTRS, keep_elements=True)
                children = f.pop("AXChildren", None) or []
                info = self.describe(f)
                if info["type"] == "button" and info["enabled"] and " ".join(info["name"].lower().split()) == want:
                    pressed = self.act(el, "AXPress")
                    self.L.release(el)
                    for child in children:
                        self.L.release(child)
                    return {"found": True, "pressed": pressed, "name": info["name"]}
                self.L.release(el)
                for child in children:
                    if child and len(queue) < max_nodes:
                        queue.append(child)
                    else:
                        self.L.release(child)
        finally:
            for el in queue:
                self.L.release(el)
        return {"found": False, "pressed": False}

    def _window_ids(self, pid: int) -> set[int]:
        ids = set()
        for el, f in self.app_windows(pid):
            self.L.release(el)
            ids.add(f["id"])
        return ids

    def _rect(self, el) -> tuple[int, int, int, int]:
        pos, size = self.get(el, "AXPosition") or (0, 0), self.get(el, "AXSize") or (0, 0)
        return int(pos[0]), int(pos[1]), int(pos[0] + size[0]), int(pos[1] + size[1])

    @staticmethod
    def _fills_screen(rect) -> bool:
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        try:
            fx, fy, fw, fh = visible_frame((cx, cy))
        except Exception:  # noqa: BLE001
            return False
        return abs(rect[0] - fx) <= 8 and abs(rect[1] - fy) <= 8 and rect[2] - rect[0] >= fw - 16 and rect[3] - rect[1] >= fh - 16

    # ---- controls --------------------------------------------------------------------------------------------

    def _enhance(self, pid: int) -> None:
        """Ask Chromium/Electron apps for their full tree once (what VoiceOver does). Harmless for other apps."""
        if pid in self._enhanced:
            return
        self._enhanced.add(pid)
        app = self.app(pid)
        self.set(app, "AXManualAccessibility", True)  # Electron
        if app_bundle(pid)[1].lower() in _CHROMIUM:
            self.set(app, "AXEnhancedUserInterface", True)
        time.sleep(0.15)  # the app builds the tree asynchronously

    def describe(self, f: dict) -> dict:
        role, sub = str(f.get("AXRole") or ""), str(f.get("AXSubrole") or "")
        kind = _SUBROLES.get(sub) or ROLES.get(role) or role.removeprefix("AX").lower() or "unknown"
        is_password = sub == "AXSecureTextField" or role == "AXSecureTextField"
        name = f.get("AXTitle") or f.get("AXDescription") or ""
        value = f.get("AXValue")
        if not name and role in _TEXT_ROLES and isinstance(value, str):
            name = value
        if not name and role in _FIELD_ROLES:
            name = f.get("AXPlaceholderValue") or ""
        name = " ".join(str(name).split())[:200]
        pos, size = f.get("AXPosition") or (0, 0), f.get("AXSize") or (0, 0)
        rect = [int(pos[0]), int(pos[1]), int(pos[0] + size[0]), int(pos[1] + size[1])]
        return {"name": name, "type": kind, "class": f"{role}/{sub}" if sub else role,
                "automation_id": str(f.get("AXIdentifier") or "")[:80], "rect": rect,
                "center": [(rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2],
                "enabled": f.get("AXEnabled") is not False, "focused": bool(f.get("AXFocused")),
                "is_password": is_password, "offscreen": size[0] <= 0 or size[1] <= 0}

    def find(self, wid: int, query: str, limit: int = 8, max_nodes: int = 2500, budget: float = 2.5) -> dict:
        """Breadth-first over one window's controls; named, visible controls scored against ``query``."""
        from app.desktop.common import score_name

        pid, root = self._find_window(wid)
        self._enhance(pid)
        queue, seen, results = [root], 0, []
        deadline = time.monotonic() + budget
        try:
            while queue and seen < max_nodes and time.monotonic() < deadline:
                el = queue.pop(0)
                seen += 1
                f = self.get_many(el, self._names, _NODE_ATTRS, keep_elements=True)
                children = f.pop("AXChildren", None) or []
                self.L.release(el)
                info = self.describe(f)
                if info["name"] and not info["offscreen"]:
                    score = score_name(query, info["name"]) if query else 0.5
                    if score > 0:
                        results.append((score, info))
                for child in children:
                    if child and len(queue) < max_nodes:
                        queue.append(child)
                    else:
                        self.L.release(child)
        finally:
            for el in queue:
                self.L.release(el)
        results.sort(key=lambda si: -si[0])
        return {"found": bool(results), "scanned": seen, "complete": not queue,
                "elements": [dict(info, score=round(score, 2)) for score, info in results[:limit]]}

    def screen_state(self, wid: int = 0, pid: int = 0, max_nodes: int = 3000, budget: float = 0.6, limit: int = 160,
                     text_chars: int = 1600) -> dict:
        """What the real-time agent (app/realtime) sees of one window in ONE round trip: the app, the window, the focused
        control, and the visible controls in document order, each with its frame. Unnamed links and buttons take the text
        inside them ("Sign in" in a <a><span>). Password values are never read. Depth first, capped in nodes and time."""
        if not wid:
            pid, wid = self.frontmost()
        if not wid:
            return {"pid": pid, "id": 0, "elements": [], "text": "", "complete": True}
        pid, root = self._find_window(wid, pid)
        self._enhance(pid)
        try:
            win = self.get_many(root, self._window_names, _WINDOW_ATTRS)
        except Exception:  # noqa: BLE001
            win = {}
        pos, size = win.get("AXPosition") or (0, 0), win.get("AXSize") or (0, 0)
        wrect = (int(pos[0]), int(pos[1]), int(pos[0] + size[0]), int(pos[1] + size[1]))
        deadline = time.monotonic() + budget
        state = {"seen": 0, "complete": True, "chars": 0}
        elements: list[dict] = []
        texts: list[str] = []
        focused: dict | None = None
        actionable = ("button", "link", "edit", "checkbox", "radiobutton", "combobox", "tabitem", "menuitem", "listitem",
                      "treeitem", "dataitem", "slider", "tab")

        def visible(r) -> bool:
            return r[2] - r[0] > 1 and r[3] - r[1] > 1 and r[2] > wrect[0] and r[0] < wrect[2] and r[3] > wrect[1] \
                and r[1] < wrect[3]

        def visit(el, depth: int) -> str:
            """Returns the visible text under ``el`` (for a parent without a name of its own)."""
            if state["seen"] >= max_nodes or time.monotonic() > deadline:
                state["complete"] = False
                self.L.release(el)
                return ""
            state["seen"] += 1
            f = self.get_many(el, self._names, _NODE_ATTRS, keep_elements=True)
            kids = f.pop("AXChildren", None) or []
            self.L.release(el)
            info = self.describe(f)
            role = str(f.get("AXRole") or "")
            r = info["rect"]
            shown = visible(r)
            entry = None
            if shown and (info["type"] in actionable or role in _FIELD_ROLES) and info["enabled"]:
                entry = {"role": info["type"], "name": _clean_marks(info["name"]), "rect": r, "center": info["center"],
                         "focused": info["focused"], "pw": info["is_password"]}
                if role in _FIELD_ROLES or info["type"] in ("checkbox", "radiobutton", "slider", "combobox"):
                    value = f.get("AXValue")
                    if role in ("AXCheckBox", "AXRadioButton") and isinstance(value, (bool, int)):
                        entry["value"] = "on" if value else "off"
                    elif not info["is_password"] and isinstance(value, (str, int, float)) and not isinstance(value, bool):
                        entry["value"] = _clean_marks(str(value))[:80]
                    if not info["name"] and f.get("AXPlaceholderValue"):
                        entry["name"] = str(f.get("AXPlaceholderValue"))[:80]
                elements.append(entry)
            own = ""
            if role in ("AXStaticText", "AXHeading") and shown:
                value = f.get("AXValue") if role == "AXStaticText" else (f.get("AXTitle") or f.get("AXValue") or info["name"])
                if isinstance(value, str) and value.strip():
                    own = _clean_marks(" ".join(value.split()))[:300]
            inner = []
            for i, child in enumerate(kids):
                if not child:
                    continue
                if depth < 60:
                    got = visit(child, depth + 1)
                    if got and sum(len(x) for x in inner) < 120:
                        inner.append(got)
                else:
                    self.L.release(child)
            under = own or " ".join(inner)
            if entry is not None:
                if not entry["name"] and under:
                    entry["name"] = under[:100]
                if entry["focused"]:
                    nonlocal_focus[0] = entry
            elif own and state["chars"] < text_chars:
                texts.append(own)
                state["chars"] += len(own) + 1
            return under[:200]

        nonlocal_focus: list[dict | None] = [None]
        visit(root, 0)
        focused = nonlocal_focus[0]
        bundle, ident = app_bundle(pid)
        out = [e for e in elements if e["name"] or e["role"] in ("edit", "combobox") or e.get("value")][:limit]
        return {"pid": pid, "id": wid, "app": bundle, "bundle_id": ident, "title": str(win.get("AXTitle") or "")[:200],
                "rect": list(wrect), "elements": out, "focused": focused, "text": "\n".join(texts)[:text_chars],
                "scanned": state["seen"], "complete": state["complete"]}

    def chat_snapshot(self, wid: int, max_nodes: int = 2500, budget: float = 0.9) -> dict:
        """One window's texts and text boxes with where they are (x, y, width, height), breadth-first and time-capped: what a chat
        app shows (app.live.chats.AppChat). Read only."""
        pid, root = self._find_window(wid)
        self._enhance(pid)
        queue, seen, nodes = [root], 0, []
        deadline = time.monotonic() + budget
        try:
            while queue and seen < max_nodes and time.monotonic() < deadline:
                el = queue.pop(0)
                seen += 1
                f = self.get_many(el, self._names, _NODE_ATTRS, keep_elements=True)
                children = f.pop("AXChildren", None) or []
                self.L.release(el)
                role = str(f.get("AXRole") or "")
                if role in ("AXStaticText", "AXTextArea", "AXTextField", "AXHeading", "AXCell", "AXGroup"):
                    pos, size = f.get("AXPosition") or (0, 0), f.get("AXSize") or (0, 0)
                    value = f.get("AXValue")
                    text = value if isinstance(value, str) else ""
                    name = str(f.get("AXTitle") or f.get("AXDescription") or "")
                    if size[0] > 0 and size[1] > 0 and (text or name or role in ("AXTextArea", "AXTextField")):
                        nodes.append({"role": role, "text": text[:4000], "name": name[:400], "focused": bool(f.get("AXFocused")),
                                      "rect": [int(pos[0]), int(pos[1]), int(size[0]), int(size[1])]})
                for child in children:
                    if child and len(queue) < max_nodes:
                        queue.append(child)
                    else:
                        self.L.release(child)
        finally:
            for el in queue:
                self.L.release(el)
        return {"tree": {"role": "AXWindow", "kids": nodes}, "count": seen, "complete": not queue, "pid": pid}

    def _parents(self, el, depth: int = 3) -> list[str]:
        names, current = [], self.L.cf.CFRetain(el)
        try:
            for _ in range(depth):
                parent = self.copy(current, "AXParent")
                self.L.release(current)
                current = parent
                if not current:
                    break
                name = self.get(current, "AXTitle") or self.get(current, "AXDescription")
                if name:
                    names.append(str(name)[:120])
        finally:
            self.L.release(current)
        return names

    def at(self, x: float, y: float) -> dict:
        out = _P()
        if self.L.ax.AXUIElementCopyElementAtPosition(self.system, float(x), float(y), ctypes.byref(out)) != AX_OK or not out:
            return {"found": False}
        try:
            info = self.describe(self.get_many(out.value, self._names, _NODE_ATTRS))
            return {"found": True, **info, "pid": self.pid_of(out.value), "parents": self._parents(out.value)}
        finally:
            self.L.release(out.value)

    def focused(self, with_value: bool = False) -> dict:
        el = self.copy(self.system, "AXFocusedUIElement")
        if not el:
            return {"found": False}
        try:
            f = self.get_many(el, self._names, _NODE_ATTRS)
            f.pop("AXChildren", None)
            info = {"found": True, **self.describe(f), "pid": self.pid_of(el)}
            if with_value and not info["is_password"]:
                value = f.get("AXValue")
                info["value"] = value[:4000] if isinstance(value, str) else None
            return info
        finally:
            self.L.release(el)

    # ---- a window's text and its code editor (app.desktop.pagetext) ---------------------------------------------

    def snapshot(self, wid: int, max_nodes: int = 8000, budget: float = 3.0, keep_inputs: bool = False):
        """The window's tree as nested dicts (depth first, document order). ``keep_inputs``: text inputs keep their
        element as ``ref`` (retained; release with ``release_refs``). Returns (tree, nodes read, complete, pid)."""
        pid, root = self._find_window(wid)
        self._enhance(pid)
        deadline = time.monotonic() + budget
        state = {"count": 0, "complete": True}

        def visit(el, depth: int) -> dict:
            state["count"] += 1
            f = self.get_many(el, self._snap_names, _SNAP_ATTRS, keep_elements=True)
            kids = f.pop("AXChildren", None) or []
            pos, size = f.get("AXPosition"), f.get("AXSize")
            value, classes = f.get("AXValue"), f.get("AXDOMClassList")
            node = {"role": str(f.get("AXRole") or ""), "sub": str(f.get("AXSubrole") or ""),
                    "text": value if isinstance(value, str) else None,
                    "name": str(f.get("AXTitle") or f.get("AXDescription") or ""),
                    "rect": [pos[0], pos[1], size[0], size[1]] if pos and size else None,
                    "cls": [str(c) for c in classes] if isinstance(classes, list) else [],
                    "focused": bool(f.get("AXFocused")), "kids": []}
            if node["sub"] == "AXSecureTextField":
                node["text"] = None  # never read
            if keep_inputs and node["role"] in ("AXTextArea", "AXTextField"):
                node["ref"] = self.L.cf.CFRetain(el)
            for kid in kids:
                if state["count"] < max_nodes and depth < 120 and time.monotonic() < deadline:
                    node["kids"].append(visit(kid, depth + 1))
                else:
                    state["complete"] = False
                self.L.release(kid)
            return node

        try:
            tree = visit(root, 0)
        finally:
            self.L.release(root)
        return tree, state["count"], state["complete"], pid

    def release_refs(self, node: dict) -> None:
        stack = [node]
        while stack:
            n = stack.pop()
            if n.get("ref"):
                self.L.release(n.pop("ref"))
            stack.extend(n.get("kids") or [])

    @staticmethod
    def _public_editor(e: dict) -> dict:
        return {k: e[k] for k in ("kind", "focused", "rect", "click", "lines", "text")}

    def read_text(self, wid: int, max_chars: int = 60000, max_nodes: int = 8000, budget: float = 3.0) -> dict:
        from app.desktop import pagetext

        started = time.monotonic()
        tree, count, complete, _ = self.snapshot(wid, max_nodes, budget)
        page = pagetext.document(tree)
        text = pagetext.render(page)
        found = [self._public_editor(e) for e in pagetext.editors(page)]
        return {"text": text[:max_chars], "chars": len(text), "truncated": len(text) > max_chars, "complete": complete,
                "nodes": count, "web_page": page is not tree, "editors": found[:3],
                "ms": int((time.monotonic() - started) * 1000)}

    # ---- forms (app.autofill): read every control once, then act on each by its index, with no second walk ---------------

    def _drop_form(self) -> None:
        for el in self._form_refs.values():
            self.L.release(el)
        self._form_refs = {}

    def _walk_for(self, wid: int, wanted, max_nodes: int, budget: float):
        """The first control in this window that ``wanted(info, fields)`` says yes to, retained for the caller, with its centre."""
        pid, root = self._find_window(wid)
        queue, seen = [root], 0
        deadline = time.monotonic() + budget
        found = None
        while queue and seen < max_nodes and time.monotonic() < deadline and found is None:
            el = queue.pop(0)
            seen += 1
            f = self.get_many(el, self._names, _NODE_ATTRS, keep_elements=True)
            children = f.pop("AXChildren", None) or []
            info = self.describe(f)
            if wanted(info, f):
                found = (el, info)
            else:
                self.L.release(el)
            for child in children:
                if child and found is None and len(queue) < max_nodes:
                    queue.append(child)
                else:
                    self.L.release(child)
        for rest in queue:
            self.L.release(rest)
        return found

    def background_press(self, wid: int, name: str, max_nodes: int = 4000, budget: float = 3.0) -> dict:
        """Press a named control, however far back its window is. The way VoiceOver does it: the mouse does not move, nothing comes to the front, and you can carry on with what you are doing."""
        want = " ".join(str(name or "").lower().split())
        hit = self._walk_for(wid, lambda info, f: info["enabled"] and info["type"] in ("button", "checkbox", "radiobutton", "menuitem", "hyperlink", "tabitem", "listitem", "combobox") and " ".join(info["name"].lower().split()) == want, max_nodes, budget)
        if hit is None:
            return {"found": False, "pressed": False}
        el, info = hit
        try:
            return {"found": True, "pressed": bool(self.act(el, "AXPress")), "name": info["name"], "type": info["type"], "center": info.get("center")}
        finally:
            self.L.release(el)

    def background_fill(self, wid: int, name: str, text: str, max_nodes: int = 4000, budget: float = 3.0) -> dict:
        """Put text in a named box without focusing it, then read it back. Some web pages say yes and do nothing without focus: the reading back is how that gets caught. Never a password box."""
        want = " ".join(str(name or "").lower().split())

        def fits(info: dict, fields: dict) -> bool:
            if info["type"] not in ("edit", "document", "combobox") or fields.get("AXSubrole") == "AXSecureTextField":
                return False
            names = [" ".join(str(fields.get(k) or "").lower().split()) for k in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXIdentifier")]
            return want in names or " ".join(info["name"].lower().split()) == want

        hit = self._walk_for(wid, fits, max_nodes, budget)
        if hit is None:
            return {"found": False, "set": False}
        el, info = hit
        try:
            accepted = self.set(el, "AXValue", str(text))
            got = self.get(el, "AXValue") if accepted else None
            return {"found": True, "set": bool(accepted) and str(got) == str(text), "name": info["name"], "center": info.get("center")}
        finally:
            self.L.release(el)

    def background_read(self, wid: int, name: str, max_nodes: int = 4000, budget: float = 3.0) -> dict:
        want = " ".join(str(name or "").lower().split())
        hit = self._walk_for(wid, lambda info, f: f.get("AXSubrole") != "AXSecureTextField" and want in " ".join(str(f.get(k) or "").lower() for k in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXIdentifier", "AXValue")), max_nodes, budget)
        if hit is None:
            return {"found": False}
        el, info = hit
        try:
            value = self.get(el, "AXValue")
            return {"found": True, "value": value if isinstance(value, (str, int, float)) else None, "name": info["name"]}
        finally:
            self.L.release(el)

    def form_scan(self, wid: int, max_nodes: int = 8000, budget: float = 3.0) -> dict:
        """The window's page (or the window) as a flat list in document order: controls with an index for ``form_*``, and
        the headings and text around them, from which labels come. A secure field's value is never read."""
        started = time.monotonic()
        pid, root = self._find_window(wid)
        self._enhance(pid)
        self._drop_form()
        self._form_token += 1
        nodes: list[dict] = []
        state = {"count": 0, "complete": True, "web": None, "url": None}
        deadline = started + budget

        def rect_of(f: dict) -> list[float] | None:
            pos, size = f.get("AXPosition"), f.get("AXSize")
            return [pos[0], pos[1], size[0], size[1]] if pos and size else None

        def visit(el, depth: int, group: str, hidden: bool, group_required: bool = False, in_control: bool = False) -> None:
            state["count"] += 1
            f = self.get_many(el, self._form_names, _FORM_ATTRS, keep_elements=True)
            kids = f.pop("AXChildren", None) or []
            role, sub = str(f.get("AXRole") or ""), str(f.get("AXSubrole") or "")
            rect = rect_of(f)
            # a box with no area hides what is inside it (measured: Safari reports a field inside "height: 0" at full size)
            empty = rect is not None and (rect[2] <= 0 or rect[3] <= 0) and role in ("AXGroup", "AXGenericElement", "AXSection")
            hidden = hidden or empty
            title, desc = str(f.get("AXTitle") or ""), str(f.get("AXDescription") or "")
            # a question: a fieldset, a radio group, or (Google Forms' tick boxes) a named list
            if sub in ("AXFieldset", "AXApplicationGroup") or role == "AXRadioGroup" or (role == "AXList" and sub == "AXContentList" and (title or desc)):
                group = title or desc or group
                group_required = bool(f.get("AXRequired")) or (group_required and sub != "AXContentList")
            listbox = role == "AXList" and sub != "AXContentList" and bool(title or desc)  # a page's own list (role=listbox)
            if role in _FORM_CONTROLS or listbox:
                index = len(self._form_refs)
                self._form_refs[index] = self.L.cf.CFRetain(el)
                value = f.get("AXValue")
                secure = sub == "AXSecureTextField"
                options = None
                if listbox:  # its options are in the tree even while closed (measured, Google Forms), the chosen one selected
                    shown = [(" ".join(str(self.get(k, "AXTitle") or self.get(k, "AXValue") or "").split()), self.get(k, "AXSelected") is True) for k in kids]
                    options = [n for n, _ in shown if n]
                    value = next((n for n, chosen in shown if chosen and n), options[0] if options else "")
                nodes.append({"i": index, "role": "AXListBox" if listbox else role, "sub": sub, **({"options": options} if listbox else {}), "what": str(f.get("AXRoleDescription") or ""), "title": title,
                              "desc": desc, "value": None if secure else (value if isinstance(value, (str, int, float)) else None),
                              "placeholder": str(f.get("AXPlaceholderValue") or ""), "dom_id": str(f.get("AXDOMIdentifier") or ""),
                              "rect": rect, "enabled": f.get("AXEnabled") is not False, "required": f.get("AXRequired") is True or group_required,
                              "invalid": str(f.get("AXInvalid") or "") not in ("", "false", "False", "0"), "focused": bool(f.get("AXFocused")),
                              "secure": secure, "hidden": hidden, "group": group, "depth": depth})
            elif role in ("AXStaticText", "AXHeading"):
                text = value = f.get("AXValue") if isinstance(f.get("AXValue"), str) else title
                if text and str(text).strip():
                    nodes.append({"role": role, "text": " ".join(str(text).split())[:300], "rect": rect, "hidden": hidden, "depth": depth,
                                  "plain": not in_control})
            elif role == "AXWebArea" and state["web"] is None:
                state["web"] = rect
                state["url"] = self.get(el, "AXURL")
                nodes.clear()  # the browser's own toolbar is not the page
                self._drop_form()
            for kid in kids:
                if state["count"] < max_nodes and depth < 120 and time.monotonic() < deadline:
                    visit(kid, depth + 1, group, hidden, group_required, in_control or role in _FORM_CONTROLS or listbox)
                else:
                    state["complete"] = False
                self.L.release(kid)

        try:
            visit(root, 0, "", False)
        finally:
            self.L.release(root)
        return {"token": self._form_token, "nodes": nodes, "complete": state["complete"], "web_area": state["web"],
                "url": state["url"] if isinstance(state["url"], str) else "", "count": state["count"], "pid": pid,
                "ms": int((time.monotonic() - started) * 1000)}

    # ---- the browser's own controls (app.desktop.browser): outside the page ---------------------------------------------

    def _chrome_controls(self, wid: int, role: str, limit: int = 600) -> list:
        """Retained elements with this role in the window, not looking inside the page."""
        _, root = self._find_window(wid)
        found, queue, seen = [], [root], 0
        while queue and seen < limit:
            el = queue.pop(0)
            seen += 1
            kind = self.get(el, "AXRole")
            if kind == role:
                found.append(self.L.cf.CFRetain(el))
            if kind != "AXWebArea":
                queue.extend(self.get(el, "AXChildren", keep_elements=True) or [])
            self.L.release(el)
        for el in queue:
            self.L.release(el)
        return found

    def browser_tabs(self, wid: int) -> dict:
        tabs = self._chrome_controls(wid, "AXRadioButton")
        try:
            return {"tabs": [str(self.get(t, "AXTitle") or self.get(t, "AXDescription") or "") for t in tabs]}
        finally:
            for t in tabs:
                self.L.release(t)

    def browser_tab(self, wid: int, name: str) -> dict:
        want = " ".join(str(name or "").lower().split())
        tabs = self._chrome_controls(wid, "AXRadioButton")
        try:
            titles = [" ".join(str(self.get(t, "AXTitle") or "").lower().split()) for t in tabs]
            match = [t for t, title in zip(tabs, titles) if title == want] or [t for t, title in zip(tabs, titles) if want and want in title]
            return {"pressed": bool(self.act(match[0], "AXPress"))} if len(match) == 1 else {"pressed": False}
        finally:
            for t in tabs:
                self.L.release(t)

    def browser_button(self, wid: int, action: str) -> dict:
        """Back, forward, reload in the window's toolbar: the same whichever Space or app is in front."""
        words = {"back": ("back", "go back"), "forward": ("forward", "go forward"),
                 "reload": ("reload this page", "reload", "reload page")}[action]
        buttons = self._chrome_controls(wid, "AXButton")
        try:
            for button in buttons:
                name = " ".join(str(self.get(button, "AXDescription") or self.get(button, "AXTitle") or "").lower().split())
                if name in words and self.get(button, "AXEnabled") is not False:
                    return {"pressed": bool(self.act(button, "AXPress"))}
            return {"pressed": False}
        finally:
            for button in buttons:
                self.L.release(button)

    def _form_el(self, token: int, index: int):
        el = self._form_refs.get(int(index)) if int(token) == self._form_token else None
        if el is None:
            raise MacError("STALE: the form changed: read it again")
        return el

    def form_read(self, token: int, index: int) -> dict:
        """What a control holds now. ``alive`` false when it is gone from the page."""
        el = self._form_el(token, index)
        role = self.get(el, "AXRole")
        if not role:
            return {"alive": False, "value": None}
        if self.get(el, "AXSubrole") == "AXSecureTextField":
            return {"alive": True, "value": None}
        value = self.get(el, "AXValue")
        return {"alive": True, "value": value if isinstance(value, (str, int, float)) else None,
                "invalid": str(self.get(el, "AXInvalid") or "") not in ("", "false", "False", "0")}

    def form_set(self, token: int, index: int, text: str, blur: bool = False) -> dict:
        """Put text into a field: focus it, then set its value (measured in Safari: without the focus the call succeeds and
        nothing happens; with it the page gets its input and change events). Focusing brings the app to the front."""
        el = self._form_el(token, index)
        if self.get(el, "AXSubrole") == "AXSecureTextField":
            raise MacError("REFUSED: a password field")
        started = time.monotonic()
        focused = self.set(el, "AXFocused", True) and _poll(lambda: self.get(el, "AXFocused") is True, 0.5)
        accepted = self.set(el, "AXValue", str(text))
        got = None
        if accepted:  # the page may take a moment to take it
            want = str(text)
            def stuck():
                nonlocal got
                got = self.get(el, "AXValue")
                return got == want
            _poll(stuck, 0.25)
        if blur:
            self.set(el, "AXFocused", False)
        return {"focused": bool(focused), "accepted": bool(accepted), "value": got if isinstance(got, str) else None,
                "ms": int((time.monotonic() - started) * 1000)}

    _NOT_PRESSED = ("AXWebArea", "AXWindow", "AXApplication", "AXScrollArea", "AXSplitGroup", "AXSplitter", "AXMenuBar", "AXToolbar")

    def _offers_press(self, el) -> bool:
        """It says it can be pressed (unknown counts as no: a guess here would press the wrong thing)."""
        out = _P()
        if self.L.ax.AXUIElementCopyActionNames(el, ctypes.byref(out)) != AX_OK or not out:
            return False
        try:
            return "AXPress" in (self.L.to_py(out.value) or [])
        finally:
            self.L.release(out.value)

    def press_at(self, x: float, y: float, climb: int = 4) -> dict:
        """The control under a point on the screen, pressed the way VoiceOver does: the mouse does not move and the user's
        cursor stays theirs. The thing under the point (a word in a link, an icon in a button) or the nearest of up to
        ``climb`` enclosing elements that says it can be pressed; never a whole page or window."""
        out = _P()
        if self.L.ax.AXUIElementCopyElementAtPosition(self.system, float(x), float(y), ctypes.byref(out)) != AX_OK or not out:
            return {"pressed": False, "found": False}
        held = [out.value]
        try:
            el = out.value
            for _ in range(climb + 1):
                role = self.get(el, "AXRole")
                if role in self._NOT_PRESSED:
                    break
                if self._offers_press(el):
                    info = self.describe(self.get_many(el, self._names, _NODE_ATTRS))
                    return {"pressed": bool(self.act(el, "AXPress")), "found": True, "name": info.get("name"), "type": info.get("type")}
                parent = self.copy(el, "AXParent")
                if not parent:
                    break
                held.append(parent)
                el = parent
            return {"pressed": False, "found": True}
        finally:
            for h in held:
                self.L.release(h)

    def _can_press(self, el) -> bool:
        out = _P()
        if self.L.ax.AXUIElementCopyActionNames(el, ctypes.byref(out)) != AX_OK or not out:
            return True  # not known: try it, and the value will tell
        try:
            return "AXPress" in (self.L.to_py(out.value) or [])
        finally:
            self.L.release(out.value)

    def form_press(self, token: int, index: int) -> dict:
        """A checkbox, radio button, button or link, pressed the way VoiceOver does: no mouse, no focus taken. The page may take
        a moment to answer. ``can_press`` false: this control has no such action (measured: Google Forms' radio buttons say
        yes to AXPress and do nothing; they offer no AXPress at all, and take focus and Space)."""
        el = self._form_el(token, index)
        if not self._can_press(el):
            return {"pressed": False, "can_press": False, "value": self.get(el, "AXValue")}
        before = self.get(el, "AXValue")
        pressed = self.act(el, "AXPress")
        got = before
        if pressed and self.get(el, "AXRole") in ("AXCheckBox", "AXRadioButton"):
            def changed():
                nonlocal got
                got = self.get(el, "AXValue")
                return got != before
            _poll(changed, 0.35)
        else:
            got = self.get(el, "AXValue")
        return {"pressed": bool(pressed), "can_press": True, "value": got if isinstance(got, (int, float, str)) else None}

    def form_point(self, token: int, index: int) -> dict:
        """Where a control is on screen, scrolled into view first: for a real click, when nothing else moved it."""
        el = self._form_el(token, index)
        self.act(el, "AXScrollToVisible")
        time.sleep(0.15)
        pos, size = self.get(el, "AXPosition"), self.get(el, "AXSize")
        return {"point": [int(pos[0] + size[0] / 2), int(pos[1] + size[1] / 2)] if pos and size else None}

    def form_space(self, token: int, index: int) -> dict:
        """Focus and the Space key, as a person using the keyboard would. The caller has made sure the window is in front."""
        el = self._form_el(token, index)
        before = self.get(el, "AXValue")
        if not (self.set(el, "AXFocused", True) and _poll(lambda: self.get(el, "AXFocused") is True, 0.4)):
            return {"focused": False, "value": before}
        for down in (True, False):
            post(key_event(KVK_SPACE, down))
        got = before

        def changed():
            nonlocal got
            got = self.get(el, "AXValue")
            return got != before
        _poll(changed, 0.35)
        return {"focused": True, "value": got if isinstance(got, (int, float, str)) else None}

    def _keys(self, text: str) -> None:
        """One key event per character: a date's parts and a list's type-ahead take a key at a time (measured: "31" as one
        event left the day at 3)."""
        for ch in text:
            units = list(struct.unpack(f"<{len(ch.encode('utf-16-le')) // 2}H", ch.encode("utf-16-le")))
            for down in (True, False):
                post(unicode_event(units, down))
            time.sleep(0.012)

    def form_type_ahead(self, token: int, index: int, text: str) -> dict:
        """A <select>: focused, then its option's name typed (measured in WebKit: the menu does not open through accessibility,
        and its options are not in the tree; typing chooses the option and the page gets its input and change events).
        The caller has made sure the window is in front, so the keys arrive here."""
        el = self._form_el(token, index)
        focused = self.set(el, "AXFocused", True) and _poll(lambda: self.get(el, "AXFocused") is True, 0.5)
        if not focused:
            return {"focused": False, "value": self.get(el, "AXValue")}
        self._keys(str(text))
        time.sleep(0.05)
        value = self.get(el, "AXValue")
        return {"focused": True, "value": value if isinstance(value, str) else None}

    def form_date(self, token: int, index: int, year: int, month: int, day: int) -> dict:
        """A native date field: its parts are named controls (day, month, year) whatever order the Mac's region shows them
        in. Each is focused and given its digits, then read back."""
        el = self._form_el(token, index)
        parts: dict[str, int] = {}

        def collect(node, depth: int = 0) -> None:
            for kid in self.get(node, "AXChildren", keep_elements=True) or []:
                role = self.get(kid, "AXRole")
                name = str(self.get(kid, "AXTitle") or self.get(kid, "AXDescription") or "").lower()
                if role == "AXIncrementor" and name in ("day", "month", "year"):
                    parts[name] = kid
                    continue
                if depth < 4:
                    collect(kid, depth + 1)
                self.L.release(kid)

        collect(el)
        try:
            if set(parts) != {"day", "month", "year"}:
                return {"parts": sorted(parts), "verified": False}
            wanted = {"day": (day, f"{day:02d}"), "month": (month, f"{month:02d}"), "year": (year, f"{year:04d}")}
            got = {}
            for name, (number, digits) in wanted.items():
                self.set(parts[name], "AXFocused", True)
                _poll(lambda n=name: self.get(parts[n], "AXFocused") is True, 0.4)
                self._keys(digits)
                time.sleep(0.03)
            time.sleep(0.05)
            for name, (number, _) in wanted.items():
                got[name] = self.get(parts[name], "AXValue")
            return {"parts": sorted(parts), "verified": all(got[n] == wanted[n][0] for n in wanted)}
        finally:
            for kid in parts.values():
                self.L.release(kid)

    def _list_options(self, el) -> list[dict]:
        """[{name, rect, selected, ref}] of a page's own list (retained refs: the caller releases them)."""
        out = []
        for kid in self.get(el, "AXChildren", keep_elements=True) or []:
            name = " ".join(str(self.get(kid, "AXTitle") or self.get(kid, "AXValue") or "").split())
            if not name:
                self.L.release(kid)
                continue
            pos, size = self.get(kid, "AXPosition"), self.get(kid, "AXSize")
            out.append({"name": name, "rect": [*pos, *size] if pos and size else None, "selected": self.get(kid, "AXSelected") is True, "ref": kid})
        return out

    def form_list_point(self, token: int, index: int) -> dict:
        """Where to click to open a page's own list (Google Forms': it answers neither AXPress nor focus, measured). Scrolled
        into view first."""
        el = self._form_el(token, index)
        self.act(el, "AXScrollToVisible")
        time.sleep(0.2)
        options = self._list_options(el)
        try:
            shown = next((o for o in options if o["selected"]), options[0] if options else None)
            rect = shown["rect"] if shown and shown["rect"] else None
            if rect is None:
                pos, size = self.get(el, "AXPosition"), self.get(el, "AXSize")
                rect = [*pos, *size] if pos and size else None
            if rect is None:
                return {"point": None}
            return {"point": [int(rect[0] + rect[2] / 2), int(rect[1] + rect[3] / 2)]}
        finally:
            for option in options:
                self.L.release(option["ref"])

    def form_list_pick(self, token: int, index: int, values: list[str]) -> dict:
        """With the list open: the first of ``values`` an option clearly says, pressed. ``point``: that option, should the press
        do nothing."""
        from app.autofill.matching import AUTO_FILL, match_option

        el = self._form_el(token, index)
        options: list[dict] = []
        end = time.monotonic() + 0.8
        while time.monotonic() < end:  # open, its options have their height (closed: 10 of 48 points, measured)
            for option in options:
                self.L.release(option["ref"])
            options = self._list_options(el)
            if len([o for o in options if o["rect"] and o["rect"][3] >= 18]) >= 2:
                break
            time.sleep(0.04)
        try:
            names = [o["name"] for o in options]
            for value in values:
                wanted, score = match_option(str(value), names)
                if wanted and score >= AUTO_FILL:
                    option = next(o for o in options if o["name"] == wanted)
                    self.act(option["ref"], "AXPress")
                    rect = option["rect"]
                    return {"options": names[:40], "chosen": wanted, "point": [int(rect[0] + rect[2] / 2), int(rect[1] + rect[3] / 2)] if rect else None}
            return {"options": names[:40], "chosen": ""}
        finally:
            for option in options:
                self.L.release(option["ref"])

    def form_list_value(self, token: int, index: int) -> dict:
        el = self._form_el(token, index)
        options = self._list_options(el)
        try:
            open_now = len([o for o in options if o["rect"] and o["rect"][3] >= 18]) >= 2
            shown = next((o["name"] for o in options if o["selected"]), options[0]["name"] if options else "")
            return {"value": shown, "open": open_now}
        finally:
            for option in options:
                self.L.release(option["ref"])

    def form_is_focused(self, token: int, index: int) -> dict:
        return {"focused": self.get(self._form_el(token, index), "AXFocused") is True}

    def _is_focused(self, el, pid: int) -> bool:
        if self.get(el, "AXFocused") is True:  # the page's own focus (true even while the app is behind others)
            return True
        current = self.copy(self.app(pid), "AXFocusedUIElement")
        if not current:
            return False
        try:
            return bool(self.L.cf.CFEqual(current, el))
        finally:
            self.L.release(current)

    def editor(self, wid: int, focus: bool = True) -> dict:
        """The window's code editor; with ``focus`` the keyboard focus is put into it through accessibility (no
        click). ``focused`` false then means the caller should click ``click``."""
        from app.desktop import pagetext

        tree, _, _, pid = self.snapshot(wid, keep_inputs=True)
        try:
            page = pagetext.document(tree)
            found = pagetext.editors(page)
            if not found:
                return {"found": False}
            best = found[0]
            el = best["node"].get("ref")
            if focus and el and not self._is_focused(el, pid):
                self.set(el, "AXFocused", True)
                best["focused"] = _poll(lambda: self._is_focused(el, pid), 1.0)
            elif el:
                best["focused"] = self._is_focused(el, pid)
            return {"found": True, **self._public_editor(best), "others": len(found) - 1}
        finally:
            self.release_refs(tree)


def _poll(condition, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return bool(condition())


def visible_frame(point: tuple[float, float]) -> tuple[float, float, float, float]:
    """The usable area (without menu bar and Dock) of the screen containing ``point``, in global top-left points."""
    L = lib()
    pool = L.objc.objc_autoreleasePoolPush()
    try:
        screens = L.send(L.cls("NSScreen"), "screens")
        count = L.send(screens, "count", ctypes.c_ulong)
        frames = []
        for i in range(count):
            screen = L.send(screens, "objectAtIndex:", _P, i, argtypes=(ctypes.c_ulong,))
            frame = L.send(screen, "frame", CGRect)
            visible = L.send(screen, "visibleFrame", CGRect)
            frames.append((frame, visible))
        if not frames:
            raise MacError("no screen")
        main_height = frames[0][0].size.height  # Cocoa: y grows upwards from the bottom of the main screen
        best = frames[0]
        for frame, visible in frames:
            top = main_height - (frame.origin.y + frame.size.height)
            if frame.origin.x <= point[0] < frame.origin.x + frame.size.width and top <= point[1] < top + frame.size.height:
                best = (frame, visible)
                break
        v = best[1]
        return v.origin.x, main_height - (v.origin.y + v.size.height), v.size.width, v.size.height
    finally:
        L.objc.objc_autoreleasePoolPop(pool)


# ---- the helper process ----------------------------------------------------------------------------------------

# ---- PDFs (app.teacher.materials): the words of each page, and a page as a picture when it is a scan -----------------------------

_pdfkit = None
_MAX_PDF_PAGES = 3000


def _pdf_document(path: str):
    global _pdfkit
    L = lib()
    if _pdfkit is None:
        _pdfkit = ctypes.CDLL("/System/Library/Frameworks/PDFKit.framework/PDFKit")
    url = L.send(L.cls("NSURL"), "fileURLWithPath:", _P, L.cfstr(path), argtypes=(_P,))
    doc = L.send(L.send(L.cls("PDFDocument"), "alloc"), "initWithURL:", _P, url, argtypes=(_P,))
    if not doc:
        raise MacError("that PDF could not be opened")
    if L.send(doc, "isLocked", ctypes.c_bool):
        raise MacError("that PDF is locked with a password")
    return doc


def pdf_text(path: str) -> dict:
    L = lib()
    doc = _pdf_document(path)
    pages = []
    for index in range(min(int(L.send(doc, "pageCount", ctypes.c_ulong)), _MAX_PDF_PAGES)):
        page = L.send(doc, "pageAtIndex:", _P, ctypes.c_ulong(index), argtypes=(ctypes.c_ulong,))
        words = L.send(page, "string") if page else None
        pages.append(L.string(words) if words else "")
    return {"pages": pages}


def pdf_page_image(path: str, index: int, longest: float = 2000.0) -> dict:
    """One page, for reading a scan."""
    import base64

    L = lib()
    doc = _pdf_document(path)
    page = L.send(doc, "pageAtIndex:", _P, ctypes.c_ulong(index), argtypes=(ctypes.c_ulong,))
    if not page:
        raise MacError("that page does not exist")
    picture = L.send(page, "thumbnailOfSize:forBox:", _P, CGSize(longest, longest), ctypes.c_long(0), argtypes=(CGSize, ctypes.c_long))
    if not picture:
        raise MacError("that page could not be drawn")
    image = L.send(picture, "CGImageForProposedRect:context:hints:", _P, None, None, None, argtypes=(_P, _P, _P))
    return {"jpeg": base64.b64encode(encode_image(image, quality=0.85)).decode()}


def pdf_page_ocr(path: str, index: int, longest: float = 2600.0) -> dict:
    """One page of a scan, read here by macOS's own text recognition (Vision): no network, no model that can be
    withdrawn (2026-12-06: Nabh dropped its OCR model and every scanned PDF a user uploaded read as empty)."""
    from app.desktop import ocr

    L = lib()
    doc = _pdf_document(path)
    page = L.send(doc, "pageAtIndex:", _P, ctypes.c_ulong(index), argtypes=(ctypes.c_ulong,))
    if not page:
        raise MacError("that page does not exist")
    picture = L.send(page, "thumbnailOfSize:forBox:", _P, CGSize(longest, longest), ctypes.c_long(0), argtypes=(CGSize, ctypes.c_long))
    if not picture:
        raise MacError("that page could not be drawn")
    image = L.send(picture, "CGImageForProposedRect:context:hints:", _P, None, None, None, argtypes=(_P, _P, _P))
    if not image:
        raise MacError("that page could not be drawn")
    try:
        return {"text": ocr.in_reading_order(ocr.recognize(image, L))}
    except ocr.OcrError as exc:
        raise MacError(str(exc)) from None


def image_ocr(path: str) -> dict:
    """A photo or a screenshot file, read by macOS's own text recognition."""
    from app.desktop import ocr

    L = lib()
    ns_path = L.send(L.cls("NSString"), "stringWithUTF8String:", _P, path.encode(), argtypes=(ctypes.c_char_p,))
    picture = L.send(L.send(L.cls("NSImage"), "alloc"), "initWithContentsOfFile:", _P, ns_path, argtypes=(_P,))
    if not picture:
        raise MacError("that image could not be opened")
    try:
        image = L.send(picture, "CGImageForProposedRect:context:hints:", _P, None, None, None, argtypes=(_P, _P, _P))
        if not image:
            raise MacError("that image could not be read")
        return {"text": ocr.in_reading_order(ocr.recognize(image, L))}
    except ocr.OcrError as exc:
        raise MacError(str(exc)) from None
    finally:
        L.send(picture, "release", None)


def _handle(ax: AX, cmd: str, a: dict):
    if cmd == "ping":
        return {"trusted": bool(ax.L.ax.AXIsProcessTrusted()), "pid": os.getpid()}
    ax.require()
    if cmd == "windows":
        return ax.list_windows(bool(a.get("hidden")))
    if cmd == "frontmost":
        pid, wid = ax.frontmost()
        return {"pid": pid, "id": wid}
    if cmd in ("focus", "minimize", "maximize", "restore", "close"):
        return getattr(ax, cmd)(int(a["id"]), int(a.get("pid") or 0))
    if cmd == "unhide":
        return ax.unhide(int(a["pid"]))
    if cmd == "fullscreen":
        value = a.get("set")
        return ax.fullscreen(int(a["id"]), int(a.get("pid") or 0), None if value is None else bool(value))
    if cmd == "press":
        return ax.press(int(a["id"]), str(a.get("name") or ""))
    if cmd == "ocr":
        from app.desktop import ocr

        try:
            return ocr.read_here(int(a["id"]), tuple(a["rect"]))
        except ocr.OcrError as exc:
            raise MacError(str(exc)) from None
    if cmd == "background_press":
        return ax.background_press(int(a["id"]), str(a.get("name") or ""))
    if cmd == "press_at":
        return ax.press_at(float(a["x"]), float(a["y"]))
    if cmd == "background_fill":
        return ax.background_fill(int(a["id"]), str(a.get("name") or ""), str(a.get("text") or ""))
    if cmd == "background_read":
        return ax.background_read(int(a["id"]), str(a.get("name") or ""))
    if cmd == "screen_state":
        return ax.screen_state(int(a.get("id") or 0), int(a.get("pid") or 0), int(a.get("max_nodes") or 3000),
                               float(a.get("budget") or 0.6), int(a.get("limit") or 160), int(a.get("text_chars") or 1600))
    if cmd == "chat_snapshot":
        return ax.chat_snapshot(int(a["id"]), int(a.get("max_nodes") or 2500), float(a.get("budget") or 0.9))
    if cmd == "find":
        return ax.find(int(a["id"]), str(a.get("query") or ""), int(a.get("limit") or 8), int(a.get("max_nodes") or 2500),
                       float(a.get("budget") or 2.5))
    if cmd == "at":
        return ax.at(float(a["x"]), float(a["y"]))
    if cmd == "focused":
        return ax.focused(bool(a.get("with_value")))
    if cmd == "text":
        return ax.read_text(int(a["id"]), int(a.get("max_chars") or 60000))
    if cmd == "editor":
        return ax.editor(int(a["id"]), bool(a.get("focus", True)))
    if cmd == "pdf_text":
        return pdf_text(str(a["path"]))
    if cmd == "pdf_page_image":
        return pdf_page_image(str(a["path"]), int(a["page"]))
    if cmd == "pdf_page_ocr":
        return pdf_page_ocr(str(a["path"]), int(a["page"]))
    if cmd == "image_ocr":
        return image_ocr(str(a["path"]))
    if cmd == "form_scan":
        return ax.form_scan(int(a["id"]), int(a.get("max_nodes") or 8000), float(a.get("budget") or 3.0))
    if cmd == "browser_tabs":
        return ax.browser_tabs(int(a["id"]))
    if cmd == "browser_tab":
        return ax.browser_tab(int(a["id"]), str(a.get("name") or ""))
    if cmd == "browser_button":
        return ax.browser_button(int(a["id"]), str(a.get("action") or ""))
    if cmd == "form_read":
        return ax.form_read(int(a["token"]), int(a["index"]))
    if cmd == "form_set":
        return ax.form_set(int(a["token"]), int(a["index"]), str(a.get("text") or ""), bool(a.get("blur")))
    if cmd == "form_press":
        return ax.form_press(int(a["token"]), int(a["index"]))
    if cmd == "form_type_ahead":
        return ax.form_type_ahead(int(a["token"]), int(a["index"]), str(a.get("text") or ""))
    if cmd == "form_date":
        return ax.form_date(int(a["token"]), int(a["index"]), int(a["year"]), int(a["month"]), int(a["day"]))
    if cmd == "form_point":
        return ax.form_point(int(a["token"]), int(a["index"]))
    if cmd == "form_space":
        return ax.form_space(int(a["token"]), int(a["index"]))
    if cmd == "form_list_point":
        return ax.form_list_point(int(a["token"]), int(a["index"]))
    if cmd == "form_list_pick":
        return ax.form_list_pick(int(a["token"]), int(a["index"]), [str(v) for v in a.get("values") or []])
    if cmd == "form_list_value":
        return ax.form_list_value(int(a["token"]), int(a["index"]))
    if cmd == "form_is_focused":
        return ax.form_is_focused(int(a["token"]), int(a["index"]))
    raise MacError(f"unknown command {cmd!r}")


def serve() -> int:
    """One JSON request per line on stdin, one JSON answer per line on stdout, until stdin closes."""
    ax = AX()
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        pool = ax.L.objc.objc_autoreleasePoolPush()
        try:
            out = {"id": req.get("id"), "ok": True, "result": _handle(ax, str(req.get("cmd")), req.get("args") or {})}
        except Exception as exc:  # noqa: BLE001 - reported to the caller as data
            out = {"id": req.get("id"), "ok": False, "error": str(exc)[:300] if isinstance(exc, MacError)
                   else f"{type(exc).__name__}: {exc}"[:300]}
        finally:
            ax.L.objc.objc_autoreleasePoolPop(pool)
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def _python() -> str:
    """XENIO's own interpreter when available (a plain CPython), else this one."""
    root = os.environ.get("XENIO_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    venv = os.path.join(root, ".venv", "bin", "python")
    return venv if os.path.isfile(venv) else sys.executable


class Helper:
    """Client for the helper process: started on first use, kept warm, restarted after a timeout or crash."""

    def __init__(self, timeout: float = 6.0, command: list[str] | None = None):
        self.timeout = timeout
        self._command = command
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._next = 0
        self._buf = b""  # bytes read from the helper but not yet a whole line

    def _start(self) -> subprocess.Popen:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env = {**os.environ, "PYTHONPATH": root, "PYTHONIOENCODING": "utf-8"}
        for name in ("PYTHONHOME", "PYTHONSTARTUP", "VIRTUAL_ENV", "PYTHONEXECUTABLE"):  # Hermes' interpreter settings
            env.pop(name, None)
        self._buf = b""
        return subprocess.Popen(self._command or [_python(), "-m", "app.desktop.macos", "serve"], cwd=root, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def _kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.kill()
                proc.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def close(self) -> None:
        with self._lock:
            self._kill()

    def call(self, cmd: str, timeout: float | None = None, **args):
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                try:
                    self._proc = self._start()
                except OSError as exc:
                    raise MacError(f"the accessibility helper could not start ({exc})") from None
            self._next += 1
            req_id = self._next
            proc = self._proc
            try:
                proc.stdin.write((json.dumps({"id": req_id, "cmd": cmd, "args": args}) + "\n").encode("utf-8"))
                proc.stdin.flush()
            except OSError:
                self._kill()
                raise MacError("the accessibility helper stopped unexpectedly") from None
            deadline = time.monotonic() + (timeout or self.timeout)
            fd = proc.stdout.fileno()
            ready = select.poll()  # not select(): that one cannot wait for a file number above 1023, and XENIO can have that many open
            ready.register(fd, select.POLLIN)
            while True:
                # raw reads into our own buffer: a buffered reader could hold a whole answer that poll() never sees
                while b"\n" not in self._buf:
                    left = deadline - time.monotonic()
                    if left <= 0 or not ready.poll(left * 1000):
                        self._kill()  # an app that hangs the helper must not hang XENIO; the next call starts fresh
                        raise MacError("the accessibility lookup timed out (an app did not answer)")
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        self._kill()
                        raise MacError("the accessibility helper stopped unexpectedly")
                    self._buf += chunk
                line, self._buf = self._buf.split(b"\n", 1)
                try:
                    out = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if out.get("id") != req_id:
                    continue  # an answer to an earlier request that timed out
                if not out.get("ok"):
                    raise MacError(str(out.get("error") or "the accessibility lookup failed"))
                return out.get("result")


_helper: Helper | None = None


def helper() -> Helper:
    global _helper
    if _helper is None:
        _helper = Helper()
    return _helper


def set_helper(value: Helper | None) -> None:
    """Tests: install a fake helper (None = the real one on next use)."""
    global _helper
    _helper = value


if __name__ == "__main__":
    raise SystemExit(serve() if sys.argv[1:2] == ["serve"] else 2)
