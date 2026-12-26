"""How notifications sound (app/mail/aloud.py), and the morning brief on the phone: at its time, once, with your name."""

import threading
import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.daily_brief import DailyBrief
from app.mail import aloud
from app.ui import push
from tests.test_mail_cloud import NOON, iso
from tests.test_phone_app import phone  # noqa: F401 - fixture
from tests.test_talk import me  # noqa: F401 - fixture
from tests.test_engineering_service import settings  # noqa: F401 - fixture
from tests.test_ui_backend import stack  # noqa: F401 - fixture


@pytest.mark.parametrize("title, body, tag, said", [
    ("Acme", "They ask when you can start.", "mail-m1", "Sir, Acme wrote to you. They ask when you can start."),
    ("Acme: your yes?", "They want a call on Monday. An answer is ready.", "L12ab", "Sir, Acme wrote to you. They want a call on Monday. My answer is ready: I only need your yes."),
    ("Acme answered", "They are interested.", "mail-m2", "Sir, Acme answered. They are interested."),
    ("Reminder", "Drink water", "rem-C1", "Sir, reminder: Drink water."), ("Reminder", "Tea is ready.", "", "Sir, reminder: Tea is ready."),
    ("Viva in 10 min", "Room 204", "calendar", "Sir, Viva in 10 minutes. Room 204."), ("Viva in 1 min", "On your calendar", "calendar", "Sir, Viva in 1 minute."),
    ("Your 9-day streak ends tonight", "One problem keeps it.", "streak", "Sir, your 9-day streak ends tonight. One problem keeps it."),
    ("XENIO needs your yes", "XENIO wants to delete a file.", "approval", "Sir, I need your yes. I want to delete a file."),
    ("XENIO", "It is 4.", "answer", "It is 4."), ("Exam at 16:00", "Until 17:30, room 204", "calendar", "Sir, Exam at 4 PM. Until 5:30 PM, room 204."),
    ("Doctor", "Bring the 2:05 PM papers", "calendar", "Sir, Doctor. Bring the 2:05 PM papers.")])
def test_every_note_is_said_as_somebody_would_say_it(title, body, tag, said):
    assert aloud.words(title, body, tag) == said


def test_never_half_a_sentence():
    long = aloud.short("यह एक लंबा वाक्य है। " * 200)
    assert len(long.encode()) <= aloud.BYTES and long.endswith("।")


def test_the_server_says_the_morning_with_your_name_at_nine(phone):  # noqa: F811
    def at(hour, minute=0):
        return datetime.fromisoformat(iso(NOON + 86400)).replace(hour=hour, minute=minute).timestamp()

    phone.at.at = at(8, 58)
    phone.watch._daily()
    assert not phone.got
    phone.at.at = at(9, 1)
    phone.watch._daily()
    phone.watch._daily()
    assert len(phone.got) == 1 and phone.got[0]["title"].startswith("Good morning, Sam") and phone.got[0]["say"].startswith("Good morning, Sam. It's ")
    assert phone.post[0][1]["Urgency"] == "high" and phone.got[0]["page"] == "today"


def test_the_longest_note_still_fits(phone):  # noqa: F811
    phone.tell("कंपनी " * 40, "उन्होंने लिखा है। " * 60, tag="mail-m1", say="नमस्ते। " * 600)
    assert phone.got and len(phone.got[0]["say"].encode()) <= aloud.BYTES


def test_the_phone_gets_it_at_its_time_even_when_the_mac_told_you_earlier(tmp_path):
    now = {"t": datetime(2026, 12, 24, 8, 30).timestamp()}
    b = DailyBrief(tmp_path, dict, lambda: now["t"])
    b.set_settings({"name": "Sam"})
    assert b.settings()["time"] == "09:00" and b.due_on_open()
    b.mark_delivered()
    assert not b.due_on_phone()
    now["t"] = datetime(2026, 12, 24, 9, 0, 20).timestamp()
    assert b.due_on_phone() and not b.due()
    b.mark_phoned()
    assert not b.due_on_phone() and b.phoned() == "2026-12-24"
    b.set_settings({"on": False})
    now["t"] += 86400
    assert not b.due_on_phone()


def test_the_mac_words_it_too_and_leaves_the_voice_to_the_phone(stack, monkeypatch):  # noqa: F811
    ctl, told, said = stack.ctl, [], []
    ctl.daily_brief.set_settings({"name": "Sam", "time": "00:00", "speak": True})
    monkeypatch.setattr(ctl.daily_brief, "due_on_phone", lambda: not told)
    monkeypatch.setattr(ctl.daily_brief, "due", lambda: len(told) == 1 and not ctl.daily_brief._state().get("delivered"))
    ctl.remote = SimpleNamespace(apps=lambda: {"apps": [{"id": "a"}]}, notify=lambda title, body, **more: told.append((title, body, more)))
    ctl.voice = SimpleNamespace()

    async def say(text):
        said.append(text)

    monkeypatch.setattr(ctl, "_say_when_free", say)

    async def once():
        task = asyncio.ensure_future(ctl.keep_briefing(0.05))
        for _ in range(400):  # up to 20 s: the first brief of a day opens everything
            await asyncio.sleep(0.05)
            if told and ctl.daily_brief._state().get("delivered"):
                break
        await asyncio.sleep(0.3)
        task.cancel()

    try:
        asyncio.run(once())
    finally:
        ctl.voice = ctl.remote = None
    title, _body, more = told[0]
    assert len(told) == 1 and title.startswith("Good ") and "Sam" in title and more["say"].startswith("Good ") and more["tag"] == "brief"


def test_push_takes_what_we_make():
    assert push.clip("x" * 500, 80).endswith("…")


def test_your_google_calendar_speaks_with_the_mac_on_and_off(phone):  # noqa: F811
    for away in (True, False):
        phone.got.clear()
        start = NOON + (90000 if away else 100000)
        phone.at.at = start
        phone.watch.calendar.items = [{"id": f"e{away}", "title": "Data structures lab", "start": iso(start + 600), "location": "Room 204"}]
        phone.watch.look_again()
        if not away:
            phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_done": "2026-12-24"})
        for _ in range(3):
            phone.watch._soon()
            phone.watch.step()
        said = [n["say"] for n in phone.got if n["tag"] == "calendar"]
        assert said == ["Sir, Data structures lab in 10 minutes. Room 204."], away


def test_reminders_and_all_day_events_are_in_the_briefing(phone):  # noqa: F811
    phone.at.at = NOON
    phone.watch.calendar.items = [{"id": "a", "title": "Submit the lab file", "start": "2026-12-23", "all_day": True}, {"id": "b", "title": "Viva", "start": iso(NOON + 7200)}]
    phone.watch.look_again()
    phone.ask("POST", "/api/remind", {"text": "Call home", "when": "in 20 minutes"})
    said = phone.watch.brief(phone.room.state()["digest"])["say"]
    assert "All day: Submit the lab file." in said and "Viva at 14:00" in said and "Call home" in said

    from app import daily_brief as db
    now = datetime(2026, 12, 23, 9, 0).astimezone()
    lines = db.headline({"schedule": {"available": True, "events": [{"title": "Submit the lab file", "start": "2026-12-23", "all_day": True}, {"title": "Viva", "start": "2026-12-23T14:00:00+05:30", "end": "2026-12-23T15:00:00+05:30"}]},
                         "reminders": {"available": True, "items": [{"text": "Take medicine", "at": "2026-12-23T08:00:00+05:30"}, {"text": "Call home", "at": "2026-12-23T17:00:00+05:30"}, {"text": "Gym", "at": "2026-12-24T07:00:00+05:30"}]}}, now)
    assert "All day: Submit the lab file." in lines and "1 reminder today, Call home at 5 PM." in lines


def test_a_reminder_of_the_mac_comes_again_the_next_day(monkeypatch):
    from app.ui import remote as r
    sent = []
    one = r.Remote.__new__(r.Remote)
    one._lock = threading.RLock()
    one.kept, one.tailnet, one._post, one.apps = SimpleNamespace(on=True, push_key="k", devices=[]), SimpleNamespace(host=""), None, lambda: {"apps": [{"id": "a", "endpoint": "https://x"}]}
    monkeypatch.setattr(r.push, "send", lambda sub, note, *a, **k: sent.append((note, a)))
    for at in (1000.0, 87400.0):
        monkeypatch.setattr(r.time, "time", lambda at=at: at)
        one.notify("Reminder", "Take medicine", page="reminders", tag="rem-4", urgent=True, wait=True)
    assert [n["say"] for n, _ in sent] == ["Sir, reminder: Take medicine."] * 2 and sent[0][0]["n"] != sent[1][0]["n"]


def test_no_piece_takes_longer_to_make_than_the_ones_before_it_take_to_say():
    """2026-12-23: "it goes silent midway". A Mac makes 1.7 seconds of voice in one."""
    for text in ("Hello sir! It's XENIO. Your mail, your reminders, and your briefing at nine every morning: I tell you, also while your phone is locked.",
                 "Sir, Acme wrote to you. They would like to talk on Monday at four in the afternoon, ask for your resume, and want to know when you can start. My answer is ready: I only need your yes."):
        parts = aloud.pieces(text)
        assert "".join(parts).replace(" ", "") == text.replace(" ", "") and max(map(len, parts)) <= 160
        made = sum(map(len, parts[:2])) / 1.7  # a note begins when two are there
        for i in range(2, len(parts)):
            made += len(parts[i]) / 1.7
            assert made <= sum(map(len, parts[:2])) / 1.7 + sum(map(len, parts[:i]))
