"""Emergency stop for desktop control (V5.5).

Two ways to stop XENIO's hands immediately:

* **Voice**: "Xenio stop" / "stop Xenio" / "Xenio cancel" / "abort" while XENIO works. The voice process writes a
  stop marker (a small file in XENIO's data folder: XENIO and Hermes are separate processes) and cancels the
  Hermes turn.
* **Keyboard**: pressing **Esc** on the physical keyboard while a mouse/keyboard action runs. XENIO's own key
  presses never count: the watcher pauses while XENIO itself sends Esc.

A stop ends the action in progress between two keystrokes or mouse steps, and every further desktop action in the
same request is refused ("stopped by the user"). The next request starts clean.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

STOP_FILE = "gui_stop"
PERMIT_FILE = "work_permit.json"  # XENIO is working on a request of the user's right now (see grant_work)
VK_ESCAPE = 0x1B


def _data_dir() -> Path:
    from app.integrations.base import data_dir

    return data_dir()


def request_stop(reason: str = "voice", folder: Path | None = None) -> None:
    """Called by XENIO's voice/console process when the user says stop."""
    path = (folder or _data_dir()) / STOP_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{time.time():.6f} {reason}\n", encoding="utf-8")
    except OSError:
        pass


def stop_requested_since(since: float, folder: Path | None = None) -> bool:
    """True when the user asked to stop after ``since`` (epoch seconds)."""
    try:
        text = ((folder or _data_dir()) / STOP_FILE).read_text(encoding="utf-8").split()
        return bool(text) and float(text[0]) >= since
    except (OSError, ValueError):
        return False


class EscWatcher:
    """While running, a physical Esc press sets ``pressed``. ``suspend()`` while XENIO itself sends keys."""

    def __init__(self, poll: float = 0.03):
        self.pressed = False
        self._poll = poll
        self._suspended = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self):
        if os.name == "nt":
            from app.desktop import win32

            self._state = win32.user32.GetAsyncKeyState
            self._state(VK_ESCAPE)  # clears the "pressed since last call" bit
        elif sys.platform == "darwin":
            from app.desktop import macos

            # the physical key's state (HID level): XENIO's own events pass the same point, hence suspend() below
            self._state = lambda _vk: 0x8000 if macos.key_down(macos.KVK_ESCAPE) else 0
        else:
            return self
        self._thread = threading.Thread(target=self._run, name="xenio-esc-watch", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
        return False

    def _run(self) -> None:
        while not self._stop.wait(self._poll):
            if self._suspended:
                self._state(VK_ESCAPE)  # swallow XENIO's own Esc
                continue
            if self._state(VK_ESCAPE) & 0x8001:
                self.pressed = True

    def suspend(self):
        watcher = self

        class _Pause:
            def __enter__(self):
                watcher._suspended += 1

            def __exit__(self, *exc):
                time.sleep(0.05)
                watcher._suspended -= 1
                return False

        return _Pause()


# ---- the work permit: XENIO's hands act only inside a request the user started ---------------------------------------
#
# Measured 2026-11-21: Stop ended Phantom Mode but the model's step went on clicking; and when XENIO was opened again,
# Hermes picked its unfinished step back up by itself and typed "flipkart" into the browser with nobody asking. XENIO now
# writes this permit while it runs a request (typed, said, or a Phantom Mode step) and removes it when the request ends;
# inside Hermes the guard refuses every screen, mouse, keyboard, browser and form action without a live one.


def grant_work(turn: str = "", folder: Path | None = None) -> None:
    import json

    path = (folder or _data_dir()) / PERMIT_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(PERMIT_FILE + ".tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "turn": str(turn)[:40], "since": time.time()}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def end_work(folder: Path | None = None) -> None:
    try:
        ((folder or _data_dir()) / PERMIT_FILE).unlink()
    except OSError:
        pass


def work_permitted(folder: Path | None = None) -> bool:
    """A request of the user's is running in a XENIO that is alive. A permit left by a XENIO that crashed counts for nothing."""
    import json

    try:
        permit = json.loads(((folder or _data_dir()) / PERMIT_FILE).read_text(encoding="utf-8"))
        pid = int(permit.get("pid") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # alive, another user's signals aside
    except OSError:
        return False
    return True
