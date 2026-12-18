"""The daily brief (app/daily_brief.py): facts only from the sources, the one thing by a fixed order, a slow or broken
source reported (never filled in), and once a morning at the chosen time."""

import time
from datetime import datetime, timedelta, timezone

import pytest

from app import daily_brief as db
from app.integrations.base import IntegrationError

TZ = timezone(timedelta(hours=5, minutes=30))
NINE = datetime(2026, 12, 11, 9, 0, tzinfo=TZ)


def ev(title, start, end, **kw):
    return {"title": title, "start": f"2026-12-11T{start}:00+05:30", "end": f"2026-12-11T{end}:00+05:30", **kw}


def dsa(**kw):
    base = {"available": True, "started": True, "streak": {"current": 4, "best": 6, "today": 0, "goal": 1, "done_today": False, "at_risk": False},
            "today": {"id": 3, "title": "Two Sum", "level": "Easy", "concept": "Hash map", "status": "todo"}, "plan": [], "resolves_due": 0, "resolves": []}
    return {**base, **kw}


def test_sender_names_and_clock():
    assert db.sender_name('"Priya Shah" <priya@x.com>') == "Priya Shah"
    assert db.sender_name("noreply@bank.com") == "noreply"
    assert db._say_clock("14:05") == "2:05 PM" and db._say_clock("09:00") == "9 AM"


@pytest.mark.parametrize("sections,kind", [
    ({"schedule": {"available": True, "events": [ev("Standup", "10:00", "10:15")]}, "dsa": dsa()}, "meeting"),  # within 90 min
    ({"schedule": {"available": True, "events": [ev("Review", "15:00", "16:00")]}, "dsa": dsa()}, "dsa"),  # later: not yet
    ({"tasks": {"available": True, "top": [{"title": "Pay rent", "overdue": True, "due": "2026-12-10"}]}, "dsa": dsa()}, "task"),
    ({"dsa": dsa(streak={"current": 4, "best": 4, "today": 0, "goal": 1, "done_today": False, "at_risk": True})}, "streak"),
    ({"dsa": dsa(streak={"current": 4, "best": 4, "today": 1, "goal": 1, "done_today": True, "at_risk": False},
                 plan=[{"title": "Group Anagrams", "done": False, "type": "resolve", "why": "re-solve from memory", "id": 7}])}, "plan"),
    ({"dsa": dsa(streak={"current": 4, "best": 4, "today": 1, "goal": 1, "done_today": True, "at_risk": False}, resolves_due=2,
                 resolves=[{"id": 7, "title": "Group Anagrams", "level": "Medium"}])}, "resolve"),
    ({}, "open"),
])
def test_the_one_thing_follows_a_fixed_order(sections, kind):
    thing = db.one_thing(sections, NINE)
    assert thing["kind"] == kind and thing["href"].startswith("#/")


def test_finished_meetings_are_not_the_one_thing_and_the_headline_counts_what_is_left():
    sections = {"schedule": {"available": True, "events": [ev("Early call", "07:00", "08:00"), ev("Lunch", "13:00", "14:00"), {"title": "Holiday", "start": "2026-12-11", "end": "2026-12-12", "all_day": True}]}}
    lines = db.headline(sections, NINE)
    assert lines[0] == "1 event left today, first Lunch at 1 PM."
    assert db.one_thing(sections, NINE)["kind"] == "open"


def test_mail_headline_names_the_senders():
    class Mail:  # through inbox_section, as the brief gets it (the bug on 2026-12-11: "from someone")
        def search(self, important_only=False, limit=6):
            return {"account": "", "messages": [{"id": "1", "sender": "Priya <p@x.com>"}, {"id": "2", "sender": "Priya <p@x.com>"}, {"id": "3", "sender": "Rahul <r@x.com>"}]}

    sections = {"inbox": {"available": True, **db.inbox_section(Mail())}}
    assert db.headline(sections, NINE) == ["3 important emails from Priya and 1 other."]


def test_a_broken_or_slow_source_is_reported_never_filled_in():
    def broken():
        raise IntegrationError("Gmail is not connected")

    def slow():
        time.sleep(2)
        return {"events": [ev("Ghost", "10:00", "11:00")]}

    out = db.gather({"inbox": broken, "schedule": slow, "tasks": lambda: {"counts": {}, "top": []}}, timeout=0.3)
    assert out["inbox"] == {"available": False, "reason": "Gmail is not connected"}
    assert out["schedule"]["available"] is False and "did not answer" in out["schedule"]["reason"]
    assert out["tasks"]["available"] is True
    made = db.compose(out, NINE)
    assert "Ghost" not in made["spoken"] and "couldn't check your calendar or your email" in made["spoken"]


def test_the_spoken_brief_is_short_and_greets_by_name():
    made = db.compose({"dsa": dsa()}, NINE, "Tanishq")
    assert made["spoken"].startswith("Good morning, Tanishq. It's Friday, 11 December.")
    assert "Your one thing: Solve Two Sum." in made["spoken"] and len(made["spoken"].split()) < 80


class Clock:
    def __init__(self, at: datetime):
        self.t = at.timestamp()

    def __call__(self):
        return self.t


def test_made_once_a_morning_at_the_chosen_time(tmp_path):
    clock = Clock(datetime(2026, 12, 11, 7, 30).astimezone())
    calls = []
    b = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: calls.append(1) or dsa()}, clock=clock)
    assert b.settings() == {"on": True, "time": "08:00", "speak": True, "name": "", "on_open": True}
    assert not b.due()  # before 8
    clock.t += 45 * 60
    assert b.due()
    b.brief(fresh=True)
    b.mark_delivered()
    assert not b.due()  # once a day
    clock.t += 24 * 3600
    assert b.due()  # the next morning again
    clock.t += 7 * 3600  # 15:15: too late for a morning brief to be pushed
    assert not b.due()
    b.set_settings({"on": False})
    clock.t += 17 * 3600
    assert not b.due()


def test_the_first_open_after_6_am_reads_the_brief_once_a_day(tmp_path):
    """2026-12-16: "after every morning 6 am whenever i open xenio" the brief comes without asking."""
    clock = Clock(datetime(2026, 12, 11, 5, 30).astimezone())
    b = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: dsa()}, clock=clock)
    assert not b.due_on_open()  # 5:30 AM is still last night
    clock.t += 40 * 60
    assert b.due_on_open()  # 6:10
    b.mark_delivered()
    assert not b.due_on_open() and not b.due()  # opened again, and the 8 AM one: not a second time today
    clock.t += 24 * 3600 - 9 * 60  # 6:01 the next day
    assert b.due_on_open()
    clock.t += 16 * 3600  # 22:01: still the first open of that day
    assert b.due_on_open()
    b.set_settings({"on_open": False})
    assert not b.due_on_open() and b.settings()["on_open"] is False
    b.set_settings({"on_open": True, "on": False})
    assert not b.due_on_open()  # the brief switched off: nothing on open either


def test_a_brief_is_kept_for_ten_minutes_unless_refreshed(tmp_path):
    clock = Clock(NINE)
    calls = []
    b = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: calls.append(1) or dsa()}, clock=clock)
    b.brief()
    b.brief()
    assert len(calls) == 1
    b.brief(fresh=True)
    assert len(calls) == 2
    clock.t += 11 * 60
    b.brief()
    assert len(calls) == 3


def test_settings_are_checked(tmp_path):
    b = db.DailyBrief(tmp_path, lambda: {})
    with pytest.raises(ValueError):
        b.set_settings({"time": "8am"})
    assert b.set_settings({"time": "07:15", "speak": False, "name": "Tanishq <script>"})["name"] == "Tanishq script"
    assert b.settings()["time"] == "07:15" and b.settings()["speak"] is False


def test_the_sources_shape_real_integration_output():
    class Cal:
        def events(self, when, limit, now=None):
            return {"events": [{"title": "Standup", "start": "2026-12-11T10:00", "end": "2026-12-11T10:15", "description": "secret notes", "attendees": 4}]}

    class Mail:
        def search(self, important_only=False, limit=6):
            return {"account": "me@gmail.com", "messages": [{"id": "m1", "sender": "Priya <p@x.com>", "subject": "Hi", "snippet": "x" * 400}]}

    assert db.schedule_section(Cal(), NINE) == {"events": [{"title": "Standup", "start": "2026-12-11T10:00", "end": "2026-12-11T10:15"}]}
    m = db.inbox_section(Mail())["messages"][0]
    assert m["from"] == "Priya" and len(m["snippet"]) <= 141


# ---- through XENIO's local server ----------------------------------------------------------------------------------------

from tests.test_engineering_service import repo, settings  # noqa: E402,F401 - fixtures
from tests.test_ui_backend import call, stack  # noqa: E402,F401 - fixtures


def test_the_brief_through_the_server(stack, tmp_path):  # noqa: F811
    stack.ctl._daily_brief = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: dsa(), "inbox": lambda: (_ for _ in ()).throw(IntegrationError("Gmail is not connected"))})
    status, body, _ = call(stack.server, "GET", "/api/v1/brief")
    assert status == 200 and body["one_thing"]["kind"] == "dsa" and body["sections"]["inbox"]["available"] is False and body["seen"] is False
    status, body, _ = call(stack.server, "POST", "/api/v1/brief", {"op": "settings", "time": "07:00", "name": "Tanishq"})
    assert status == 200 and body["settings"]["time"] == "07:00" and body["spoken"].startswith("Good")
    status, body, _ = call(stack.server, "POST", "/api/v1/brief", {"op": "settings", "time": "7am"})
    assert status == 422
    assert call(stack.server, "POST", "/api/v1/brief", {"op": "seen"})[0] == 200
    assert call(stack.server, "GET", "/api/v1/brief")[1]["seen"] is True
    assert call(stack.server, "GET", "/api/v1/brief", token=False)[0] == 401


def test_opening_xenio_reads_the_brief_once_on_xenios_voice(stack, tmp_path):  # noqa: F811
    import threading
    from types import SimpleNamespace

    said, done = [], threading.Event()

    async def announce(text):
        said.append(text)
        done.set()
        return True

    # 9 AM where the tests run (CI is on UTC: 9 AM in India was 3:30 AM there, before the brief's day starts)
    stack.ctl._daily_brief = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: dsa()}, clock=Clock(datetime(2026, 12, 11, 9, 0).astimezone()))
    stack.ctl.voice = SimpleNamespace(announce=announce, hush=lambda: None)
    try:
        status, body, _ = call(stack.server, "POST", "/api/v1/brief", {"op": "opened"})
        assert status == 200 and body == {"started": True}
        assert done.wait(5) and said[0].startswith("Good")
        assert call(stack.server, "POST", "/api/v1/brief", {"op": "opened"})[1] == {"started": False}  # a reload: not again
        assert len(said) == 1
        assert any(e["type"] == "brief.ready" for e in stack.hub.since(0)[0])
    finally:
        stack.ctl.voice = None


# ---- asked for in words ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["play today's brief", "play todays brief", "Play today's breif", "brief me", "what's my briefing",
                                  "read my morning brief", "give me the daily brief", "today's brief", "brief", "xenio play todays briefing",
                                  "tell me my brief for today"])
def test_any_words_that_name_the_brief_ask_for_it(text):
    assert db.parse_brief_command(text) is not None


@pytest.mark.parametrize("text", ["play despacito", "give me a brief summary of world war 2", "be brief", "keep it brief please",
                                  "brief me on the 3pm meeting", "prepare the meeting briefing", "write a design brief for the logo",
                                  "briefly explain recursion", "play brief encounter soundtrack on spotify", ""])
def test_brief_as_a_word_or_a_meeting_briefing_is_not_the_daily_brief(text):
    assert db.parse_brief_command(text) is None


def test_play_todays_brief_is_the_brief_never_spotify(tmp_path, monkeypatch):
    """The 2026-12-11 bug: "play today's brief" opened Spotify."""
    import asyncio

    from app.fastpath import FastPath
    from app.safety import policy as p
    from tests.test_fastpath import CATALOG, FakeDesktop, FakeMusic

    music = FakeMusic(service="spotify")
    fp = FastPath(p.PathPolicy(workspace=tmp_path), music=music, desktop=FakeDesktop(CATALOG))
    b = db.DailyBrief(tmp_path, lambda: {"dsa": lambda: dsa()})
    fp.brief = lambda: b
    reply = asyncio.run(fp.handle("play today's brief"))
    assert reply is not None and reply.ok and music.calls == []
    assert reply.text.startswith("Good") and "Your one thing: Solve Two Sum." in reply.text
    assert reply.attachments == [{"kind": "brief", "id": b.brief()["day"]}]
    assert asyncio.run(fp.handle("play today's brief again")).text  # "again": made fresh
