"""What matters in your mail (app/mail/digest.py): one ranked list, numbers that are true, and the same words for the morning brief, the evening note, the pages and your questions."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.integrations.base import IntegrationError
from app.mail import digest, say
from app.mail.office import known
from tests.test_diary import FIXED, IST, YES, Desk
from tests.test_outreach import DAY


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    yield d
    d.store.close()


def told(d):
    return d.room.state()["digest"]


def ask(d, text):
    return say.reply(text, lambda: known(d.store, d.room, False))


def mail(d, mid, sender="HDFC Bank <alerts@hdfc.example>", summary="A new device signed in.", importance="important", subject="Notice", **verdict):
    d.model.verdict = {"summary": summary, "importance": importance, "needs_reply": False, "reply": "", **verdict}
    d.gmail.put(mid, sender, subject, "Dear Sam")
    d.gmail.box[mid]["at"] = d.clock.at
    d.go(61)


TWO = "Acme, priya@acme.example, Priya, Backend intern\nBolt, bo@bolt.example, Bo, Backend intern"


def test_a_quiet_day_says_so(desk):
    d = told(desk)
    assert d["needs"] == [] and d["say"] == "Nothing in your mail needs you." and d["today"]["sent"] == 0 and ask(desk, "any important mails?") == d["say"]
    desk.room.act("settings", {"on": False})
    assert told(desk)["say"] == "" and known(desk.store, desk.room, False).digest == {}


def test_a_full_day_in_the_right_order(desk):
    cid = desk.begin(TWO + "\nCedar, , , \nNowhere Ltd, , , ")
    desk.go(5 * 3600, 300)
    assert told(desk)["today"] == {"sent": 3, "first": 3, "follow": 0, "alone": 0, "yours": 0, "answered": 0, "interested": 0, "read": 0, "important": 0}
    desk.answers("What is your expected stipend?", "It depends on [your expected stipend].\n\nSam", kind="question", stance="question", summary="They ask what stipend you expect.")
    desk.answers("Please pick a time here: https://cal.example/bo", "Thank you, I picked one.\n\nSam", "b1", "Bo <bo@bolt.example>", "Bolt", kind="received", todo="Pick a time on their page.", due="2026-12-24", summary="They sent a page with free times.")
    mail(desk, "m1")
    mail(desk, "m2", "College <exam@college.example>", "The exam fee is due.", due="2026-12-24")
    mail(desk, "m3", "Shop <hi@shop.example>", "A sale.", "low")
    d = told(desk)
    assert [(x["kind"], x["title"]) for x in d["needs"]] == [("todo", "Pick a time on their page"), ("letter", "Acme has a question"), ("due", "Due tomorrow: College"), ("missing", "1 company without an address I could find")]
    todo, letter, due, missing = d["needs"]
    assert todo["text"] == "For Bolt, due tomorrow. My answer is ready for when you have done that." and todo["do"] == "seen" and todo["letter"] in {x["id"] for x in desk.room.state()["waiting"]}
    assert letter["do"] == "letter" and "They ask what stipend you expect. My answer waits for your yes: only you know this: your expected stipend." in letter["text"]
    assert missing["do"] == "campaign" and missing["id"] == cid and [m["sender"] for m in d["matters"]] == ["HDFC Bank"]
    assert d["say"].startswith("Four things need you. For Bolt: pick a time on their page, due tomorrow. Acme has a question, and my answer waits for your yes. Due tomorrow, from College: The exam fee is due. And 1 more. "
                               "Also important: HDFC Bank: A new device signed in. Today: I wrote to 3 companies.")
    assert (d["today"]["answered"], d["today"]["interested"], d["today"]["read"], d["today"]["important"]) == (2, 2, 5, 4)
    desk.room.act("seen", {"id": todo["id"]})
    desk.room.act("seen", {"id": "m2"})
    assert [x["title"] for x in told(desk)["needs"]] == ["Bolt is interested", "Acme has a question", "1 company without an address I could find"]  # what you did is done: its answer waits like any other


def test_an_interview_is_on_the_list_the_day_before_and_known_when_asked(desk):
    cid = desk.begin()
    desk.answers("Can we talk on Monday at 11?")
    desk.model.dates = [{**FIXED, "place": "https://meet.google.com/abc-defg-hij"}]
    desk.go(700)
    state = desk.room.state()
    c, d = state["campaigns"][0], state["digest"]
    assert c["numbers"]["talks"] == 1 and c["outlook"].endswith("Interview with Acme Monday at 11 AM.") and d["needs"] == [] and [x["when"] for x in d["coming"]] == ["Monday at 11 AM"]
    assert "I wrote to 1 company and answered 1 by myself. Acme is interested. Agreed: interview with Acme Monday at 11 AM." in d["say"]
    person = desk.room.act("campaign", {"id": cid})["campaign"]["people"][0]
    assert person["date"]["when"] == "Monday at 11 AM" and person["date"]["kept"] and not person["date"]["over"]
    assert ask(desk, "when is my interview?") == ask(desk, "do I have any interviews this week") == "Interview with Acme Monday at 11 AM, for the Backend intern role."
    assert ask(desk, "what about Acme?").endswith("They answered today: They want to talk. I answered today by myself. The interview is on Monday at 11 AM, in your calendar.")
    desk.to(27, 10)
    (item,) = told(desk)["needs"]
    assert item["kind"] == "date" and item["title"] == "Interview with Acme, tomorrow at 11 AM" and "Interview with Acme, tomorrow at 11 AM." in told(desk)["say"]
    desk.to(29, 18)
    assert told(desk)["coming"] == [] and desk.room.act("campaign", {"id": cid})["campaign"]["people"][0]["date"]["over"] and "The interview was yesterday." in ask(desk, "what about Acme?")
    assert desk.room.state()["campaigns"][0]["numbers"]["talks"] == 1


def test_what_goes_wrong_comes_before_everything(desk):
    cid = desk.begin(TWO)
    desk.calendar.add("Lab", "2026-12-28T10:30+05:30", "2026-12-28T12:00+05:30")
    desk.model.dates = [FIXED]
    desk.answers("Your interview is on Monday, 28 December at 11:00.", "Thank you!\n\nSam", kind="received", summary="The interview is on Monday at 11.")
    desk.go(61)
    desk.room.outreach._pause(desk.store.one("campaigns", cid), "3 of the last 9 letters came back")
    desk.room.diary._keep("t-x", {"company": "Priya"}, {**FIXED, "what": "Call"}, datetime(2026, 12, 26, 15, 0, tzinfo=IST), False, False)
    paused, clash, letter, asked = needs = told(desk)["needs"]
    assert [x["rank"] for x in needs] == [1, 1, 2, 4] and [x["kind"] for x in needs] == ["paused", "clash", "letter", "ask"]
    assert clash["title"] == "Interview with Acme, Monday at 11 AM" and clash["text"] == "You have something else at that time." and "not free at the time that they set" in letter["text"]
    assert asked["title"] == "Call with Priya, Saturday at 3 PM" and asked["do"] == "date_in"
    desk.gmail.allowed = False
    assert told(desk)["needs"][0]["kind"] == "allow"
    desk.gmail.fail = IntegrationError("Google rejected the sign-in. Run it again.")
    desk.go(200)
    first = told(desk)["needs"][0]
    assert first["kind"] == "google" and "sign in again" in first["title"]
    desk.gmail.fail = IntegrationError("Could not reach Google (timed out)")
    desk.go(200)
    assert all(x["kind"] != "google" for x in told(desk)["needs"])  # a weak line passes by itself


def test_numbers_of_today_and_yesterday_when_asked(desk):
    desk.begin(TWO)
    desk.go(3 * 3600)
    desk.answers("Can we talk on Monday at 11?")
    desk.go(700)
    assert ask(desk, "how many mails did you send today?") == "Today I sent 3 letters: 2 first letters and 1 answer by myself. 1 company answered, 1 of them with interest."
    desk.to(24, 9)
    assert ask(desk, "how many emails went out yesterday") == "Yesterday I sent 3 letters: 2 first letters and 1 answer by myself. 1 company answered, 1 of them with interest."
    assert ask(desk, "how many mails have you sent today").startswith("No letter has gone out today.") and ask(desk, "how many companies have you written to so far?") == "In all I have written to 2 companies, and 1 answered."
    assert told(desk)["say"].startswith("Nothing in your mail needs you. Since yesterday: I wrote to 2 companies and answered 1 by myself.")


def test_what_goes_out_today_is_counted_honestly(desk):
    names = [f"Firm{i}" for i in range(14)]
    for n in names:
        desk.web.company(f"{n.lower()}.example", n, f"hr@{n.lower()}.example")
        desk.model.sites[n] = f"{n.lower()}.example"
    desk.begin("\n".join(f"{n}, hr@{n.lower()}.example, , Backend intern" for n in names))
    assert told(desk)["today"]["sent"] == 1 and told(desk)["next"] == "9 letters go out today."  # ten on the first day, one of them has gone
    desk.to(23, 17, 0)
    assert told(desk)["today"]["sent"] == 10 and told(desk)["next"] == ""
    desk.to(24, 8)
    assert told(desk)["next"] == "4 letters go out today."
    desk.to(27, 9)
    assert told(desk)["next"] == ""  # Sunday


@pytest.mark.parametrize("text", ["how many people went to the moon", "how many emails did I send on whatsapp", "what is the interview process at Google", "start a mock interview", "give me interview questions on trees", "how much did India score",
                                  "when is my next meeting", "is this email important or spam in general"])
def test_questions_about_something_else_are_left_alone(desk, text):
    desk.begin()
    assert ask(desk, text) == ""


def test_the_same_list_on_the_other_side(desk):
    """The post is on XENIO Cloud: the Mac's chat answers from what the server last said."""
    desk.begin()
    desk.answers("What is the stipend you expect?", "[your number]\n\nSam", kind="question", stance="question")
    state = desk.room.state()
    desk.store.put("campaigns_there", state["campaigns"])
    desk.store.put("digest_there", state["digest"])
    there = known(desk.store, desk.room, True)
    assert there.digest["needs"][0]["title"] == "Acme has a question" and say.reply("any urgent mails?", lambda: there).startswith("One thing needs you. Acme has a question")


def test_a_letter_that_did_not_go_and_one_you_asked_for(desk):
    desk.room.act("write", {"to": "prof@college.example", "subject": "Leave on Friday", "body": "Dear Professor, may I take leave on Friday?"})
    (own,) = told(desk)["needs"]
    assert (own["kind"], own["title"], own["text"]) == ("letter", "Your letter to prof@college.example", "“Leave on Friday” is written and waits for your yes.")
    desk.gmail.fail = IntegrationError("Google request failed (HTTP 400: bad)")
    with pytest.raises(Exception, match="HTTP 400"):
        desk.room.act("send", {"id": own["id"]})
    desk.gmail.fail = None
    (failed,) = told(desk)["needs"]
    assert failed["kind"] == "failed" and failed["title"] == "The letter to prof@college.example did not go" and "HTTP 400" in failed["text"]


def test_sending_the_answer_closes_what_you_had_to_do(desk):
    desk.begin()
    letter = desk.answers("Please fill in https://form.example and tell me.", "Done, thank you.\n\nSam", kind="received", todo="Fill in their form.")
    assert [x["kind"] for x in told(desk)["needs"]] == ["todo"]
    desk.room.act("send", {"id": letter["id"]})
    assert told(desk)["needs"] == []


def test_one_note_when_somebody_interested_waits_for_hours(desk):
    desk.begin(TWO)
    desk.go(3 * 3600)
    desk.answers("What stipend do you expect?", "[your number]\n\nSam", kind="question", stance="question")
    desk.answers("What is your expected salary?", "[your number]\n\nSam", "b1", "Bo <bo@bolt.example>", "Bolt", kind="question", stance="yes")
    desk.told.clear()
    desk.to(23, 23, 30)
    assert [t for t, _ in desk.told] == ["Your outreach today"]
    desk.told.clear()
    desk.to(24, 12)
    assert desk.told == [("Bolt and Acme still wait for your yes", "The answers are written: read them and tap Send.")]
    desk.told.clear()
    desk.go(2 * DAY, 1800)
    assert [t for t, _ in desk.told] == ["Your outreach today", "Your outreach today"]  # said again once each evening, not every few hours


def test_the_evening_note_names_an_interview_once(desk):
    desk.begin()
    desk.go(3 * 3600)
    desk.model.dates = [FIXED]
    desk.answers("Shall we talk on Monday, 28 December at 11:00?")
    desk.told.clear()
    desk.to(23, 23, 30)
    (note,) = [m for t, m in desk.told if t == "Your outreach today"]
    assert "Agreed: interview with Acme" in note and note.lower().count("interview with acme") == 1
    desk.told.clear()
    desk.to(24, 23, 30)
    assert not any("Agreed" in m for _, m in desk.told)  # that was yesterday


def test_words_for_days_and_counts():
    items = [{"said": f"Thing {n}."} for n in range(12)]
    assert digest.said(items[:1]) == "One thing needs you. Thing 0." and digest.said(items) == "12 things need you. Thing 0. Thing 1. Thing 2. And 9 more." and digest.said([]) == ""
    assert digest._next(3, 0) == "3 letters go out today." and digest._next(1, 2) == "3 letters go out today: 1 first one and 2 follow-ups." and digest._next(0, 1) == "1 follow-up goes out today."
