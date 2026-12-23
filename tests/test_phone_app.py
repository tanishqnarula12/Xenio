"""XENIO's app on the phone, as the server and the Mac see it (app/cloud/phone.py): its address, calls, what is said when you pick up, widgets."""

import json
import re
import threading
import urllib.request
import uuid
from types import SimpleNamespace

import pytest

from app.cloud import service
from app.cloud.service import Refused, make_server
from app.ui import push
from tests.test_mail_cloud import NOON, iso
from tests.test_phone_access import subscription as a_phone
from tests.test_talk import me  # noqa: F401 - fixture

APP = "app-12345678"


@pytest.fixture
def phone(me):  # noqa: F811
    """The app is known; what goes to it is opened as the phone would."""
    me.phone, me.got, me.post = a_phone(), [], []
    me.config["push_key"] = push.new_key()
    me._post = lambda url, body, headers: (me.got.append(me.phone.open(body)), me.post.append((url, headers)), 201)[-1]
    me.room._tell = me.watch.tell = me.tell
    me.ask("POST", "/api/phone", {"id": APP, "name": "Pixel 9", "subscription": me.phone.raw})
    return me


def test_the_app_says_where_it_is(phone):
    got = phone.ask("GET", "/api/phone", {})
    assert got["apps"] == [{"id": APP, "name": "Pixel 9"}] and not got["alone"] and len(push.unb64(got["key"])) == 65
    assert "endpoint" not in json.dumps(got)
    phone.ask("POST", "/api/phone", {"id": APP, "name": "Pixel 9", "subscription": phone.phone.raw})
    assert len(phone.config["apps"]) == 1  # the same phone again
    assert phone.ask("POST", "/api/phone", {"id": APP, "off": True})["apps"] == []
    for bad in ({}, {"id": "x"}, {"id": APP, "subscription": {"endpoint": "https://evil.example/x", "keys": {}}}):
        with pytest.raises(Refused):
            phone.ask("POST", "/api/phone", bad)
    assert phone.config["apps"] == []


def test_a_note_reaches_the_app_at_once_and_the_browser_only_until_it_is_replaced(phone):
    browser = a_phone()
    phone.config["phones"] = [push.clean_subscription({**browser.raw, "endpoint": "https://fcm.googleapis.com/fcm/send/browser"})]
    phone._post = lambda url, body, headers: (phone.post.append((url, headers)), 201)[-1]
    phone.tell("Acme", "Thanks", tag="mail-m1")
    assert [h["Urgency"] for _, h in phone.post] == ["high", "normal"]
    phone.ask("POST", "/api/phone", {"id": APP, "alone": True})
    phone.post.clear()
    phone.tell("Acme", "Thanks", tag="mail-m1")
    assert len(phone.post) == 1
    phone.ask("POST", "/api/phone", {"id": APP, "off": True})  # the app is gone: the browser gets them again
    phone.post.clear()
    phone.tell("Acme", "Thanks", tag="mail-m1")
    assert [u.endswith("browser") for u, _ in phone.post] == [True]


def test_an_address_that_is_gone_is_forgotten(phone):
    phone._post = lambda *a: 410
    phone.tell("Acme", "Thanks", tag="mail-m1")
    assert phone.config["apps"] == []


def calls(phone):
    return [n["call"] for n in phone.got]


def test_it_calls_only_for_what_cannot_wait(phone):
    phone.tell("Acme", "Thanks", urgent=False, tag="mail-m1")
    phone.tell("Your streak", "x", urgent=True, tag="streak")
    phone.tell("No mail", "x", urgent=True, tag="mail-trouble")
    phone.tell("Reminder", "Tea", urgent=True, tag="rem-C1")
    assert calls(phone) == [False] * 4
    for _ in range(6):
        phone.tell("Acme", "They need an answer by 2 pm.", urgent=True, tag="mail-m2")
        phone.at.at += 1300
    assert calls(phone)[4:] == [True] * 6  # as often as it is needed


def ring(phone, minutes, after=0):
    """The watch goes round for so many minutes. What came: (title, is it a call)."""
    before, end = len(phone.got), phone.at.at + minutes * 60
    while phone.at.at < end:
        phone.at.at += 5
        phone.watch.step()
    return [(n["title"], n["body"], n["call"]) for n in phone.got[before:]]


@pytest.mark.parametrize("mac", [False, True])
def test_it_calls_five_minutes_before_a_reminder(phone, mac):
    at = phone.at.at + 3600
    if mac:
        hello = {"tz": "Asia/Kolkata", "brief_at": "", "reminders": [{"id": "m1", "text": "Call your mother", "next_run": iso(at), "once": True, "schedule": ""}]}
        phone.ask("POST", "/api/mac", hello)
    else:
        phone.watch.keep("Call your mother", at)
        phone.watch.step()
    assert ring(phone, 54) == []
    if mac:
        phone.ask("POST", "/api/mac", hello)
    assert ring(phone, 4) == [("In 5 minutes", "Call your mother", True)]
    n = phone.got[-1]["n"]
    assert phone.got[-1]["say"] == "Sir, in 5 minutes: Call your mother."
    assert phone.ask("POST", "/api/talk/call", {"n": n})["messages"][-1]["text"] == "Hi sir, it's XENIO. In 5 minutes: Call your mother"
    if mac:
        assert "In 5 minutes" not in [x["title"] for x in phone.ask("POST", "/api/mac", hello)["notes"]]  # your Mac shows it once, when it is due
        assert ring(phone, 2.4) == []  # and tells the phone itself
    else:
        assert ring(phone, 3) == [("Reminder", "Call your mother", False)]


def test_one_that_was_just_set_rings_when_it_is_due(phone):
    phone.watch.keep("Tea", phone.at.at + 600)
    assert ring(phone, 9) == []
    assert ring(phone, 2) == [("Your reminder", "Tea", True), ("Reminder", "Tea", False)]


@pytest.mark.parametrize("schedule, rings", [("0 8 * * *", True), ("30 9 * * 1-5", True), ("0 8,20 * * *", True), ("0 * * * *", False), ("0 9-18 * * *", False), ("every 60m", False), ("every 24h", True)])
def test_what_comes_back_all_day_long_does_not_call(phone, schedule, rings):
    phone.watch.keep("Drink water", phone.at.at + 3600, schedule)
    phone.watch.step()
    assert (("In 5 minutes", "Drink water", True) in ring(phone, 59)) is rings


def test_it_calls_before_what_is_in_your_calendar_also_early_in_the_morning(phone):
    phone.at.at = NOON - 6 * 3600  # six o'clock: your quiet hours
    phone.watch.calendar.add("Flight to Delhi", iso(phone.at.at + 1200), iso(phone.at.at + 9000), location="Gate 4")
    phone.watch.look_again()
    assert ring(phone, 19) == [("Flight to Delhi in 12 min", "Gate 4", True)]
    assert phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]["text"] == "Hi sir, it's XENIO. Flight to Delhi in 12 minutes. Gate 4"


def on_the_phone(phone, words, *plan):
    phone.model.plan = [words, *plan]
    turn = phone.talk.say(sound=b"x" * 3000, kind="audio/mp4", spoken=True, call=True, key=uuid.uuid4().hex)
    return list(phone.talk.follow(turn))[-1]


def test_a_mail_is_answered_on_the_phone(phone):
    phone.room.gmail.put("g1", "Priya <hr@acme.example>", "Internship", "When can you start?")
    end = on_the_phone(phone, "tell Acme I can start on Monday", [("find_mail", {"query": "acme"})], lambda seen: [("write_email", {"answer_to": re.search(r"\bm\d+", seen[-1]["content"])[0], "text": "Hi Priya,\n\nI can start on Monday.\n\nSam"})], "It is written.")
    last = end["messages"][-1]
    assert last["text"] == "Here is what I would write to hr: “Hi Priya, I can start on Monday. Sam” Shall I send it?" and last["ask"]["yes"] == "Send it"
    assert phone.room.gmail.sent == []
    assert on_the_phone(phone, "yes, send it")["messages"][-1]["text"] == "Sent. Nothing else waits for your yes. Shall I hang up, sir?" and len(phone.room.gmail.sent) == 1


def test_an_answer_that_waits_is_taken_up_on_the_phone(phone):
    phone.room.compose({"to": "hr@acme.example", "subject": "Re: Intern", "body": "Yes, May is fine.\nSam"})
    phone.room.compose({"to": "jobs@bolt.example", "subject": "Re: Hello", "body": "Thank you.\nSam"})
    end = on_the_phone(phone, "send the answer to Bolt", [("open_draft", {"who": "bolt"})], "You thank them. Shall I send it?")
    assert end["messages"][-1]["ask"]["text"] == "Send it to jobs@bolt.example?" and phone.room.gmail.sent == []
    assert on_the_phone(phone, "no")["messages"][-1]["text"].startswith("Okay, I do not send it") and phone.room.gmail.sent == []


def an_answer(phone, mail, who, text):
    """A mail came, and XENIO wrote the answer."""
    phone.store._do("INSERT INTO mail (id, thread, sender, address, subject, at, importance, summary, deadline, did, remind, todo, seen, prospect) VALUES (?,?,?,?,'Hi',?,'important',?,'','drafted','','',0,'')",
                    mail, f"t{mail}", f"{who} <hr@{who.lower()}.example>", f"hr@{who.lower()}.example", phone.at.at, f"{who} asks when you can start.")
    return phone.store.add({"kind": "reply", "to_address": f"hr@{who.lower()}.example", "subject": "Re: Hi", "body": text, "thread": f"t{mail}", "mail": mail, "origin": "xenio", "why": ""}, "written")["id"]


def test_you_settle_one_after_the_other_on_the_phone(phone):
    first, second = an_answer(phone, "a1", "Acme", "From May.\nSam"), an_answer(phone, "b1", "Bolt", "From June.\nSam")
    phone.tell("Acme: your yes?", "Acme asks when you can start. An answer is ready.", urgent=True, tag=first)
    phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})
    last = on_the_phone(phone, "yes")["messages"][-1]
    assert last["text"] == "Sent. Next, Bolt. Bolt asks when you can start. Here is what I would write to hr: “From June. Sam” Shall I send it?" and last["letter"] == second
    assert [m["To"] for m, *_ in phone.room.gmail.sent] == ["hr@acme.example"]
    last = phone.ask("POST", "/api/talk/answer", {"id": last["ask"]["id"], "yes": True, "call": True})["messages"][-1]  # your touch instead of your word
    assert last["text"].startswith("Sent. Nothing else waits") and last["ask"] is None and len(phone.room.gmail.sent) == 2


def test_a_no_on_the_phone_is_kept_and_not_asked_twice(phone):
    first, _ = an_answer(phone, "a1", "Acme", "From May.\nSam"), an_answer(phone, "b1", "Bolt", "From June.\nSam")
    phone.tell("Acme: your yes?", "x", urgent=True, tag=first)
    phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})
    assert "Next, Bolt." in on_the_phone(phone, "no")["messages"][-1]["text"]
    assert on_the_phone(phone, "no")["messages"][-1]["text"].endswith("Nothing else waits for your yes. Shall I hang up, sir?") and phone.room.gmail.sent == []


def test_your_yes_right_on_the_note(phone):
    lid = an_answer(phone, "a1", "Acme", "From May.\nSam")
    phone.tell("Acme: your yes?", "Acme asks when you can start. An answer is ready.", tag=lid)
    note = phone.got[-1]
    assert note["draft"] == "From May.\nSam" and [(a["label"], a["op"], a["id"]) for a in note["acts"]] == [("Send it", "send", lid), ("Change it", "rewrite", lid)] and note["acts"][1]["ask"]
    phone.ask("POST", "/api/mail", {"op": note["acts"][0]["op"], "id": lid, "how": ""})
    assert len(phone.room.gmail.sent) == 1
    with pytest.raises(Refused):
        phone.ask("POST", "/api/mail", {"op": "send", "id": lid})  # touched twice: sent once
    assert len(phone.room.gmail.sent) == 1
    phone.tell("Acme", "Thanks", tag="mail-a1")
    assert "acts" not in phone.got[-1] and "draft" not in phone.got[-1]


def test_a_long_letter_still_fits_into_a_note(phone):
    for text in ("Dear Priya, thank you. " * 200, "नमस्ते प्रिया जी, धन्यवाद। " * 200):
        lid = an_answer(phone, f"m{len(text)}", "Acme", text)
        phone.tell("Acme: your yes?", "प्रिया " * 60, tag=lid)
        assert phone.got[-1]["tag"] == lid
    assert len(phone.got) == 2


def test_a_date_that_waits_for_you_is_settled_on_the_note_and_on_the_phone(phone):
    def ask(name):
        phone.store._do("INSERT INTO dates (id, thread, prospect, who, person, role, address, what, about, start, minutes, whole, place, state, event, link, own, why, tries, thanked, made, changed) "
                         "VALUES (?,?,'','Acme','Priya','','hr@acme.example','Interview','',?,30,0,'','ask','','',0,'',0,0,0,0)", name, f"t{name}", phone.at.at + 86400)
    ask("D1")
    phone.tell("Acme", "They propose tomorrow.", tag="date-tD1")
    acts = phone.got[-1]["acts"]
    assert [a["op"] for a in acts] == ["date_in", "date_out"]
    phone.ask("POST", "/api/mail", {"op": "date_in", "id": acts[0]["id"], "how": ""})
    assert phone.store.one("dates", "D1")["state"] == "fixed"
    ask("D2")
    assert on_the_phone(phone, "yes put the interview in", [("settle_date", {"yes": True})], "It is in.")["messages"][-1]["did"] == ["In your calendar: Interview with Acme"]


def test_a_call_about_nothing_never_reads_out_your_chat(phone):
    phone.say("which game is good?", "Minecraft.")
    assert phone.ask("POST", "/api/talk/call", {"n": 0})["messages"] == []


def test_a_goodbye_ends_the_call(phone):
    for words in ("bye", "yes, hang up", "you can hang up now", "okay you can cut the call", "okay thanks, bye", "That's all, thank you", "nothing else"):
        end = on_the_phone(phone, words)
        assert end["bye"] is True and end["messages"][-1]["text"] == "Okay. Talk to you soon, sir."
    assert "bye" not in on_the_phone(phone, "write goodbye to Acme", "Whom?")


def test_when_it_is_settled_xenio_asks_whether_it_may_hang_up_and_does(phone):
    ask = lambda end: end["messages"][-1]["text"]  # noqa: E731
    phone.tell("In 5 minutes", "Call your mother", urgent=True, tag="ring-soon-C1")
    phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})
    end = on_the_phone(phone, "okay, thanks")  # no model for this
    assert ask(end) == "Alright. Shall I hang up, sir?" and "bye" not in end and end["messages"][-1]["ask"] is None
    assert ask(on_the_phone(phone, "no")) == "Okay, I am listening."
    end = on_the_phone(phone, "remind me at 6 pm to buy milk")
    assert ask(end).endswith("Shall I hang up, sir?") and end["messages"][-1]["did"] and "bye" not in end
    end = on_the_phone(phone, "yes")
    assert end["bye"] is True and ask(end) == "Okay. Talk to you soon, sir."
    assert not ask(on_the_phone(phone, "how tall is Everest?", "8,849 metres.")).endswith("?")  # only told: you may want to know more
    on_the_phone(phone, "hm", "Do you want anything else?")
    assert on_the_phone(phone, "no thanks")["bye"] is True
    on_the_phone(phone, "hm", "Do you want a table?")
    assert "bye" not in on_the_phone(phone, "okay", "Which day?")  # that "okay" was a yes to something: it is not taken for the end
    assert phone.say("okay thanks", "You are welcome.")["text"] == "You are welcome."  # nobody hangs up a chat


def test_when_you_say_nothing_it_asks_and_then_hangs_up(phone):
    phone.room.compose({"to": "hr@acme.example", "subject": "Re: Intern", "body": "Yes, in May.\nSam"})
    phone.tell("Acme: your yes?", "They ask when.", urgent=True, tag=phone.store.letters(("waiting",))[0]["id"])
    phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})
    first = phone.ask("POST", "/api/talk/quiet", {})
    assert first["messages"][-1]["text"] == "It waits for you in your mail. Shall I hang up, sir?" and "bye" not in first
    last = phone.ask("POST", "/api/talk/quiet", {})
    assert last["bye"] is True and last["messages"][-1]["text"] == "Okay. Talk to you soon, sir."
    assert phone.room.gmail.sent == [] and len(phone.store.letters(("waiting",))) == 1  # silence sends nothing
    phone.ask("POST", "/api/talk/quiet", {})
    assert on_the_phone(phone, "yes")["bye"] is True and phone.room.gmail.sent == []  # and that yes was for hanging up


def test_not_twice_in_a_row_and_never_at_night(phone):
    phone.tell("Acme", "Now", urgent=True, tag="mail-m2")
    phone.tell("Bolt", "Now", urgent=True, tag="mail-m3")
    phone.at.at = NOON + 12 * 3600  # midnight
    phone.tell("Acme", "Now", urgent=True, tag="mail-m2")
    assert calls(phone) == [True, False, False]


def a_company(phone, company="Acme", stance="yes", body="Thank you! Does [a time] suit you?\nSam", state="waiting", text=""):
    """A company that you wrote to answered, and XENIO tells you of it as the mailroom does."""
    low = company.lower()
    phone.store._do("INSERT INTO prospects (id, campaign, company, address, state, stance) VALUES (?,'C1',?,?,'answered',?)", f"P{low}", company, f"hr@{low}.example", stance)
    phone.store._do("INSERT INTO mail (id, thread, sender, address, subject, at, importance, summary, deadline, did, remind, todo, seen, prospect) VALUES (?,?,?,?,'Hi',?,'important','They want to talk.','','asks','','',0,?)",
                    low, f"t{low}", company, f"hr@{low}.example", phone.at.at, f"P{low}")
    lid = phone.store.add({"kind": "reply", "to_address": f"hr@{low}.example", "subject": "Re: Hi", "body": body, "thread": f"t{low}", "mail": low, "prospect": f"P{low}", "origin": "auto" if state == "holding" else "xenio", "why": "",
                           **({"state": state, "send_at": phone.at.at + 600} if state == "holding" else {})}, "written")["id"]
    phone.room.tell(f"{company} answered", f"They want to talk. {text or 'My answer waits for your yes: only you know this: a time.'}", tag=lid, call=stance in ("yes", "question"))
    return lid


def picked_up(phone):
    return phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]


def test_it_calls_when_a_company_is_interested_and_asks_for_what_only_you_know(phone):
    lid = a_company(phone)
    assert calls(phone) == [True]
    last = picked_up(phone)
    assert last["text"] == "Hi sir, it's XENIO. Good news: Acme is interested. They want to talk. My answer is written, and I only need one thing from you: a time. What should I write?"
    assert last["ask"] is None and last["letter"] == lid
    seen = []
    def write(messages):
        seen.extend(messages)
        return [("write_email", {"again": True, "text": "Thank you! Does Monday at 4 suit you?\n\nSam"})]
    last = on_the_phone(phone, "say Monday at four", write, "Changed.")["messages"][-1]
    assert any("Does [a time] suit you?" in str(m["content"]) for m in seen)
    assert "Monday at 4" in last["text"] and last["text"].endswith("Shall I send it?") and phone.room.gmail.sent == []
    assert on_the_phone(phone, "yes")["messages"][-1]["text"].startswith("Sent.") and len(phone.room.gmail.sent) == 1


@pytest.mark.parametrize("words, state, says", [("stop it", "waiting", "Stopped."), ("no", "waiting", "Stopped."), ("yes", "holding", "Good, it goes in 10 minutes."), ("send it now", "sent", "Sent.")])
def test_an_answer_that_goes_by_itself_can_be_stopped_on_the_phone(phone, words, state, says):
    lid = a_company(phone, stance="question", body="Yes, I study in Pune.\nSam", state="holding", text="I answer in 10 min unless you stop it: “Yes, I study in Pune. Sam”")
    assert calls(phone) == [True] and phone.store.letter(lid)["state"] == "holding"
    assert picked_up(phone)["text"] == "Hi sir, it's XENIO. Acme answered. They want to talk. I answer them in 10 minutes: “Yes, I study in Pune. Sam” Is that all right?"
    last = on_the_phone(phone, words)["messages"][-1]
    assert last["text"].startswith(says) and last["text"].endswith("Shall I hang up, sir?") and phone.store.letter(lid)["state"] == state


def test_you_change_an_answer_that_goes_by_itself_and_it_waits_for_your_yes(phone):
    lid = a_company(phone, body="Yes, I study in Pune.\nSam", state="holding")
    picked_up(phone)
    last = on_the_phone(phone, "no wait, say Jaipur", [("write_email", {"again": True, "text": "Yes, I study in Jaipur.\n\nSam"})], "Changed.")["messages"][-1]
    assert "I study in Jaipur" in last["text"] and last["text"].endswith("Shall I send it?") and phone.store.letter(lid)["state"] == "waiting"


def test_a_tool_that_comes_as_words_is_never_read_to_you(phone):
    phone.model.plan = ["One moment. <｜DSML｜ calls>\n<｜DSML｜ invoke name=\"find_mail\">"]
    lines = list(phone.talk.follow(phone.talk.say("how are you")))
    assert lines[-1]["messages"][-1]["text"] == "One moment." and not any("DSML" in str(x) for x in lines)
    assert phone.say("and now", "<｜DSML｜ calls>", "Fine, sir.")["text"] == "Fine, sir."


def test_saying_nothing_does_not_change_an_answer_that_goes_by_itself(phone):
    lid = a_company(phone, body="Yes.\nSam", state="holding")
    picked_up(phone)
    phone.ask("POST", "/api/talk/quiet", {})
    phone.ask("POST", "/api/talk/quiet", {})
    assert phone.store.letter(lid)["state"] == "holding" and phone.room.gmail.sent == []


def test_a_no_does_not_call(phone):
    a_company(phone, stance="no")
    assert calls(phone) == [False]


def test_interest_that_comes_at_night_is_a_call_in_the_morning(phone):
    phone.at.at = NOON + 12 * 3600  # midnight
    a_company(phone)
    a_company(phone, "Bolt", "question")
    phone.room.tell("Somebody", "Something", tag="mail-x1")
    phone.room._good_morning()
    assert phone.got == []
    phone.at.at = NOON + 20 * 3600  # 8 in the morning
    phone.room._good_morning()
    phone.room._good_morning()
    assert calls(phone) == [True] and phone.got[0]["title"] == "Acme answered"
    assert phone.got[0]["body"].endswith("Bolt answered too. 1 more thing came in while you were away.")
    assert picked_up(phone)["text"].startswith("Hi sir, it's XENIO. Good news: Acme is interested. They want to talk. Bolt answered too. 1 more thing came in while you were away. My answer is written")


def test_without_the_app_nothing_rings(phone):
    phone.ask("POST", "/api/phone", {"id": APP, "off": True})
    assert not phone.phones.rings(True, "mail-m1") and not phone.phones.rings(True, "ring-C1")


def test_call_me_at_five(phone):
    said = phone.say("call me at 5 pm to wake me up", [("remind", {"text": "wake up", "when": "at 5 pm", "call": True})], "Okay, I call you at 5.")
    assert said["did"][0].startswith("A call ") and phone.watch.reminders()[0]["call"]
    back = phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata"})
    assert back["own"] == []  # the Mac cannot call: it stays here
    phone.watch.step()
    phone.at.at = NOON + 5 * 3600 + 5
    phone.watch._ring()
    assert phone.got[-1]["call"] is True and phone.got[-1]["page"] == "reminders"
    n = phone.got[-1]["n"]
    last = phone.ask("POST", "/api/talk/call", {"n": n})["messages"][-1]
    assert last["text"] == "Hi sir, it's XENIO. You asked me to call: wake up" and last["ask"] is None
    assert len(phone.ask("POST", "/api/talk/call", {"n": n})["messages"]) == len(phone.ask("GET", "/api/talk", {})["messages"])  # picked up twice: said once


def test_an_interview_is_a_call_with_the_mac_on_too_and_only_once(phone):
    at = phone.at.at + 600
    phone.store._do("INSERT INTO dates (id, thread, prospect, who, person, role, address, what, about, start, minutes, whole, place, state, event, link, own, why, tries, thanked, made, changed) "
                     "VALUES ('D1','t','','Acme','Priya','','hr@acme.example','Interview','',?,30,0,'meet.example','fixed','','',0,'',0,0,0,0)", at)
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata"})
    phone.watch.step()
    phone.watch.step()
    assert [(n["title"], n["call"], n["page"]) for n in phone.got] == [("Interview with Acme in 10 min", True, "today")]
    assert "Interview with Acme" in phone.ask("POST", "/api/talk/call", {"n": phone.got[0]["n"]})["messages"][-1]["text"]


@pytest.mark.parametrize("words, sent", [("yes", True), ("yes send it", True), ("send it please", True), ("bhej do", True), ("no", False), ("no, leave it", False)])
def test_picking_up_about_a_letter_and_saying_yes_sends_it(phone, words, sent):
    made = phone.room.compose({"to": "hr@acme.example", "subject": "Re: Intern", "body": "Yes, I can start in May.\nSam"})
    lid = phone.store.letters(("waiting",))[0]["id"]
    phone.tell("Acme: your yes?", "They ask when you can start. An answer is ready.", urgent=True, tag=lid)
    assert made is not None and phone.got[-1]["call"]
    last = phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]
    assert last["text"] == "Hi sir, it's XENIO. Acme wrote to you. They ask when you can start. I would answer: “Yes, I can start in May. Sam” Shall I send it?"
    assert last["letter"] == lid and set(last["ask"]) == {"id", "text", "yes"}
    answer = phone.say(words)
    assert len(phone.room.gmail.sent) == int(sent) and answer["text"].startswith("Sent" if sent else "Okay, I do not send it")


def test_send_it_means_nothing_when_nothing_was_asked(phone):
    phone.room.compose({"to": "hr@acme.example", "subject": "Hi", "body": "Hello.\nSam"})
    phone.say("send it", "Which one?")
    assert phone.room.gmail.sent == []


def test_what_the_widget_shows(phone):
    phone.watch.calendar.add("Data structures", iso(phone.at.at + 3600), iso(phone.at.at + 7200))
    phone.watch.look_again()
    phone.watch.keep("Tea", phone.at.at + 600)
    got = phone.ask("GET", "/api/glance", {})
    assert [x["title"] for x in got["next"]] == ["Tea", "Data structures"] and got["mac"] is False and got["n"] == len(got["needs"]) == 0
    assert len(json.dumps(got)) < 2500
    assert "out" not in got and "streak" not in got
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "dsa": {"streak": 12, "done": True, "goal": 2, "day": phone.watch.now().date().isoformat()}})
    mail = phone.room.state()
    phone.room.state = lambda: mail
    phone.room.outreach.state = lambda: [{"state": s, "numbers": {"all": 60, "skipped": 4, "needs": 6, "written": 20, "answered": 2}} for s in ("running", "paused", "draft")]
    got = phone.ask("GET", "/api/glance", {})
    assert got["streak"] == {"n": 12, "done": True} and got["out"] == {"all": 100, "sent": 40, "answered": 4}


def test_the_mac_tells_the_app_too(tmp_path):
    from app.ui.remote import Remote

    phone, got = a_phone(), []
    r = Remote.__new__(Remote)
    r.kept = SimpleNamespace(on=True, push_key=push.new_key(), devices=[{"id": "b", "push": push.clean_subscription(phone.raw)}], save=lambda: None)
    r.tailnet, r._lock, r._post, r._changed = SimpleNamespace(host="mac.tail.ts.net"), threading.RLock(), lambda url, body, headers: (got.append((phone.open(body), headers["Urgency"])), 201)[-1], lambda: None
    app = {**push.clean_subscription(phone.raw), "id": APP}
    r.apps = dict
    assert r.notify("Hi", "you", wait=True) and "mac" not in got[-1][0] and len(got) == 1
    r.apps = lambda: {"apps": [app], "alone": True}
    assert r.notify("Hi", "you", page="inbox", wait=True)
    assert len(got) == 2 and got[-1][0]["mac"] == "https://mac.tail.ts.net/" and got[-1][1] == "high"
    r.apps = lambda: {"apps": [app], "alone": False}
    r.notify("Hi", "you", wait=True)
    assert len(got) == 4
    r.notify("Answer", "you", only="b", wait=True)
    assert len(got) == 5


def test_the_server_hands_the_app_out(phone, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "APP", tmp_path / "xenio.apk")
    assert phone.ask("GET", "/api/state", {})["app"] is False
    (tmp_path / "xenio.apk").write_bytes(b"PK app")
    (tmp_path / "cloud.html").write_text("page")
    assert phone.ask("GET", "/api/state", {})["app"] is True
    door = make_server(phone, tmp_path, 0)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    try:
        host = phone.config["host"]
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{door.server_address[1]}/xenio.apk", headers={"Host": host, "Tailscale-User-Login": phone.config["owner"]}), timeout=5) as r:
            assert r.read() == b"PK app" and r.headers["Content-Type"] == "application/vnd.android.package-archive"
    finally:
        door.shutdown()
        door.server_close()
