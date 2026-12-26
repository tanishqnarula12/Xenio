"""Campaigns (app/mail/outreach.py): a list of companies in, letters, follow-ups and answers out. The web, the models and Gmail are made up."""

from __future__ import annotations

import base64
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.foundry.webtools import WebError
from app.integrations.base import IntegrationError
from app.mail import lookup, outreach, sheet
from app.mail.outreach import A_DAY, GAPS, WARM_UP
from app.mail.room import MailError, Mailroom
from app.mail.store import MailStore
from tests.test_mail_cloud import ME, PASS, Clock, Gmail
from tests.where import private

IST = ZoneInfo("Asia/Kolkata")
MORNING = datetime(2026, 12, 23, 10, 0, tzinfo=IST).timestamp()  # a Wednesday
DAY = 86400
GOAL = "A summer internship as a backend developer"
ABOUT = "Third-year computer science student. Built a voice assistant in Python. Portfolio: sam.example"


class Web:
    """A few companies with a website each."""

    def __init__(self):
        self.pages = {}
        self.down = False
        self.asked, self.searched = [], []

    def company(self, domain, name, mail="", more=""):
        self.pages[f"https://{domain}/"] = f"<title>{name}</title><h1>{name}</h1><p>{more or 'We build tools for small shops.'}</p><a href='/careers'>Careers</a>"
        self.pages[f"https://{domain}/careers"] = f"<title>Careers at {name}</title><p>Write to <a href='mailto:{mail}'>{mail}</a> or priya.sharma@{domain}</p>" if mail else "<p>No openings.</p>"

    def markup(self, url, _key=""):
        self.asked.append(url)
        if self.down:
            raise WebError("That page could not be reached: offline")
        if url not in self.pages:
            raise WebError("That page answered with an error (404).")
        return self.pages[url]

    def search(self, query, _key=""):
        self.searched.append(query)
        if self.down:
            raise WebError("Web search is not available for now")
        found = [{"title": "Zen Works", "url": "https://zenworks.example/", "snippet": "Zen Works official site"}] if "Zen Works" in query and "https://zenworks.example/" in self.pages else []
        if not found:
            raise WebError("The search did not work: nothing was found.")
        return [{"title": "Zen Works | LinkedIn", "url": "https://www.linkedin.com/company/zen", "snippet": "Zen Works"}, *found]


class Model:
    """Names websites, writes letters, reads answers: whatever the prompt asks for."""

    def __init__(self):
        self.sites, self.verdict, self.asked, self.down, self.letter, self.follow = {}, {}, [], False, None, []

    def chat_json(self, messages, **_):
        system, data = messages[0]["content"], messages[1]["content"]
        self.asked.append((system, data))
        if self.down:
            raise RuntimeError("no model")
        if "official website" in system:
            return {n: self.sites.get(n, "") for n in data.split("\n")}
        if "first email" in system:
            name = data.split("Organisation: ")[1].split("\n")[0]
            made = self.letter.pop(0) if isinstance(self.letter, list) and self.letter else self.letter if isinstance(self.letter, dict) else {}
            return {"subject": f"Backend internship at {name}", "body": f"Hello {name} team,\n\nI like that you build tools for small shops. I am a third-year student. Would you take an intern?\n\nSam", **made}
        if "follow-up number" in system:
            return {"body": self.follow.pop(0) if self.follow else "Hello again, I wrote last week about an internship. Is someone else there the right person to ask?\n\nSam"}
        return {"importance": "normal", "summary": "They want to talk.", "deadline": "", "due": "", "needs_reply": True, "stance": "yes", "kind": "meeting", "reply": "Thank you! Does [a time] suit you?\nSam",
                "rules": [], **self.verdict}


@pytest.fixture
def desk(tmp_path):
    class Desk:
        pass

    d = Desk()
    d.clock, d.gmail, d.model, d.web, d.told, d.reminded, d.dice, d.rang = Clock(MORNING), Gmail(), Model(), Web(), [], [], 0.5, []
    d.store = MailStore(tmp_path, d.clock)
    d.room = Mailroom(d.store, d.gmail, lambda: d.model, lambda title, message, urgent=False, tag="", call=False: (d.told.append((title, message)), d.rang.append(tag) if call else None), d.clock, remind=lambda text, at: d.reminded.append((text, at)))
    d.out = d.room.outreach = outreach.Outreach(d.room, lambda: d.web, lambda: d.dice, wait=True)
    d.room.act("settings", {"on": True, "name": "Sam", "tz": "Asia/Kolkata"})
    d.room.look(True)
    for name in ("Acme", "Bolt", "Cedar", "Delta"):
        d.web.company(f"{name.lower()}.example", name, f"careers@{name.lower()}.example")
        d.model.sites[name] = f"{name.lower()}.example"
    yield d
    d.store.close()


def begin(d, companies="Acme\nBolt\nCedar\nDelta", start=True, **more):
    c = d.room.act("campaign_new", {"name": "Internships", "goal": GOAL, "about": ABOUT, "companies": companies, **more})["campaign"]
    for _ in range(3):
        d.room.step()
    if start:
        d.room.act("campaign_start", {"id": c["id"]})
    return c["id"]


def people(d, cid):
    return {p["company"]: p for p in d.room.act("campaign", {"id": cid})["campaign"]["people"]}


def pass_time(d, seconds, every=300):
    """The day goes on: the mailroom takes its rounds."""
    until = d.clock.at + seconds
    while d.clock.at < until:
        d.clock.at = min(until, d.clock.at + every)
        d.room.step()


def answer(d, mid, company, subject="Re: Backend internship", sender=None, thread=None, verdict=None, **headers):
    p = d.store._all("SELECT * FROM prospects WHERE company=?", company)[0]
    d.model.verdict = verdict or {}
    d.gmail.put(mid, sender or f"Priya <{p['address']}>", subject, "Hello Sam", thread=p["thread"] if thread is None else thread, **headers)
    d.gmail.box[mid]["at"] = d.clock.at
    d.clock.at += 61
    d.room.step()


# ---- the list ----

@pytest.mark.parametrize("text, first, count", [
    ("Acme\nBolt Labs\n\n  - Cedar\n2. Delta Works", {"company": "Acme"}, 4),
    ("https://www.acme.example/about\nbolt.example", {"company": "Acme", "site": "acme.example"}, 2),
    ("Acme, hr@acme.example, Priya", {"company": "Acme", "address": "hr@acme.example", "person": "Priya"}, 1),
    ("Company,Email,HR Name,Role\nAcme,HR@Acme.example,Priya,Backend intern\nBolt,,,", {"company": "Acme", "address": "hr@acme.example", "person": "Priya", "role": "Backend intern"}, 2),
    ("Name\tWebsite\nAcme\tacme.example\nBolt\tbolt.example", {"company": "Acme", "site": "acme.example"}, 2),
    ("Priya Sharma <priya@acme.example>", {"address": "priya@acme.example"}, 1),
    ("jobs@acme.example\njobs@acme.example", {"company": "Acme", "address": "jobs@acme.example"}, 1),
    ("\n ;; \n", {}, 0),
])
def test_a_list_is_read_the_way_people_write_one(text, first, count):
    got = sheet.parse_list(text)
    assert len(got) == count and (not first or {k: got[0][k] for k in first} == first)


def test_a_list_survives_the_way_to_the_server():
    rows = sheet.parse_list('Company,Email,Contact,Website,Note\n"Acme, Inc.",hr@acme.example,Priya,acme.example,"backend, intern"\nBolt,,,bolt.example,')
    assert sheet.parse_list(sheet.as_list(rows)) == rows and rows[0]["company"] == "Acme, Inc."


def test_only_shared_addresses_of_the_company_itself_are_taken():
    page = "priya.sharma@acme.example info@acme.example careers@acme.example jobs@other.example logo@2x.png"
    assert lookup.pick_address([page], "acme.example", True) == "careers@acme.example"
    assert lookup.pick_address([page], "acme.example", False) == "info@acme.example"
    assert lookup.pick_address(["priya.sharma@acme.example jobs@other.example"], "acme.example", True) == ""


# ---- a draft ----

def test_a_draft_finds_everyone_writes_three_and_sends_nothing(desk):
    cid = begin(desk, start=False)
    who = people(desk, cid)
    assert {p["address"] for p in who.values()} == {f"careers@{n}.example" for n in ("acme", "bolt", "cedar", "delta")}
    assert [p["state"] for p in who.values()] == ["ready", "ready", "ready", "found"]
    assert desk.gmail.sent == [] and desk.web.searched == []
    assert [t for t, _ in desk.told] == ["“Internships” is ready"] and "write to 4 companies," in desk.told[0][1]
    pass_time(desk, 3600)
    assert desk.gmail.sent == [] and len(desk.told) == 1
    system, data = next(x for x in desk.model.asked if "first email" in x[0])
    assert GOAL in system and ABOUT in system and "Nothing is attached" in system and "We build tools for small shops" in data


def test_a_wrong_website_is_not_believed_and_the_search_finds_the_right_one(desk):
    desk.model.sites["Zen Works"] = "acme.example"  # the model is mistaken: that page is someone else's
    desk.web.company("zenworks.example", "Zen Works", "hello@zenworks.example")
    who = people(desk, begin(desk, "Zen Works", start=False))["Zen Works"]
    assert who["address"] == "hello@zenworks.example" and who["site"] == "zenworks.example"


def test_what_xenio_cannot_find_asks_you_and_never_guesses(desk):
    desk.web.company("quiet.example", "Quiet", "")
    cid = begin(desk, "Acme\nQuiet, quiet.example\nNowhere Ltd", start=False)
    who = people(desk, cid)
    assert who["Quiet"]["state"] == "needs" and "no shared address" in who["Quiet"]["why"]
    assert who["Nowhere Ltd"]["state"] == "needs" and "did not find" in who["Nowhere Ltd"]["why"]
    assert desk.room.state()["campaigns"][0]["numbers"]["needs"] == 2
    desk.room.act("prospect", {"id": who["Quiet"]["id"], "address": "owner@quiet.example"})
    desk.room.step()
    assert people(desk, cid)["Quiet"]["state"] == "ready"
    with pytest.raises(MailError, match="not an email address"):
        desk.room.act("prospect", {"id": who["Nowhere Ltd"]["id"], "address": "nobody"})


def test_the_web_being_away_is_tried_again_later(desk):
    desk.web.down = True
    cid = begin(desk, "Acme", start=False)
    assert people(desk, cid)["Acme"]["state"] == "new"
    desk.web.down = False
    pass_time(desk, 1900)
    assert people(desk, cid)["Acme"]["state"] == "ready"


def test_someone_you_wrote_to_before_is_not_met_for_the_first_time(desk):
    desk.gmail.friends = {"careers@acme.example"}
    cid = begin(desk, "Acme", start=False)
    who = people(desk, cid)["Acme"]
    assert who["state"] == "needs" and "written to this address before" in who["why"]
    desk.room.act("prospect", {"id": who["id"], "anyway": True})
    desk.room.step()
    desk.room.act("campaign_start", {"id": cid})
    desk.room.step()
    assert len(desk.gmail.sent) == 1  # you said so


@pytest.mark.parametrize("bad, why", [
    ({"body": "Hello [name], would you take an intern this summer? I would love to learn.\n\nSam"}, "square brackets"),
    ({"body": "Hello, see https://evil.example/cv for all about me. Would you take an intern?\n\nSam"}, "link"),
    ({"body": "Hello, I have 12 years of experience and 340 projects. Would you take an intern?\n\nSam"}, "number"),
    ({"body": "Hello, my resume is attached to this email. Would you take an intern this summer?\n\nSam"}, "attached"),
    ({"subject": "Re: our talk"}, "subject"),
    ({"body": "Hi"}, "empty"),
])
def test_what_a_model_makes_up_never_reaches_a_letter(desk, bad, why):
    desk.model.letter = [bad]
    who = people(desk, begin(desk, "Acme", start=False))["Acme"]
    assert who["state"] == "ready" and who["body"].startswith("Hello Acme team") and who["subject"].startswith("Backend")  # the next try was fine
    assert why in [d for s, d in desk.model.asked if "first email" in s][1]
    desk.model.letter = bad
    who = people(desk, begin(desk, "Bolt", start=False))["Bolt"]
    assert who["state"] == "needs" and "write it yourself" in who["why"]


def test_no_model_for_a_while_loses_nobody(desk):
    desk.model.down = True
    cid = begin(desk, "Acme, careers@acme.example", start=False)
    pass_time(desk, 1200)
    assert people(desk, cid)["Acme"]["state"] == "found"
    desk.model.down = False
    pass_time(desk, 400)
    assert people(desk, cid)["Acme"]["state"] == "ready"


def test_the_samples_change_the_way_you_ask_and_by_your_own_hand(desk):
    cid = begin(desk, start=False)
    desk.room.act("campaign_again", {"id": cid, "how": "Shorter, and mention my GSSoC work"})
    desk.room.step()
    assert "mention my GSSoC work" in [s for s, _ in desk.model.asked if "first email" in s][-1]
    acme = people(desk, cid)["Acme"]
    desk.room.act("prospect", {"id": acme["id"], "subject": "Hello", "body": "My own words, for you."})
    desk.room.act("campaign_start", {"id": cid})
    desk.room.step()
    assert desk.gmail.sent[0][0]["Subject"] == "Hello" and "My own words" in desk.gmail.sent[0][0].get_payload()


def test_without_your_name_nothing_goes_and_then_the_letters_are_signed_again(desk):
    desk.room.act("settings", {"name": ""})
    cid = begin(desk, start=False)
    own = people(desk, cid)["Bolt"]
    desk.room.act("prospect", {"id": own["id"], "subject": "Hello", "body": "My own words, for you."})
    for op in ("campaign_start", "campaign_try"):
        with pytest.raises(MailError, match="what name"):
            desk.room.act(op, {"id": cid})
    wrote = len([1 for s, _ in desk.model.asked if "first email" in s])
    desk.room.act("settings", {"name": "Riya Sen"})
    assert people(desk, cid)["Acme"]["body"] == "" and people(desk, cid)["Bolt"]["body"] == "My own words, for you."
    desk.room.step()
    assert "Riya Sen" in people(desk, cid)["Acme"]["body"]
    asked = len([1 for s, _ in desk.model.asked if "first email" in s])
    assert asked == wrote + 2
    desk.room.act("settings", {"name": "Riya Sen", "budget": 200})
    desk.room.step()
    assert len([1 for s, _ in desk.model.asked if "first email" in s]) == asked  # nothing is written twice for nothing


def test_letters_from_before_this_was_kept_are_signed_too(desk):
    cid = begin(desk, start=False)
    desk.store._do("UPDATE prospects SET body='Hello\n\nThe sender' WHERE campaign=? AND state='ready'", cid)
    desk.store.put("signed_as", "")
    desk.room.act("campaign_start", {"id": cid})
    pass_time(desk, 3600)
    assert desk.gmail.sent and not any("The sender" in m[0].get_payload() for m in desk.gmail.sent)


def test_what_a_campaign_needs(desk):
    for wrong, why in (({"goal": "", "companies": "Acme"}, "what you want"), ({"goal": GOAL, "companies": " "}, "add the companies"), ({"goal": GOAL, "companies": "Acme"}, "who you are"), ({"goal": GOAL, "companies": "Acme", "per_day": "x"}, "number"),
                       ({"goal": GOAL, "companies": "Acme", "from_time": "18:00", "to_time": "09:00"}, "start before"), ({"goal": GOAL, "companies": "Acme", "from_time": "9"}, "like 09:30")):
        with pytest.raises(MailError, match=why):
            desk.room.act("campaign_new", wrong)
    c = desk.room.act("campaign_new", {"goal": GOAL, "companies": "Acme", "about": ABOUT, "per_day": 500, "follow": 9})["campaign"]
    kept = desk.room.state()["campaigns"][0]
    assert kept["per_day"] == A_DAY and kept["follow"] == len(GAPS) and kept["name"].startswith("A summer internship")
    with pytest.raises(MailError, match="not written yet"):
        desk.room.act("campaign_start", {"id": c["id"]})
    desk.room.step()
    desk.gmail.allowed = False
    with pytest.raises(MailError, match="may not send"):
        desk.room.act("campaign_start", {"id": c["id"]})
    desk.room.act("campaign_delete", {"id": c["id"]})
    assert desk.room.state()["campaigns"] == []


# ---- sending ----

def test_letters_go_one_at_a_time_in_working_hours_and_more_each_day(desk):
    names = [f"Shop{i}" for i in range(40)]
    cid = begin(desk, "\n".join(f"{n}, hello@{n.lower()}.example" for n in names), per_day=30)
    start = desk.clock.at
    desk.room.step()
    assert len(desk.gmail.sent) == 1
    desk.clock.at += 200
    desk.room.step()
    assert len(desk.gmail.sent) == 1  # not in a burst
    pass_time(desk, start + 9 * 3600 - desk.clock.at)
    assert len(desk.gmail.sent) == WARM_UP
    letters = desk.store._all("SELECT sent FROM letters ORDER BY sent")
    assert all(datetime.fromtimestamp(x["sent"], IST).strftime("%H:%M") < "17:30" for x in letters)
    pass_time(desk, 5 * 3600)
    assert len(desk.gmail.sent) == WARM_UP  # nothing at night
    pass_time(desk, DAY)
    assert len(desk.gmail.sent) == WARM_UP + 15
    first = desk.gmail.sent[0][0]
    assert first["To"] == "hello@shop0.example" and first["From"] == f"Sam <{ME}>" and first["Auto-Submitted"] is None and first["In-Reply-To"] is None
    assert len({m["To"] for m, _ in desk.gmail.sent}) == len(desk.gmail.sent)
    assert people(desk, cid)["Shop0"]["state"] == "sent"


def test_the_weekend_is_quiet(desk):
    desk.clock.at = datetime(2026, 12, 26, 11, 0, tzinfo=IST).timestamp()  # a Saturday
    begin(desk)
    pass_time(desk, 3 * 3600)
    assert desk.gmail.sent == []
    pass_time(desk, 2 * DAY)
    assert desk.gmail.sent


def test_all_campaigns_together_stay_under_the_limit(desk, monkeypatch):
    monkeypatch.setattr(outreach, "WARM_UP", 30)
    for k in "abc":
        begin(desk, "\n".join(f"{k}{i}, hello@{k}{i}.example" for i in range(20)), name=k, per_day=30)
    pass_time(desk, 7 * 3600 + 1200, every=60)
    assert len(desk.gmail.sent) <= A_DAY and {m["To"][6] for m, _ in desk.gmail.sent} == {"a", "b", "c"}  # taking turns
    desk.room.act("write", {"to": "mum@example.org", "body": "Hi"})
    desk.room.act("send", {"id": desk.room.state()["waiting"][0]["id"]})  # your own mail is not held up by it


def test_a_pdf_goes_with_the_first_letter_only(desk):
    pdf = base64.b64encode(b"%PDF-1.4 my resume").decode()
    with pytest.raises(MailError, match="PDF"):
        begin(desk, "Acme", attach={"name": "a.exe", "data": base64.b64encode(b"MZ").decode()})
    cid = begin(desk, "Acme", attach={"name": "../Sam resume.pdf", "data": pdf})
    assert "Sam resume.pdf is attached (call it what it is" in next(s for s, _ in desk.model.asked if "first email" in s)
    desk.room.step()
    (part,) = [p for p in desk.gmail.sent[0][0].walk() if p.get_filename()]
    assert part.get_filename().endswith("Sam resume.pdf") and "/" not in part.get_filename() and part.get_payload(decode=True) == b"%PDF-1.4 my resume"
    pass_time(desk, 5 * DAY, every=1800)
    assert len(desk.gmail.sent) == 2 and not [p for p in desk.gmail.sent[1][0].walk() if p.get_filename()]
    desk.room.act("campaign_change", {"id": cid, "attach": None})
    assert not desk.store.file(f"{cid}.pdf").exists()


def test_ask_me_before_each_one(desk):
    cid = begin(desk, each_first=True)
    pass_time(desk, 1200)
    waiting = desk.room.state()["waiting"]
    assert len(waiting) == 4 and desk.gmail.sent == [] and {x["kind"] for x in waiting} == {"cold"}
    assert [t for t, _ in desk.told if t == "A letter is ready"] == ["A letter is ready"]  # once, not four times
    first, second = waiting[0], waiting[1]
    desk.room.act("send", {"id": first["id"], "body": "With my own words.", "subject": "Mine"})
    desk.room.act("drop", {"id": second["id"]})
    who = {p["address"]: p for p in people(desk, cid).values()}
    assert who[first["to_address"]]["state"] == "sent" and who[first["to_address"]]["subject"] == "Mine" and who[second["to_address"]]["state"] == "skipped"
    assert desk.gmail.sent[0][0]["Subject"] == "Mine"


def test_skip_pause_end(desk):
    cid = begin(desk)
    desk.room.act("prospect", {"id": people(desk, cid)["Bolt"]["id"], "skip": True})
    desk.room.step()
    desk.room.act("campaign_pause", {"id": cid})
    pass_time(desk, 4 * 3600)
    assert len(desk.gmail.sent) == 1
    desk.room.act("campaign_start", {"id": cid})
    pass_time(desk, 1900)
    assert [m["To"] for m, _ in desk.gmail.sent] == ["careers@acme.example", "careers@cedar.example"]
    desk.room.act("campaign_end", {"id": cid})
    pass_time(desk, 12 * DAY, every=3600)
    assert len(desk.gmail.sent) == 2 and people(desk, cid)["Delta"]["state"] == "skipped"
    with pytest.raises(MailError, match="end it instead"):
        desk.room.act("campaign_delete", {"id": cid})


def test_a_company_skipped_while_its_letter_is_written_stays_skipped(desk):
    cid = begin(desk, "Acme, careers@acme.example\nBolt, careers@bolt.example", start=False)
    desk.room.act("campaign_again", {"id": cid})
    acme = people(desk, cid)["Acme"]
    real = desk.model.chat_json

    def slow(messages, **kw):
        desk.room.act("prospect", {"id": acme["id"], "skip": True})
        return real(messages, **kw)

    desk.model.chat_json = slow
    desk.room.step()
    assert people(desk, cid)["Acme"]["state"] == "skipped"


def test_google_away_waits_and_a_broken_line_never_sends_twice(desk):
    cid = begin(desk, "Acme")
    desk.gmail.fail = "Could not reach Google (URLError)."
    desk.room.step()
    assert people(desk, cid)["Acme"]["state"] == "going"  # it may have gone
    desk.gmail.fail, desk.gmail.found = None, True
    pass_time(desk, 600, every=60)
    assert desk.gmail.sent == [] and people(desk, cid)["Acme"]["state"] == "sent"  # it was in the Sent mail


def test_a_letter_that_surely_did_not_go_is_tried_again(desk):
    cid = begin(desk, "Acme")
    desk.gmail.fail = "Could not reach Google (URLError)."
    desk.room.step()
    desk.gmail.fail = None
    pass_time(desk, 800, every=60)
    assert desk.gmail.sent == []  # Google may still be putting it in the Sent mail
    pass_time(desk, 1800, every=60)
    assert len(desk.gmail.sent) == 1 and people(desk, cid)["Acme"]["state"] == "sent"


def test_sending_that_is_not_allowed_any_more_pauses_and_says_why(desk):
    cid = begin(desk)
    desk.gmail.allowed = False
    desk.room.step()
    c = desk.room.state()["campaigns"][0]
    assert c["state"] == "paused" and "may not send" in c["why"] and desk.told[-1][0] == "I paused “Internships”"
    assert people(desk, cid)["Acme"]["state"] == "ready" and desk.room.state()["waiting"] == []


def test_the_mailroom_off_stops_everything(desk):
    begin(desk)
    desk.room.act("settings", {"on": False})
    pass_time(desk, 3600)
    assert desk.gmail.sent == [] and "switched off" in desk.room.state()["campaigns"][0]["outlook"]


# ---- follow-ups ----

def test_silence_is_followed_up_twice_in_the_same_conversation_and_then_left_alone(desk):
    cid = begin(desk, "Acme")
    desk.room.step()
    thread = people_thread(desk, "Acme")
    desk.gmail.talks[thread] = [{"id": "g1", "mine": True, "message_id": "<real-1@mail.gmail.com>", "at": desk.clock.at, "sender": ME, "body": ""}]
    pass_time(desk, 3 * DAY, every=1800)
    assert len(desk.gmail.sent) == 1
    pass_time(desk, 3 * DAY, every=1800)  # over the weekend: Monday
    assert len(desk.gmail.sent) == 2
    follow, sent_in = desk.gmail.sent[1]
    assert sent_in == thread and follow["Subject"] == "Re: Backend internship at Acme" and follow["In-Reply-To"] == "<real-1@mail.gmail.com>"
    desk.gmail.talks[thread].append({"id": "g2", "mine": True, "message_id": "<real-2@mail.gmail.com>", "at": desk.clock.at, "sender": ME, "body": ""})
    pass_time(desk, 8 * DAY, every=1800)
    assert len(desk.gmail.sent) == 3 and "last time" in [s for s, _ in desk.model.asked if "follow-up number" in s][-1]
    desk.gmail.talks[thread].append({"id": "g3", "mine": True, "message_id": "<real-3@mail.gmail.com>", "at": desk.clock.at, "sender": ME, "body": ""})
    pass_time(desk, 20 * DAY, every=3600)
    assert len(desk.gmail.sent) == 3 and people(desk, cid)["Acme"]["state"] == "silent"
    assert desk.room.state()["campaigns"][0]["state"] == "done" and desk.told[-1] == ("“Internships” is finished", "I wrote to 1 company and 0 answered.")


@pytest.mark.parametrize("made_up", ["Since then I have been teaching juniors to test their code.", "I've been reading about how you test browsers.", "In the meantime I built two more services.", "Hope your week is going well."])
def test_a_follow_up_never_tells_what_nobody_told_xenio(desk, made_up):
    desk.model.follow = [f"Hi again,\n\n{made_up} Is an internship still possible this summer?\n\nSam"]
    begin(desk, "Acme")
    desk.room.step()
    desk.gmail.talks[people_thread(desk, "Acme")] = [{"id": "g1", "mine": True, "message_id": "<1>", "at": desk.clock.at, "sender": ME, "body": ""}]
    pass_time(desk, 6 * DAY, every=1800)
    follow = desk.gmail.sent[1][0]
    text = next(p for p in follow.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert made_up not in text and "right person" in text
    first, again = [data for system, data in desk.model.asked if "follow-up number" in system][:2]
    assert "could not be used" not in first and "could not be used: it" in again  # the second try knows what was wrong


def test_what_the_facts_do_not_say_is_asked_and_never_guessed(desk):
    sent_to_all(desk)
    answer(desk, "r1", "Acme", verdict={"reply": "Thank you! On Kubernetes: [what you have done with it]\nSam"})
    system = desk.model.asked[-1][0]
    assert "you do not know" in system and "Leave a blank there" in system
    (letter,) = desk.room.state()["waiting"]
    with pytest.raises(MailError):
        desk.room.act("send", {"id": letter["id"]})  # it does not go with the gap in it
    assert len(desk.gmail.sent) == 4


def people_thread(d, company):
    return d.store._all("SELECT thread FROM prospects WHERE company=?", company)[0]["thread"]


def test_no_follow_up_when_you_wrote_to_them_yourself(desk):
    cid = begin(desk, "Acme")
    desk.room.step()
    desk.gmail.talks[people_thread(desk, "Acme")] = [{"id": "g1", "mine": True, "message_id": "<1>", "at": 0, "sender": ME, "body": ""}, {"id": "zz", "mine": True, "message_id": "<2>", "at": 0, "sender": ME, "body": ""}]
    pass_time(desk, 9 * DAY, every=3600)
    assert len(desk.gmail.sent) == 1 and people(desk, cid)["Acme"]["answer"] == "You wrote to them yourself."


# ---- answers ----

def sent_to_all(desk, **more):
    cid = begin(desk, **more)
    pass_time(desk, 4 * 3600)
    assert len(desk.gmail.sent) == 4
    desk.told.clear()
    return cid


def test_an_interested_answer_is_told_and_waits_when_only_you_know_the_answer(desk):
    cid = sent_to_all(desk)
    answer(desk, "r1", "Acme")
    p, s = people(desk, cid)["Acme"], desk.room.state()
    assert p["state"] == "answered" and p["stance"] == "yes" and s["campaigns"][0]["numbers"]["interested"] == 1
    assert desk.told == [("Acme answered", "They want to talk. My answer waits for your yes: only you know this: a time.")]
    assert len(desk.rang) == 1  # worth a call
    (letter,) = s["waiting"]
    assert letter["state"] == "waiting" and letter["to_address"] == "careers@acme.example"
    system = desk.model.asked[-1][0]
    assert "wrote first, to Acme" in system and ABOUT in system
    pass_time(desk, 12 * DAY, every=3600)
    assert "careers@acme.example" not in [m["To"] for m, _ in desk.gmail.sent[4:]]  # nobody who answered is followed up


def test_no_is_no_for_ever(desk):
    cid = sent_to_all(desk)
    answer(desk, "r1", "Acme", verdict={"stance": "no", "summary": "No openings.", "needs_reply": False, "reply": ""})
    assert desk.told and desk.rang == []
    assert desk.told == [("Acme answered", "No openings. I will not write to them again.")] and desk.room.state()["waiting"] == []
    desk.clock.at += 200 * DAY
    other = begin(desk, "Acme, careers@acme.example", start=False)
    who = people(desk, other)["Acme"]
    assert who["state"] == "needs" and "asked not to be written to" in who["why"]
    for attempt in ({"anyway": True}, {"address": "careers@acme.example"}):
        with pytest.raises(MailError, match="respected"):
            desk.room.act("prospect", {"id": who["id"], **attempt})
    assert people(desk, cid)["Acme"]["stance"] == "no"


@pytest.mark.parametrize("headers, subject, wait", [({"auto_submitted": "auto-replied"}, "Re: Backend internship", 3600), ({}, "Automatic reply: Backend internship", 3600), ({}, "Re: We got your message", -4 * 3600 + 30)])
def test_i_am_away_is_not_an_answer(desk, headers, subject, wait):
    cid = sent_to_all(desk)
    sent = desk.store._all("SELECT sent FROM prospects WHERE company='Acme'")[0]["sent"]
    before = people(desk, cid)["Acme"]["next_at"]
    desk.gmail.put("r1", "Acme <careers@acme.example>", subject, "We will get back to you", thread="t-new", **headers)
    desk.gmail.box["r1"]["at"] = sent + (30 if wait < 0 else wait)
    desk.model.verdict = {"stance": "other"}
    desk.clock.at += 61
    desk.room.step()
    p = people(desk, cid)["Acme"]
    assert p["state"] == "sent" and p["next_at"] >= before and desk.told == [] and desk.room.state()["mail"][0]["did"] == "auto"


def test_a_colleague_who_answers_from_another_address_counts_and_a_newsletter_does_not(desk):
    cid = sent_to_all(desk)
    answer(desk, "n1", "Bolt", subject="Our December news", sender="Bolt <careers@bolt.example>", thread="t-news", list_unsubscribe="<x>")
    assert people(desk, cid)["Bolt"]["state"] == "sent"
    answer(desk, "r2", "Bolt", sender="Ravi <ravi@bolt.example>", thread="t-other")
    assert people(desk, cid)["Bolt"]["state"] == "answered"


def test_your_own_faster_answer_leaves_no_draft(desk):
    sent_to_all(desk)
    thread = people_thread(desk, "Acme")
    desk.gmail.talks[thread] = [{"id": "mine", "mine": True, "message_id": "<m>", "at": desk.clock.at + 10, "sender": ME, "body": "Yes!"}]
    answer(desk, "r1", "Acme", in_reply_to="<x>")
    assert desk.room.state()["waiting"] == [] and desk.room.state()["mail"][0]["did"] == "yourself"


def bounce(d, mid, company, subject="Delivery Status Notification (Failure)", body="Address not found"):
    p = d.store._all("SELECT * FROM prospects WHERE company=?", company)[0]
    d.gmail.put(mid, "Mail Delivery Subsystem <mailer-daemon@googlemail.com>", subject, body, thread=p["thread"], x_failed_recipients=p["address"])
    d.clock.at += 61
    d.room.step()


def test_wrong_addresses_are_put_aside_and_too_many_stop_the_campaign(desk):
    cid = sent_to_all(desk)
    asked = len(desk.model.asked)
    bounce(desk, "b0", "Acme", subject="Delivery Status Notification (Delay)")
    assert people(desk, cid)["Acme"]["state"] == "sent"
    for i, name in enumerate(("Acme", "Bolt", "Cedar")):
        bounce(desk, f"b{i + 1}", name)
    who = people(desk, cid)
    assert who["Acme"]["state"] == "bounced" and "does not exist" in who["Acme"]["why"] and len(desk.model.asked) == asked
    c = desk.room.state()["campaigns"][0]
    assert c["state"] == "paused" and "3 of the last 4 letters came back" in c["why"] and [t for t, _ in desk.told] == ["I paused “Internships”"]
    desk.room.act("prospect", {"id": who["Acme"]["id"], "address": "jobs@acme.example"})
    desk.room.act("campaign_start", {"id": cid})
    pass_time(desk, DAY)
    assert "jobs@acme.example" in [m["To"] for m, _ in desk.gmail.sent]


def test_why_companies_wait_for_you_is_said_as_it_is(desk):
    """The note once said "no address" when all of them had one and had been written to for another campaign."""
    begin(desk, "Acme\nBolt")
    pass_time(desk, 3 * 3600)
    assert len(desk.gmail.sent) == 2
    desk.told.clear()
    begin(desk, "Acme\nBolt\nNowhere Ltd", start=False, name="Guest posts")
    assert desk.told == [("“Guest posts” needs you", "I cannot write to any of these companies yet: 2 you wrote to before, 1 without an address I could find. You decide on the campaign's page.")]
    desk.told.clear()
    begin(desk, "Acme\nCedar", start=False, name="Talks")
    assert desk.told == [("“Talks” is ready", "I can write to 1 company, and the first letters are written. Read them, then press Start. The rest need you: 1 you wrote to before.")]


# ---- like an assistant ----

def test_the_evening_report_and_the_morning_line(desk):
    cid = begin(desk, "Acme\nBolt\nCedar\nDelta\nNowhere Ltd")
    pass_time(desk, 4 * 3600)
    desk.told.clear()
    answer(desk, "r1", "Acme")
    answer(desk, "r2", "Bolt", verdict={"stance": "no", "summary": "No.", "reply": ""})
    bounce(desk, "b1", "Cedar")
    desk.told.clear()
    pass_time(desk, 5 * 3600)
    needs = "Two things need you. Acme is interested, and my answer waits for your yes. “Internships” has 1 company without an address I could find."
    assert desk.told == [("Your outreach today", f"I wrote to 4 companies. Acme is interested and Bolt said no. The address of Cedar is wrong. {needs} Every first letter has gone. I follow up with 1 if they stay quiet.")]
    desk.clock.at = datetime(2026, 12, 24, 8, 0, tzinfo=IST).timestamp()
    digest = desk.room.state()["digest"]
    assert digest["say"] == f"{needs} Since yesterday: I wrote to 4 companies. Acme is interested and Bolt said no. The address of Cedar is wrong." and digest["n"] == 2
    desk.told.clear()
    pass_time(desk, 14 * 3600, 600)
    assert desk.told == [("Acme still waits for your yes", "The answer is written: read it and tap Send."), ("Your outreach today", "One thing needs you. Acme is interested, and my answer waits for your yes. Every first letter has gone. I follow up with 1 if they stay quiet.")]  # the missing address was said yesterday
    desk.room.act("drop", {"id": desk.room.state()["waiting"][0]["id"]})
    desk.told.clear()
    pass_time(desk, DAY, 600)
    assert desk.told == []  # a day without anything has no report
    assert people(desk, cid)["Nowhere Ltd"]["state"] == "needs"


def test_the_whole_story_of_one_company(desk):
    cid = sent_to_all(desk)
    answer(desk, "r1", "Acme")
    desk.room.act("send", {"id": desk.room.state()["waiting"][0]["id"], "body": "Tuesday at 4 pm suits me.\nSam"})
    acme = people(desk, cid)["Acme"]
    letters = desk.room.act("prospect_letters", {"id": acme["id"]})["letters"]
    assert [x["kind"] for x in letters] == ["cold", "reply"] and letters[1]["body"].startswith("Tuesday")
    done = desk.room.state()["done"]
    assert [x["kind"] for x in done] == ["reply"]  # the record of your mail is not flooded by the campaign


def test_new_companies_wake_a_finished_campaign_and_nobody_twice(desk):
    cid = begin(desk, "Acme", follow=0)
    desk.room.step()
    pass_time(desk, 11 * DAY, every=3600)
    assert desk.room.state()["campaigns"][0]["state"] == "done"
    desk.room.act("campaign_add", {"id": cid, "companies": "acme\nBolt"})
    assert desk.room.state()["campaigns"][0]["numbers"]["all"] == 2
    with pytest.raises(MailError, match="no new company"):
        desk.room.act("campaign_add", {"id": cid, "companies": "Bolt"})
    pass_time(desk, DAY)
    assert [m["To"] for m, _ in desk.gmail.sent] == ["careers@acme.example", "careers@bolt.example"]


def test_a_problem_in_a_campaign_does_not_stop_the_mail(desk):
    begin(desk)
    desk.out._send_next = lambda: 1 / 0
    desk.gmail.put("m1")
    desk.clock.at += 61
    desk.room.step()
    assert desk.room.state()["mail"]
    desk.gmail.ids = lambda *_a: (_ for _ in ()).throw(IntegrationError("Could not reach Google"))
    desk.room.step()


def test_the_page_gets_no_facts_and_json_only(desk):
    cid = begin(desk)
    s = json.dumps(desk.room.act("campaign", {"id": cid}))
    assert "We build tools" not in s and PASS not in s


# ---- on XENIO Cloud, and from the chat ----

def test_a_campaign_moves_to_the_server_goes_on_there_and_comes_back(tmp_path):
    from app.cloud.service import MOVING, Cloud
    from app.mail.office import COPY_FILE, Office
    from tests.test_mail_cloud import Calendar, Wire

    clock, web, model, told = Clock(MORNING), Web(), Model(), []
    web.company("acme.example", "Acme", "careers@acme.example")
    web.company("bolt.example", "Bolt", "careers@bolt.example")
    model.sites = {"Acme": "acme.example", "Bolt": "bolt.example"}

    def tied(room):  # the same made-up web and dice on both sides
        idle = room.outreach.idle
        room.outreach = outreach.Outreach(room, lambda: web, lambda: 0.5, wait=True)
        room.outreach.idle = idle

    o = Office(tmp_path / "mac", Gmail(), lambda: model, tell=lambda *a, **_k: told.append(a[0]), changed=lambda: None, line=lambda _h: o.wire, said=lambda: {"tz": "Asia/Kolkata"}, clock=clock)
    tied(o.room)
    o.act("settings", {"on": True, "name": "Sam", "tz": "Asia/Kolkata"})
    pdf = base64.b64encode(b"%PDF-1.4 resume").decode()
    made = o.act("campaign_new", {"name": "Internships", "goal": GOAL, "about": ABOUT, "companies": "Acme\nBolt", "attach": {"name": "cv.pdf", "data": pdf}})["campaign"]
    o.step()
    o.act("campaign_start", {"id": made["id"]})
    o.step()
    assert len(o.room.gmail.sent) == 1

    folder = tmp_path / "server"
    folder.mkdir()
    with o.still():
        packed = o.store.pack()
        (folder / MOVING).write_text(json.dumps(packed))
        c = Cloud(folder, gmail=Gmail(), calendar=Calendar(), model=lambda: model, clock=clock)
        tied(c.room)
        o.wire = Wire(c)
        o.join("xenio-cloud.tail.ts.net", packed)
    assert o.state()["campaigns"][0]["name"] == "Internships" and o.store._all("SELECT * FROM prospects") == [] and "campaign" not in o.state()
    for _ in range(20):
        clock.at += 300
        o.step()
        c.step()
    assert len(o.room.gmail.sent) == 1 and [m["To"] for m, _ in c.room.gmail.sent] == ["careers@bolt.example"]  # only one side sends, and nobody gets two
    assert [p.get_filename() for p in c.room.gmail.sent[0][0].walk() if p.get_filename()] == ["cv.pdf"]
    assert o.act("campaign", {"id": made["id"]})["campaign"]["people"][1]["state"] == "sent" and "campaign" not in o.state()

    # one made in the chat, on the Mac: it goes over, once
    o.room.outreach.act("campaign_new", {"name": "Second", "goal": "A chat", "companies": 'company,note\n"Cedar, Inc.",hi'})
    c.wire_lost = True
    clock.at += 31
    o.step()
    o.hello()
    there = c.room.state()["campaigns"]
    assert [x["name"] for x in there] == ["Second", "Internships"] and there[0]["about"] == ABOUT and o.store._all("SELECT * FROM campaigns") == []
    assert c.store._all("SELECT company,note FROM prospects WHERE campaign=?", there[0]["id"]) == [{"company": "Cedar, Inc.", "note": "hi"}]
    o.store.put("asks", [{"id": "A1", "campaign": made["id"]}])  # "pause it"
    o.hello()
    assert c.room.state()["campaigns"][1]["state"] == "paused" and o.store.get("asks") == [] and o.store.get("campaigns_there")[1]["state"] == "paused"
    assert o.about("what about Bolt?").startswith("I wrote to Bolt today") and "I wrote to 2 of 2" in o.about("how is my outreach going?")  # asked on the Mac, known on the server
    before = o.store.get("people_there")["at"]
    clock.at += 31
    o.step()
    assert o.store.get("people_there")["at"] == before  # only what changed comes over again

    # the server is gone for good: the last copy, with nothing in it going out by itself
    c.room.act("campaign_start", {"id": made["id"]})
    o._copied = 0
    o.hello()
    assert private((tmp_path / "mac" / COPY_FILE))
    o.wire.down = True
    o.leave(anyway=True)
    mine = {x["name"]: x for x in o.state()["campaigns"]}
    assert o.state()["where"] == "mac" and mine["Internships"]["state"] == "paused" and mine["Internships"]["numbers"]["written"] == 2 and "server stopped" in mine["Internships"]["why"]
    o.store.close()
    c.store.close()


def test_the_chat_makes_a_draft_and_can_never_start_one(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.safety.policy import classify_personal_tool
    from app.tools.personal import outreach as tool

    monkeypatch.setenv("XENIO_DATA_DIR", str(tmp_path))
    ctx = SimpleNamespace()
    assert tool({}, ctx).message.startswith("There is no outreach yet.")
    out = tool({"action": "create", "goal": GOAL, "about": ABOUT, "companies": "Acme\nBolt, hr@bolt.example"}, ctx)
    assert out.success and "NOTHING is sent" in out.message and "2 people" in out.message
    for action in ("start", "send", "campaign_start", "end"):
        assert not tool({"action": action, "name": "A summer"}, ctx).success
        assert classify_personal_tool("xenio_outreach", {"action": action}).level.name == "CONFIRM_REQUIRED"
    assert classify_personal_tool("xenio_outreach", {"companies": "Acme"}).level.name == "SAFE_WRITE" and classify_personal_tool("xenio_outreach", {}).level.name == "READ"
    assert not tool({"action": "create", "goal": GOAL}, ctx).success and not tool({"action": "pause"}, ctx).success
    store = MailStore(tmp_path)
    (c,) = store._all("SELECT * FROM campaigns")
    assert c["state"] == "draft" and c["about"] == ABOUT and store.letters(("waiting", "holding", "sending", "sent")) == []
    store.change("campaigns", c["id"], state="running")
    store.close()
    assert tool({"action": "pause", "name": "summer internship"}, ctx).success
    assert "Paused." in tool({"action": "status"}, ctx).message


# ---- one person at a time, roles, your profile, what it costs ----

SHEET = [["Company", "Contact name", "Email", "Role"], ["Acme", "Priya Sharma", "priya@acme.example", "Backend intern"], ["Acme", "Rahul Rao", "rahul@acme.example", "Backend intern"], ["Bolt", "", "hr@bolt.example", "Data intern"]]


def from_sheet(d, rows=SHEET, start=True, **more):
    import csv
    import io

    out = io.StringIO()
    csv.writer(out).writerows(rows)
    d.web.pages["https://acme.example/careers"] += "<p>priya@acme.example, rahul@acme.example</p>"
    d.web.company("bolt.example", "Bolt", "hr@bolt.example")
    with pytest.MonkeyPatch.context() as real:  # the made-up companies here end in .example, like the rows of the sample that are left out
        real.setattr(sheet, "EXAMPLES", re.compile("nothing at all"))
        got = d.room.act("sheet", {"name": "list.csv", "data": base64.b64encode(out.getvalue().encode()).decode()})["sheet"]
    return begin(d, "", start, sheet={"kinds": [c["kind"] for c in got["columns"]], "rows": got["rows"]}, **more)


def by_person(d, cid):
    return {p["person"] or p["company"]: p for p in d.room.act("campaign", {"id": cid})["campaign"]["people"]}


def test_a_sheet_becomes_letters_for_each_role_to_one_person_at_a_time(desk):
    cid = from_sheet(desk, start=False)
    who = by_person(desk, cid)
    assert (who["Priya Sharma"]["state"], who["Bolt"]["state"], who["Rahul Rao"]["state"]) == ("ready", "ready", "found") and who["Rahul Rao"]["waits_for"] == "Priya Sharma"
    asked = [data for system, data in desk.model.asked if "first email" in system]
    assert len(asked) == 2 and "Person: Priya Sharma" in asked[0] and "The role this letter is about: Backend intern" in asked[0] and "Data intern" in asked[1]
    n = desk.room.state()["campaigns"][0]["numbers"]
    assert n["reach"] == "3 people at 2 companies" and n["to_go"] == 2 and n["wait"] == 1
    desk.room.act("campaign_start", {"id": cid})
    pass_time(desk, 6 * 3600)
    assert [m["To"] for m, _ in desk.gmail.sent] == ["priya@acme.example", "hr@bolt.example"]
    assert "1 more is next if a colleague stays quiet" in desk.room.state()["campaigns"][0]["outlook"]


def test_the_next_one_there_gets_a_letter_only_when_the_first_stays_quiet(desk):
    cid = from_sheet(desk, follow=0)
    pass_time(desk, 2 * 3600)
    pass_time(desk, 13 * DAY, 1800)
    assert [m["To"] for m, _ in desk.gmail.sent] == ["priya@acme.example", "hr@bolt.example", "rahul@acme.example"]
    assert by_person(desk, cid)["Priya Sharma"]["state"] == "silent"


def test_an_answer_ends_it_for_the_colleagues_and_you_can_still_write_to_them(desk):
    cid = from_sheet(desk)
    pass_time(desk, 3600)
    p = desk.store._all("SELECT * FROM prospects WHERE person='Priya Sharma'")[0]
    desk.gmail.put("a1", "Priya <priya@acme.example>", "Re: Backend internship", "Tell me more", thread=p["thread"])
    desk.gmail.box["a1"]["at"] = desk.clock.at
    desk.clock.at += 61
    desk.room.step()
    rahul = by_person(desk, cid)["Rahul Rao"]
    assert rahul["state"] == "skipped" and rahul["why"] == "Priya Sharma there answered"
    desk.room.act("prospect", {"id": rahul["id"], "back": True})
    pass_time(desk, 2 * 3600)
    assert "rahul@acme.example" in [m["To"] for m, _ in desk.gmail.sent]


def test_both_can_be_written_to_at_once_when_you_say_so(desk):
    cid = from_sheet(desk)
    desk.room.act("prospect", {"id": by_person(desk, cid)["Rahul Rao"]["id"], "anyway": True})
    pass_time(desk, 4 * 3600)
    assert len(desk.gmail.sent) == 3


def test_please_write_to_my_colleague_becomes_a_letter_that_waits_when_you_want_to_see_them(desk):
    cid = begin(desk, "Acme, priya@acme.example, Priya", alone=False)
    pass_time(desk, 600)
    desk.gmail.sent.clear()
    p = desk.store._all("SELECT * FROM prospects")[0]
    desk.model.verdict = {"stance": "other", "write_to": "Mia@acme.example", "write_to_name": "Mia Roy"}
    desk.gmail.put("a1", "Priya <priya@acme.example>", "Re: Backend internship", "Please write to mia@acme.example about this.", thread=p["thread"])
    desk.gmail.box["a1"]["at"] = desk.clock.at
    desk.clock.at += 61
    desk.told.clear()
    pass_time(desk, 3600)
    assert "They say to write to Mia Roy" in desk.told[0][1]
    asked = [data for system, data in desk.model.asked if "first email" in system][-1]
    assert "Person: Mia Roy" in asked and "Priya at Acme answered and said to write to this person" in asked
    waiting = [x for x in desk.room.state()["waiting"] if x["kind"] == "cold"]
    assert [x["to_address"] for x in waiting] == ["mia@acme.example"] and desk.gmail.sent == []
    desk.room.act("send", {"id": waiting[0]["id"]})
    assert [m["To"] for m, _ in desk.gmail.sent] == ["mia@acme.example"] and by_person(desk, cid)["Mia Roy"]["state"] == "sent"


def test_an_address_that_only_the_model_thought_of_is_not_written_to(desk):
    begin(desk, "Acme")
    answer(desk, "a1", "Acme", verdict={"write_to": "boss@elsewhere.example"})
    assert len(desk.store._all("SELECT * FROM prospects")) == 1


MINE = {"about": "Studies computer science, third year.\nBuilt a voice assistant in Python with 40 tests.", "links": {"github": "sam-roy", "site": "sam.example", "linkedin": "in/sam-roy"}}


def test_your_profile_is_in_every_letter_with_your_links_under_your_name(desk):
    desk.room.act("me", {**MINE, "resume": {"name": "Sam_Resume.pdf", "data": base64.b64encode(b"%PDF-1.4 me").decode()}})
    cid = begin(desk, "Acme", about="Free from May to July.")
    pass_time(desk, 600)
    system = next(s for s, _ in desk.model.asked if "first email" in s)
    assert "Built a voice assistant in Python with 40 tests." in system and "Free from May to July." in system and "Sam_Resume.pdf is attached" in system
    letter = desk.gmail.sent[0][0]
    text = next(p for p in letter.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert text.endswith("Sam\nPortfolio: https://sam.example\nGitHub: https://github.com/sam-roy\nLinkedIn: https://www.linkedin.com/in/sam-roy\n")
    assert [p.get_filename() for p in letter.walk() if p.get_filename()] == ["Sam_Resume.pdf"]
    c = desk.room.state()["campaigns"][0]
    assert c["attach"] == "Sam_Resume.pdf" and c["attach_is"] == "me"
    desk.room.act("campaign_change", {"id": cid, "resume": False})
    assert desk.room.state()["campaigns"][0]["attach"] == ""


def test_a_new_resume_reaches_the_campaigns_and_new_facts_write_the_waiting_letters_again(desk):
    pdf = lambda t: base64.b64encode(b"%PDF-1.4 " + t).decode()  # noqa: E731
    desk.room.act("me", {**MINE, "resume": {"name": "old.pdf", "data": pdf(b"old")}})
    cid = begin(desk, "Acme\nBolt", start=False)
    mine = people(desk, cid)["Bolt"]
    desk.room.act("prospect", {"id": mine["id"], "subject": "My own words", "body": "Hello Bolt, I wrote this one myself.\n\nSam"})
    before = len(desk.model.asked)
    desk.room.act("me", {"about": MINE["about"] + "\nWon the college hackathon.", "resume": {"name": "new.pdf", "data": pdf(b"new")}})
    desk.room.step()
    asked = [d for s, d in desk.model.asked[before:] if "first email" in s]
    assert len(asked) == 1 and "Organisation: Acme" in asked[0] and people(desk, cid)["Bolt"]["subject"] == "My own words"
    desk.room.act("campaign_start", {"id": cid})
    pass_time(desk, 600)
    assert next(p for p in desk.gmail.sent[0][0].walk() if p.get_filename()).get_payload(decode=True) == b"%PDF-1.4 new"
    desk.room.act("me", {"resume": None})
    assert desk.room.state()["campaigns"][0]["attach"] == "" and desk.room.state()["me"]["resume"] == ""


def test_the_answer_that_is_ready_for_you_has_your_resume_when_they_ask_for_it(desk):
    desk.room.act("me", {**MINE, "resume": {"name": "Sam_Resume.pdf", "data": base64.b64encode(b"%PDF-1.4 me").decode()}})
    begin(desk, "Acme", resume=False)
    pass_time(desk, 600)
    assert not [p for p in desk.gmail.sent[0][0].walk() if p.get_filename()]
    answer(desk, "a1", "Acme", verdict={"stance": "yes", "reply": "Thank you! My resume is attached.\nSam", "attach": True})
    letter = desk.room.state()["waiting"][0]
    assert letter["attach"] == "Sam_Resume.pdf" and letter["prospect"]
    system = next(s for s, _ in desk.model.asked if "This email answers a letter" in s)
    assert "GitHub: https://github.com/sam-roy" in system and "resume or CV" in system
    desk.room.act("change", {"id": letter["id"], "attach": False})
    assert desk.room.state()["waiting"][0]["attach"] == ""
    desk.room.act("change", {"id": letter["id"], "attach": True})
    desk.room.act("send", {"id": letter["id"]})
    assert [p.get_filename() for p in desk.gmail.sent[-1][0].walk() if p.get_filename()] == ["Sam_Resume.pdf"]


def test_what_it_costs_is_counted_and_stops_at_your_limit(desk):
    plain = desk.model.chat_json

    def paid(messages, used=None, **more):
        made = plain(messages, **more)
        if used:
            used("deepseek-v4-1-flash", {"prompt_tokens": 500_000, "completion_tokens": 0})  # 20 rupees
        return made

    desk.model.chat_json = paid
    desk.room.act("settings", {"budget": 50})
    cid = begin(desk, start=False)
    c = desk.room.state()["campaigns"][0]
    assert c["spent"] == 60 and desk.room.state()["spent"] == 60  # one asked for the websites, two letters, and there it stopped
    assert [p["state"] for p in people(desk, cid).values()] == ["ready", "ready", "found", "found"]
    assert [t for t, _ in desk.told if "budget" in t] == ["This month's mail budget is used up"]
    desk.room.act("settings", {"budget": 500})
    pass_time(desk, 3700)
    assert people(desk, cid)["Cedar"]["state"] == "ready"


def test_letters_that_everybody_writes_are_written_again(desk):
    desk.model.letter = [{"body": "Hi Acme team,\n\nI hope this email finds you well. I am a third-year student. Would you take an intern?\n\nSam"}, {}]
    cid = begin(desk, "Acme", start=False)
    assert people(desk, cid)["Acme"]["state"] == "ready" and "finds you well" not in people(desk, cid)["Acme"]["body"]


def test_the_careers_page_says_what_the_role_is(desk):
    desk.web.pages["https://acme.example/careers"] = "<title>Careers</title><p>" + "We like people. " * 60 + "</p><h2>Backend intern</h2><p>You build our billing service in Go.</p><p>careers@acme.example</p>"
    desk.web.pages["https://bolt.example/jobs/7"] = "<title>Job</title><h1>Data intern</h1><p>You clean sensor data with Python.</p>"
    from_sheet(desk, [["Company", "Role", "Website", "Note"], ["Acme", "Backend intern", "acme.example", ""], ["Bolt", "Data intern", "bolt.example", "https://bolt.example/jobs/7"]], start=False)
    asked = [data for system, data in desk.model.asked if "first email" in system]
    assert "About the role, from its careers page" in asked[0] and "billing service in Go" in asked[0]
    assert "The job posting says" in asked[1] and "clean sensor data" in asked[1]


def test_you_can_have_one_sent_to_yourself_first(desk):
    desk.room.act("me", {"resume": {"name": "Sam CV.pdf", "data": base64.b64encode(b"%PDF-1.4 my resume").decode()}})
    cid = begin(desk, "Acme\nBolt", start=False, resume=True)
    before = desk.room.state()["campaigns"][0]["numbers"]
    desk.room.act("campaign_try", {"id": cid})
    (raw, thread), = desk.gmail.sent
    acme = by_person(desk, cid)["Acme"]
    assert raw["To"] == desk.gmail.account() and raw["Subject"] == acme["subject"] and thread == ""
    text = next(p for p in raw.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert text.strip() == acme["body"].strip() and [p.get_filename() for p in raw.walk() if p.get_filename()] == ["Sam CV.pdf"]
    state = desk.room.state()
    assert state["campaigns"][0]["numbers"] == before and state["campaigns"][0]["state"] == "draft" and state["waiting"] == []  # it counts for nothing
    assert [x["kind"] for x in state["done"]] == ["try"] and desk.out.sent_since(0) == []
    desk.gmail.allowed = False
    with pytest.raises(MailError, match="may not send"):
        desk.room.act("campaign_try", {"id": cid})
    assert len(desk.store.letters(("waiting", "failed", "sent"))) == 1
    pass_time(desk, 12 * 86400)
    assert not [x for x in desk.store.letters(("waiting",)) if x["kind"] == "nudge"]  # nobody follows up with you
    assert desk.store.examples() == []  # and it does not count as your own way to write


def test_a_letter_is_about_one_role_when_the_sheet_lists_several():
    from app.mail.reader import _role

    for several in ("Frontend Intern / Backend Intern / AI Intern", "UI/UX Designer / Web Developer", "SDE; Data", "Backend, frontend, data"):
        assert "ONE of these" in _role(several, "Sam") and several in _role(several, "Sam")
    for one in ("Backend intern, API platform team", "UI/UX Designer", "Software Engineer Intern (Python/Backend)", "AI & Data Intern"):
        assert _role(one, "Sam") == f"\nThe role this letter is about: {one}"
    assert _role("", "Sam") == ""


# ---- "Send now": one letter, by your own press ----

def press(d, cid, company, **more):
    return d.room.act("prospect_send", {"id": people(d, cid)[company]["id"], **more})["campaign"]


def test_send_now_goes_at_once_at_night_from_a_draft_and_only_that_one(desk):
    cid = begin(desk, start=False)
    desk.clock.at += 14 * 3600  # long after the hours of the campaign
    company = next(n for n, p in people(desk, cid).items() if p["state"] == "ready")
    after = press(desk, cid, company)
    (mail, _), = desk.gmail.sent
    p = next(x for x in after["people"] if x["company"] == company)
    assert mail["To"] == p["address"] and p["state"] == "sent" and p["step"] == 1 and p["next_at"] > desk.clock.at
    assert next(c for c in desk.room.state()["campaigns"] if c["id"] == cid)["state"] == "draft"  # nothing else has begun
    press(desk, cid, company)  # pressed twice, or the first answer was lost
    assert len(desk.gmail.sent) == 1


def test_send_now_takes_the_words_on_the_screen_and_asks_nothing(desk):
    cid = begin(desk, each_first=True)
    company = next(n for n, p in people(desk, cid).items() if p["state"] == "ready")
    press(desk, cid, company, subject="Mine", body="Hello, my own words.\n\nSam")
    (mail, _), = desk.gmail.sent
    assert mail["Subject"] == "Mine" and "my own words" in mail.get_payload(decode=True).decode() and people(desk, cid)[company]["state"] == "sent"


def test_send_now_warns_once_when_you_wrote_there_before(desk):
    cid = begin(desk, start=False)
    company, p = next((n, p) for n, p in people(desk, cid).items() if p["state"] == "ready")
    desk.gmail.friends.add(p["address"])
    with pytest.raises(MailError, match="written to this address before"):
        press(desk, cid, company)
    assert not desk.gmail.sent and people(desk, cid)[company]["state"] == "needs"
    press(desk, cid, company)
    assert len(desk.gmail.sent) == 1


def test_send_now_never_passes_a_no_the_limit_or_a_missing_letter(desk, monkeypatch):
    cid = begin(desk, start=False)
    who = people(desk, cid)
    company, p = next((n, p) for n, p in who.items() if p["state"] == "ready")
    desk.store.put("never", [p["address"]])
    with pytest.raises(MailError, match="asked not to be written to"):
        press(desk, cid, company)
    desk.store.put("never", [])
    monkeypatch.setattr(outreach, "A_DAY", 0)
    with pytest.raises(MailError, match="went today"):
        press(desk, cid, company)
    unwritten = next((n for n, x in who.items() if x["state"] == "found"), None)
    if unwritten:
        with pytest.raises(MailError, match="still writing"):
            press(desk, cid, unwritten)
    assert not desk.gmail.sent


def test_send_now_says_what_went_wrong_and_keeps_the_letter(desk):
    cid = begin(desk)
    company = next(n for n, p in people(desk, cid).items() if p["state"] == "ready")
    desk.gmail.allowed = False
    with pytest.raises(MailError, match="may not send"):
        press(desk, cid, company)
    desk.gmail.allowed, desk.gmail.fail = True, "Google says no"
    with pytest.raises(MailError, match="Google says no"):
        press(desk, cid, company)
    p = people(desk, cid)[company]
    assert p["body"] and next(c for c in desk.room.state()["campaigns"] if c["id"] == cid)["state"] == "running"
    desk.gmail.fail = None
    press(desk, cid, company)
    assert len(desk.gmail.sent) == 1 and people(desk, cid)[company]["state"] == "sent"


@pytest.mark.parametrize("start", [True, False])
def test_what_you_sent_yourself_is_followed_up_like_the_others(desk, start):
    cid = begin(desk, "Acme\nBolt", start=start)
    company = next(n for n, p in people(desk, cid).items() if p["state"] == "ready")
    press(desk, cid, company)
    address = people(desk, cid)[company]["address"]
    pass_time(desk, 14 * 86400, every=1800)
    to_them = [m for m, _ in desk.gmail.sent if m["To"] == address]
    assert len(to_them) == 3 and all(m["Subject"].startswith("Re: ") for m in to_them[1:])  # the letter, and two follow-ups in its conversation
    assert start or {m["To"] for m, _ in desk.gmail.sent} == {address}  # a draft writes to nobody else


def test_no_follow_up_to_what_you_sent_yourself_once_they_answered(desk):
    cid = begin(desk, "Acme", start=False)
    press(desk, cid, "Acme")
    answer(desk, "a1", "Acme", verdict={"stance": "no", "needs_reply": False, "reply": ""})
    pass_time(desk, 14 * 86400, every=1800)
    assert len(desk.gmail.sent) == 1


def test_a_finished_campaign_goes_on_for_the_one_you_send(desk):
    cid = begin(desk, "Acme", start=False)
    desk.store.change("campaigns", cid, state="done")
    press(desk, cid, "Acme")
    assert next(c for c in desk.room.state()["campaigns"] if c["id"] == cid)["state"] == "running"
