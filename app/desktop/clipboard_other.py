"""The clipboard on Windows (its own functions, through ctypes) and Linux (wl-copy, xclip or xsel), with the same three promises as on the Mac
(app/desktop/clipboard.py): what you had copied is kept in memory only, it comes back afterwards, and when something is on it that XENIO cannot put back (a
picture, files) it does not use the clipboard at all."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import time

from app.desktop.clipboard import ClipboardError, Saved


def make():
    return WindowsClipboard() if sys.platform == "win32" else LinuxClipboard()


class WindowsClipboard:
    _TEXT, _HANDLES = 13, {1, 7, 13, 16}  # what plain text consists of: CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT and its CF_LOCALE

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w

        self.c = ctypes
        self.u, self.k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        for f, back, args in ((self.u.OpenClipboard, w.BOOL, [w.HWND]), (self.u.GetClipboardData, ctypes.c_void_p, [w.UINT]), (self.u.SetClipboardData, ctypes.c_void_p, [w.UINT, ctypes.c_void_p]),
                              (self.u.EnumClipboardFormats, w.UINT, [w.UINT]), (self.u.RegisterClipboardFormatW, w.UINT, [w.LPCWSTR]), (self.k.GlobalAlloc, ctypes.c_void_p, [w.UINT, ctypes.c_size_t]),
                              (self.k.GlobalLock, ctypes.c_void_p, [ctypes.c_void_p]), (self.k.GlobalUnlock, w.BOOL, [ctypes.c_void_p]), (self.u.GetClipboardFormatNameW, ctypes.c_int, [w.UINT, w.LPWSTR, ctypes.c_int])):
            f.restype, f.argtypes = back, args

    def _open(self):
        clip = self

        class Held:
            def __enter__(self):
                for _ in range(40):  # another program may hold it for a moment
                    if clip.u.OpenClipboard(None):
                        return
                    time.sleep(0.025)
                raise ClipboardError("another program holds the clipboard")

            def __exit__(self, *_exc):
                clip.u.CloseClipboard()

        return Held()

    def change_count(self) -> int:
        return int(self.u.GetClipboardSequenceNumber())

    def _formats(self) -> set[int]:
        out, one = set(), 0
        while one := self.u.EnumClipboardFormats(one):
            out.add(int(one))
        return out

    def _name(self, form: int) -> str:
        room = self.c.create_unicode_buffer(80)
        return room.value if self.u.GetClipboardFormatNameW(form, room, 80) else ""

    def _text(self) -> str:
        handle = self.u.GetClipboardData(self._TEXT)
        if not handle:
            return ""
        at = self.k.GlobalLock(handle)
        try:
            return self.c.wstring_at(at) if at else ""
        finally:
            self.k.GlobalUnlock(handle)

    def _put(self, form: int, data: bytes) -> None:
        handle = self.k.GlobalAlloc(2, len(data))
        self.c.memmove(self.k.GlobalLock(handle), data, len(data))
        self.k.GlobalUnlock(handle)
        if not self.u.SetClipboardData(form, handle):
            raise ClipboardError("Windows did not take the text")

    def save(self) -> Saved:
        with self._open():
            forms = self._formats()
            # formatted text (from Word, a web page) also has its plain text, and that is what comes back; a picture or files have none
            kept = [] if not forms else [self._text()] if self._TEXT in forms else None
        return Saved(self.change_count(), kept)

    def set_text(self, text: str) -> int:
        with self._open():
            self.u.EmptyClipboard()
            self._put(self._TEXT, text.encode("utf-16-le") + b"\0\0")
            for name in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory"):  # Windows' clipboard history does not record it
                self._put(self.u.RegisterClipboardFormatW(name), b"\0\0\0\0")
        return self.change_count()

    def get_text(self) -> str:
        with self._open():
            return self._text().replace("\r\n", "\n")

    def restore(self, saved: Saved, expect: int) -> bool:
        if saved.items is None or self.change_count() != expect:
            return False
        with self._open():
            self.u.EmptyClipboard()
            if saved.items:
                self._put(self._TEXT, str(saved.items[0]).encode("utf-16-le") + b"\0\0")
        return True


class LinuxClipboard:
    """There is no counter of changes here, so a change is seen by the text itself."""

    def __init__(self, run=subprocess.run):
        self._run = run
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy") and shutil.which("wl-paste"):
            self._get, self._set, self._kinds = ["wl-paste", "--no-newline"], ["wl-copy"], ["wl-paste", "--list-types"]
        elif shutil.which("xclip"):
            self._get, self._set, self._kinds = ["xclip", "-selection", "clipboard", "-out"], ["xclip", "-selection", "clipboard", "-in"], ["xclip", "-selection", "clipboard", "-out", "-target", "TARGETS"]
        elif shutil.which("xsel"):
            self._get, self._set, self._kinds = ["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"], []
        else:
            self._get, self._set, self._kinds = [], [], []

    def _tool(self, argv: list[str], given: str | None = None) -> tuple[int, str]:
        if not argv:
            raise ClipboardError("no clipboard tool is installed: xclip, or wl-clipboard on Wayland; use type instead")
        try:
            if given is not None:  # it stays running to answer whoever pastes, so its output is not waited for
                done = self._run(argv, input=given.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                return done.returncode, ""
            done = self._run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ClipboardError(f"the clipboard could not be used ({type(exc).__name__})") from None
        return done.returncode, (done.stdout or b"").decode("utf-8", "replace")

    def change_count(self) -> int:
        return int.from_bytes(hashlib.sha256(self.get_text().encode()).digest()[:6], "big")

    def save(self) -> Saved:
        if self._kinds:
            code, kinds = self._tool(self._kinds)
            if code == 0 and kinds.strip() and not any(k in kinds for k in ("text/plain", "UTF8_STRING", "STRING", "TEXT")):
                return Saved(0, None)
        text = self.get_text()
        return Saved(self.change_count(), [text] if text else [])

    def set_text(self, text: str) -> int:
        if self._tool(self._set, text)[0] != 0:
            raise ClipboardError("the clipboard did not take the text")
        return self.change_count()

    def get_text(self) -> str:
        return self._tool(self._get)[1]  # an empty clipboard is an error of theirs, and simply nothing here

    def restore(self, saved: Saved, expect: int) -> bool:
        if saved.items is None or self.change_count() != expect:
            return False
        self._tool(self._set, str(saved.items[0]) if saved.items else "")
        return True
