"""What XENIO does without you in a conversation with a company, and where it stops: answers (rules.may_go_to_a_company), times in your calendar (diary.py) and "write again in March".
Gmail, Google Calendar and the models are made up; the mailbox keeps whole conversations, like the real one."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.integrations.base import IntegrationError
from app.mail import outreach, rules
from app.mail.room import MailError, Mailroom
from app.mail.store import MailStore
from tests.test_mail_cloud import Calendar, Clock, Gmail
from tests.test_outreach import DAY, MORNING, Model, Web

IST = ZoneInfo("Asia/Kolkata")
FIXED = {"state": "fixed", "what": "Interview", "start": "2026-12-28T11:00", "minutes": 0, "about": "", "place": ""}
YES = "Thank you! Monday, 28 December at 11:00 suits me well.\n\nSam"


class Mailbox(Gmail):
    """It keeps every conversation: what you sent and what came."""

    def __init__(self, clock):
        super().__init__()
        self.clock, self.spam = clock, set()

    def note(self, thread, mid, mine, body, at=None):
        self.talks.setdefault(thread, []).append({"id": mid, "mine": mine, "at": at or self.clock.at, "sender": "", "message_id": f"<{mid}@x>", "body": body})

    def come(self, mid, sender, body, thread, subject="Re: Backend internship", inbox=True, **headers):
        self.put(mid, sender, subject, body, thread=thread, **headers)
        self.box[mid]["at"] = self.clock.at
        self.box[mid]["labels"] = [] if inbox else ["SPAM"] if mid in self.spam else []
        self.note(thread, mid, False, body)
        if not inbox:
            self.elsewhere.append((mid, thread))

    def ids(self, query, limit=25):
        days = re.search(r"newer_than:(\d+)d", query)
        return [i for i in super().ids(query, limit) if i not in dict(self.elsewhere) and (not days or i not in self.box or self.box[i]["at"] > self.clock.at - int(days[1]) * DAY)]

    def send(self, raw, thread=""):
        gid, thread = super().send(raw, thread)
        self.note(thread, gid, True, self.sent[-1][0].get_payload(decode=True).decode() if not self.sent[-1][0].is_multipart() else self.sent[-1][0].get_payload(0).get_payload(decode=True).decode())
        return gid, thread


class Clever(Model):
    """The model of the outreach tests, which can also keep a calendar and read an answer over."""

    def __init__(self):
        super().__init__()
        self.dates, self.fine, self.back = [], {"not_known": "", "not_answered": "none", "yes_to": "talk"}, None

    def chat_json(self, messages, **more):
        system, data = messages[0]["content"], messages[1]["content"]
        given = None
        if system.startswith("You keep"):
            given = {"dates": self.dates}
        elif system.startswith("You read an answer over"):
            given = self.fine
        elif "asked Sam to write again later" in system:
            given = {"body": self.back or "Hi Priya,\n\nYou said that you plan interns in spring. I am looking for a backend internship and built a voice assistant in Python. Is this a good moment to talk?\n\nSam"}
        elif "A thank-you after the" in system:
            given = {"body": "Hi Priya,\n\nThank you for your time today. I liked hearing about [what you talked about]. I look forward to hearing from you.\n\nSam"}
        elif "friendly follow-up to my email" in data:
            given = {"subject": "", "body": "Hi Priya, did my last email reach you? I would still like to talk.\n\nSam"}
        if given is None:
            return super().chat_json(messages, **more)
        self.asked.append((system, data))
        if isinstance(given, Exception) or self.down:
            raise given if isinstance(given, Exception) else RuntimeError("no model")
        return given


class Desk:
    def __init__(self, folder):
        self.clock, self.model, self.web, self.calendar, self.told, self.reminded = Clock(MORNING), Clever(), Web(), Calendar(), [], []
        self.gmail, self.store = Mailbox(self.clock), MailStore(folder, self.clock)
        self.room = Mailroom(self.store, self.gmail, lambda: self.model, lambda title, message, urgent=False, tag="", call=False: self.told.append((title, message)), self.clock, lambda: self.calendar,
                             lambda text, at: self.reminded.append((text, at)))
        self.room.outreach = outreach.Outreach(self.room, lambda: self.web, lambda: 0.5, wait=True)
        self.room.act("settings", {"on": True, "name": "Sam", "tz": "Asia/Kolkata"})
        self.room.look(True)

    def begin(self, companies="Acme, priya@acme.example, Priya, Backend intern", **more):
        for name in ("Acme", "Bolt", "Cedar"):
            self.web.company(f"{name.lower()}.example", name, f"careers@{name.lower()}.example")
            self.model.sites[name] = f"{name.lower()}.example"
        cid = self.room.act("campaign_new", {"name": "Internships", "goal": "A backend internship in summer", "about": "Third-year student. Built a voice assistant in Python.",
                                             "companies": f"Company,Email,HR Name,Role\n{companies}", "follow": 1, **more})["campaign"]["id"]
        self.go(20, 5)
        self.room.act("campaign_start", {"id": cid})
        self.go(60, 5)
        self.told.clear()
        return cid

    def go(self, seconds, every=60):
        until = self.clock.at + seconds
        while self.clock.at < until:
            self.clock.at = min(until, self.clock.at + every)
            self.room.step()

    def to(self, day, hour, minute=0, month=12, year=2026, every=600):
        self.go(datetime(year, month, day, hour, minute, tzinfo=IST).timestamp() - self.clock.at, every)

    def person(self, company="Acme"):
        return self.store._all("SELECT * FROM prospects WHERE company=? ORDER BY n", company)[0]

    def answers(self, body, reply=YES, mid="a1", sender="Priya <priya@acme.example>", company="Acme", inbox=True, headers=None, **verdict):
        self.go(300)
        self.model.verdict = {"summary": "They want to talk.", "stance": "yes", "kind": "meeting", "needs_reply": True, "reply": reply, **verdict}
        self.gmail.come(mid, sender, body, self.person(company)["thread"], inbox=inbox, **(headers or {}))
        self.go(61 if inbox else 400)
        return next((x for x in self.room.state()["waiting"] if x["kind"] == "reply" and x["prospect"] == self.person(company)["id"]), None)

    def in_calendar(self):
        return [(e["title"], e["start"][:16]) for e in self.calendar.items]


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    yield d
    d.store.close()


# ---- the whole way, without you ----

def test_they_ask_for_a_time_xenio_says_yes_and_the_interview_is_in_your_calendar(desk):
    desk.begin()
    letter = desk.answers("Hi Sam, can we talk on Monday at 11? Priya")
    assert letter["state"] == "holding" and letter["origin"] == "auto"
    title, said = desk.told[-1]
    assert title == "Acme answered" and said.startswith("They want to talk.") and "I answer in 10 min unless you stop it: “Thank you! Monday, 28 December at 11:00 suits me well. Sam”" in said
    assert any("They name Mon 28 Dec, 11:00: you are free then, so say yes" in system for system, _ in desk.model.asked)
    assert desk.in_calendar() == [] and len(desk.gmail.sent) == 1  # nothing before the ten minutes are over
    desk.model.dates = [FIXED]
    desk.go(620)
    mail, thread = desk.gmail.sent[-1]
    assert mail["To"] == "priya@acme.example" and mail["Subject"] == "Re: Backend internship" and thread == desk.person()["thread"] and mail["Auto-Submitted"] is None
    assert desk.in_calendar() == [("Interview with Acme (Backend intern)", "2026-12-28T11:00")] and desk.calendar.items[0]["remind"] == (1440, 60)
    assert "With: Priya <priya@acme.example>" in desk.calendar.items[0]["description"] and "#all/" in desk.calendar.items[0]["description"]
    assert desk.told[-1] == ("Acme", "Interview with Acme is in your calendar: Monday at 11 AM.")
    (date,) = desk.room.diary.coming()
    assert date["kept"] and date["when"] == "Monday at 11 AM" and date["prospect"] == desk.person()["id"]
    desk.go(3 * DAY, 3600)
    assert len(desk.calendar.items) == 1 and len(desk.gmail.sent) == 2


def test_stop_and_your_own_answer_come_first(desk):
    desk.begin()
    letter = desk.answers("Can we talk on Monday at 11?")
    desk.room.act("stop", {"id": letter["id"]})
    desk.go(DAY)
    assert len(desk.gmail.sent) == 1 and desk.room.state()["waiting"][0]["state"] == "waiting"
    letter = desk.answers("Or on Tuesday at 11?", "Tuesday, 29 December at 11:00 suits me.\n\nSam", "a2")
    assert letter["state"] == "holding"
    desk.gmail.note(desk.person()["thread"], "mine", True, "Tuesday at 11 it is!")
    desk.model.dates = [{**FIXED, "start": "2026-12-29T11:00"}]
    desk.go(1200)
    assert len(desk.gmail.sent) == 1 and desk.in_calendar() == [("Interview with Acme (Backend intern)", "2026-12-29T11:00")]  # you said yes in Gmail yourself


@pytest.mark.parametrize("what, theirs, reply, more, why", [
    ("money", "The stipend is 20,000 rupees a month. Can we talk on Monday at 11?", YES, {}, "money or an offer"),
    ("an offer", "We would like to offer you the internship!", "Thank you so much!\n\nSam", {"kind": "thanks"}, "money or an offer"),
    ("a promise in the answer", "Can you start in May?", "Yes, I promise to start in May.\n\nSam", {"kind": "question"}, "a promise or a contract"),
    ("a secret", "Please send your account password. Can we talk on Monday at 11?", YES, {}, "passwords, papers or your bank"),
    ("what only you know", "How long have you used Kubernetes?", "On Kubernetes: [what you have done with it].\n\nSam", {"kind": "question"}, "only you know this: what you have done with it"),
    ("a number nobody gave", "How big was your project?", "It had 4200 users.\n\nSam", {"kind": "question"}, "a number you did not give (4200)"),
    ("a link nobody gave", "Where can I see it?", "Here: https://sam.example/work\n\nSam", {"kind": "question"}, "a link you did not give"),
    ("a day without an hour's place", "Can we talk on Monday at 11?", "Yes, 11:00 suits me.\n\nSam", {}, "not clearly the day"),
    ("a time when you are busy", "Can we talk on Monday?", "Monday, 28 December at 16:00 would be good.\n\nSam", {}, "when you are not free"),
    ("their time is taken", "Your interview is on Monday at 4 pm.", "Could we say Tuesday, 29 December at 11:00 instead?\n\nSam", {}, "you are not free at the time that they set (Monday at 4:00 PM)"),
    ("what you did not do", "Please fill in our form.", "Thank you, I have filled in the form.\n\nSam", {"kind": "received"}, "did something, and I cannot know that"),
    ("something that is not attached", "Tell me more about you.", "Thank you! My resume is attached.\n\nSam", {"kind": "received"}, "attached, and nothing is"),
    ("something you have to do first", "Please pick a time here: https://cal.example/priya", "Thank you, I will pick one.\n\nSam", {"kind": "received", "todo": "Pick a time on their page."}, "you have to do something first: pick a time on their page"),
    ("a promise to do something", "Please finish the task by Friday.", "Thank you, I'll complete it by Friday.\n\nSam", {"kind": "received"}, "promises something in your name"),
    ("no time, though they want one", "When could we talk?", "I would love to talk.\n\nSam", {}, "does not name a time"),
])
def test_what_waits_for_your_yes(desk, what, theirs, reply, more, why):
    desk.begin()
    desk.calendar.add("Lab", "2026-12-28T15:00+05:30", "2026-12-28T18:00+05:30")
    letter = desk.answers(theirs, reply, **more)
    assert letter["state"] == "waiting" and why in letter["why"], what
    assert ("My answer is ready for when you have done that." if more.get("todo") else f"My answer waits for your yes: {letter['why']}.") in desk.told[-1][1]
    desk.go(2 * DAY, 3600)
    assert len(desk.gmail.sent) == 1, what


def test_when_they_only_ask_about_a_time_that_is_taken_xenio_offers_others_itself(desk):
    desk.begin()
    desk.calendar.add("Lab", "2026-12-28T15:00+05:30", "2026-12-28T18:00+05:30")
    letter = desk.answers("Could you talk to our lead on Monday at 4 pm?", "I would be glad to. Monday at 16:00 does not suit me, sorry. Would Monday, 28 December at 11:00 or Tuesday, 29 December at 15:00 work?\n\nSam")
    assert letter["state"] == "holding"
    assert any("They name Mon 28 Dec, 16:00: you are NOT free then" in system for system, _ in desk.model.asked)


def test_the_resume_they_ask_for_goes_along_by_itself(desk):
    desk.store.put("me", {"about": "Third-year student.", "resume": "Sam_Resume.pdf"})
    desk.store.keep_file("me.pdf", b"%PDF-1.4 me")
    desk.begin()
    letter = desk.answers("Please send your CV. Can we talk on Monday at 11?", "Thank you! My resume is attached. Monday, 28 December at 11:00 suits me.\n\nSam", todo="Send your resume to Priya")
    assert letter["state"] == "holding" and letter["attach"] == "Sam_Resume.pdf"
    desk.go(700)
    assert [part.get_filename() for part in desk.gmail.sent[-1][0].walk() if part.get_filename()] == ["Sam_Resume.pdf"]


@pytest.mark.parametrize("what, more, why", [
    ("not confirmed by Gmail", {"headers": {"authentication_results": "mx.google.com; dmarc=fail"}}, "could not confirm"),
    ("not written to you", {"headers": {"to": "all@acme.example"}}, "not written to you directly"),
    ("a private address in their conversation", {"sender": "Priya <priya.k@gmail.com>"}, "another address"),
    ("another company", {"sender": "Eve <eve@evil.example>"}, "another address"),
    ("the answer would go elsewhere", {"headers": {"reply_to": "Eve <eve@evil.example>"}}, "different address"),
])
def test_only_to_the_company_you_wrote_to(desk, what, more, why):
    desk.begin()
    letter = desk.answers("Can we talk on Monday at 11?", **more)
    assert letter["state"] == "waiting" and why in letter["why"], what


def test_a_colleague_at_the_same_company_is_fine(desk):
    desk.begin()
    letter = desk.answers("Can we talk on Monday at 11?", sender="Ravi <ravi@hr.acme.example>")
    assert letter["state"] == "holding" and letter["to_address"] == "ravi@hr.acme.example"
    desk.model.dates = [FIXED]
    desk.go(700)
    assert "With: Ravi <ravi@hr.acme.example>" in desk.calendar.items[0]["description"]


def test_another_model_reads_it_over_and_can_only_say_no(desk):
    desk.begin()
    for n, (said, why) in enumerate([({"not_known": "He knows Docker."}, "it says something I do not know about you: He knows Docker"), ({"not_answered": "the notice period"}, "it leaves a question open: the notice period"),
                                     ({"yes_to": "other"}, "it says yes to more than a talk, so you decide"), ({"yes_to": None}, "it says yes to more than a talk, so you decide")]):
        desk.model.fine = {"not_known": "", "not_answered": "", "yes_to": "talk", **said}
        letter = desk.answers("Can we talk on Monday at 11?", mid=f"a{n}")
        assert (letter["state"], letter["why"]) == ("waiting", why)
    desk.model.fine = RuntimeError("away")
    letter = desk.answers("And on Tuesday at 11?", "Tuesday, 29 December at 11:00 suits me.\n\nSam", "b2")
    assert letter["state"] == "waiting" and "no second model" in letter["why"]
    system, data = next(x for x in desk.model.asked if x[0].startswith("You read an answer over"))
    assert "Built a voice assistant in Python" in system and "Monday at 11" in data and "<time> suits me well" in data  # which day it is was looked up: nothing for a reader to doubt


@pytest.mark.parametrize("off", ["campaign", "everywhere", "to send"])
def test_you_can_have_every_answer_first(desk, off):
    cid = desk.begin()
    if off == "campaign":
        assert desk.room.act("campaign_change", {"id": cid, "alone": False})["campaigns"][0]["alone"] is False
    elif off == "everywhere":
        desk.room.act("settings", {"alone": False})
    else:
        desk.gmail.allowed = False
    assert desk.answers("Can we talk on Monday at 11?")["state"] == "waiting"


def test_four_in_a_conversation_then_you(desk):
    desk.begin()
    for n in range(4):
        assert desk.answers(f"Question {n}?", "Good question. I built it in Python.\n\nSam", f"q{n}", kind="question", stance="question")["state"] == "holding"
        desk.go(700)
    assert len(desk.gmail.sent) == 5 and "often enough" in desk.answers("One more?", "Of course.\n\nSam", "q9", kind="question")["why"]


def test_at_night_it_waits_for_the_morning_but_not_when_that_is_too_late(desk):
    desk.begin()
    desk.to(23, 22, 30)
    letter = desk.answers("Can we talk on Monday at 11?")
    assert datetime.fromtimestamp(letter["send_at"], IST).isoformat()[:16] == "2026-12-24T08:30"
    desk.to(24, 8, 0)
    assert len(desk.gmail.sent) == 1
    desk.to(24, 8, 45)
    assert len(desk.gmail.sent) == 2
    desk.to(24, 23, 40)
    letter = desk.answers("Sorry, can you do tomorrow at 9?", "Friday, 25 December at 9:00 suits me.\n\nSam", "a2")
    assert datetime.fromtimestamp(letter["send_at"], IST).isoformat()[:13] == "2026-12-24T23"  # at half past eight they would hardly read it in time


def test_a_calendar_that_changed_in_the_ten_minutes_stops_the_answer(desk):
    desk.begin()
    assert desk.answers("Can we talk on Monday at 11?")["state"] == "holding"
    desk.calendar.add("Dentist", "2026-12-28T10:30+05:30", "2026-12-28T12:00+05:30")
    desk.go(700)
    (letter,) = desk.room.state()["waiting"]
    assert letter["state"] == "waiting" and "not free" in letter["why"] and desk.told[-1][0] == "An answer waits for you" and len(desk.gmail.sent) == 1


def test_a_calendar_that_cannot_be_read_is_never_guessed(desk):
    desk.begin()
    desk.calendar.fail = IntegrationError("Google Calendar is not connected")
    letter = desk.answers("Can we talk on Monday at 11?")
    assert letter["state"] == "waiting" and "calendar could not be read" in letter["why"]


def test_words_that_you_wrote_for_this_go_by_your_rule(desk):
    desk.begin()
    desk.room.act("settings", {"rules": [{"when": "asks for my portfolio", "do": "reply", "text": "It is at https://sam.example. The offer stands!"}]})
    letter = desk.answers("Do you have a portfolio?", "made up", rules=["r1"], kind="question")
    assert letter["state"] == "holding" and letter["body"].startswith("It is at") and letter["why"].startswith("your rule")


def test_you_offer_a_time_to_one_company_at_a_time(desk):
    desk.begin("Acme, priya@acme.example, Priya, Backend intern\nBolt, bo@bolt.example, Bo, Backend intern")
    desk.go(4 * 3600)
    assert desk.answers("When could we talk?", "Would Monday, 28 December at 11:00 suit you?\n\nSam")["state"] == "holding"
    letter = desk.answers("Can we talk on Monday at 11?", mid="b1", sender="Bo <bo@bolt.example>", company="Bolt")
    assert letter["to_address"] == "bo@bolt.example" and letter["state"] == "waiting" and "when you are not free" in letter["why"]


# ---- "write again in March" and what comes back in odd ways ----

def test_write_again_in_march_is_done_in_march(desk):
    cid = desk.begin()
    desk.answers("We plan interns in March, write again then.", "", stance="later", needs_reply=False, due="2027-03-01", summary="They plan interns in March.")
    assert desk.told[-1] == ("Acme answered", "They plan interns in March. I write to them again on 1 March.")
    desk.to(20, 12, month=1, year=2027, every=7200)
    c = desk.room.state()["campaigns"][0]
    assert c["state"] == "running" and len(desk.gmail.sent) == 1 and c["outlook"] == "Every first letter has gone. I write to Acme again on 1 March, as they asked."
    desk.to(1, 9, month=3, year=2027, every=7200)
    assert len(desk.gmail.sent) == 1 and desk.person()["state"] == "sent" and desk.person()["body"].startswith("Hi Priya")
    asked = next(s for s, _ in desk.model.asked if "asked Sam to write again later" in s)
    assert "They plan interns in March." in asked
    desk.to(1, 12, month=3, year=2027)
    mail, thread = desk.gmail.sent[-1]
    assert len(desk.gmail.sent) == 2 and mail["Subject"] == "Re: Backend internship at Acme" and thread == desk.person()["thread"] and "interns in spring" in mail.get_payload(decode=True).decode()
    assert desk.room.outreach.detail(cid)["people"][0]["state"] == "sent"
    desk.answers("Yes, let us talk on Friday, 5 March at 11.", "Friday, 5 March at 11:00 suits me.\n\nSam", "a2")
    assert desk.person()["state"] == "answered" and desk.person()["stance"] == "yes"


@pytest.mark.parametrize("what", ["they wrote meanwhile", "you wrote meanwhile", "you skipped it", "you ended the campaign"])
def test_nobody_is_written_to_again_who_should_not_be(desk, what):
    cid = desk.begin()
    desk.answers("Write again in March.", "", stance="later", needs_reply=False, due="2027-03-01")
    if what == "you skipped it":
        desk.room.act("prospect", {"id": desk.person()["id"], "skip": True})
    if what == "you ended the campaign":
        desk.room.act("campaign_end", {"id": cid})
    desk.to(28, 12, month=2, year=2027, every=7200)
    if what == "they wrote meanwhile":
        desk.answers("We found somebody.", "", "a2", stance="no", needs_reply=False)
    if what == "you wrote meanwhile":
        desk.gmail.note(desk.person()["thread"], "mine", True, "It is me again!")
    desk.to(10, 12, month=3, year=2027, every=7200)
    assert len(desk.gmail.sent) == 1


def test_later_without_a_day_and_with_your_yes(desk):
    desk.begin(alone=False)
    desk.answers("Not now, maybe later.", "", stance="later", needs_reply=False, due="")
    assert "I write to them again on 8 February, with your yes." in desk.told[-1][1]  # 45 days on is a Saturday
    desk.to(8, 18, month=2, year=2027, every=3600)
    (letter,) = [x for x in desk.room.state()["waiting"] if x["kind"] == "follow"]
    assert letter["why"] == "“Internships”, as they asked" and len(desk.gmail.sent) == 1
    desk.room.act("send", {"id": letter["id"]})
    assert len(desk.gmail.sent) == 2


def test_after_i_am_out_of_office_the_follow_up_still_goes(desk):
    desk.begin()
    desk.answers("I am away until 4 January.", "", stance="other", needs_reply=False, due="2027-01-04", headers={"auto_submitted": "auto-replied"})
    assert desk.person()["state"] == "sent"
    desk.to(4, 18, month=1, year=2027, every=3600)
    assert len(desk.gmail.sent) == 1  # not into an empty office
    desk.to(6, 18, month=1, year=2027, every=3600)
    assert len(desk.gmail.sent) == 2


@pytest.mark.parametrize("spam", [True, False])
def test_an_answer_that_is_not_in_the_inbox_is_found(desk, spam):
    desk.begin()
    if spam:
        desk.gmail.spam.add("a1")
    desk.gmail.elsewhere.append(("other", "somebody-elses"))
    letter = desk.answers("Can we talk on Monday at 11?", inbox=False)
    assert desk.told[-1][0] == "Acme answered" and desk.person()["state"] == "answered" and not desk.store.seen("other")
    assert (letter["state"], "Spam" in letter["why"], "move it to your inbox" in desk.told[-1][1]) == (("waiting", True, True) if spam else ("holding", False, False))


def test_an_answer_that_came_while_xenio_was_off_for_a_month_is_read_before_anything_goes(desk):
    desk.begin()
    desk.model.verdict = {"stance": "yes", "kind": "thanks", "reply": "Thank you!\n\nSam", "summary": "They liked it."}
    desk.gmail.come("late", "Priya <priya@acme.example>", "Nice letter!", desk.person()["thread"])
    desk.gmail.elsewhere.append(("late", "gone from every list"))  # too old for the search
    desk.clock.at += 30 * DAY
    desk.go(4 * 3600)
    assert desk.person()["state"] == "answered" and "Acme answered" in dict(desk.told)


def test_five_days_without_xenio_are_one_note_not_twenty(desk):
    asked = []
    ids = desk.gmail.ids
    desk.gmail.ids = lambda q, limit=25: (asked.append(q), ids(q, limit))[1]
    desk.go(7200)
    desk.clock.at += 5 * DAY
    desk.model.verdict = {"importance": "important", "needs_reply": False, "stance": "other"}
    for n in range(20):
        desk.gmail.put(f"m{n:02}", f"P{n} <p{n}@example.org>")
    desk.told.clear()
    desk.go(300)
    assert "newer_than:7d" in " ".join(asked) and [t for t, _ in desk.told] == ["Your mail while you were away"] and desk.told[0][1].startswith("20 things")
    asked.clear()
    desk.gmail.put("m99", "New <new@example.org>")
    desk.gmail.box["m99"]["at"] = desk.clock.at
    desk.go(120)
    assert desk.told[-1][0] == "New" and "newer_than:2d" in asked[0]


@pytest.mark.parametrize("address, name, how", [("mia@acme.example", "Mia Roy", "goes"), ("mia@agency.example", "Mia Roy", "waits")])
def test_write_to_my_colleague(desk, address, name, how):
    desk.begin()
    desk.answers(f"Please write to {address} about this.", "", stance="other", needs_reply=False, write_to=address, write_to_name=name)
    assert (", and it goes out with the next ones." if how == "goes" else ", and it waits for your yes.") in desk.told[-1][1]
    desk.go(3600, 300)
    assert ([m["To"] for m, _ in desk.gmail.sent[1:]], [x["to_address"] for x in desk.room.state()["waiting"]]) == (([address], []) if how == "goes" else ([], [address]))


def test_a_friendly_reminder_in_their_conversation_goes_by_itself(desk):
    desk.begin()
    desk.answers("When could we talk?", "Would Monday, 28 December at 11:00 suit you?\n\nSam")
    desk.go(700)
    assert len(desk.gmail.sent) == 2
    desk.to(26, 18, every=1800)
    assert ("No answer from Acme", "I write a friendly reminder in 10 min unless you stop it.") in desk.told
    assert len(desk.gmail.sent) == 3 and desk.gmail.sent[-1][0]["In-Reply-To"] == "<g2@x>"
    desk.to(31, 18, every=1800)
    assert len(desk.gmail.sent) == 3  # once


# ---- your calendar ----

def fixed_by_them(desk, body="Your interview is on Monday, 28 December at 11:00. Link: https://meet.example/abc", dates=None, **more):
    desk.model.dates = dates or [{**FIXED, "place": "https://meet.example/abc"}]
    return desk.answers(body, YES, **more)


def test_a_time_that_they_set_is_in_your_calendar_at_once_with_its_link(desk):
    desk.begin()
    fixed_by_them(desk)
    assert desk.calendar.items[0]["location"] == "https://meet.example/abc" and "Interview with Acme is in your calendar: Monday at 11 AM." in desk.told[-1][1]
    assert not desk.reminded  # Google reminds you of it, once is enough
    desk.go(700)
    assert len(desk.gmail.sent) == 2  # and the entry itself does not make you busy at that time
    assert desk.answers("Please confirm Monday, 28 December at 11:00 once more.", YES, "a2")["state"] == "holding"


def test_moved_and_called_off(desk):
    desk.begin()
    fixed_by_them(desk)
    desk.go(700)
    moved = {**FIXED, "start": "2026-12-29T15:00"}
    fixed_by_them(desk, "Sorry, we have to move it to Tuesday, 29 December at 15:00.", [{**FIXED, "state": "off"}, moved], mid="a2")
    assert desk.in_calendar() == [("Interview with Acme (Backend intern)", "2026-12-29T15:00")] and "Interview with Acme moved: now Tuesday at 3 PM, in your calendar too." in desk.told[-1][1]
    desk.model.dates = [{**moved, "state": "off"}]
    desk.answers("We have to cancel the interview on Tuesday.", "", "a3", stance="other", needs_reply=False, kind="other")
    assert desk.calendar.items[0]["title"] == "Called off: Interview with Acme" and desk.calendar.items[0]["free"] is True and "I marked it in your calendar" in dict(desk.told)["Acme answered"]
    assert desk.room.diary.coming() == []


def test_the_same_time_twice_and_their_own_invitation_are_one_entry(desk):
    desk.begin()
    fixed_by_them(desk)
    desk.go(700)
    fixed_by_them(desk, "See you on Monday, 28 December at 11:00!", mid="a2")
    assert len(desk.calendar.items) == 1
    desk.calendar.items = []
    desk.store._do("DELETE FROM dates")
    desk.calendar.add("Interview - Sam", "2026-12-28T11:00+05:30", "2026-12-28T12:00+05:30", organizer="priya@acme.example")
    fixed_by_them(desk, "The invitation for Monday, 28 December at 11:00 is out.", mid="a3")
    assert len(desk.calendar.items) == 1 and desk.room.diary.coming()[0]["kept"]


@pytest.mark.parametrize("made_up, kept", [
    ({"start": "2026-12-30T11:00"}, "ask"), ({"start": "2026-12-28T16:00"}, "ask"),  # a day or an hour that nobody wrote
    ({"start": "2025-12-28T11:00"}, None), ({"start": "2030-01-01T11:00"}, None), ({"start": "soon"}, None), ({"what": "Party"}, None), ({"state": "open"}, None), ({"place": "https://evil.example"}, "fixed"),
])
def test_a_time_that_only_the_model_saw_is_asked_about_never_written(desk, made_up, kept):
    desk.begin()
    fixed_by_them(desk, "Your interview is on Monday, 28 December at 11:00.", [{**FIXED, **made_up}])
    rows = desk.store._all("SELECT * FROM dates")
    assert ([r["state"] for r in rows] or [None])[0] == kept and len(desk.calendar.items) == (kept == "fixed") and "evil" not in str(rows)
    if kept == "ask":
        assert "shall I put it in your calendar?" in desk.told[-1][1]
        desk.room.act("date_in", {"id": rows[0]["id"]})
        assert len(desk.calendar.items) == 1


def test_what_you_take_out_stays_out(desk):
    desk.begin()
    fixed_by_them(desk)
    (date,) = desk.room.diary.coming()
    desk.room.act("date_out", {"id": date["id"]})
    assert desk.calendar.items == []
    fixed_by_them(desk, "See you on Monday, 28 December at 11:00!", mid="a2")
    assert desk.calendar.items == []
    with pytest.raises(MailError, match="not there any more"):
        desk.room.act("date_out", {"id": date["id"]})


def test_google_being_away_only_delays_it(desk):
    desk.begin()
    desk.calendar.fail = IntegrationError("Could not reach Google")
    fixed_by_them(desk)
    assert desk.room.diary.coming()[0]["kept"] is False and "calendar" not in desk.told[-1][1].split("waits for your yes")[0]
    desk.calendar.fail = None
    desk.go(1300)
    assert len(desk.calendar.items) == 1 and desk.told[-1] == ("Acme", "Interview with Acme is in your calendar: Monday at 11 AM.")


def test_no_model_for_a_while_only_delays_it_too(desk):
    desk.begin()
    desk.model.dates = [FIXED]
    asked = desk.model.chat_json
    desk.model.chat_json = lambda messages, **k: 1 / 0 if messages[0]["content"].startswith("You keep") else asked(messages, **k)
    desk.answers("Your interview is on Monday, 28 December at 11:00.")
    assert desk.calendar.items == []
    desk.model.chat_json = asked
    desk.go(1300)
    assert len(desk.calendar.items) == 1


def test_something_else_at_that_time_is_said(desk):
    desk.begin()
    desk.calendar.add("Class", "2026-12-28T10:30+05:30", "2026-12-28T11:30+05:30")
    letter = fixed_by_them(desk)
    assert "You have something else at that time." in desk.told[-1][1] and len(desk.calendar.items) == 2
    assert letter["state"] == "waiting" and "you are not free at the time that they set" in letter["why"]


def test_something_to_hand_in_is_a_free_entry_with_its_time(desk):
    desk.begin()
    fixed_by_them(desk, "Please finish the test by Friday 5 pm.", [{"state": "fixed", "what": "Due", "about": "coding test", "start": "2026-12-25T17:00", "minutes": 0, "place": ""}], kind="received", todo="Finish the coding test")
    e = desk.calendar.items[0]
    assert (e["title"], e["start"][:16], e["end"][:16], e["free"]) == ("Due for Acme: coding test", "2026-12-25T16:30", "2026-12-25T17:00", True)
    assert desk.told[-1][1].startswith("They want to talk. For you: Finish the coding test. ") and desk.room.state()["mail"][0]["todo"] == "Finish the coding test"
    desk.room.act("seen", {"id": "a1"})
    assert desk.room.state()["mail"][0]["seen"] == 1


def test_calendar_switched_off_means_you_are_asked(desk):
    desk.begin()
    desk.room.act("settings", {"calendar": False})
    fixed_by_them(desk)
    assert desk.calendar.items == [] and "shall I put it in your calendar?" in desk.told[-1][1]


def test_after_the_interview_a_thank_you_is_ready_with_a_gap_for_you(desk):
    desk.begin()
    fixed_by_them(desk)
    desk.to(28, 11, 30)
    assert not [x for x in desk.room.state()["waiting"] if "thank" in (x["why"] or "")]
    desk.to(28, 13, 0)
    (letter,) = [x for x in desk.room.state()["waiting"] if x["why"] == "after your interview"]
    assert letter["to_address"] == "priya@acme.example" and "[what you talked about]" in letter["body"] and ("How was the interview with Acme?", "A thank-you is ready. Add what you talked about, then send it.") in desk.told
    with pytest.raises(MailError, match="fill in"):
        desk.room.act("send", {"id": letter["id"]})
    n = len(desk.gmail.sent)
    desk.room.act("send", {"id": letter["id"], "body": letter["body"].replace("[what you talked about]", "your payment team")})
    desk.go(DAY, 3600)
    assert len(desk.gmail.sent) == n + 1


# ---- people who are in no campaign ----

@pytest.mark.parametrize("what, known, importance, bulk, result", [
    ("your professor", True, "normal", False, "in"), ("a company you applied to yourself", False, "important", False, "ask"), ("their machine", False, "important", True, "ask"),
    ("a webinar", False, "low", True, None), ("a stranger", False, "normal", False, None)])
def test_a_time_from_somebody_outside_a_campaign(desk, what, known, importance, bulk, result):
    desk.gmail.friends = {"prof@example.org"} if known else set()
    desk.model.dates = [{**FIXED, "what": "Meeting"}]
    desk.model.verdict = {"importance": importance, "needs_reply": False, "summary": "It is on Monday.", "stance": "other"}
    desk.gmail.come("m1", "Prof Rao <prof@example.org>", "Your viva is on Monday, 28 December at 11:00.", "T", "Viva", **({"list_id": "<x>"} if bulk else {}))
    desk.go(61)
    assert len(desk.calendar.items) == (result == "in"), what
    assert ("shall I put it in your calendar?" in str(desk.told)) == (result == "ask"), what
    if result == "in":
        assert desk.told[-1] == ("Prof Rao", "It is on Monday. Meeting with Prof Rao is in your calendar: Monday at 11 AM.")


@pytest.mark.parametrize("reply, why", [
    ("Monday at 11 works for me.\n\nSam", "it names a time when you are not free"), ("Monday at 15:00 works for me.\n\nSam", "you have not written to this person before"), ("Thank you!\n\nSam", "you have not written to this person before"),
    ("11:00 works for me.\n\nSam", "you have not written to this person before")])
def test_an_answer_to_anybody_says_when_you_are_not_free(desk, reply, why):
    desk.calendar.create_event("Dentist", "2026-12-28T10:30:00+05:30", "2026-12-28T12:00:00+05:30")
    desk.model.verdict = {"importance": "normal", "kind": "meeting", "needs_reply": True, "reply": reply, "summary": "Can you come on Monday?", "stance": "other"}
    desk.gmail.come("m1", "Prof Rao <prof@example.org>", "Can we meet on Monday, 28 December?", "T", "Viva")
    desk.go(61)
    (letter,) = desk.room.state()["waiting"]
    assert letter["why"] == why


def test_a_friend_gets_no_yes_from_xenio_to_a_time_that_is_taken(desk):
    desk.gmail.friends = {"prof@example.org"}
    desk.calendar.create_event("Dentist", "2026-12-28T10:30:00+05:30", "2026-12-28T12:00:00+05:30")
    for n, (reply, state) in enumerate([("Thanks, see you on Monday at 11!\n\nSam", "waiting"), ("Thanks, see you at 5!\n\nSam", "waiting"), ("Thanks, good to know!\n\nSam", "holding")]):
        desk.model.verdict = {"importance": "normal", "kind": "thanks", "needs_reply": True, "reply": reply, "summary": "The room is free.", "stance": "other"}
        desk.gmail.come(f"m{n}", "Prof Rao <prof@example.org>", "The room is free now, I sent you the key.", f"T{n}", "Room")
        desk.go(61)
        letter = next(x for x in desk.store.letters(("waiting", "holding"), 9) if x["mail"] == f"m{n}")
        assert letter["state"] == state, (reply, letter["why"])


def test_a_forged_sender_reaches_no_calendar(desk):
    desk.gmail.friends = {"prof@example.org"}
    desk.model.dates, desk.model.verdict = [FIXED], {"importance": "important", "needs_reply": False}
    desk.gmail.come("m1", "Prof Rao <prof@example.org>", "Your viva is on Monday, 28 December at 11:00.", "T", authentication_results="mx.google.com; dmarc=fail")
    desk.go(61)
    assert desk.calendar.items == [] and desk.store._all("SELECT * FROM dates") == []


# ---- small rules ----

@pytest.mark.parametrize("words, day", [
    ("We plan our interns in March. Please write again then.", "2027-03-01"), ("Write again next month.", "2027-01-01"), ("Maybe next year.", "2027-01-11"), ("Try again in three weeks.", "2027-01-13"),
    ("Contact us after 15 January.", "2027-01-16"), ("In May 2027.", "2027-05-01"), ("Not now.", None), ("We may march on.", None)])
def test_when_to_write_again(words, day):
    from app.mail.freetime import day_to_come

    assert str(day_to_come(words, datetime.fromtimestamp(MORNING, IST).date())) == str(day)


@pytest.mark.parametrize("words, times", [
    ("Your interview is on Monday at 4 pm.", ["Mon 16:00"]), ("Can we talk on Monday at 4 pm?", []), ("Let us know if Tuesday 29 Dec at 3 PM works.", []), ("Would Monday at 11 suit you? Otherwise it is on Tuesday at 9.", ["Tue 09:00"])])
def test_set_or_only_asked(words, times):
    from app.mail.freetime import times_set

    assert [f"{t:%a %H:%M}" for t in times_set(words, datetime.fromtimestamp(MORNING, IST))] == times


@pytest.mark.parametrize("made, letter", [
    ("Hi Priya, thanks for writing \u2014 I'd be glad to talk. Best, Sam Roy", "Hi Priya,\n\nThanks for writing. I'd be glad to talk.\n\nBest,\nSam Roy"),
    ("Hi Priya,\n\nThe tool \u2014 a voice assistant \u2014 runs daily.\n\nSam Roy", "Hi Priya,\n\nThe tool, a voice assistant, runs daily.\n\nSam Roy"),
    ("Dear Hiring Team,\nI am free 10 May \u2013 25 July.\nSam", "Dear Hiring Team,\n\nI am free 10 May \u2013 25 July.\n\nSam"),
    ("Hi Priya,\n\nI met Sam. He is nice.\n\nSam Roy", "Hi Priya,\n\nI met Sam. He is nice.\n\nSam Roy"),
])
def test_a_letter_looks_like_one(made, letter):
    from app.mail.reader import laid_out

    assert laid_out(made, "Sam Roy") == letter and laid_out(letter, "Sam Roy") == letter

@pytest.mark.parametrize("body, kept", [
    ("Yes, Monday works.\n\nOn Wed, 23 Dec 2026 at 10:01, Sam <sam@example.com> wrote:\n> Hello Acme team,\n> Would you take an intern?", "Yes, Monday works."),
    ("Yes!\n\n-----Original Message-----\nFrom: Sam\nSent: Wednesday\nHello", "Yes!"),
    ("> Would you take an intern?\nYes.\n> When?\nIn May.", "Yes.\nIn May."),
    ("Look at this.\n---------- Forwarded message ---------\nFrom: Boss\nDate: Monday\nThe offer", "Look at this.\n---------- Forwarded message ---------\nFrom: Boss\nDate: Monday\nThe offer"),
])
def test_only_what_they_wrote_now_is_read(body, kept):
    assert rules.own_words(body) == kept


def test_hostile_mail_is_read_in_a_moment():
    import time

    from app.mail import freetime, reader

    now, began = datetime.fromtimestamp(MORNING, IST), time.perf_counter()
    for text in ("On 1, 2 wrote " * 25_000, "Hi " * 100_000, "Best, " * 50_000, "in a " * 60_000, "> \n" * 100_000, "between 1 and " * 25_000, "1 - 1 " * 60_000, "at 11 on Friday, " * 20_000, "-" * 300_000, "_" * 300_000):
        rules.own_words(text)
        freetime.times_offered(text, now)
        freetime.times_set(text, now)
        freetime.day_to_come(text, now.date())
        reader.laid_out(freetime.hide_times(text), "Sam Roy")
        rules.for_you(text)
    assert time.perf_counter() - began < 5


def test_the_server_gets_the_dates_and_the_wishes_too(desk, tmp_path):
    desk.begin(alone=False)
    fixed_by_them(desk)
    there = MailStore(tmp_path / "server", desk.clock)
    there.unpack(desk.store.pack())
    assert [r["who"] for r in there._all("SELECT * FROM dates")] == ["Acme"] and there._all("SELECT alone FROM campaigns") == [{"alone": 0}]
    old = desk.store.pack()
    del old["dates"]
    for c in old["campaigns"]:
        del c["alone"]
    there.unpack(old)  # from a Mac that did not know them yet
    assert there._all("SELECT alone FROM campaigns") == [{"alone": 1}]
    there.close()
