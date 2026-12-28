"""The evening call (app/cloud/evening.py): what got done, what is first tomorrow, what waits, and the offer to wake you. When it comes, and when it does not."""

import pytest

from app.cloud.service import Refused
from tests.test_mail_cloud import NOON, iso
from tests.test_phone_app import a_company, an_answer, phone, ring  # noqa: F401 - fixture
from tests.test_phone_round import says
from tests.test_talk import me  # noqa: F401 - fixture

HOUR, DAY = 3600, 86400
OTHERS = {"plan": False, "week": False, "nudge": True, "ticks": True}
NIGHT = NOON + 9.5 * HOUR  # 21:30 on 23 December


@pytest.fixture
def eve(phone):  # noqa: F811
    """It is 21:29. The Mac was here this evening, and has gone."""
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_at": "", "tasks": [], "todo": [{"id": "7", "title": "Send the lab file", "due": "2026-12-24"}],
                                   "dsa": {"streak": 13, "done": True, "goal": 1, "today": 2, "day": "2026-12-23"}, "finished": ["Pay the fees", "Call the bank"], "finished_day": "2026-12-23", "place": {"label": "Jaipur", "lat": 26.9, "lon": 75.8}})
    phone.ask("POST", "/api/evening", {"plan": False, "week": False})  # those two are in test_dayplan.py
    phone.at.at = NIGHT - 60
    phone.got.clear()
    return phone


def tomorrow(c, title="Data structures lab", hour=9.0):
    at = NOON + DAY + (hour - 12) * HOUR
    c.calendar_items.append({"id": f"t{hour}", "title": title, "start": iso(at), "end": iso(at + HOUR)})


@pytest.fixture(autouse=True)
def _calendar(phone):  # noqa: F811
    phone.calendar_items = phone.talk.calendar.items


def evenings(c, minutes=5):
    c.talk.evening._read_at = 0.0
    got = [n for n in c.got if n["tag"] == "evening"]
    after = c.at.at + minutes * 60
    while c.at.at < after:
        c.at.at += 20
        c.evening.step()
    return [n for n in c.got if n["tag"] == "evening"][len(got):]


def pick_up(c, note):
    return c.ask("POST", "/api/talk/call", {"n": note["n"]})["messages"][-1]


def test_it_calls_once_and_tells_the_whole_day(eve):
    tomorrow(eve)
    tomorrow(eve, "Mentor call", 16)
    eve.talk._weather = lambda place, here: f"{here['label']}, now: 14°C.\nToday: 9 to 22°C, clear, chance of rain 0%.\nTomorrow: 11 to 19°C, light rain, chance of rain 80%.\nFriday: 1 to 2°C, fog."
    note, = evenings(eve)
    assert note["call"] is True and note["title"] == "Your evening" and note["page"] == "today"
    said = pick_up(eve, note)
    assert said["text"] == ("Good evening sir, it's XENIO. You solved 2 DSA problems, day 13 of your streak. You finished pay the fees and call the bank. Tomorrow begins with Data structures lab at 9 AM, and one more thing is in your calendar. "
                            "Due tomorrow: Send the lab file. Rain is likely, 80 percent: take an umbrella. Nothing waits for you tonight. Shall I wake you with a call at 8 AM?")
    text, end = says(eve, "yes")
    assert text == "Good, I call you tomorrow at 8 AM. That was everything for today. Sleep well. Shall I hang up, sir?" and end["messages"][-1]["did"] == ["A call tomorrow at 8 AM: to wake you"]
    woken, = [r for r in eve.watch.reminders() if r.get("call")]
    assert woken["text"] == "Time to get up. Data structures lab is at 9 AM." and woken["at"] == NOON + DAY - 4 * HOUR
    assert says(eve, "yes")[1]["bye"] is True and evenings(eve, 100) == []


@pytest.mark.parametrize("words, hour", [("no, make it 7:30", 7.5), ("yes at seven thirty", 7.5), ("half past six please", 6.5), ("at 7", 7), ("7.15 am", 7.25)])
def test_you_name_another_time_to_be_woken(eve, words, hour):
    tomorrow(eve)
    pick_up(eve, evenings(eve)[0])
    assert says(eve, words)[0].startswith("Good, I call you tomorrow at ")
    assert [r["at"] for r in eve.watch.reminders() if r.get("call")] == [NOON + DAY + (hour - 12) * HOUR]


def test_no_means_no_and_silence_sets_nothing(eve):
    tomorrow(eve)
    pick_up(eve, evenings(eve)[0])
    eve.ask("POST", "/api/talk/quiet", {})
    assert eve.watch.reminders() == []
    assert says(eve, "no")[0] == "Okay. So, shall I wake you with a call at 8 AM?"  # you do not want to hang up
    assert says(eve, "no")[0] == "Okay, I let you sleep. That was everything for today. Sleep well. Shall I hang up, sir?"
    assert eve.watch.reminders() == []


def test_what_waits_is_settled_in_the_same_call(eve):
    an_answer(eve, "a1", "Acme", "From May.\nSam")
    an_answer(eve, "b1", "Bolt", "From June.\nSam")
    tomorrow(eve)
    eve.watch.keep("Take the ID card", NOON + DAY - 4.5 * HOUR)  # it rings before the lab: you are up
    said = pick_up(eve, evenings(eve)[0])
    assert "I remind you at 7:30 AM: take the ID card. " in said["text"] and " 2 things still wait for you. First, Acme. Acme asks when you can start." in said["text"] and said["text"].endswith("Shall I send it?")
    assert says(eve, "yes")[0].startswith("Sent. And the last one: Bolt.") and len(eve.room.gmail.sent) == 1
    assert says(eve, "no")[0] == "Okay, I do not send it. It waits in your mail, and you can change it there. That was everything for today. Sleep well. Shall I hang up, sir?"


def test_one_thing_and_waking_you(eve):
    an_answer(eve, "a1", "Acme", "From May.\nSam")
    tomorrow(eve)
    assert " One thing still waits for you. Acme. Acme asks" in pick_up(eve, evenings(eve)[0])["text"]
    assert says(eve, "yes")[0] == "Sent. Shall I wake you with a call at 8 AM?"
    assert says(eve, "what is that lab about?", "I do not know, sir.")[0] == "I do not know, sir. So, shall I wake you with a call at 8 AM?"


def test_the_sound_that_is_made_before_it_rings_is_what_you_hear(eve):
    tomorrow(eve)
    an_answer(eve, "a1", "Acme", "From May.\nSam")
    ahead = []
    eve._voiced = lambda parts, *_: ahead.append(" ".join(parts))
    note = {"n": 1, "tag": "evening", "title": "Your evening", "body": "x", "at": eve.at.at}
    first = eve._first_words(note)
    assert first == pick_up(eve, evenings(eve)[0])["text"] and first.startswith("Good evening sir")


def test_money_is_told_on_the_phone_but_stands_on_no_locked_screen(eve):
    eve.store.put("heard_on", NIGHT)
    eve.store.put("money", [{"at": NIGHT - HOUR, "way": "out", "amount": 450, "say": "x", "matters": "no", "how": "", "day": "2026-12-23"}])
    note, = evenings(eve)
    assert "450" not in note["body"] + note["say"] and "You spent ₹450 today, in 1 payment." in pick_up(eve, note)["text"]


def test_it_waits_while_you_are_in_something_and_does_not_ring_into_it(eve):
    eve.calendar_items.append({"id": "x", "title": "Film", "start": iso(NIGHT - HOUR), "end": iso(NIGHT + 0.5 * HOUR)})
    eve.watch.look_again()
    assert evenings(eve, 25) == []
    note, = evenings(eve, 15)
    assert note["call"] is True and "That" not in note["body"]


def test_a_long_evening_gets_a_note_and_no_call(eve):
    eve.calendar_items.append({"id": "x", "title": "Wedding", "start": iso(NIGHT - HOUR), "end": iso(NIGHT + 2.4 * HOUR)})
    eve.watch.look_again()
    note, = evenings(eve, 110)
    assert note["call"] is False and "2 DSA problems" in note["body"]


def test_not_while_you_two_talk(eve):
    eve.at.at = NIGHT - 40
    eve.say("remind me to buy milk at 11 pm")
    assert evenings(eve, 2) == [] and len(evenings(eve, 3)) == 1


def test_nothing_to_tell_is_no_call(phone):  # noqa: F811
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "brief_at": "", "todo": []})
    phone.ask("POST", "/api/evening", {"plan": False})
    phone.at.at = NIGHT - 60
    assert evenings(phone, 30) == [] and phone.got == []


def test_your_time_or_never(eve):
    assert eve.ask("GET", "/api/state", {})["evening"] == {**OTHERS, "on": True, "at": "21:30"}
    assert eve.ask("POST", "/api/evening", {"at": "22:15"}) == {**OTHERS, "on": True, "at": "22:15"}
    assert evenings(eve, 40) == [] and len(evenings(eve, 10)) == 1
    eve.at.at += DAY - HOUR
    assert eve.ask("POST", "/api/evening", {"on": False}) == {**OTHERS, "on": False, "at": "22:15"} and evenings(eve, 90) == []
    for bad in ("12:00", "25:00", "22:75", "soon", "23:59"):
        with pytest.raises(Refused):
            eve.ask("POST", "/api/evening", {"at": bad})


def test_you_change_it_by_saying_so(eve):
    m = eve.say("the time of that late call, ten would suit me more", [("evening_call", {"at": "22:00"})], "I call you at 10, sir.")
    assert m["did"] == ["The evening call comes at 10 PM"] and eve.evening.settings() == {**OTHERS, "on": True, "at": "22:00"}
    assert eve.say("I do not like it that you phone so late, leave it", [("evening_call", {"on": False})], "Okay, sir.")["did"] == ["No more evening calls"] and not eve.evening.settings()["on"]


@pytest.mark.parametrize("words, on, at", [
    ("can you do the evening call at 10 from now on", True, "22:00"), ("please stop calling me in the evenings", False, "21:30"), ("no more evening calls", False, "21:30"), ("turn the evening call off", False, "21:30"),
    ("actually do call me in the evening again at quarter to nine", True, "20:45"), ("move the wrap up call to half past eight", True, "20:30"), ("call me every evening at nine fifteen", True, "21:15"), ("evening call at 9:45 pm please", True, "21:45"),
    ("turn the evening call back on", True, "21:30")])
def test_the_evening_call_is_changed_without_a_model(eve, words, on, at):
    m = eve.say(words)
    assert eve.evening.settings() == {**OTHERS, "on": on, "at": at} and len(m["did"]) == 1


def test_a_single_call_and_a_question_are_something_else(eve):
    from app.cloud.evening import order

    for words in ("call me in the evening at 7 about the rent", "when is the evening call?", "what do you tell me in the evening call", "remind me every evening at 9 to read", "call me at 9", "evening call at 9 am"):
        assert order(words) is None, words
    with pytest.raises(ValueError):
        eve.evening.set(True, "12:00")
    assert "between 5 PM" in eve.say("do the evening call at 3")["text"] and eve.evening.settings()["at"] == "21:30"


def test_a_model_that_only_says_so_is_not_believed(eve):
    m = eve.say("bro this calling in the evening is too much", "Evening calls are off, sir.", [("evening_call", {"on": False})], "They are off now, sir.")
    assert m["did"] == ["No more evening calls"] and not eve.evening.settings()["on"]


@pytest.mark.parametrize("words", ["how was my day?", "Wrap up my day", "hey xenio, what did I get done today", "sum up my day please", "How did my day go bro"])
def test_you_ask_how_the_day_was(eve, words):
    tomorrow(eve)
    m = eve.say(words)
    assert m["text"].startswith("You solved 2 DSA problems") and m["text"].endswith("Shall I wake you with a call at 8 AM?") and m["ask"]["yes"] == "Wake me"
    assert evenings(eve, 100) == []  # you know it now
    eve.ask("POST", "/api/talk/answer", {"id": m["ask"]["id"], "yes": True})
    assert [r["text"] for r in eve.watch.reminders()] == ["Time to get up. Data structures lab is at 9 AM."]


def test_what_is_not_about_the_day_goes_to_the_model(eve):
    for words in ("how was my day at the office party last year", "what did I get done today at the gym?", "good night kiss is a film, right?"):
        assert eve.say(words, "Hm.")["text"] == "Hm."


def test_good_night(eve):
    tomorrow(eve)
    assert eve.say("Good night xenio")["text"] == "Good night, sir. Tomorrow begins with Data structures lab at 9 AM. Due tomorrow: Send the lab file. Shall I wake you with a call at 8 AM?"


def test_tomorrow_is_free_a_holiday_or_not_known(eve):
    from app.integrations.base import IntegrationError

    assert "Your calendar is free tomorrow." in eve.evening.ahead()
    eve.at.at += DAY  # the day before Christmas
    eve.evening._read_at = 0.0
    assert eve.evening.ahead()[:2] == ["Your calendar is free tomorrow.", "It is Christmas."]
    eve.talk.calendar.fail = IntegrationError("offline")
    eve.evening._read_at = 0.0
    assert not any("calendar" in x for x in eve.evening.ahead())  # it never says "free" without having looked


def test_an_open_streak_is_said_here_and_noted_only_later(eve):
    mac = eve.store.get("mac")
    eve.store.put("mac", {**mac, "dsa": {**mac["dsa"], "done": False, "today": 0}})
    note, = evenings(eve)
    assert "Your DSA for today is still open: one problem keeps your 13 days." in note["body"]
    assert "Your 13-day streak ends tonight" not in [t for t, *_ in ring(eve, 50)] and "Your 13-day streak ends tonight" in [t for t, *_ in ring(eve, 10)]
    eve.ask("POST", "/api/evening", {"on": False})
    assert eve.evening.streak_from() == "20:30"


def test_the_call_that_you_missed_is_told_when_you_call_back(eve):
    a_company(eve, body="Yes, in May.\nSam", text="My answer waits for your yes.")
    eve.at.at += 400
    note = evenings(eve)[0]
    eve.at.at += 1200
    text = eve.ask("POST", "/api/talk/call", {"all": True, "about": [note["n"]]})["messages"][-1]["text"]
    assert text.startswith("Good evening sir") and "Acme is interested" in text
    eve.at.at += 12 * HOUR
    assert eve.ask("POST", "/api/talk/call", {"all": True, "about": [note["n"]]})["messages"][-1]["text"].startswith("Hi sir, it's XENIO.")


def test_later_please(eve):
    tomorrow(eve)
    note = evenings(eve)[0]
    eve.ask("POST", "/api/talk/later", {"n": note["n"], "minutes": 10})
    ring(eve, 11)
    again = eve.got[-1]
    assert again["tag"] == "roundup" and pick_up(eve, again)["text"].startswith("Good evening sir, it's XENIO. You solved 2 DSA")


def test_what_you_finish_on_the_phone_counts_too(eve):
    eve.watch.finish_task("7")
    assert eve.evening.finished() == ["Pay the fees", "Call the bank", "Send the lab file"]
    eve.at.at += DAY
    assert eve.evening.finished() == []


def test_the_mac_says_what_was_finished_today(tmp_path):
    from datetime import date, timedelta

    from app.personal.store import PersonalStore
    from app.personal.tasks import TaskList

    tasks = TaskList(PersonalStore(tmp_path / "p.db"))
    one = tasks.add("Pay the fees")
    tasks.add("Still open")
    tasks.complete(one.id)
    assert tasks.done_on(date.today()) == ["Pay the fees"] and tasks.done_on(date.today() - timedelta(days=1)) == []


def test_it_never_reaches_the_macs_own_notes(eve):
    note, = evenings(eve)
    assert note["n"] not in [n["n"] for n in eve.ask("POST", "/api/mac", {"notes_after": 0, "tz": "Asia/Kolkata"})["notes"]]


# ---- 2026-12-27: the evening calls stand apart in the list of chats ----


def test_the_evening_call_is_a_chat_of_its_own(eve):
    list(eve.talk.follow(eve.talk.say("what's on today?")))
    before = eve.talk._in()["c"]
    note = evenings(eve, 40)[0]
    pick_up(eve, note)
    assert eve.talk._in()["kind"] == "evening" and eve.talk._in()["c"] > before
    c = eve.talk._in()["c"]
    eve.at.at += 90
    eve.ask("POST", "/api/talk/call", {"n": note["n"]})  # the line broke, and you call back: the same chat
    assert eve.talk._in()["c"] == c
    for_the_mac = eve.talk.since(0)
    assert {m.get("kind") for m in for_the_mac if m["c"] == c} == {"evening"} and not any(m.get("kind") for m in for_the_mac if m["c"] < c)
    eve.at.at += 2 * HOUR
    says(eve, "good night")  # still on a call: the same one
    assert eve.talk._in()["c"] == c
    eve.at.at += HOUR
    list(eve.talk.follow(eve.talk.say("what is on tomorrow?")))  # typed an hour later: a chat like any other
    assert eve.talk._in()["c"] == c + 1 and not eve.talk._in().get("kind")
    assert [x["kind"] for x in eve.talk.chats_list()][:1] == ["evening"]


def test_the_mac_puts_it_in_its_part_of_the_list(tmp_path):
    from types import SimpleNamespace

    from app.ui.history import ChatHistory
    from app.ui.post import Post

    kept, named = {}, []
    ctl = SimpleNamespace(history=ChatHistory(tmp_path / "mac.db"), redact=lambda x: x, _name_chat=named.append, hub=SimpleNamespace(publish=lambda *a: None))
    post = Post.__new__(Post)
    post.ctl, post.office = ctl, SimpleNamespace(store=SimpleNamespace(get=kept.get, put=kept.__setitem__))
    base = {"at": NIGHT, "did": []}
    post.spoken([{**base, "n": 1, "who": "you", "text": "what's on today?", "c": 1}, {**base, "n": 2, "who": "xenio", "text": "Nothing.", "c": 1},
                 {**base, "n": 3, "who": "xenio", "text": "Good evening sir, it's XENIO.", "c": 2, "kind": "evening"}, {**base, "n": 4, "who": "you", "text": "all done", "c": 2, "kind": "evening"}])
    post.spoken([{**base, "n": 5, "who": "xenio", "text": "Sleep well.", "c": 2, "kind": "evening"}])
    kinds = {c["title"]: (c["kind"], c["messages"]) for c in ctl.history.list()}
    call, = [t for t in kinds if t.startswith("Evening call, ")]
    assert kinds[call] == ("evening", 3) and sorted(k for k, _ in kinds.values()) == ["chat", "evening"]
