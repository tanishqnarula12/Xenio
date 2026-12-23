"""Closing XENIO, for certain (2026-12-22: "backend kept running even after closing xenio which created problem in re-opening").

A quit asks every part to end. One part that does not (a task that swallowed its cancellation, a thread stuck in another app) kept the whole
backend alive behind a closed window: it still held the port, so the next start said "XENIO is already running" and showed nothing. So a quit
now has a limit: what has not ended by then is ended, XENIO's own child processes with it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterable

from app.logging_setup import event

log = logging.getLogger("xenio.shutdown")

LIMIT_S = 12.0  # a normal quit takes 1-2 s

_armed: threading.Thread | None = None


def _end_children() -> None:
    """XENIO's own child processes (Hermes, the orb, the screen helpers): direct children of this process only."""
    try:
        subprocess.run(["/usr/bin/pkill", "-TERM", "-P", str(os.getpid())], check=False, capture_output=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass


def _stuck() -> str:
    """The threads still alive, for the log: which part would not end."""
    return ", ".join(t.name for t in threading.enumerate() if t.is_alive() and not t.daemon and t is not threading.main_thread())[:300]


def arm(limit: float = LIMIT_S, leave: Callable[[int], None] = os._exit) -> None:
    """From now on this process ends within ``limit`` seconds, whatever happens. Safe to call twice (the first limit holds)."""
    global _armed
    if _armed is not None and _armed.is_alive():
        return

    def work() -> None:
        time.sleep(limit)
        event(log, "XENIO did not close by itself; ended", logging.WARNING, after_s=limit, threads=_stuck() or "none")
        logging.shutdown()
        _end_children()
        leave(0)

    _armed = threading.Thread(target=work, daemon=True, name="xenio-shutdown-limit")  # a daemon: a normal exit does not wait for it
    _armed.start()


async def cancel_all(tasks: Iterable[asyncio.Future], within: float = 5.0) -> list[asyncio.Future]:
    """Cancel ``tasks`` and wait for them, asking again each second: one that swallowed the first cancellation is asked again.
    Returns those that still had not ended."""
    left = {t for t in tasks if not t.done()}
    end = time.monotonic() + within
    while left and time.monotonic() < end:
        for task in left:
            task.cancel()
        _done, left = await asyncio.wait(left, timeout=min(1.0, max(0.05, end - time.monotonic())))
    if left:
        event(log, "Some of XENIO's work did not end when asked", logging.WARNING, tasks=len(left),
              names=", ".join(getattr(getattr(t, "get_coro", lambda: None)(), "__qualname__", "?") for t in left)[:300])
    return list(left)


__all__ = ["LIMIT_S", "arm", "cancel_all"]
