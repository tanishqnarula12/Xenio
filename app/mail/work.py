"""What the mailroom does at this moment, for the map on the Mail page (ui/src/mail/Flow.tsx): one step at a time in each thread, and the last ones that ended.
Kept in memory only: it is for looking at, nothing depends on it."""

from __future__ import annotations

import itertools
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from app.integrations.base import clip

STEPS = ("gmail", "read", "write", "dates", "tell", "sent", "sheet", "find")
KEPT, FRESH = 24, 1800.0  # ended steps, and the seconds that they are of interest


class Work:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock, self._lock, self._count = clock, threading.Lock(), itertools.count(1)
        self._now: dict[int, list[dict]] = {}  # by thread, the innermost step last
        self._ended: deque[dict] = deque(maxlen=KEPT)

    @contextmanager
    def on(self, step: str, who: str = "", way: str = "") -> Iterator[None]:
        """``who`` it is about, as far as it is known. ``way``: for a letter that goes out, "alone" or "yes"."""
        one, me = {"n": next(self._count), "step": step, "who": clip(who, 60), "way": way, "at": self._clock()}, threading.get_ident()
        with self._lock:
            self._now.setdefault(me, []).append(one)
        try:
            yield
        finally:
            with self._lock:
                self._now[me].remove(one)
                if not self._now[me]:
                    del self._now[me]
                self._ended.append({**one, "at": self._clock()})

    def about(self, who: str) -> None:
        """The step in this thread found out whom it is about."""
        with self._lock:
            if steps := self._now.get(threading.get_ident()):
                steps[-1]["who"] = clip(who, 60)

    def state(self) -> dict:
        since = self._clock() - FRESH
        with self._lock:
            return {"now": [dict(steps[-1]) for steps in self._now.values()], "ended": [dict(x) for x in self._ended if x["at"] > since]}


__all__ = ["STEPS", "Work"]
