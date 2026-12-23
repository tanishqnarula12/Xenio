"""One call about everything (app/cloud/agenda.py): what you missed, what needs your word, the news; "call me back"; and when XENIO starts it by itself."""

import pytest

from tests.test_mail_cloud import NOON
from tests.test_phone_app import a_company, an_answer, on_the_phone, phone, ring  # noqa: F401 - fixture
from tests.test_talk import me  # noqa: F401 - fixture


def a_date(phone, name="D1", who="Bolt"):  # noqa: F811
    phone.store._do("INSERT INTO dates (id, thread, prospect, who, person, role, address, what, about, start, minutes, whole, place, state, event, link, own, why, tries, thanked, made, changed) "
                    "VALUES (?,?,'',?,'Priya','','hr@bolt.example','Interview','',?,30,0,'','ask','','',0,'',0,0,0,0)", name, f"t{name}", who, phone.at.at + 86400)


def a_todo(phone, mail="k1", who="Kite", what="Send your transcript"):  # noqa: F811
    phone.store._do("INSERT INTO mail (id, thread, sender, address, subject, at, importance, summary, deadline, did, remind, todo, due, seen, prospect) VALUES (?,?,?,?,'Hi',?,'important','x','','kept','',?,'',0,'')",
                    mail, f"t{mail}", who, "hr@kite.example", phone.at.at, what)


def back(phone, *missed, **more):  # noqa: F811
    return phone.ask("POST", "/api/talk/call", {"all": True, "about": list(missed), **more})["messages"][-1]


def says(phone, words, *plan):  # noqa: F811
    end = on_the_phone(phone, words, *plan)
    return end["messages"][-1]["text"], end


def test_everything_is_settled_in_one_call(phone):  # noqa: F811
    first = a_company(phone, body="Yes, in May.\nSam", text="My answer waits for your yes.")
    a_date(phone)
    a_todo(phone)
    phone.tell("Cobalt", "They thank you for your letter.", tag="mail-c1")
    phone.watch.keep("Call your mother", phone.at.at + 200)
    phone.at.at += 1
    phone.tell("In 5 minutes", "Water the plants", urgent=True, tag="ring-soon-C9")  # its time has passed
    last = back(phone, phone.got[-1]["n"])
    assert last["text"].startswith("Hi sir, it's XENIO. I have 5 things for you, and 3 of them need your word. You missed a reminder: Water the plants. Next, Acme is interested. They want to talk. ")
    assert last["text"].endswith("“Yes, in May. Sam” Shall I send it?") and last["ask"]["yes"] == "Send it" and phone.room.gmail.sent == []
    text, end = says(phone, "yes")
    assert text == "Sent. Next, for Kite: send your transcript. Is that done already?" and phone.store.letter(first)["state"] == "sent" and end["messages"][-1]["ask"]["yes"] == "Yes, done"
    text, end = says(phone, "yes I sent it yesterday")  # its own words for yes, without a model
    assert text.startswith("Good, I take it off the list. And the last one") is False and "Next, Interview with Bolt" in text and text.endswith("Shall I put it in your calendar?")
    assert phone.store.one("mail", "k1")["seen"] == 1
    text, end = says(phone, "yes, put it in")
    assert text == "Done, it is in your calendar. The news: Cobalt. They thank you for your letter. That was everything. Shall I hang up, sir?" and phone.store.one("dates", "D1")["state"] == "fixed"
    text, end = says(phone, "yes")
    assert end["bye"] is True
    assert back(phone)["text"].startswith("Hi sir, it's XENIO. There is one thing. Interview with Bolt")  # now only a fact; the news is not told twice


def test_nothing_and_one_thing(phone):  # noqa: F811
    assert back(phone)["text"] == "Hi sir, it's XENIO. Nothing waits for you right now. What can I do for you?"
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    assert back(phone)["text"] == "Hi sir, it's XENIO. There is one thing. Acme. Acme asks when you can start. Here is what I would write to hr: “From May. Sam” Shall I send it?"
    assert says(phone, "no")[0] == "Okay, I do not send it. It waits in your mail, and you can change it there. That was everything. Shall I hang up, sir?" and phone.room.gmail.sent == []


def test_a_question_in_between_does_not_lose_the_place(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    an_answer(phone, "b1", "Bolt", "From June.\nSam")
    back(phone)
    text, end = says(phone, "what do they make?", "They make bicycles, sir.")
    assert text == "They make bicycles, sir. So, shall I send it to Acme?" and end["messages"][-1]["ask"]["yes"] == "Send it"
    text, end = says(phone, "remind me at 6 pm to buy milk")
    assert text.endswith("So, shall I send it to Acme?") and end["messages"][-1]["did"]
    assert says(phone, "send it")[0].startswith("Sent. And the last one: Bolt.")
    assert says(phone, "next")[0] == "Okay. That was everything. Shall I hang up, sir?" and len(phone.room.gmail.sent) == 1


def test_a_gap_is_filled_and_it_goes_on(phone):  # noqa: F811
    a_company(phone)
    an_answer(phone, "b1", "Bolt", "From June.\nSam")
    assert back(phone)["text"].endswith("a time. What should I write?")
    text, _ = says(phone, "say Monday at four", [("write_email", {"again": True, "text": "Thank you! Does Monday at 4 suit you?\n\nSam"})], "Changed.")
    assert "Monday at 4" in text and text.endswith("Shall I send it?") and "Bolt" not in text
    assert says(phone, "yes")[0].startswith("Sent. And the last one: Bolt.")


def test_silence_settles_nothing_and_a_no_to_hanging_up_goes_on(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    a_date(phone)
    back(phone)
    assert phone.ask("POST", "/api/talk/quiet", {})["messages"][-1]["text"].endswith("Shall I hang up, sir?")
    assert says(phone, "no")[0] == "Okay. So, shall I send it to Acme?"
    phone.ask("POST", "/api/talk/quiet", {})
    assert phone.ask("POST", "/api/talk/quiet", {})["bye"] is True
    assert phone.room.gmail.sent == [] and phone.store.one("dates", "D1")["state"] == "ask" and phone.talk._round is None


def test_what_was_settled_elsewhere_meanwhile_is_left_out(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    second = an_answer(phone, "b1", "Bolt", "From June.\nSam")
    back(phone)
    phone.ask("POST", "/api/mail", {"op": "send", "id": second})
    assert "Bolt" not in says(phone, "no")[0]


def test_leave_it_out_and_not_yet(phone):  # noqa: F811
    a_todo(phone)
    a_date(phone)
    back(phone)
    assert says(phone, "not yet")[0].startswith("Okay, it stays on the list. And the last one: Interview with Bolt")
    assert says(phone, "leave it out")[0].startswith("Okay, I leave it out. That was everything.") and phone.store.one("dates", "D1")["state"] == "dropped" and phone.store.one("mail", "k1")["seen"] == 0


def test_a_touch_does_what_a_word_does(phone):  # noqa: F811
    a_date(phone)
    a_todo(phone)
    ask = back(phone)["ask"]
    last = phone.ask("POST", "/api/talk/answer", {"id": ask["id"], "yes": True, "call": True})["messages"][-1]
    assert last["ask"]["yes"] == "Put it in" and phone.store.one("mail", "k1")["seen"] == 1


@pytest.mark.parametrize("words, minutes, told", [("call me back later", 15, "in 15 minutes"), ("I'm busy right now", 15, "in 15 minutes"), ("not now, call me back in 30 minutes", 30, "in 30 minutes"), ("call me in 5 minutes", 5, "in 5 minutes"), ("sorry i am driving", 15, "in 15 minutes")])
def test_call_me_back(phone, words, minutes, told):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    back(phone)
    text, end = says(phone, words)
    assert text == f"Okay, I call you back {told}, sir." and end["bye"] is True
    assert ring(phone, minutes - 1) == []
    came = ring(phone, 2)
    assert [(t, c) for t, _, c in came] == [("I call you back", True)]
    assert phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]["text"].startswith("Hi sir, it's XENIO. There is one thing. Acme.")
    assert phone.room.gmail.sent == [] and ring(phone, 40) == []


def test_later_on_a_ringing_call_keeps_what_it_was_about(phone):  # noqa: F811
    phone.tell("In 5 minutes", "Water the plants", urgent=True, tag="ring-soon-C9")
    phone.ask("POST", "/api/talk/later", {"n": phone.got[-1]["n"], "minutes": 15})
    assert [c for *_, c in ring(phone, 16)] == [True]
    assert "You missed a reminder: Water the plants." in phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]["text"]


def test_a_call_that_reminds_you_can_still_be_about_something_else(phone):  # noqa: F811
    text, end = on_the_phone(phone, "call me at 5 pm to talk about the exam", [("remind", {"text": "the exam", "when": "at 5 pm", "call": True})], "Okay, I call you at five.")["messages"][-1]["text"], None
    assert text.startswith("Okay, I call you at five.") and phone.store.get("callback") is None


def test_you_ask_for_the_call_in_the_chat(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    a_date(phone)
    assert phone.say("call me and tell me what needs me")["text"] == "I am calling you, sir."
    note = phone.got[-1]
    assert note["call"] is True and note["title"] == "2 things for you" and note["tag"] == "roundup"
    assert phone.ask("POST", "/api/talk/call", {"n": note["n"]})["messages"][-1]["text"].startswith("Hi sir, it's XENIO. I have 2 things for you. First, ")
    assert says(phone, "what else needs me?")[0].startswith("Yes. So, ")
    phone.ask("POST", "/api/phone", {"id": "app-12345678", "off": True})
    assert "once XENIO's app is on your phone" in phone.say("call me")["text"]


def test_you_ask_for_everything_while_you_talk_anyway(phone):  # noqa: F811
    a_company(phone)
    text, end = says(phone, "what needs me?")
    assert text.startswith("There is one thing. Acme is interested.") and text.endswith("What should I write?")


def test_much_at_once_is_one_call_and_not_at_night(phone):  # noqa: F811
    def much(k):
        for who in ("Acme", "Bolt", "Cobalt"):
            phone.tell(f"{who}: your yes?", "x", tag=an_answer(phone, f"{who}{k}", who, "Hi.\nSam"))
    much(1)
    came = ring(phone, 2)
    assert [(t, c) for t, _, c in came] == [("3 things for you", True)] and came[0][1].count(",") >= 1
    much(2)
    assert ring(phone, 10) == []  # at most once an hour
    phone.at.at = NOON + 12 * 3600 + 30
    much(3)
    assert ring(phone, 3) == []
    assert all(n["tag"] != "roundup" for n in phone.ask("POST", "/api/mac", {})["notes"])


def test_two_notes_are_no_reason_to_call(phone):  # noqa: F811
    for who in ("Acme", "Bolt"):
        phone.tell(f"{who}: your yes?", "x", tag=an_answer(phone, who, who, "Hi.\nSam"))
    assert ring(phone, 3) == []


def test_picked_up_twice_on_a_weak_line_says_it_once(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    n = back(phone)["n"]
    assert back(phone)["n"] == n


def test_the_sound_that_is_made_ahead_is_what_is_said(phone):  # noqa: F811
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    phone.tell("Cobalt", "They thank you.", tag="mail-c1")
    before = phone.talk.preview([])
    assert before == phone.talk.preview([]) == back(phone)["text"]
    assert says(phone, "no")[0].count("Cobalt") == 1


def test_a_single_call_stays_a_single_call(phone):  # noqa: F811
    first = an_answer(phone, "a1", "Acme", "From May.\nSam")
    a_date(phone)
    back(phone)
    phone.tell("Acme: your yes?", "x", urgent=True, tag=first)
    phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})
    assert says(phone, "yes")[0] == "Sent. Nothing else waits for your yes. Shall I hang up, sir?"


def test_a_call_that_comes_late_is_still_heard_of(phone):  # noqa: F811
    phone.tell("In 5 minutes", "Water the plants", urgent=True, tag="ring-soon-C9")
    assert phone.post[-1][1]["TTL"] == "900" and phone.got[-1]["at"] == int(phone.at.at)  # an older app would ring for something that is over
    phone.ask("POST", "/api/phone", {"id": "app-12345678", "name": "Pixel 9", "late": True, "subscription": phone.phone.raw})
    phone.tell("In 5 minutes", "Water the plants", urgent=True, tag="ring-soon-C9")
    assert phone.post[-1][1]["TTL"] == "43200"  # the phone was off: it shows a missed call


def test_answers_that_wait_for_hours_are_one_call(phone):  # noqa: F811
    phone.tell("Acme and Bolt still wait for your yes", "The answers are written.", tag="mail-waits", call=True)
    an_answer(phone, "a1", "Acme", "From May.\nSam")
    an_answer(phone, "b1", "Bolt", "From June.\nSam")
    assert phone.got[-1]["call"] is True
    assert "I have 2 things for you. First, Acme." in phone.ask("POST", "/api/talk/call", {"n": phone.got[-1]["n"]})["messages"][-1]["text"]
