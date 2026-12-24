"""Interview mode: the sheet for an interview (app/mail/prep.py), the practice round on the phone (app/cloud/practice.py) and how it went. Nothing here reaches Google, a model, the web or a phone."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.integrations.nabh import NabhError
from app.mail import prep
from app.mail.room import MailError
from tests.test_mail_cloud import NOON, iso
from tests.test_outreach import Web
from tests.test_phone_app import on_the_phone, phone  # noqa: F401 - fixture
from tests.test_talk import me  # noqa: F401 - fixture

IST = ZoneInfo("Asia/Kolkata")
HOUR, DAY = 3600, 86400
MONDAY = datetime(2026, 12, 28, 11, tzinfo=IST).timestamp()
SHEET = {"company": "Acme makes tools for small shops.", "know": ["They build tools for small shops.", "They have 900 people."], "you": [{"point": "You built a voice assistant in Python", "why": "they work in Python"}, {"point": "You won 7 prizes", "why": "x"}],
         "questions": [{"q": "Tell me about yourself.", "kind": "you", "hint": "Start with the voice assistant."}, {"q": "How do you test an API", "kind": "role", "hint": "Say what you tested."}, {"q": "What is an index?", "kind": "role", "hint": ""},
                       {"q": "Why Acme?", "kind": "company", "hint": "You like small shops."}, {"q": "A bug that was hard?", "kind": "situation", "hint": "It cost 300 users."}, {"q": "A time you disagreed?", "kind": "situation", "hint": ""}, {"q": "What is REST?", "kind": "basics", "hint": "A way to name things."},
                       {"q": "How does your voice assistant hear you?", "kind": "project", "hint": "From the microphone on."}, {"q": "Two numbers that make ten: how do you find them?", "kind": "problem", "hint": "Try 10 of them."},
                       {"q": "Design a queue for a shop.", "kind": "design", "hint": ""}, {"q": "What is a weakness of yours?", "kind": "you", "hint": ""}],
         "ask": ["How do interns work with the team?"], "topics": ["Indexes", "REST"], "dsa": ["trees", "arrays", "cooking"]}


@pytest.fixture
def ready(phone, monkeypatch):  # noqa: F811
    """Work in the background is done at once, and a model that prepares, listens and sums up."""
    monkeypatch.setattr(prep.Prep, "_in_background", lambda self, do: do())
    phone.web2 = Web()
    phone.web2.company("acme.example", "Acme")
    phone.room.prep._web = lambda: phone.web2
    phone.asked, phone.coach = [], {"say": "You named the result. Say your own part first.", "score": 7, "follow": ""} | {"say": "That is clear to me.", "tip": "You named the result. Say your own part first."}
    before = phone.model.chat_json

    def chat_json(messages, **more):
        system, data = messages[0]["content"], messages[-1]["content"]
        phone.asked.append((system, data))
        for start, given in (("You prepare", phone.sheet), ("You are the interviewer", phone.coach), ("You were the interviewer", {"good": ["Clear results"], "better": ["Start with your own part"], "say": "That went well. Start with your own part.", "stronger": [{"n": 2, "text": "I built it in Python, and [how many] friends use it."}, {"n": 1, "text": "900 people use it."}, {"n": 99, "text": "x"}]})):
            if system.startswith(start):
                if isinstance(given, Exception):
                    raise given
                return given
        return before(messages, **more)

    phone.sheet, phone.model.chat_json = SHEET, chat_json
    phone.store.put("me", {"about": "Third-year student. Built a voice assistant in Python."})
    return phone


OPENS = "I am your interviewer at Acme now: the whole interview"


def an_interview(phone, start=MONDAY, key="D1", who="Acme", what="Interview", prospect="", state="fixed"):  # noqa: F811
    phone.store._do("INSERT INTO dates (id, thread, prospect, who, person, role, address, what, about, start, minutes, whole, place, state, event, link, own, why, tries, thanked, made, changed) "
                    "VALUES (?,?,?,?,'Priya','Backend intern','priya@acme.example',?,'',?,45,0,'',?,'e1','',1,'',0,0,0,0)", key, f"t{key}", prospect, who, what, start, state)


def full(phone):  # noqa: F811
    """Each interview as its page has it."""
    return [phone.room.act("prep", {"id": x["id"]})["prep"] for x in phone.room.state()["preps"]]


def go(phone, seconds, every=60):  # noqa: F811
    end, before = phone.at.at + seconds, len(phone.got)
    while phone.at.at < end:
        phone.at.at = min(end, phone.at.at + every)
        phone.room.prep.step()
        phone.watch.step()
        phone.talk.left_practice()
    return [(n["title"], n["call"]) for n in phone.got[before:]]


def call(phone):  # noqa: F811
    return phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]


def says(phone, words, *plan):  # noqa: F811
    end = on_the_phone(phone, words, *plan)
    return end["messages"][-1]["text"], end


# ---- the sheet ----

def test_an_interview_gets_a_sheet_by_itself(ready):
    an_interview(ready)
    assert go(ready, 120) == [("You are prepared for Acme", False)]
    [x] = full(ready)
    s = x["sheet"]
    assert x["title"] == "Interview with Acme" and x["when"] == "Monday at 11 AM" and x["days"] == 5 and x["can_practise"] and s["site"] == "" or s["site"] == "acme.example"
    assert s["know"] == ["They build tools for small shops."] and [y["point"] for y in s["you"]] == ["You built a voice assistant in Python"]  # 900 people and 7 prizes stand nowhere
    assert next(q for q in s["questions"] if "bug" in q["q"])["hint"] == "" and s["dsa"] == ["arrays", "trees"]
    system, data = next(a for a in ready.asked if a[0].startswith("You prepare"))
    assert "for the role Backend intern" in system and "voice assistant" in data and "<page>" in data
    [short] = ready.room.state()["preps"]
    assert "sheet" not in short and "rounds" not in short and short["ready"] and short["score"] == 0  # the pages ask for the list every few seconds
    assert go(ready, 600) == []  # once
    assert sum(a[0].startswith("You prepare") for a in ready.asked) == 1


def test_the_plan_fits_the_days_that_are_left(ready):
    an_interview(ready)
    go(ready, 60)
    plan = full(ready)[0]["plan"]
    assert [p["day"] for p in plan] == ["Today", "Tomorrow", "Friday", "Saturday", "Sunday", "Monday"] and "best project" in plan[1]["do"] and "Indexes" in plan[2]["do"] and "DSA coach" in plan[2]["do"] and "two stories" in plan[3]["do"] and "ask them" not in plan[4]["do"]
    assert "Do a practice interview" in plan[4]["do"] and plan[5]["do"].startswith("11:00 AM: the interview.")
    ready.at.at = MONDAY - 2 * HOUR
    assert [p["day"] for p in full(ready)[0]["plan"]] == ["Today"]
    ready.at.at = MONDAY - 20 * HOUR
    assert [p["day"] for p in full(ready)[0]["plan"]] == ["Today", "Tomorrow"]


def test_no_model_or_no_web_is_tried_again_and_says_so(ready):
    ready.sheet = NabhError("provider", "away")
    ready.web2.down = True
    an_interview(ready)
    assert go(ready, 600) == [] and "tries again" in full(ready)[0]["waits"]
    ready.sheet = SHEET
    assert go(ready, 900) == [("You are prepared for Acme", False)]  # without the web, from what you wrote and who you are


def test_one_in_your_calendar_counts_and_a_mock_one_does_not(ready):
    calendar = ready.watch.calendar
    for title, at in (("Technical interview with Bolt Labs (SDE intern)", MONDAY), ("Mock interview", MONDAY + DAY), ("Called off: Interview with Kite", MONDAY + DAY), ("Lunch", MONDAY), ("Cobalt interview", MONDAY + 2 * DAY)):
        calendar.add(title, iso(at), iso(at + 3600))
    ready.room.prep.look_again()
    go(ready, 300)
    got = full(ready)
    assert [(x["who"], x["role"]) for x in got] == [("Bolt Labs", "SDE intern"), ("Cobalt", "")] and all(x["sheet"] for x in got) and got[0]["minutes"] == 60
    calendar.items = [e for e in calendar.items if "Bolt" not in e["title"]]
    ready.room.prep.look_again()
    go(ready, 60)
    assert [x["who"] for x in full(ready)] == ["Cobalt"]
    calendar.fail = RuntimeError("away")  # it cannot be read: nothing is forgotten
    ready.room.prep.look_again()
    go(ready, 60)
    assert [x["who"] for x in full(ready)] == ["Cobalt"]


def test_called_off_or_moved(ready):
    an_interview(ready)
    go(ready, 60)
    ready.store._do("UPDATE dates SET start=? WHERE id='D1'", MONDAY + DAY)
    go(ready, 60)
    [x] = full(ready)
    assert x["when"] == "Tuesday at 11 AM" and x["sheet"]
    ready.store._do("UPDATE dates SET state='off' WHERE id='D1'")
    go(ready, 60)
    assert full(ready) == [] and ready.room.prep.next() is None


def test_you_add_one_yourself(ready):
    state = ready.ask("POST", "/api/mail", {"op": "prep_add", "who": "Kite", "role": "Data intern", "start": "2026-12-29T15:00"})
    go(ready, 700)
    ready.room.diary.step()
    assert full(ready)[0]["who"] == "Kite" and full(ready)[0]["id"] == state["prep"]["id"]
    for wrong in ({"who": "", "start": "2026-12-29T15:00"}, {"who": "Kite", "start": "2026-12-01T15:00"}, {"who": "Kite", "start": "soon"}):
        with pytest.raises(MailError):
            ready.room.act("prep_add", wrong)
    ready.at.at += 60
    ready.room.diary._looked = 0
    ready.room.diary.step()
    assert [e["title"] for e in ready.watch.calendar.items] == ["Interview with Kite (Data intern)"]


@pytest.mark.parametrize("title, who, role", [("Interview with Acme", "Acme", ""), ("Interview: Zen Works for backend intern", "Zen Works", "backend intern"), ("Acme - HR interview", "Acme", ""), ("Zen Works Technical Interview (SDE)", "Zen Works", "SDE"),
                                              ("Interview @ Google", "Google", ""), ("Interview", "Interview", "")])
def test_who_it_is_with(title, who, role):
    assert prep.company_of(title) == (who, role)


# ---- practising ----

def test_the_evening_before_it_asks_to_practise(ready):
    an_interview(ready)
    go(ready, 60)
    ready.at.at = MONDAY - DAY + 7 * HOUR  # Sunday, six in the evening
    assert go(ready, 50 * 60, 300) == []
    assert go(ready, 1800, 300) == [("Interview with Acme tomorrow at 11 AM", True)]
    said = call(ready)
    assert said["text"] == "Hi sir, it's XENIO. Interview with Acme tomorrow at 11 AM. Shall we do a practice interview?" and said["ask"]["yes"] == "Practise"
    text, end = says(ready, "yes")
    assert text == f"{OPENS}, about twenty minutes. Answer as you would there, and I tell you at the end how it went. You can say “hint”, “repeat” or “stop”. Let us begin. Tell me about yourself."
    assert end["messages"][-1]["long"] is True
    assert go(ready, 3 * HOUR, 300) == []  # asked once


def test_no_offer_when_it_is_too_late_or_you_said_no(ready):
    an_interview(ready, start=ready.at.at + HOUR)
    assert ("Interview with Acme today at 1:16 PM", True) not in go(ready, 50 * 60, 300)
    an_interview(ready, start=ready.at.at + 5 * HOUR, key="D2", who="Bolt")
    assert any(t.startswith("Interview with Bolt today") and c for t, c in go(ready, 1800, 300))
    call(ready)
    text, end = says(ready, "no")
    assert text == "Okay. Your page for it is in the app, under Interviews. Shall I hang up, sir?"


def test_a_whole_interview(ready):
    """As a real one: its parts one after the other, a question about what you said, no advice in between, your own questions at the end, and then how it went."""
    an_interview(ready)
    go(ready, 60)
    assert ready.say("practise with me for my interview")["text"] == "I am calling you for it, sir."
    assert ready.got[-1]["tag"] == "practice-D1" and ready.got[-1]["call"]
    first = call(ready)
    assert first["text"].startswith(f"Hi sir, it's XENIO. {OPENS}") and first["long"]
    assert call(ready)["n"] == first["n"]  # picked up twice, on a weak line
    ready.coach["follow"] = "How many people use it?"
    text, _ = says(ready, "I am Sam and I built a voice assistant in Python that my friends use every single day")
    assert text == "That is clear to me. How many people use it?"  # and not what would have been better
    assert says(ready, "wait, let me think")[0] == "Take your time." and says(ready, "repeat the question")[0] == "How many people use it?"
    ready.coach["follow"] = "And who are they, these people?"
    text, _ = says(ready, "About ten of my friends use it every day")
    assert text == "That is clear to me. Let us go into something that you built. How does your voice assistant hear you?"  # one more question was enough here
    system, data = next(a for a in reversed(ready.asked) if a[0].startswith("You are the interviewer"))
    assert "follow: always empty" in system and "You asked: Tell me about yourself.\nThey said: I am Sam" in data  # it knows what you said before
    ready.coach["follow"] = ""
    assert says(ready, "From the microphone, all the time")[0] == "That is clear to me. Now to the work itself. How do you test an API?"
    assert says(ready, "I don't know")[0] == "Say what you tested. Try it like that. How do you test an API?"
    assert says(ready, "I don't know")[0] == "Okay. Some basics now. What is REST?"  # and then it goes on
    assert says(ready, "It is a way to name things")[0] == "That is clear to me. Now a problem. Think aloud, and tell me how you would go about it. Two numbers that make ten: how do you find them?"
    assert says(ready, "I keep the ones that I saw")[0] == "That is clear to me. Now something bigger, to design. Design a queue for a shop."
    assert says(ready, "One table and one worker")[0] == "That is clear to me. Now a little about how you work. A bug that was hard?"
    assert says(ready, "Once two threads ran at the same time")[0] == "That is clear to me. Then about us. Why Acme?"
    assert says(ready, "Because of the small shops")[0] == "That is clear to me. That is all from me. What would you like to ask me?"
    ready.coach = {"say": "Interns sit with the team, as far as I know.", "tip": "Good: it is about the work.", "score": 9}
    assert says(ready, "How do interns work with the team?")[0] == "Interns sit with the team, as far as I know. Is there anything else that you want to ask?"
    text, end = says(ready, "no, thank you")
    assert text == ("Okay. That was the interview. Now as your coach. That makes 7 out of 10. The best part was your own questions, and the weakest the work itself. That went well. Start with your own part. "
                    "Every answer is on the interview's page, with what would make it better. Shall I hang up, sir?")
    assert end["messages"][-1]["did"] == ["Practised for Acme: 7 of 10"] and "long" not in end["messages"][-1]
    [x] = full(ready)
    [r] = x["rounds"]
    assert r["score"] == 7 and r["better"] == ["Start with your own part"] and r["shape"] == "whole" and [(p["part"], p["score"]) for p in r["parts"]][:3] == [("you", 7), ("project", 7), ("role", 1)]
    assert len(r["answers"]) == 10 and r["answers"][1]["more"] and r["answers"][3] == {"q": "How do you test an API?", "a": "", "score": 1, "tip": "Say what you tested.", "part": "role"}
    assert r["answers"][1]["stronger"] == "I built it in Python, and [how many] friends use it." and "stronger" not in r["answers"][0]  # 900 people were never there
    assert says(ready, "yes")[1]["bye"] is True
    assert "Work on this from the last round: Start with your own part." in " ".join(p["do"] for p in x["plan"])
    assert "What is an index?" in [q["q"] for q in ready.talk._pick(ready.room.prep.one("D1"))]  # the next time it asks what it did not ask yet
    assert "7 of 10" in ready.room.prep.in_words()


@pytest.mark.parametrize("words, begins, first, coach", [
    ("practise the HR round with me", "the HR round", ["Tell me about yourself.", "Why Acme?"], False), ("do a technical interview practice with me", "", [], False), ("interview me, only the technical round", "the technical round", ["How does your voice assistant hear you?"], False),
    ("let's practise a short one and coach me", "a short round", ["Tell me about yourself."], True), ("mock interview, the proper one", "the whole interview", ["Tell me about yourself."], False)])
def test_you_choose_the_round(ready, words, begins, first, coach):
    an_interview(ready)
    go(ready, 60)
    ready.ask("POST", "/api/phone", {"id": "app-12345678", "off": True})
    if not begins:
        return
    said = ready.say(words)["text"]
    assert f"Acme now: {begins}" in said and ("I tell you after each answer" in said) is coach
    assert [q["q"] for q in ready.store.get("practice")["qs"]][:len(first)] == first
    if coach:
        assert ready.say("I am Sam")["text"].startswith("You named the result. Say your own part first. Let us go into")
        assert ready.say("only feedback at the end please")["text"].startswith("Okay, only at the end.")


def test_the_page_chooses_too_and_the_evening_call_takes_an_answer_with_a_round_in_it(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1", "shape": "hr", "coach": True})
    assert "the HR round, about ten minutes" in call(ready)["text"]
    says(ready, "stop")
    ready.at.at = MONDAY - DAY + 8 * HOUR
    go(ready, 600)
    assert call(ready)["ask"]["yes"] == "Practise"
    assert "the technical round" in says(ready, "yes, but only the technical part")[0]
    says(ready, "stop")


def test_no_question_for_them_is_a_mistake_too(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1", "shape": "hr"})
    call(ready)
    for _ in range(5):
        text, _ = says(ready, "I like to work with people")
    assert text.endswith("What would you like to ask me?")
    assert "That was the interview." in says(ready, "no")[0]
    assert full(ready)[0]["rounds"][0]["answers"][-1]["tip"] == "Always ask something. For example: How do interns work with the team?"


def test_a_long_answer_is_heard_and_kept_whole(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1"})
    call(ready)
    long = " ".join(f"then I did part {n} of it" for n in range(330)) + " and that was the end"
    says(ready, long)
    assert ready.store.get("practice")["answers"][0]["a"] == long and "that was the end" in ready.asked[-1][1]


def test_stop_silence_and_hanging_up(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1"})
    call(ready)
    quiet = ready.ask("POST", "/api/talk/quiet", {})
    assert quiet["messages"][-1]["text"] == "Take your time. Tell me about yourself."
    quiet = ready.ask("POST", "/api/talk/quiet", {})
    assert quiet["messages"][-1]["text"] == "Shall I hang up, sir?"
    assert says(ready, "no")[0] == "Okay. Tell me about yourself."
    says(ready, "I am Sam and I built things")
    assert says(ready, "okay, let's stop")[0].startswith("Okay, we stop here.") and full(ready)[0]["rounds"] == []  # one answer is no round
    ready.room.act("prep_call", {"id": "D1"})
    call(ready)
    says(ready, "I am Sam and I built things")
    says(ready, "I test it")
    go(ready, 700)  # you hung up in the middle
    assert full(ready)[0]["rounds"][0]["score"] == 7 and ready.store.get("practice") is None


def test_no_model_in_the_middle_goes_on(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1"})
    call(ready)
    ready.coach = NabhError("timeout", "slow")
    assert says(ready, "I am Sam")[0].startswith("Okay. Let us go into something that you built. ")


def test_what_you_say_starts_it_or_not(ready):
    assert "I see no interview ahead" in ready.say("mock interview please")["text"]
    an_interview(ready)
    go(ready, 60)
    for words in ("practise with me", "let's practice for Acme", "interview me", "can you prepare me for the interview"):
        assert ready.say(words)["text"] == "I am calling you for it, sir.", words
    for words in ("remind me to practise the guitar at 6 pm", "practice a dsa problem with me"):
        assert "I am calling you" not in ready.say(words, *([] if words.startswith("remind") else ["That is on your Mac."]))["text"], words
    ready.ask("POST", "/api/phone", {"id": "app-12345678", "off": True})
    assert ready.say("practise with me")["text"].startswith(OPENS)  # no app: here in the chat
    with pytest.raises(MailError):
        ready.room.act("prep_call", {"id": "D1"})


def test_a_missed_offer_is_asked_again_in_the_round_up(ready):
    an_interview(ready)
    go(ready, 60)
    ready.at.at = MONDAY - DAY + 8 * HOUR
    go(ready, 600)
    said = ready.ask("POST", "/api/talk/call", {"all": True, "about": [ready.got[-1]["n"]]})["messages"][-1]
    assert "Interview with Acme tomorrow at 11 AM. Shall we do a practice interview?" in said["text"] and said["ask"]["yes"] == "Practise"
    assert says(ready, "yes please")[0].startswith(OPENS)


def test_it_does_not_nod_the_same_way_each_time_and_never_puts_a_number_into_your_mouth(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1"})
    call(ready)
    ready.coach |= {"say": "Okay, I see.", "tip": "Clear. Say that it went from 800 ms to 200 ms. You said 40 users: begin with them."}
    nods = [says(ready, "It has 40 users now")[0].split(". ")[0] for _ in range(4)]
    assert len(set(nods)) == 4
    assert ready.store.get("practice")["answers"][0]["tip"] == "Clear. You said 40 users: begin with them."


# ---- afterwards ----

def test_afterwards_it_calls_and_your_words_stay(ready):
    ready.store._do("INSERT INTO prospects (id, campaign, company, person, address, state, step, facts, subject, answer, note, role, title) VALUES ('p1','c1','Acme','Priya','priya@acme.example','answered',1,'','Hello','','','Backend intern','')")
    an_interview(ready, prospect="p1")
    go(ready, 60)
    letter = ready.store.add({"kind": "reply", "to_address": "priya@acme.example", "subject": "Re: Hello", "body": "Hi Priya,\n\nThank you. I liked [what you talked about].\n\nSam", "why": "after your interview", "prospect": "p1", "about": "x"}, "x")
    ready.at.at = MONDAY + 2 * HOUR
    ready.tell("How was the interview with Acme?", "A thank-you is ready.", tag=letter["id"], call=True)
    assert ready.got[-1]["call"]
    said = call(ready)
    assert said["text"] == "Hi sir, it's XENIO. How did the interview with Acme go? Tell me what you talked about, and I put it into your thank-you."
    text, end = says(ready, "It went well, we talked about their new billing system", [("write_email", {"again": True, "text": "Hi Priya,\n\nThank you. I liked hearing about your new billing system.\n\nSam"})], "Changed.")
    assert "billing system" in text and text.endswith("Shall I send it?") and ready.room.gmail.sent == []
    assert ready.room.prep.one("D1")["felt"] == "It went well, we talked about their new billing system"
    an_interview(ready, start=ready.at.at + 5 * DAY, key="D9", who="Bolt")
    go(ready, 60)
    assert "their new billing system" in ready.asked[-1][1]  # the next sheet knows it


def test_the_mac_does_not_ring_for_practice(ready):
    an_interview(ready)
    go(ready, 60)
    ready.room.act("prep_call", {"id": "D1"})
    assert not any(n["tag"].startswith("practice-") for n in ready.ask("POST", "/api/mac", {"tz": "Asia/Kolkata"})["notes"])


def test_the_talk_knows_the_sheet(ready):
    an_interview(ready)
    go(ready, 60)
    seen = {}
    ready.say("what should I know about Acme before Monday?", lambda messages: seen.setdefault("s", messages[0]["content"]) and "They make tools for small shops.")
    assert re.search(r"Their next interview: Interview with Acme, Backend intern, Monday at 11 AM\..*tools for small shops.*Why Acme\?", seen["s"])


assert NOON  # the clock of all these tests
