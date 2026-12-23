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
        def recent(self):
            return {"account": "", "messages": [{"id": str(i), "sender": who, "unread": True, "important": True} for i, who in
                                                enumerate(("Priya <p@x.com>", "Priya <p@x.com>", "Rahul <r@x.com>"))]}

    sections = {"inbox": {"available": True, **db.inbox_section(Mail())}}
    assert db.headline(sections, NINE) == ["3 important emails from Priya and 1 other."]


def test_mail_gmail_did_not_mark_important_still_shows():
    """2026-12-22: "nothing shows in the daily brief ... mails are there": 10 unread, 1 marked important by Gmail."""
    def said(*mails):
        box = type("Mail", (), {"recent": lambda self: {"account": "me@gmail.com", "messages": list(mails)}})()
        section = {"available": True, **db.inbox_section(box)}
        return db.headline({"inbox": section}, NINE), section

    mail = lambda i, who, **k: {"id": f"m{i}", "sender": f"{who} <a@x.com>", "unread": True, **k}  # noqa: E731
    lines, box = said(mail(1, "Bank"), mail(2, "College"))
    assert lines == ["2 unread emails, the latest from Bank."] and [m["from"] for m in box["messages"]] == ["Bank", "College"]
    lines, box = said(mail(0, "Priya", important=True), *(mail(i, f"P{i}") for i in range(1, 10)))
    assert lines == ["1 important email from Priya, and 9 more unread."] and box["unread"] == 10 and len(box["messages"]) == 6
    lines, box = said(*(mail(i, f"P{i}", unread=False) for i in range(5)))
    assert lines == ["No unread email."] and len(box["messages"]) == 3 and not box["messages"][0]["unread"]  # read ones, marked as read
    assert said()[0] == ["No unread email."]


def test_a_brief_with_a_source_that_did_not_answer_is_tried_again_soon(tmp_path):
    now, asked = [1_797_900_000.0], []

    def inbox():
        asked.append(1)
        if len(asked) == 1:
            raise IntegrationError("Could not reach Google")
        return {"messages": []}

    brief = db.DailyBrief(tmp_path, lambda: {"inbox": inbox}, clock=lambda: now[0])
    assert not brief.brief()["sections"]["inbox"]["available"] and brief.brief()["cached"]
    now[0] += 30
    assert brief.brief()["sections"]["inbox"]["available"] and len(asked) == 2
    now[0] += 300
    assert brief.brief()["cached"] and len(asked) == 2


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
    assert b.settings() == {"on": True, "time": "09:00", "speak": True, "name": "", "on_open": True}
    assert not b.due()  # before 9
    clock.t += 105 * 60
    assert b.due()
    b.brief(fresh=True)
    b.mark_delivered()
    assert not b.due()  # once a day
    clock.t += 24 * 3600
    assert b.due()  # the next morning again
    clock.t += 6 * 3600  # 15:15: too late for a morning brief to be pushed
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
    assert not b.due_on_open() and not b.due()  # opened again, and the 9 AM one: not a second time today
    clock.t += 24 * 3600 - 9 * 60  # 6:01 the next day
    assert b.due_on_open()
    clock.t += 16 * 3600  # 22:01: still the first open of that day
    assert b.due_on_open()
    b.set_settings({"on_open": False})
    assert not b.due_on_open() and b.settings()["on_open"] is False
    b.set_settings({"on_open": True, "on": False})
    assert not b.due_on_open()  # the brief switched off: nothing on open either


def test_google_is_asked_every_ten_minutes_and_what_is_here_every_time(tmp_path):
    clock, google = Clock(NINE), []
    letters = [item(2, "todo", "Send your transcript", do="seen", id="m1"), item(3, "letter", "Acme is interested", do="letter", id="L1")]
    b = db.DailyBrief(tmp_path, lambda: {"schedule": lambda: google.append(1) or {"events": []}, "mail": lambda: mail(*letters)}, clock=clock)
    first = b.brief()
    assert [x["title"] for x in first["needs"]] == ["Send your transcript", "Acme is interested"] and not first["cached"]
    letters.pop(0)  # you pressed Done
    clock.t += 60
    again = b.brief()
    assert [x["title"] for x in again["needs"]] == ["Acme is interested"] and again["one_thing"]["title"] == "Acme is interested" and "transcript" not in again["spoken"]
    assert again["cached"] and again["made"] == first["made"] and len(google) == 1
    b.brief(fresh=True)
    assert len(google) == 2
    clock.t += 11 * 60
    b.brief()
    assert len(google) == 3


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
        def recent(self):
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


# ---- what needs you, first (2026-12-23) --------------------------------------------------------------------------------------

def item(rank, kind, title, **more):
    return {"rank": rank, "kind": kind, "title": title, "text": f"About {title}.", "said": f"{title}.", "id": "x1", "do": "", "mail": "", "thread": "", "at": 0.0, **more}


def mail(*needs, **more):
    return {"available": True, "on": True, "outreach": True, "needs": list(needs), "n": len(needs), "did": "", "next": "", "matters": [], "coming": [], **more}


def test_what_needs_you_is_said_first_and_the_first_of_it_is_the_one_thing():
    sections = {"mail": mail(item(2, "letter", "Acme is interested", do="letter", id="L1"), item(2, "date", "Interview with Bolt, tomorrow at 11 AM"), item(5, "start", "“Summer” is ready to start", do="campaign", id="K1"),
                             did="Since yesterday: I wrote to 8 companies.", next="10 letters go out today."),
                "heads_up": {"available": True, "approvals": 1, "items": []}, "tasks": {"available": True, "counts": {"overdue": 1}, "top": [{"title": "Lab file", "overdue": True, "due": "2026-12-10"}]}, "dsa": dsa()}
    made = db.compose(sections, NINE, "Tanishq")
    assert [x["kind"] for x in made["needs"]] == ["approval", "letter", "date", "task", "start"]
    assert made["one_thing"]["kind"] == "approval" and made["needs"][1]["href"] == "#/mail/L1" and made["needs"][1]["action"] == "Read it" and made["needs"][-1]["href"] == "#/mail/K1"
    assert made["spoken"].startswith("Good morning, Tanishq. It's Friday, 11 December. Five things need you. 1 approval waits for your yes or no. Acme is interested. Interview with Bolt, tomorrow at 11 AM. And 2 more.")
    assert made["spoken"].endswith("Since yesterday: I wrote to 8 companies. 10 letters go out today.") and "one thing" not in made["spoken"]
    del sections["heads_up"], sections["tasks"]
    made = db.compose(sections, NINE)
    assert made["one_thing"] == {"kind": "letter", "title": "Acme is interested", "why": "About Acme is interested.", "href": "#/mail/L1", "action": "Read it"}


def test_small_things_are_listed_but_todays_problem_stays_the_one_thing():
    made = db.compose({"mail": mail(item(7, "missing", "2 companies need you", do="campaign", id="K1")), "dsa": dsa()}, NINE)
    assert made["one_thing"]["kind"] == "dsa" and len(made["needs"]) == 1
    assert "One thing needs you. 2 companies need you." in made["spoken"] and made["spoken"].endswith("Your one thing: Solve Two Sum.")


def test_an_interview_that_starts_soon_is_there_once():
    sections = {"schedule": {"available": True, "events": [ev("Interview with Bolt (Data intern)", "09:30", "10:15")]}, "mail": mail(item(2, "date", "Interview with Bolt, today at 9:30 AM"))}
    wants = db.needs(sections, NINE)
    assert [x["kind"] for x in wants] == ["meeting"] and wants[0]["said"] == "Get ready for Interview with Bolt (Data intern): it starts in 30 min, at 9:30 AM."


def test_important_mail_is_told_with_what_it_says():
    also = [{"sender": "HDFC Bank", "summary": "A new device signed in to your account.", "importance": "urgent"}, {"sender": "Priya", "summary": "The lab moved to Friday", "importance": "important"}]
    inbox = {"available": True, "messages": [{"from": "Shop", "unread": True, "important": True}], "unread": 1, "important": 1}
    assert db.headline({"mail": mail(matters=also), "inbox": inbox}, NINE) == ["2 important emails: HDFC Bank: A new device signed in to your account. Priya: The lab moved to Friday."]
    assert db.headline({"mail": {"available": True, "on": False}, "inbox": inbox}, NINE) == ["1 important email from Shop."]


@pytest.mark.parametrize("text", ["what needs my attention?", "Does anything need my attention", "what all needs my attention today", "anything important?", "xenio, anything urgent today?", "give me what is important",
                                  "what's important today bro", "what do you need from me?", "is there anything waiting for me", "what is pending for me", "what should i do today", "what do I have to do today?", "is there anything that needs me"])
def test_asking_what_matters(text):
    assert db.asks_what_matters(text)


@pytest.mark.parametrize("text", ["what does my mom want me to buy", "what should I do now", "what is important in a system design interview", "remind me to call mom", "what needs to be installed for this project",
                                  "why is attention important in transformers", "what do you want to eat", "tell me something interesting", "what should I do first in this code", ""])
def test_other_questions_about_what_to_do_go_on_to_the_model(text):
    assert not db.asks_what_matters(text)


def test_the_answer_looks_again_at_what_xenio_knows_but_not_at_google(tmp_path):
    asked = []
    now = [NINE.timestamp()]
    letters = [item(2, "letter", "Acme is interested", do="letter")]
    b = db.DailyBrief(tmp_path, lambda: {"schedule": lambda: asked.append("google") or {"events": []}, "mail": lambda: mail(*letters), "dsa": lambda: dsa()}, clock=lambda: now[0])
    assert b.attention() == "One thing needs you. Acme is interested."
    letters.clear()
    now[0] += 60
    assert b.attention() == "Nothing needs you right now. A good next step: solve Two Sum." and asked == ["google"]


def test_the_chat_tells_what_needs_you_without_the_model(tmp_path):
    import asyncio

    from app.fastpath import FastPath
    from app.safety import policy as p

    fp = FastPath(p.PathPolicy(workspace=tmp_path))
    fp.brief = lambda: db.DailyBrief(tmp_path, lambda: {"mail": lambda: mail(item(2, "letter", "Acme is interested"))})
    reply = asyncio.run(fp.handle("what needs my attention?"))
    assert reply.ok and reply.text == "One thing needs you. Acme is interested." and "own records" in reply.note
