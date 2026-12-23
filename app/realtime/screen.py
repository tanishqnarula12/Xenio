"""What the real-time agent sees, kept fresh continuously.

Skydive streams the whole desktop to its model as video; Freefall streams change-gated, timestamped frames. XENIO's model
reads faster than it looks (a window's accessibility tree is 5-110 ms and exact; a screenshot through a vision model is
seconds), so the agent's eyes are:

* ``Screen.read()``: the target window's controls as a numbered table plus its visible text, in ONE helper round trip
  (``screen_state`` in app/desktop/macos.py). A screenshot is added only where the tree shows little (games, canvases,
  some Electron views): then the vision model plans with coordinates.
* ``Watcher``: a thread that fingerprints the target window ~8 times a second (a 160x100 grey thumbnail) and
  timestamps every visible change. After an action the agent waits for *the screen to change and settle* instead of a
  fixed sleep: a click that opens a menu is seen in ~150 ms, a page load as soon as it stops painting.

The target is the front window that is not XENIO's own (the orb, its chat, Mission Control).
"""

from __future__ import annotations

import asyncio
import ctypes
import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np

OWN_BUNDLES = ("local.xenio.",)
OWN_OWNERS = {"xenio", "window server", "dock", "control center", "notification center", "screenshot"}
THUMB_W, THUMB_H = 160, 100
CHANGE_PIXELS = 5  # thumbnail pixels that changed by more than CHANGE_STEP: a visible change (a ticked box is ~8)
CHANGE_STEP = 18
SPARSE_TABLE = 6  # fewer controls than this: the tree does not show the window, so it is looked at
SHOT_MAX_W = 1280


@dataclass
class Snapshot:
    t: float
    pid: int = 0
    wid: int = 0
    app: str = ""
    bundle_id: str = ""
    title: str = ""
    rect: tuple = (0, 0, 0, 0)
    elements: list[dict] = field(default_factory=list)  # each with "n" (1-based), role, name, value, rect, center
    focused: dict | None = None
    text: str = ""
    complete: bool = True
    read_ms: float = 0.0
    image: bytes | None = None  # JPEG, when the turn needs pixels
    image_size: tuple[int, int] = (0, 0)

    def element(self, n: int | None) -> dict | None:
        if n is None or n < 1 or n > len(self.elements):
            return None
        return self.elements[n - 1]

    @property
    def sparse(self) -> bool:
        return len(self.elements) < SPARSE_TABLE

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        """A point in the screenshot -> global screen points."""
        w, h = self.image_size
        x0, y0, x1, y1 = self.rect
        if not w or not h:
            return x0 + x, y0 + y
        return x0 + x * (x1 - x0) / w, y0 + y * (y1 - y0) / h

    def table(self, max_text: int = 1400) -> str:
        """The snapshot as the planner reads it."""
        lines = [f"App: {self.app or '?'}  Window: {self.title[:120]!r}"]
        f = self.focused
        if f:
            lines.append(f"Keyboard focus: {f.get('role')} {f.get('name', '')[:60]!r}"
                         + (f" value={f.get('value')!r}" if f.get("value") else ""))
        if self.elements:
            lines.append("Controls (#N role \"name\" [value]):")
            for e in self.elements:
                value = f" ={e['value']!r}" if e.get("value") not in (None, "") else ""
                mark = " *focused*" if e.get("focused") else ""
                pw = " (password)" if e.get("pw") else ""
                lines.append(f"#{e['n']} {e['role']} \"{e['name'][:70]}\"{value}{pw}{mark}")
        else:
            lines.append("Controls: none readable (use the screenshot)")
        if self.text:
            lines.append("Visible text:\n" + self.text[:max_text])
        if self.image:
            lines.append(f"A screenshot of the window is attached ({self.image_size[0]}x{self.image_size[1]} px; "
                         "click X Y and drag X Y to X Y use its pixels).")
        return "\n".join(lines)

    def signature(self) -> tuple:
        """What identifies this screen's controls (two snapshots with the same signature show the same thing)."""
        return (self.wid, self.title, tuple((e["role"], e["name"]) for e in self.elements[:60]))


_TEXT_ROLES = {"edit", "textfield", "textarea", "text", "document", "combobox", "searchfield"}


def _is_the_page(e: dict, rect) -> bool:
    """A "control" that is really the page itself: it covers most of the window and its name is everything written on it. Clicking it clicks
    whatever is in the middle (measured 2026-12-21: "Skip to main content [ ] import numpy as np ...", the whole Colab page)."""
    if len(str(e.get("name") or "")) <= 80 or e.get("focused") or str(e.get("role") or "") in _TEXT_ROLES or not e.get("rect"):
        return False
    x0, y0, x1, y1 = e["rect"]
    wx0, wy0, wx1, wy1 = rect
    return (x1 - x0) * (y1 - y0) >= 0.5 * max(1, (wx1 - wx0) * (wy1 - wy0))


def _plain(name: str) -> str:
    """An app's name as people say it: no invisible direction marks (WhatsApp for Mac is "\u200eWhatsApp")."""
    return "".join(ch for ch in name if ch not in "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff").strip()


def _own(window: dict) -> bool:
    if int(window.get("pid") or 0) == os.getpid():
        return True
    owner = _plain(str(window.get("owner") or "")).lower()
    return owner in OWN_OWNERS


class Screen:
    def __init__(self, helper=None, macos=None):
        if macos is None:
            from app.desktop import macos as macos_mod

            macos = macos_mod
        self.m = macos
        self._helper = helper
        self._bundles: dict[int, str] = {}

    @property
    def helper(self):
        if self._helper is None:
            # its own helper process: the main one is busy with XENIO's other work and is serialised by a lock
            self._helper = self.m.Helper(timeout=4.0)
        return self._helper

    def close(self) -> None:
        helper, self._helper = self._helper, None
        if helper is not None and hasattr(helper, "close"):
            helper.close()

    def _bundle(self, pid: int) -> str:
        if pid not in self._bundles:
            try:
                self._bundles[pid] = self.m.app_bundle(pid)[1] or ""
            except Exception:  # noqa: BLE001
                self._bundles[pid] = ""
        return self._bundles[pid]

    def target(self) -> dict | None:
        """The front app window that is not XENIO's own: {id, pid, owner, title, rect}."""
        for w in self.m.cg_windows(on_screen_only=True):
            if w["layer"] != 0 or w["alpha"] <= 0.05 or _own(w):
                continue
            x0, y0, x1, y1 = w["rect"]
            if x1 - x0 < 80 or y1 - y0 < 60:
                continue
            if self._bundle(int(w["pid"])).lower().startswith(OWN_BUNDLES) or not self.m.regular_app(int(w["pid"])):
                continue
            return w
        return None

    def read(self, with_image: bool | None = None, budget: float = 0.6) -> Snapshot:
        started = time.monotonic()
        win = self.target()
        if win is None:
            return Snapshot(time.monotonic(), app="(no app window)", read_ms=0)
        try:
            state = self.helper.call("screen_state", id=win["id"], pid=win["pid"], budget=budget, timeout=budget + 2.5)
        except Exception:  # noqa: BLE001 - a window that is not an AX window (or just closed): read the front one
            try:
                state = self.helper.call("screen_state", budget=budget, timeout=budget + 2.5)
            except Exception:  # noqa: BLE001
                state = {"elements": [], "text": "", "title": win.get("title", ""), "app": win.get("owner", "")}
        els = []
        area = tuple(state.get("rect") or win["rect"])
        for i, e in enumerate((e for e in state.get("elements") or [] if not _is_the_page(e, area)), 1):
            els.append({**e, "n": i})
        focused = state.get("focused")
        if focused:
            focused = next((e for e in els if e.get("rect") == focused.get("rect") and e.get("name") == focused.get("name")),
                           focused)
        snap = Snapshot(time.monotonic(), pid=int(state.get("pid") or win["pid"]), wid=int(state.get("id") or win["id"]),
                        app=_plain(str(win.get("owner") or state.get("app") or "")), bundle_id=str(state.get("bundle_id") or ""),
                        title=str(state.get("title") or win.get("title") or ""),
                        rect=tuple(state.get("rect") or win["rect"]), elements=els, focused=focused,
                        text=str(state.get("text") or ""), complete=bool(state.get("complete", True)))
        if snap.sparse and with_image is None and not getattr(self, "_retrying", False):
            # WebKit and Electron build their tree on the first read: one more read 150 ms later usually has it, and
            # costs far less than a turn through the vision model (measured 5.6 s)
            time.sleep(0.15)
            self._retrying = True
            try:
                again = self.read(with_image=None, budget=budget)
            finally:
                self._retrying = False
            again.read_ms = (time.monotonic() - started) * 1000
            return again
        if with_image or (with_image is None and snap.sparse):
            try:
                snap.image, snap.image_size = self.screenshot(snap.rect)
            except Exception:  # noqa: BLE001 - no Screen Recording permission: the table is all there is
                snap.image = None
        snap.read_ms = (time.monotonic() - started) * 1000
        return snap

    def screenshot(self, rect) -> tuple[bytes, tuple[int, int]]:
        m = self.m
        x0, y0, x1, y1 = rect
        img = m.capture_rect(x0, y0, x1 - x0, y1 - y0)
        if not img:
            raise RuntimeError("no screen capture permission")
        try:
            w, h = m.image_size(img)
            scale = min(1.0, SHOT_MAX_W / max(1, w))
            tw, th = max(1, int(w * scale)), max(1, int(h * scale))
            small, _raw = m.scale_image(img, tw, th)
            try:
                return m.encode_image(small, quality=0.7), (tw, th)
            finally:
                m.lib().release(small)
        finally:
            m.lib().release(img)

    def thumb(self, rect) -> np.ndarray | None:
        """A 160x100 grey thumbnail of a screen area (~10 ms): what the watcher compares."""
        m = self.m
        L = m.lib()
        x0, y0, x1, y1 = rect
        # nominal (1x) resolution: a quarter of the pixels of a Retina capture, and a thumbnail needs none of them
        img = L.cg.CGWindowListCreateImage(m.CGRect(m.CGPoint(x0, y0), m.CGSize(max(1, x1 - x0), max(1, y1 - y0))), 1, 0, 0x200)
        if not img:
            return None
        try:
            space = L.cg.CGColorSpaceCreateDeviceGray()
            ctx = L.cg.CGBitmapContextCreate(None, THUMB_W, THUMB_H, 8, THUMB_W, space, 0)  # kCGImageAlphaNone
            L.cg.CGColorSpaceRelease(space)
            if not ctx:
                return None
            try:
                L.cg.CGContextSetInterpolationQuality(ctx, 1)  # none: fast, and enough to see a change
                L.cg.CGContextDrawImage(ctx, m.CGRect(m.CGPoint(0, 0), m.CGSize(THUMB_W, THUMB_H)), img)
                stride = L.cg.CGBitmapContextGetBytesPerRow(ctx)
                raw = ctypes.string_at(L.cg.CGBitmapContextGetData(ctx), stride * THUMB_H)
            finally:
                L.cg.CGContextRelease(ctx)
            arr = np.frombuffer(raw, dtype=np.uint8).reshape(THUMB_H, stride)[:, :THUMB_W].astype(np.int16)
            return arr
        finally:
            L.release(img)


class Watcher:
    """Timestamps every visible change of the target window, continuously, in a thread."""

    def __init__(self, screen: Screen, interval: float = 0.12):
        self.screen = screen
        self.interval = interval
        self.changes = 0
        self.last_change = 0.0
        self.last_frame = 0.0
        self.window: dict | None = None
        self._prev: np.ndarray | None = None
        self._prev_wid = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._users = 0
        self.available = True

    def acquire(self) -> None:
        with self._lock:
            self._users += 1
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, daemon=True, name="xenio-rt-watch")
                self._thread.start()

    def release(self) -> None:
        with self._lock:
            self._users = max(0, self._users - 1)
            if self._users == 0:
                self._stop.set()

    def _run(self) -> None:
        fails = 0
        while not self._stop.wait(self.interval):
            try:
                win = self.screen.target()
                self.window = win
                if win is None:
                    continue
                arr = self.screen.thumb(win["rect"])
                now = time.monotonic()
                self.last_frame = now
                if arr is None:
                    fails += 1
                    if fails > 5:
                        self.available = False
                    continue
                fails = 0
                if self._prev is None or self._prev_wid != win["id"] or self._prev.shape != arr.shape:
                    changed = self._prev is not None
                else:
                    changed = int((np.abs(arr - self._prev) > CHANGE_STEP).sum()) >= CHANGE_PIXELS
                self._prev, self._prev_wid = arr, win["id"]
                if changed:
                    self.changes += 1
                    self.last_change = now
            except Exception:  # noqa: BLE001 - the watcher never takes XENIO down
                fails += 1
                time.sleep(0.2)

    async def settle(self, since: float, first: float = 0.9, quiet: float = 0.2, cap: float = 2.5) -> bool:
        """After an action at ``since``: wait up to ``first`` s for the screen to change, then until it has been still for
        ``quiet`` s (at most ``cap`` s in all). True when it changed. Without a watcher (no capture permission), a short
        fixed pause instead."""
        if not self.available or self._thread is None:
            await asyncio.sleep(min(first, 0.35))
            return True
        start = time.monotonic()
        while time.monotonic() - start < first:
            if self.last_change > since:
                break
            await asyncio.sleep(0.03)
        else:
            return False
        while time.monotonic() - start < cap:
            if time.monotonic() - self.last_change >= quiet and self.last_frame > self.last_change:
                break
            await asyncio.sleep(0.03)
        return True


__all__ = ["Screen", "Snapshot", "Watcher"]
