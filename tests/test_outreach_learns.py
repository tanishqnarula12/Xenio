"""Outreach that learns: public holidays are left out, ways of writing are compared, and Sunday brings a report (app/mail/holidays.py, app/mail/learn.py)."""

from __future__ import annotations

import random
from datetime import date, datetime

import pytest

from app.mail import holidays, learn, say
from app.mail.store import MailStore
from tests.test_outreach import DAY, IST, Clock, begin, desk, people  # noqa: F401 - the desk is a fixture
from tests.test_outreach import pass_time

LIST = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270322
DESCRIPTION:Public holiday
SUMMARY:Holi
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270414
DESCRIPTION:Observance\\nTo hide observances\\, go to Google Calendar Setting
 s > Holidays in India
SUMMARY:Vishu
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20271029
DESCRIPTION:Public holiday\\nDate is tentative and may change.
SUMMARY:Diwali/Deepavali (tentative)
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270616
DESCRIPTION:Public holiday in Bavaria
SUMMARY:Somewhere only
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20210302
DESCRIPTION:Public holiday
SUMMARY:Long ago
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n")


def at(*when):
    return datetime(*when, tzinfo=IST).timestamp()


# ---- holidays ----

def test_only_real_public_holidays_are_taken_from_googles_list():
    assert holidays.read(LIST, date(2026, 12, 24)) == {"2027-03-22": "Holi", "2027-10-29": "Diwali"}
    assert holidays.read("not a calendar", date(2026, 12, 24)) == {}


@pytest.fixture
def days(tmp_path):
    store = MailStore(tmp_path, Clock(at(2026, 12, 24, 9)))
    store.put("settings", {"tz": "Asia/Kolkata"})
    yield holidays.Holidays(store, lambda: datetime.fromtimestamp(store.clock(), IST))
    store.close()


def test_the_list_is_read_once_a_week_and_kept_when_google_is_away(days, monkeypatch):
    asked = []
    monkeypatch.setattr(holidays, "fetch", lambda where: asked.append(where) or LIST)
    assert days.name(date(2026, 12, 25)) == "Christmas" and days.name(date(2027, 1, 1)) == "New Year's Day" and days.name(date(2027, 3, 22)) == "Holi"  # known without a list
    days.look()
    days.look()
    assert asked == ["en.indian"] and days.name(date(2027, 10, 29)) == "Diwali" and days.name(date(2027, 1, 27)) == ""
    days.store.clock.at += 8 * DAY
    monkeypatch.setattr(holidays, "fetch", lambda _where: (_ for _ in ()).throw(OSError("away")))
    days.look()
    assert days.name(date(2027, 10, 29)) == "Diwali" and days.store.get("holidays")["next"] == days.store.clock.at + holidays.TRY_AGAIN


def test_another_country_has_its_own_holidays(days):
    days.store.put("settings", {"tz": "Europe/Berlin"})
    assert holidays.country("Europe/Berlin", days.now()) == "en.german" and holidays.country("", days.now()) == "en.indian" and holidays.country("Asia/Tokyo", days.now()) == ""
    assert days.name(date(2027, 1, 26)) == "" and days.name(date(2027, 1, 1)) == "New Year's Day"


def test_no_letter_goes_out_on_christmas(desk):  # noqa: F811
    desk.clock.at = at(2026, 12, 24, 16, 50)
    begin(desk, per_day=2)
    pass_time(desk, 3600)
    assert len(desk.gmail.sent) == 2
    assert "No letters tomorrow: it is Christmas. The next ones go on Monday." in desk.room.state()["campaigns"][0]["outlook"]
    desk.clock.at = at(2026, 12, 25, 9, 0)
    desk.room.step()
    assert desk.room.state()["digest"]["next"] == "No letters today: it is Christmas. The next ones go on Monday."
    pass_time(desk, 2 * DAY, every=1800)
    assert len(desk.gmail.sent) == 2
    pass_time(desk, DAY + 9 * 3600, every=600)
    assert len(desk.gmail.sent) == 4 and datetime.fromtimestamp(desk.clock.at, IST).weekday() == 0


def test_who_writes_every_day_also_writes_on_christmas(desk):  # noqa: F811
    desk.clock.at = at(2026, 12, 25, 10, 0)
    begin(desk, "Acme", weekdays=False)
    pass_time(desk, 3600)
    assert len(desk.gmail.sent) == 1 and "No letters" not in desk.room.state()["campaigns"][0]["outlook"]


def test_a_follow_up_for_later_waits_for_a_working_day(desk):  # noqa: F811
    cid = begin(desk, "Acme")
    assert desk.out._opens(cid, date(2026, 12, 25)) == at(2026, 12, 28, 9, 30)
    assert desk.out._opens(cid, date(2027, 1, 26)) == at(2027, 1, 27, 9, 30)


# ---- what works ----

def letters(n, good, **more):
    return [{"good": i < good, "own": 0, "work": "", "who": "", "time": "morning", "length": "full", "opening": "you", "subject": "plain", **more} for i in range(n)]


def test_how_sure_a_difference_is():
    assert learn.better(0, 0, 0, 0) == pytest.approx(0.5) and learn.better(5, 30, 1, 30) == pytest.approx(0.946, abs=0.002)
    assert learn.better(10, 200, 20, 200) + learn.better(20, 200, 10, 200) == pytest.approx(1)


def test_nothing_is_claimed_too_early_or_without_a_clear_difference():
    assert learn.findings(letters(10, 5, length="short") + letters(10, 0)) == []  # too few letters
    assert learn.findings(letters(40, 4, length="short") + letters(40, 3)) == []  # no clear difference
    assert learn.findings(letters(40, 3, length="short") + letters(40, 0)) == []  # three answers are an accident
    early = learn.summary(letters(10, 1), [])
    assert early.startswith("It is too early to say what works best: 10 letters are old enough") and learn.summary([], []).startswith("It is too early to say what works best: no letter is old enough")
    assert learn.summary(letters(80, 6), []).startswith("6 of 80 letters were answered, and no way of writing is clearly better")


def test_what_is_clearly_better_is_said_with_its_numbers():
    found = learn.findings(letters(40, 8, length="short") + letters(40, 1))
    assert [x["text"] for x in found] == ["Short letters are answered most: 8 of 40, against 1 of 40 for the others, so most of my letters are like that now."]
    found = learn.findings(letters(40, 9, work="backend") + letters(40, 1, work="data") + letters(20, 1, work="design"))
    assert found[0]["text"] == "Companies answer most for backend roles: 9 of 40, against 2 of 60 for the others, so I write to those first."
    key = learn.first_ones(found)
    assert [p["role"] for p in sorted([{"role": "Data intern"}, {"role": "Back-end intern"}, {"role": ""}], key=key)] == ["Back-end intern", "Data intern", ""]
    assert "so" not in learn.findings(letters(40, 9, time="afternoon") + letters(40, 0))[0]["text"].split(":")[1].split()


def test_your_own_words_are_not_counted_as_a_way_xenio_writes():
    mine = letters(40, 20, opening="them", own=1)
    assert learn.count(mine, "opening") == {} and learn.count(mine, "length") == {"full": (20, 40)}


def test_the_better_way_gets_more_letters_and_the_other_is_still_tried():
    dice = random.Random(3).random
    few, many = [], letters(100, 20, length="short") + letters(100, 2)
    share = lambda x, of: sum(learn.way(learn.choose(x, dice))["length"] == "short" for _ in range(of)) / of  # noqa: E731
    assert 0.4 < share(few, 600) < 0.6 and 0.75 < share(many, 600) < 0.85
    assert 0.15 < share(letters(100, 2, length="short") + letters(100, 20), 600) < 0.25


def test_roles_people_and_ways_are_told_apart():
    assert {learn.work(x) for x in ("Backend Developer Intern (Python)", "Back-end internship", "Java Engineer")} == {"backend"}
    assert learn.work("Full Stack Developer") == "full-stack" and learn.work("AI/ML Intern") == "AI and machine learning" and learn.work("") == ""
    assert [learn.who(p) for p in ({"title": "HR Manager"}, {"title": "Co-founder & CTO"}, {"title": "Head of Talent"}, {"title": "Engineering Manager"}, {"address": "careers@a.example"}, {"address": "info@a.example"}, {"address": "sam@a.example"})] == \
        ["hr", "boss", "hr", "team", "hr", "general", ""]
    assert learn.way("length=short opening=nonsense") == {"length": "short", "opening": "you", "subject": "plain"} and learn.way("") == {"length": "full", "opening": "you", "subject": "plain"}
    assert learn.words("Hello Acme team,\n\nOne two three.\n\nSam\nhttps://sam.example") == 7


def test_a_letter_counts_when_they_had_time_to_answer():
    now = at(2027, 2, 1, 10)
    row = {"state": "answered", "stance": "yes", "answer": "Let us talk.", "role": "", "title": "", "address": "", "way": "", "own": 0, "wrote": "Hello", "hour": 9, "went": now - 7 * DAY}
    rows = [row, {**row, "went": now - 2 * DAY}, {**row, "state": "bounced"}, {**row, "answer": learn.YOURSELF}, {**row, "stance": "no"}, {**row, "state": "sent"}]
    assert [x["good"] for x in learn.judged(rows, now)] == [True, False, False]


def test_letters_are_written_in_the_chosen_way_and_it_is_kept(desk):  # noqa: F811
    desk.dice = 0.1
    cid = begin(desk, "Acme")
    asked = next(system for system, _ in desk.model.asked if "first email" in system)
    assert "The body is 50 to 65 words" in asked and asked.index("2. Why this organisation") < asked.index("3. What Sam is writing about") and "the strongest fact about Sam" in asked and "{" not in asked.replace('{"subject"', "")
    assert desk.store.one("prospects", people(desk, cid)["Acme"]["id"])["way"] == "length=short opening=them subject=fact"
    desk.model.asked.clear()
    desk.dice = 0.9
    begin(desk, "Bolt", start=False)
    asked = next(system for system, _ in desk.model.asked if "first email" in system)
    assert "80 to 130 words" in asked and asked.index("2. What Sam is writing about") < asked.index("3. Why this organisation") and "strongest fact" not in asked


def _history(desk, n=80):  # noqa: F811
    """A campaign that has been going on for weeks: short letters were answered, long ones were not."""
    cid = begin(desk, "Acme\nBolt", weekdays=False)
    p = desk.store.one("prospects", people(desk, cid)["Acme"]["id"])
    for i in range(n):
        short, sent = i % 2, desk.clock.at - (10 + i % 5) * DAY
        good = short and i % 8 == 1
        one = {**p, "id": f"H{i}", "n": 100 + i, "company": f"Firm {i}", "address": f"hr@firm{i}.example", "site": f"firm{i}.example", "role": "Backend intern", "state": "answered" if good else "silent", "stance": "yes" if good else "", "answer": "Yes." if good else "",
               "step": 1, "sent": sent, "answered": desk.clock.at - DAY if good else None, "way": f"length={'short' if short else 'full'}"}
        desk.store.insert("prospects", one)
        letter = desk.store.add({"kind": "cold", "origin": "campaign", "to_address": one["address"], "subject": "Hello", "body": "word " * (60 if short else 110), "prospect": one["id"], "about": one["company"]}, "written")
        desk.store._do("UPDATE letters SET state='sent', sent=? WHERE id=?", sent, letter["id"])
    return cid


def test_it_learns_from_real_letters_and_says_so(desk):  # noqa: F811
    _history(desk)
    got = desk.out.learned()
    assert got["letters"] == 80 and got["found"][0]["best"] == "short" and got["found"][0]["good"] == 10
    assert "length=short" in learn.choose(desk.out._letters()[0], lambda: 0.75) and "length=short" not in learn.choose(desk.out._letters()[0], lambda: 0.85)
    known = lambda: say.Known(desk.out.state(), desk.out.people(), set(), desk.room.now(), desk.room.state()["digest"])  # noqa: E731
    for question in ("what works best in my outreach?", "which mails get the most replies", "what kind of letters work best?", "which roles answer most?"):
        assert say.reply(question, known).startswith("Short letters are answered most: 10 of 40, against 0 of 40"), question
    assert say.reply("how was my outreach this week?", known).startswith("This week")
    for other in ("what works best for learning graphs?", "what works on a mac", "how was my week", "which song works best with rain"):
        assert say.reply(other, known) == "", other


def test_sunday_brings_the_week_once(desk):  # noqa: F811
    _history(desk)
    desk.clock.at = at(2026, 12, 27, 8, 0)  # a Sunday
    desk.told.clear()
    pass_time(desk, 5 * 3600, every=600)
    week = [text for title, text in desk.told if title == "Your outreach this week"]
    assert len(week) == 1 and "10 companies answered, all with interest." in week[0] and "Short letters are answered most" in week[0], week
    pass_time(desk, DAY, every=1800)
    assert sum(title == "Your outreach this week" for title, _ in desk.told) == 1
    desk.store.put("week_told", "2026-12-20")  # XENIO was off on Sunday: Monday then
    desk.clock.at = at(2026, 12, 28, 14, 0)
    desk.told.clear()
    desk.room.step()
    assert [title for title, _ in desk.told].count("Your outreach this week") == 1


def test_a_week_without_anything_has_no_report(desk):  # noqa: F811
    desk.clock.at = at(2026, 12, 27, 12, 0)
    desk.room.step()
    assert desk.told == [] and desk.room.state()["digest"]["works"] == ""


def test_the_words_of_the_week():
    none, some = {"first": 0, "follow": 0, "answered": 0, "good": 0}, {"first": 48, "follow": 12, "answered": 5, "good": 2}
    assert learn.week(some, {**none, "first": 40, "answered": 3}, 2, "", "9 first letters are still to go.") == \
        "This week I wrote to 48 companies and followed up with 12. 5 companies answered, 2 with interest. 2 of the answers came after a follow-up. The week before it was 40 and 3. 9 first letters are still to go."
    assert learn.week({**none, "follow": 1}, none, 0, "", "").startswith("This week I followed up with 1. Nobody answered yet.")
