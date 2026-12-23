"""Your Mac's notifications, said out loud: "Rahul on WhatsApp: are you coming?". Off until you switch it on.

macOS shows every app's notification as a banner of its Notification Center. XENIO looks at that banner about once a second through
the Accessibility permission it already has, so it needs nothing from the apps. What Focus holds back never becomes a banner and is
never said. Nothing read here is stored, logged or sent to a model: the words go from the banner to XENIO's voice.

Not said: a code or a password (only that one came), anything while the Mac is locked or another app uses the microphone (you are in
a call), an app you switched off, and XENIO's own notifications, which it says itself.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger("xenio.notices")

LOOK_EVERY = 1.0
SETTLE = 1.2  # a chat often sends its words in two or three notifications: they are said together
TOO_MANY = 4  # so many new ones in one look: you opened Notification Center, which lists the old ones
TOO_OLD = 180.0  # XENIO was busy that long: only how many there were
LONGEST = 220
OWN = {"script editor", "xenio", "osascript"}
CHATS = {"whatsapp", "messages", "telegram", "signal", "slack", "discord", "messenger", "instagram", "microsoft teams", "teams", "google chat", "wechat", "line"}
_SECRET = re.compile(r"\b(?:otp|one[- ]time|pass ?codes?|passwords?|pin|codes?|2fa|verif\w+)\b", re.I)
_DIGITS = re.compile(r"(?<![\w.])(?:\d[ -]?){3,9}\d(?![\w.])|\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,10}\b")
_LINK = re.compile(r"\b(?:https?://|www\.)\S+", re.I)


@dataclass(frozen=True)
class Notice:
    id: str
    app: str
    title: str
    subtitle: str = ""
    body: str = ""


def _plain(text: str) -> str:
    """Without links, emoji and other signs that a voice would spell out."""
    text = _LINK.sub("a link", text or "")
    return " ".join("".join(c for c in text if c.isalnum() or c.isspace() or c in ".,:;!?'’\"()&%+-/@#₹$€£" or 0x900 <= ord(c) < 0xE00).split())


def _short(text: str, longest: int = LONGEST) -> str:
    return text if len(text) <= longest else text[:longest].rsplit(" ", 1)[0].rstrip(" ,;:.") + ", and more on your screen"


def secret(n: Notice) -> bool:
    words = f"{n.title} {n.subtitle} {n.body}"
    return bool(_SECRET.search(words) and _DIGITS.search(words))


def line(n: Notice, names_only: bool = False) -> str:
    """One notification as XENIO says it."""
    app = _plain(n.app) or "an app"
    if secret(n):
        return f"{app} sent you a code. It is on your screen."
    title, subtitle, body = _plain(n.title), _plain(n.subtitle), _plain(n.body)
    chat = n.app.lower() in CHATS
    if names_only:
        return f"{title} on {app}." if chat and title else f"{app} has something for you."
    if chat and title:
        return _short(f"{title}{f', {subtitle},' if subtitle else ''} on {app}: {body}" if body else f"{title} on {app}.")
    parts = [p.rstrip(".") for p in (title if title.lower() != app.lower() else "", subtitle, body) if p]
    return _short(f"{app}: {' '.join(p if p[-1] in '?!' else p + '.' for p in parts)}" if parts else f"{app} has something for you.")


def together(notes: list[Notice], names_only: bool = False) -> str:
    """Everything that came since XENIO last spoke, in a few words: two are read, more are counted and the last one is read."""
    if len(notes) == 1:
        return line(notes[0], names_only)
    same = {(n.app, n.title, n.subtitle) for n in notes}
    if len(same) == 1 and notes[0].app.lower() in CHATS and not names_only and not any(map(secret, notes)):  # one person, several messages
        first = notes[0]
        return line(Notice(first.id, first.app, first.title, first.subtitle, ". ".join(n.body.rstrip(".") for n in notes if n.body)))
    if len(notes) == 2:
        return " ".join(line(n, names_only) for n in notes)
    return f"{count(notes)} The last one: {line(notes[-1], names_only)}"


def count(notes: list[Notice]) -> str:
    apps: dict[str, int] = {}
    for n in notes:
        apps[n.app] = apps.get(n.app, 0) + 1
    most = sorted(apps.items(), key=lambda a: -a[1])
    said = [f"{k} from {_plain(a) or 'an app'}" for a, k in most[:3]] + ([f"{sum(k for _, k in most[3:])} from others"] if most[3:] else [])
    return f"{len(notes)} notification{'s' if len(notes) > 1 else ''}: {', '.join(said)}."


class Banners:
    """What macOS shows as banners right now, read through Accessibility."""

    PARTS, DEEP = 160, 14

    def __init__(self) -> None:
        self._ax = None
        self._pid, self._asked = 0, 0.0

    def _centre(self) -> int:
        if not self._pid and time.monotonic() - self._asked > 15:
            self._asked = time.monotonic()
            out = subprocess.run(["pgrep", "-x", "NotificationCenter"], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout.split()
            self._pid = int(out[0]) if out else 0
        return self._pid

    def now(self) -> list[Notice] | None:
        """None: it cannot be read (no permission, or the Mac is locked)."""
        from app.desktop import macos

        if not macos.trusted() or macos.session_locked():
            return None
        pid = self._centre()
        if not pid:
            return None
        if self._ax is None:
            self._ax = macos.AX()
        ax = self._ax
        windows = ax.get(ax.app(pid), "AXWindows", True)
        if windows is None:  # Notification Center was started again
            self._pid = 0
            return None
        found, left = [], [self.PARTS]
        for w in windows:
            try:
                if ax.get(w, "AXSubrole") != "AXUnknown":  # those are the desktop's widgets
                    self._walk(ax, w, 0, found, left)
            finally:
                ax.L.release(w)
        return found

    def _walk(self, ax, el, depth: int, found: list[Notice], left: list[int]) -> None:
        left[0] -= 1
        if left[0] < 0 or depth > self.DEEP:
            return
        banner = str(ax.get(el, "AXSubrole") or "").startswith("AXNotificationCenter")
        children, words = ax.get(el, "AXChildren", True) or [], {}
        for c in children:
            try:
                if banner:
                    words[str(ax.get(c, "AXIdentifier") or "")] = str(ax.get(c, "AXValue") or "")
                else:
                    self._walk(ax, c, depth + 1, found, left)
            finally:
                ax.L.release(c)
        if banner and (words.get("title") or words.get("body")):
            found.append(notice(str(ax.get(el, "AXIdentifier") or ""), str(ax.get(el, "AXDescription") or ""), words))


def notice(ident: str, told: str, words: dict[str, str]) -> Notice:
    """``told``: "WhatsApp, Rahul, are you coming?": the app's name is what stands before the title."""
    title, body = words.get("title", ""), words.get("body", "")
    at = told.find(f", {title or body}")
    app = told[:at] if at > 0 else told.split(",")[0]
    return Notice(ident, app.strip()[:60], title.strip(), words.get("subtitle", "").strip(), body.strip())


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def microphone_users() -> set[int]:
    """The programs that record from a microphone right now (CoreAudio's own list, macOS 14.4 and later)."""
    try:
        ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")

        def address(what: str) -> _Address:
            return _Address(int.from_bytes(what.encode(), "big"), int.from_bytes(b"glob", "big"), 0)

        def number(which: int, what: str) -> int:
            value, size, a = ctypes.c_uint32(), ctypes.c_uint32(4), address(what)
            ok = ca.AudioObjectGetPropertyData(ctypes.c_uint32(which), ctypes.byref(a), 0, None, ctypes.byref(size), ctypes.byref(value)) == 0
            return value.value if ok else 0

        size, a = ctypes.c_uint32(), address("prs#")
        if ca.AudioObjectGetPropertyDataSize(ctypes.c_uint32(1), ctypes.byref(a), 0, None, ctypes.byref(size)) != 0:
            return set()
        ids = (ctypes.c_uint32 * (size.value // 4))()
        if ca.AudioObjectGetPropertyData(ctypes.c_uint32(1), ctypes.byref(a), 0, None, ctypes.byref(size), ids) != 0:
            return set()
        return {number(i, "ppid") for i in ids if number(i, "piri")} - {0}
    except (OSError, AttributeError):
        return set()


def in_a_call(users: Callable[[], set[int]] = microphone_users, run=subprocess.run) -> bool:
    """Another app than XENIO, its helpers and Siri has the microphone."""
    others = users() - {os.getpid()}
    for pid in others:
        said = run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=5).stdout.strip()
        parent, _, command = said.partition(" ")
        if said and parent != str(os.getpid()) and not re.search(r"speech|siri|XenioOrb|xenio", command, re.I):
            return True
    return False


class Reader:
    """Watches the banners and has them said. ``say(text)`` starts to say it and gives back something with ``done()``; ``choice()`` gives
    ("off" | "names" | "all", {app: False when it is switched off}); ``met(app)`` hears of an app that is new here."""

    def __init__(self, say: Callable, choice: Callable[[], tuple[str, dict]], met: Callable[[str], None] = lambda _app: None, look: Callable[[], list[Notice] | None] | None = None,
                 busy: Callable[[], bool] = in_a_call, clock: Callable[[], float] = time.monotonic) -> None:
        self.say, self.choice, self.met, self.look, self.busy, self.clock = say, choice, met, look or Banners().now, busy, clock
        self._seen: dict[tuple[str, str], None] = {}
        self._first = True
        self._waiting: list[tuple[float, Notice]] = []
        self._saying = None
        self._last = ""
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="xenio-notices", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def again(self) -> str:
        """What was said last (kept in memory only)."""
        return self._last

    def _run(self) -> None:
        trouble = False
        while not self._stop.wait(LOOK_EVERY):
            try:
                self.step()
                trouble = False
            except Exception:  # noqa: BLE001 - tried again in a second; told once
                if not trouble:
                    log.exception("The Mac's notifications could not be read")
                trouble = True

    def step(self) -> None:
        how, apps = self.choice()
        if how == "off":
            self._first, self._waiting = True, []
            return
        shown = self.look()
        if shown is None:
            return
        now, new = self.clock(), []
        for n in shown:
            key = (n.id or f"{n.app}|{n.title}", n.body)
            if key not in self._seen:
                self._seen[key] = None
                new.append(n)
        for old in list(self._seen)[:-300]:
            del self._seen[old]
        if self._first or len(new) >= TOO_MANY:  # what stood there already, or Notification Center was opened
            self._first = False
            new = []
        for n in new:
            if n.app.lower() in OWN:
                continue
            if n.app and n.app not in apps:
                self.met(n.app)
            if apps.get(n.app, True):
                self._waiting.append((now, n))
        self._speak(now, how == "names")

    def _speak(self, now: float, names_only: bool) -> None:
        if not self._waiting or now - self._waiting[-1][0] < SETTLE or (self._saying is not None and not self._saying.done()):
            return
        waiting, self._waiting = self._waiting, []
        if self.busy():
            return
        notes = [n for _, n in waiting]
        self._last = f"While we were busy: {count(notes)}" if now - waiting[0][0] > TOO_OLD else together(notes, names_only)
        self._saying = self.say(self._last)


_ASK = re.compile(r"^\W*(?:(?:hey|please|xenio|can you|could you)\W+)*(?:"
                  r"(?P<off>(?:stop|don'?t|do not|no more|never)\W+(?:read(?:ing)?|say(?:ing)?|speak(?:ing)?|tell(?:ing)?)(?:\W+me)?(?:\W+out)?\W+(?:my\W+|the\W+)?notifications?)"
                  r"|(?P<names>(?:only|just)\W+(?:say|tell|read)(?:\W+me)?\W+who\b.*notifications?.*)"
                  r"|(?P<on>(?:start\W+)?(?:read(?:ing)?|say(?:ing)?|speak(?:ing)?)(?:\W+out)?\W+(?:me\W+)?(?:my\W+|the\W+|all\W+(?:my\W+)?)?notifications?)"
                  r"|(?P<again>(?:read|say|repeat)\W+(?:that|the\W+last|my\W+last)(?:\W+notification)?(?:\W+again)?|what\W+(?:was|did)\W+(?:that|the\W+last)\W+notification(?:\W+say)?)"
                  r")(?:\W+(?:out\W+loud|aloud|please|now|to\W+me|again))*\W*$", re.I)


def asked(text: str) -> str:
    """"read my notifications out loud" -> "all"; "stop reading my notifications" -> "off"; "read that again" -> "again"; anything else -> ""."""
    m = _ASK.match(text or "")
    return "" if not m else "off" if m["off"] else "names" if m["names"] else "all" if m["on"] else "again"
