"""The notification centre (Home's bell) and XENIO's voice for every notification: reminders, schedule results, the
engineering team and Phantom Mode, said when XENIO is free instead of being dropped while it is busy."""

import asyncio
import threading
from types import SimpleNamespace

from app.notifications import NotificationCenter
from app.personal.store import PersonalStore
from tests.test_engineering_service import repo, settings  # noqa: F401 - fixtures
from tests.test_ui_backend import call, stack  # noqa: F401 - fixtures


def centre(tmp_path) -> NotificationCenter:
    return NotificationCenter(PersonalStore(tmp_path / "personal.db"))


def test_the_centre_keeps_read_and_cleared_apart_from_delivered(tmp_path):
    c = centre(tmp_path)
    a = c.add("Reminder", "Stand-up", source="reminder")
    b = c.add("Engineering", "Done and verified", priority="high", source="engineering")
    c.mark_delivered([a.id, b.id])  # shown as a toast: still unread in the centre
    got = c.centre()
    assert got["unread"] == 2 and [i["id"] for i in got["items"]] == [b.id, a.id]
    assert c.mark_read([a.id]) == 1 and c.centre()["unread"] == 1
    assert c.mark_read() == 1 and c.centre()["unread"] == 0
    c.add("DSA", "Today's problem is ready", source="reminder")
    assert c.clear_centre() == 3
    assert c.centre() == {"items": [], "unread": 0}
    assert len(c.recent(10)) == 3  # Activity keeps the history


def test_an_older_database_gets_the_new_columns(tmp_path):
    import sqlite3

    path = tmp_path / "personal.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, title TEXT NOT NULL, "
                 "message TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal', source TEXT NOT NULL, created TEXT NOT NULL, "
                 "action_required INTEGER NOT NULL DEFAULT 0, delivered TEXT)")
    conn.execute("INSERT INTO notifications (title, message, source, created) VALUES ('Old', 'from before', 'xenio', '2026-12-01T09:00:00')")
    conn.commit()
    conn.close()
    got = NotificationCenter(PersonalStore(path)).centre()
    assert got["unread"] == 1 and got["items"][0]["title"] == "Old"


def test_the_centre_through_the_server(stack, tmp_path):  # noqa: F811
    stack.ctl.notifications = centre(tmp_path)
    try:
        first = stack.ctl.notifications.add("Reminder", "Stand-up in 10 minutes", source="reminder")
        stack.ctl.notifications.add("Engineering", "The login fix is done", priority="high", source="engineering")
        status, body, _ = call(stack.server, "GET", "/api/v1/notifications")
        assert status == 200 and body["available"] is True and body["unread"] == 2 and len(body["items"]) == 2
        body = call(stack.server, "POST", "/api/v1/notifications", {"op": "read", "ids": [first.id]})[1]
        assert body["unread"] == 1
        assert call(stack.server, "POST", "/api/v1/notifications", {"op": "read"})[1]["unread"] == 0
        assert call(stack.server, "POST", "/api/v1/notifications", {"op": "clear"})[1]["items"] == []
        assert call(stack.server, "POST", "/api/v1/notifications", {"op": "explode"})[0] == 400
        assert call(stack.server, "GET", "/api/v1/notifications", token=False)[0] == 401
        assert any(e["type"] == "notifications.changed" for e in stack.hub.since(0)[0])
    finally:
        stack.ctl.notifications = None


def test_without_a_centre_the_page_is_told_so(stack):  # noqa: F811
    assert call(stack.server, "GET", "/api/v1/notifications")[1] == {"items": [], "unread": 0, "available": False}


class BusyVoice:
    """XENIO's voice: busy for the first ``busy`` tries (a turn running, or already speaking), then free."""

    def __init__(self, busy=0):
        self.busy, self.said, self.tries = busy, [], 0
        self.done = threading.Event()
        self.wake_enabled = True

    async def announce(self, text):
        self.tries += 1
        if self.tries <= self.busy:
            return False
        self.said.append(text)
        self.done.set()
        return True

    def hush(self):
        pass


def test_a_notice_waits_until_xenio_is_free_instead_of_being_lost(stack):  # noqa: F811
    """2026-12-16: notifications and schedules should speak like the DSA reminders; a busy XENIO dropped them."""
    voice = BusyVoice(busy=2)
    stack.ctl.voice = voice
    try:
        ok = asyncio.run_coroutine_threadsafe(stack.ctl._say_when_free("Reminder: stand-up", every=0.01), stack.loop).result(5)
        assert ok and voice.said == ["Reminder: stand-up"] and voice.tries == 3
        late = BusyVoice(busy=10_000)
        stack.ctl.voice = late
        gave_up = asyncio.run_coroutine_threadsafe(stack.ctl._say_when_free("x", wait=0.05, every=0.01), stack.loop).result(5)
        assert gave_up is False and late.said == []
    finally:
        stack.ctl.voice = None


def test_notices_are_said_one_at_a_time_in_order(stack):  # noqa: F811
    voice = BusyVoice()
    stack.ctl.voice = voice

    async def both():
        await asyncio.gather(stack.ctl._say_when_free("first"), stack.ctl._say_when_free("second"))
    try:
        asyncio.run_coroutine_threadsafe(both(), stack.loop).result(5)
        assert voice.said == ["first", "second"]
    finally:
        stack.ctl.voice = None


def test_schedule_results_and_dsa_reminders_are_spoken_and_kept(stack, tmp_path):  # noqa: F811
    stack.ctl.notifications = centre(tmp_path)
    voice = BusyVoice()
    stack.ctl.voice = voice
    try:
        scheduled = stack.ctl.notifications.add("Morning check", "Two new emails from Priya", source="schedule")
        dsa = SimpleNamespace(id=None, title="DSA", message="Today's problem is ready", priority="normal", source="reminder")
        stack.ctl.deliver_notifications([scheduled, dsa])
        for _ in range(100):
            if len(voice.said) == 2:
                break
            threading.Event().wait(0.05)
        assert voice.said == ["Sir, Morning check. Two new emails from Priya.", "Sir, reminder: Today's problem is ready."]
        items = stack.ctl.notifications.centre()["items"]
        assert {i["title"] for i in items} == {"Morning check", "DSA"}  # the DSA coach's notice is in the centre too
        assert stack.ctl.notifications.pending() == []
    finally:
        stack.ctl.voice = None
        stack.ctl.notifications = None


def test_speaking_notifications_can_be_switched_off(stack):  # noqa: F811
    voice = BusyVoice()
    stack.ctl.voice = voice
    try:
        stack.ctl.save_ui_settings({"speak_notifications": False})
        stack.ctl.speak_notice("Reminder: stand-up")
        threading.Event().wait(0.2)
        assert voice.tries == 0
        stack.ctl.save_ui_settings({"speak_notifications": True})
        stack.ctl.speak_notice("Reminder: stand-up")
        assert voice.done.wait(5)
    finally:
        stack.ctl.voice = None


def test_phantom_mode_needing_you_is_said_and_kept(stack, tmp_path):  # noqa: F811
    stack.ctl.notifications = centre(tmp_path)
    voice = BusyVoice()
    stack.ctl.voice = voice
    try:
        stack.ctl.phantom_notify("Phantom Mode needs you", "Riya asked about Friday.", "attention")
        assert voice.done.wait(5) and voice.said == ["Phantom Mode needs you: Riya asked about Friday."]
        stack.ctl.phantom_notify("Phantom Mode ended", "3 messages sent.", "info")
        threading.Event().wait(0.2)
        assert len(voice.said) == 1  # a plain update is shown, not said
        assert [i["source"] for i in stack.ctl.notifications.centre()["items"]] == ["phantom", "phantom"]
    finally:
        stack.ctl.voice = None
        stack.ctl.notifications = None


def test_the_engineering_team_needing_you_is_said():
    from app.main import _UiNotifications

    said, published = [], []
    notes = _UiNotifications(None, lambda t, d: published.append(t))
    notes.speak = said.append
    notes.add("Engineering", "A plan is waiting for you", priority="normal", action_required=True)
    notes.add("Engineering", "Task 2 started", priority="normal")
    notes.add("Engineering", "Done and verified", priority="high")
    assert said == ["Engineering: A plan is waiting for you", "Engineering: Done and verified"]
    assert published == ["engineering.milestone"] * 3


def test_chat_and_the_briefing_say_the_same_as_the_bell(tmp_path, monkeypatch):
    """2026-12-27: the bell was cleared, and chat still told of "10 unread notifications" from weeks before: they had never been shown as a toast."""
    from app import briefing
    from app.tools import personal
    from app.safety.policy import PathPolicy
    from app.tools.base import ToolContext
    c, ctx = centre(tmp_path), ToolContext(paths=PathPolicy(workspace=tmp_path))
    monkeypatch.setattr(personal, "_make", lambda what: c)

    def say(action: str) -> list[dict]:
        return personal.notifications({"action": action}, ctx).to_dict()["data"]["notifications"]

    old = [c.add("Engineering", f"Build {n} is done", source="engineering") for n in range(12)]
    assert old[0] and old[0].id
    c.mark_delivered([old[0].id])  # a toast is not reading it
    assert len(say("list")) == 10 and say("list")[0]["message"] == "Build 11 is done"
    c.clear_centre()
    assert say("list") == [] and c.pending() == [] and briefing.gather(notifications=c)["notifications"]["unread"] == []
    assert len(say("recent")) == 10 and all(n["read"] for n in say("recent"))  # still there when asked for
    c.add("Reminder", "Stand-up", source="reminder")
    assert [n["message"] for n in say("list")] == ["Stand-up"]
    assert personal.notifications({"action": "clear"}, ctx).success
    assert c.centre() == {"items": [], "unread": 0} and say("list") == []  # cleared in chat is cleared in the bell too
