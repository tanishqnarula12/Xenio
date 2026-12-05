"""Phase 4: the meeting event bus. One way for everything that happens in a meeting: kept first, then told.

``emit`` writes the event to the meeting's ordered log (``meetings.db``, app/meetings/store.py) and, only if it is new,
publishes it to Mission Control and the orb with its sequence number. An event id makes it idempotent: the same event
delivered twice is kept once and shown once. The log is the source of truth: ``replay(since)`` gives everything after a
sequence number (a page that reconnects, the meeting's timeline later), and ``recover()`` closes, honestly, a meeting
XENIO was capturing when it stopped (a crash, a quit, the Mac shutting down).
"""

from __future__ import annotations

import logging
import time

from app.logging_setup import event

log = logging.getLogger("xenio.meetings.bus")

LIFECYCLE = {  # capture states, as meeting events
    "capturing": "meeting.capturing", "paused": "meeting.paused", "reconnecting": "audio.capture.reconnecting",
    "stopped": "meeting.ended", "error": "audio.capture.failed",
}


class MeetingBus:
    """``store`` is MeetingStore; ``publish(type, data)`` is the UI's EventHub."""

    def __init__(self, store, publish=None, clock=time.time):
        self.store = store
        self._publish = publish or (lambda kind, data: None)
        self._clock = clock

    def emit(self, meeting_id: str, kind: str, payload: dict | None = None, event_id: str = "") -> dict | None:
        """Kept, then told: returns the stored event, or None when it was already there (nothing is shown twice)."""
        if not meeting_id:
            return None
        data = dict(payload or {})
        stored = self.store.event(meeting_id, kind, event_id, **data)
        if stored.get("seq") is None:
            return None  # a duplicate delivery: already in the log, already shown
        self._publish(f"meeting.{kind}", {"meeting": meeting_id, "seq": stored["seq"], **data})
        return stored

    def replay(self, meeting_id: str, since: int = 0, limit: int = 1000) -> list[dict]:
        return self.store.events(meeting_id, since, limit)

    def recover(self) -> list[str]:
        """Meetings left "live" by a XENIO that stopped: closed, with an event saying so. Nothing is invented about what was
        not captured; the gap between the last event and now is the gap."""
        closed = []
        for m in self.store.meetings(limit=200):
            if m.get("state") != "live":
                continue
            last = self.store.events(m["id"], 0, 100000)
            ended = last[-1]["at"] if last else m["started"]
            self.store.update(m["id"], state="interrupted", ended=ended)
            self.emit(m["id"], "meeting.ended", {"why": "XENIO stopped while capturing", "interrupted": True,
                                                 "last_event_at": ended}, f"recovered:{m['id']}")
            closed.append(m["id"])
        if closed:
            event(log, "Meetings closed after XENIO stopped while capturing", logging.WARNING, count=len(closed))
        return closed


__all__ = ["MeetingBus", "LIFECYCLE"]
