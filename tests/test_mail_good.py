"""Ordinary mail: what you would be glad to hear, placements, what is worth a call, and what stays silent. And letters that you write yourself."""

import pytest

from app.mail import rules
from app.mail.office import Office
from app.mail.room import CALLS_A_DAY, GOOD_A_DAY, MailError
from tests.test_mail_cloud import Gmail, Model, Refused, come_in, move, office, post  # noqa: F401 - post and office are fixtures

DKIM = "mx.google.com; dkim=pass header.i=@college.example; spf=pass; dmarc=none"
KIND = {"importance": "normal", "kind": "thanks", "good": True, "summary": "Prof. Rao liked your project.", "reply": "Thank you so much for your kind words!\n\nSam"}


@pytest.fixture
def desk(post):  # noqa: F811
    post.calls = []
    post.room._tell = lambda title, message, urgent=False, tag="", call=False: (post.told.append((title, message, urgent, tag)), post.calls.append(title) if call or urgent else None)
    post.told.clear()
    return post


def rao(p, mid="m1", **says):
    p.model.says = {**KIND, **says}
    return come_in(p, mid, sender="Prof. Rao <rao@college.example>", subject="Well done", body="Really neat work!")


def test_a_kind_mail_from_somebody_new_is_told_and_answered(desk):
    (letter,) = rao(desk)["waiting"]
    assert letter["state"] == "holding" and letter["why"] == "a few kind words back" and desk.told[0][0].startswith("Answering Prof. Rao") and not desk.calls
    assert desk.room.state()["mail"][0]["good"] == 1


def test_one_that_says_what_nobody_told_xenio_waits_for_you(desk):
    desk.model.look = {"not_known": "college is going well"}
    (letter,) = rao(desk)["waiting"]
    assert letter["state"] == "waiting" and "college is going well" in letter["why"]


def test_only_a_few_answers_a_day_to_people_you_do_not_know(desk):
    for n in range(rules.STRANGERS_A_DAY + 1):
        rao(desk, f"m{n}")
    asks = [x for x in desk.room.state()["waiting"] if x["state"] == "waiting"]  # (the first ones have gone meanwhile)
    assert len(asks) == 1 and "whom you do not know yet" in asks[0]["why"] and desk.store.alone_since(0) == rules.STRANGERS_A_DAY


def test_good_news_without_an_answer_is_told_a_few_times_a_day(desk):
    for n in range(GOOD_A_DAY + 2):
        rao(desk, f"m{n}", needs_reply=False, reply="", kind="notice")
    assert len(desk.told) == GOOD_A_DAY and not desk.calls


@pytest.mark.parametrize("says", [{}, {"good": True}, {"call": True}, {"placement": True}, {"good": True, "call": True, "placement": True}])
def test_junk_is_silent_whatever_it_claims(desk, says):
    rao(desk, **{**says, "importance": "low", "needs_reply": False, "reply": ""})
    assert not desk.told and not desk.calls


def test_an_advert_never_rings_or_counts_as_nice(desk):
    desk.model.says = {**KIND, "call": True, "needs_reply": False, "reply": "", "importance": "normal"}
    desk.gmail.put("m1", sender="Boost <hi@boost.example>", subject="Your interview is waiting!", body="Placement assistance, 12 seats left", list_id="<x>")
    desk.gmail.box["m1"]["labels"] = ["CATEGORY_PROMOTIONS"]
    desk.clock.at += 61
    desk.room.step()
    assert desk.model.asked and not desk.told  # it was read, because it speaks of an interview, and then left alone


def college(p, mid="p1", results=DKIM, **says):
    p.model.says = {"importance": "normal", "kind": "notice", "needs_reply": False, "reply": "", "summary": "You are shortlisted for Zeta.", "placement": True, **says}
    p.gmail.put(mid, sender="TPO <tpo@college.example>", subject="Shortlisted students for Zeta", body="Interview tomorrow at 10.", list_id="<batch.college.example>", authentication_results=results)
    p.gmail.box[mid]["labels"] = ["CATEGORY_FORUMS"]
    p.clock.at += 61
    p.room.step()


def test_a_placement_mail_over_a_college_list_is_read_told_and_rings(desk):
    college(desk, call=True)
    assert desk.model.asked and desk.calls == ["TPO"] and desk.room.state()["mail"][0]["importance"] == "important"


def test_a_placement_mail_is_always_told_but_rings_only_when_it_is_worth_it(desk):
    college(desk)
    assert [t[0] for t in desk.told] == ["TPO"] and not desk.calls


def test_it_is_told_too_when_no_model_answers(desk):
    college(desk)
    desk.told.clear()
    desk.gmail.put("p2", sender="TPO <tpo@college.example>", subject="Campus drive: Acme", body="Register by Friday", list_id="<x>")
    desk.model.says = RuntimeError("away")
    for _ in range(3):
        desk.clock.at += 61
        desk.room.step()
    assert [t[0] for t in desk.told] == ["TPO"]


def test_a_sender_in_doubt_does_not_ring(desk):
    college(desk, call=True, importance="urgent", results="mx.google.com; dkim=fail; spf=fail; dmarc=fail")
    assert desk.told and not desk.calls


def test_calls_about_ordinary_mail_are_few(desk):
    for n in range(CALLS_A_DAY + 2):
        college(desk, f"p{n}", call=True)
    assert len(desk.calls) == CALLS_A_DAY and len(desk.told) == CALLS_A_DAY + 2


# ---- your own letters ----

MINE = {"to": "Priya <priya@example.com>", "subject": "Friday", "body": "Hi Priya,\n\nsee you there.\n\nSam", "key": "k1"}


def test_your_own_words_go_with_one_press_and_only_once(desk):
    desk.room.act("write", {**MINE, "send": True})
    (mail, _), = desk.gmail.sent
    assert mail["To"] == "priya@example.com" and mail["Subject"] == "Friday" and "see you there" in mail.get_payload(decode=True).decode() and not desk.model.asked
    desk.room.act("write", {**MINE, "send": True})  # pressed again: the first answer was lost on a weak line
    assert len(desk.gmail.sent) == 1 and desk.room.state()["done"][0]["steps"][0]["what"] == "written by you"


def test_one_that_did_not_go_is_the_same_letter_the_next_time(desk):
    desk.gmail.fail = "Google says no"
    with pytest.raises(MailError):
        desk.room.act("write", {**MINE, "send": True})
    desk.gmail.fail = None
    desk.room.act("write", {**MINE, "to": "dev@example.com", "body": "Hi Dev", "send": True})
    (mail, _), = desk.gmail.sent
    assert mail["To"] == "dev@example.com" and "Hi Dev" in mail.get_payload(decode=True).decode() and not desk.room.state()["waiting"]


def test_it_can_wait_and_nothing_empty_goes(desk):
    made = desk.room.act("write", MINE)["made"]
    assert not desk.gmail.sent and [x["id"] for x in desk.room.state()["waiting"]] == [made]
    for bad in ({"body": " "}, {"body": "See you at [the time]"}, {"to": "nobody"}):
        with pytest.raises(MailError):
            desk.room.act("write", {**MINE, "key": "k2", "send": True, **bad})
    assert not desk.gmail.sent and len(desk.room.state()["waiting"]) == 1


def test_you_answer_an_email_in_its_conversation(desk):
    rao(desk, needs_reply=False, reply="")
    desk.room.act("write", {"mail": "m1", "to": "rao@college.example", "body": "Thank you, sir!", "key": "k3", "send": True})
    (mail, thread), = desk.gmail.sent
    assert mail["To"] == "rao@college.example" and mail["Subject"] == "Re: Well done" and mail["In-Reply-To"] == "<m1@x>" and thread == "t-m1" and desk.room.state()["mail"][0]["did"] == "answered"


def test_your_words_take_the_place_of_xenios(desk):
    rao(desk, reply="Thanks, I will call you.")
    assert len(desk.room.state()["waiting"]) == 1
    desk.room.act("write", {"mail": "m1", "to": "rao@college.example", "body": "Thank you, sir!", "key": "k4", "send": True})
    assert len(desk.gmail.sent) == 1 and not desk.room.state()["waiting"]


def test_a_server_from_before_is_named_and_nothing_goes(office, tmp_path):  # noqa: F811
    """2026-12-24: the Mac had "Send now", the server did not, and the page said "that campaign is not there any more"."""
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    c = move(o, tmp_path)
    whole = c.room.state
    c.room.state = lambda: {k: v for k, v in whole().items() if k != "knows"}
    o.act("settings", {"name": "Sam"})
    with pytest.raises(MailError, match="nothing was sent.*Update the server"):
        o.act("prospect_send", {"id": "P1"})
    c.room.state = whole
    o.act("settings", {"name": "Sam"})
    with pytest.raises(MailError, match="not in the list"):  # it is asked, and knows
        o.act("prospect_send", {"id": "P1"})


def test_your_letter_goes_over_the_server_and_one_that_was_only_kept_says_so(office, tmp_path):  # noqa: F811
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    c = move(o, tmp_path)
    o.act("write", {**MINE, "send": True})
    assert len(c.room.gmail.sent) == 1
    c.room._write_or_send = lambda p: c.room.compose(p)["id"]  # as a server from before does it
    with pytest.raises(MailError, match="kept, not sent"):
        o.act("write", {**MINE, "key": "k9", "send": True})
    assert len(c.room.gmail.sent) == 1


def test_after_a_start_the_last_mail_is_shown_at_once_while_the_line_is_slow(office, tmp_path):  # noqa: F811
    """2026-12-24: "mail is loading only": the page waited a minute for the first answer of the server."""
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    move(o, tmp_path)
    kept = o.act("write", MINE)["made"]
    wire, asked, changed = o.wire, [], []
    wire.down = True
    again = Office(tmp_path / "mac", Gmail(), Model, tell=lambda *a, **k: None, changed=lambda: changed.append(1), line=lambda _h: (asked.append(1), wire)[1], said=lambda: {"tz": "Asia/Kolkata"}, rang=lambda _x: None,
                   adopt=lambda _t, _a: None, clock=o.at)
    s = again.state()
    assert [x["id"] for x in s["waiting"]] == [kept] and not asked  # nothing was waited for
    assert "This is how it was at" in s["problem"] and s["now"] == o.at.at
    again.step()
    assert again.state()["waiting"] and "cannot be reached" in again.state()["problem"]
    wire.down = False
    o.at.at += 6  # it tries again soon, not only after half a minute
    changed.clear()
    again.step()
    assert again.state()["problem"] == "" and changed
    again.store.close()


def test_what_was_kept_of_a_server_is_forgotten_with_it(office, tmp_path):  # noqa: F811
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    move(o, tmp_path)
    assert o.store.get("seen_there")["mail"]["on"] is True
    o.leave()
    assert not o.store.get("seen_there") and o.state()["where"] == "mac"


def test_a_call_about_a_mail_leaves_the_reminders_alone(office, tmp_path):  # noqa: F811
    """2026-12-24, 23:08: the first such call wrote over the reminders' note, and the server refused every hello of the Mac for an hour."""
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    c = move(o, tmp_path)
    c.room.store.put("rang", {"r1": {"at": 1, "once": True}})
    assert c.room._may_ring({"authentication-results": DKIM}) and c.room._may_ring({"authentication-results": DKIM})
    assert c.store.get("rang") == {"r1": {"at": 1, "once": True}} and len(c.store.get("mail_rang")) == 2
    c.store.put("rang", [1.0, 2.0])  # a server that has the damage already
    o.hello()
    c.watch.step()
    assert o.state()["problem"] == "" and o.heard and isinstance(c.watch.reminders(), list)


def test_a_server_that_answers_with_an_error_is_not_called_away(office, tmp_path):  # noqa: F811
    o = office
    o.act("settings", {"on": True, "name": "Sam"})
    c = move(o, tmp_path)
    ask = c.ask

    def broken(method, path, body):
        if path == "/api/mac":
            raise Refused("XENIO Cloud hit an internal error", 500)
        return ask(method, path, body)

    c.ask = broken
    o.hello()
    assert "Your server has a problem: XENIO Cloud hit an internal error" in o.state()["problem"]
    c.ask = ask
    o.hello()
    assert o.state()["problem"] == ""


def test_no_two_parts_of_the_server_keep_different_things_under_one_name():
    """Names that several files write are shared on purpose, and listed here. A new one is a question first."""
    import collections
    import re
    from pathlib import Path

    writes = collections.defaultdict(set)
    for part in ("mail", "cloud"):
        for file in (Path(__file__).resolve().parents[1] / "app" / part).glob("*.py"):
            for name in re.findall(r'store\.put\(\s*"(\w+)"', file.read_text(encoding="utf-8")):
                writes[name].add(file.stem)
    shared = {name for name, files in writes.items() if len(files) > 1}
    assert shared <= {"also", "callback", "me", "news_n", "plan_asked", "round_about", "round_rang", "rounded", "settings", "talk", "ticks_asked"}, shared
