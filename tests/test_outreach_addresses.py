"""Wrong addresses (app/mail/outreach.py): found out before a letter goes, replaced from the company's website, left out, or deleted by you."""

from __future__ import annotations

import io
import json

import pytest

from app.foundry.webtools import WebTools
from app.mail import lookup, office
from app.mail.room import MailError
from tests.test_outreach import DAY, begin, bounce, desk, from_sheet, pass_time, people  # noqa: F401


def to(d):
    return [m["To"] for m, _ in d.gmail.sent]


def test_an_address_that_the_website_shows_is_kept_and_another_shared_one_is_put_right(desk):  # noqa: F811
    cid = begin(desk, "Acme, careers@acme.example\nBolt, hr@bolt.example")
    who = people(desk, cid)
    assert (who["Acme"]["address"], who["Acme"]["proof"], who["Acme"]["former"]) == ("careers@acme.example", "site", "")
    assert (who["Bolt"]["address"], who["Bolt"]["proof"], who["Bolt"]["former"]) == ("careers@bolt.example", "site", "hr@bolt.example")


def test_a_persons_own_address_stays_and_is_written_to_last(desk):  # noqa: F811
    begin(desk, "Acme, maya@acme.example\nBolt, careers@bolt.example")
    pass_time(desk, DAY)
    assert to(desk) == ["careers@bolt.example", "maya@acme.example"]


def test_a_domain_without_mail_is_left_out_and_the_letter_never_written(desk):  # noqa: F811
    desk.web.takes_mail = lambda domain: domain != "nowhere.example"
    cid = begin(desk, "Nowhere, careers@nowhere.example\nBolt, careers@bolt.example")
    pass_time(desk, DAY)
    one = people(desk, cid)["Nowhere"]
    assert one["state"] == "skipped" and one["why"] == "the address careers@nowhere.example is wrong: nowhere.example does not take email" and to(desk) == ["careers@bolt.example"]
    assert "I left out 1 with a wrong address." in desk.out.recap(desk.clock() - DAY)
    desk.room.act("prospect", {"id": one["id"], "back": True})  # you know better
    pass_time(desk, DAY)
    assert "careers@nowhere.example" in to(desk)


def test_a_website_that_does_not_answer_leaves_nobody_out(desk):  # noqa: F811
    desk.web.down = True
    cid = begin(desk, "Acme, careers@acme.example")
    assert (people(desk, cid)["Acme"]["state"], people(desk, cid)["Acme"]["proof"]) == ("ready", "away")


def test_letters_that_were_ready_before_the_update_are_looked_at_before_they_go(desk):  # noqa: F811
    cid = begin(desk, "Acme, careers@acme.example\nBolt, careers@bolt.example")
    desk.store._do("UPDATE prospects SET proof='', address='hr@acme.example' WHERE company='Acme'")
    pass_time(desk, DAY)
    assert sorted(to(desk)) == ["careers@acme.example", "careers@bolt.example"] and people(desk, cid)["Acme"]["former"] == "hr@acme.example"


def test_a_letter_that_came_back_goes_once_more_to_another_address_and_no_further(desk):  # noqa: F811
    desk.web.pages["https://acme.example/careers"] += "<p>hello@acme.example, jobs@acme.example</p>"
    cid = begin(desk, "Acme")
    pass_time(desk, 3600)
    assert to(desk) == ["careers@acme.example"]
    asked = len(desk.model.asked)
    bounce(desk, "b1", "Acme")
    pass_time(desk, DAY)
    one = people(desk, cid)["Acme"]
    assert to(desk) == ["careers@acme.example", "jobs@acme.example"] and one["former"] == "careers@acme.example" and one["state"] == "sent"
    assert len(desk.model.asked) == asked  # the same letter: nobody has read it
    bounce(desk, "b2", "Acme")
    pass_time(desk, DAY)
    assert len(to(desk)) == 2 and people(desk, cid)["Acme"]["state"] == "bounced"


def test_second_tries_still_count_towards_the_pause(desk):  # noqa: F811
    for name in ("acme", "bolt", "cedar"):
        desk.web.pages[f"https://{name}.example/careers"] += f"<p>jobs@{name}.example</p>"
    begin(desk)
    pass_time(desk, DAY)
    for i, name in enumerate(("Acme", "Bolt", "Cedar")):
        bounce(desk, f"b{i}", name)
        pass_time(desk, 300)
    assert desk.room.state()["campaigns"][0]["state"] == "paused"


def test_when_guessed_addresses_come_back_the_others_of_that_kind_are_left_out(desk):  # noqa: F811
    names = [f"Firm{i}" for i in range(8)]
    for n in names:
        desk.web.company(f"{n.lower()}.example", n)
    cid = begin(desk, "Acme, careers@acme.example\n" + "\n".join(f"{n}, careers@{n.lower()}.example" for n in names), per_day=30)
    pass_time(desk, 5400, 60)
    gone = [p["company"] for p in people(desk, cid).values() if p["step"] and p["company"] != "Acme"]
    assert 2 <= len(gone) < 8 and to(desk)[0] == "careers@acme.example"
    bounce(desk, "b1", gone[0])
    assert not [p for p in people(desk, cid).values() if p["state"] == "skipped"]
    before = len(to(desk))
    bounce(desk, "b2", gone[1])
    left = [p for p in people(desk, cid).values() if p["state"] == "skipped"]
    assert len(left) == 9 - before and "others like it came back" in left[0]["why"] and people(desk, cid)["Acme"]["state"] == "sent"
    assert any(t.startswith("I left out") for t, _ in desk.told)


def test_an_address_that_failed_once_is_not_tried_in_the_next_campaign(desk):  # noqa: F811
    desk.web.company("acme.example", "Acme", "careers@acme.example")
    begin(desk, "Acme, careers@acme.example")
    pass_time(desk, 3600)
    bounce(desk, "b1", "Acme")
    cid = begin(desk, "Acme, careers@acme.example\nBolt")
    assert people(desk, cid)["Acme"]["state"] == "skipped" and "came back before" in people(desk, cid)["Acme"]["why"]


# ---- deleting ----


def skipped(d, *names, companies="Acme\nBolt\nCedar\nDelta"):
    cid = begin(d, companies, start=False)
    who = people(d, cid)
    for n in names:
        d.room.act("prospect", {"id": who[n]["id"], "skip": True})
    return cid, who


def test_deleted_companies_leave_every_list_and_undo_brings_them_back(desk):  # noqa: F811
    cid, who = skipped(desk, "Acme", "Bolt")
    ids = [who["Acme"]["id"], who["Bolt"]["id"]]
    left = desk.room.act("prospect_delete", {"id": cid, "ids": ids})["campaign"]["people"]
    assert [p["company"] for p in left] == ["Cedar", "Delta"] and [p["company"] for p in desk.out.people()] == ["Cedar", "Delta"]
    n = desk.room.state()["campaigns"][0]["numbers"]
    assert (n["all"], n["skipped"]) == (2, 0)
    back = desk.room.act("prospect_delete", {"id": cid, "ids": ids, "back": True})["campaign"]["people"]
    assert len(back) == 4


def test_only_who_is_out_of_it_can_be_deleted_and_only_from_their_own_campaign(desk):  # noqa: F811
    cid, who = skipped(desk, "Acme")
    with pytest.raises(MailError, match="skipped"):
        desk.room.act("prospect_delete", {"id": cid, "ids": [who["Bolt"]["id"]]})
    left = desk.room.act("prospect_delete", {"id": cid, "ids": [who["Acme"]["id"], who["Bolt"]["id"], "nonsense"]})["campaign"]["people"]
    assert "Bolt" in [p["company"] for p in left] and len(left) == 3
    other = begin(desk, "Zen Works", start=False)
    with pytest.raises(MailError):
        desk.room.act("prospect_delete", {"id": other, "ids": [who["Acme"]["id"]]})


def test_a_deleted_one_who_came_back_never_returns_with_the_list_but_a_skipped_one_may(desk):  # noqa: F811
    cid = begin(desk, "Acme, careers@acme.example\nBolt, careers@bolt.example\nCedar", per_day=1)
    pass_time(desk, 3600)
    sent = next(p for p in people(desk, cid).values() if p["step"])
    bounce(desk, "b1", sent["company"])
    pass_time(desk, 600)
    rest = next(p for p in people(desk, cid).values() if p["state"] == "ready")
    desk.room.act("prospect", {"id": rest["id"], "skip": True})
    desk.room.act("prospect_delete", {"id": cid, "ids": [sent["id"], rest["id"]]})
    assert desk.out._add(cid, [{**dict.fromkeys(("person", "title", "role", "site", "note"), ""), "company": rest["company"], "address": rest["address"]}]) == 0  # the sheet it follows
    desk.room.act("campaign_add", {"id": cid, "companies": f"{rest['company']}, {rest['address']}"})  # you
    assert rest["company"] in people(desk, cid)
    with pytest.raises(MailError, match="no new company"):
        desk.room.act("campaign_add", {"id": cid, "companies": f"{sent['company']}, {sent['address']}"})
    assert len(to(desk)) == 1 and len(desk.out.sent_since(0)) == 1  # the day's limit still knows of it


def test_the_mac_forgets_whom_you_deleted_on_the_server(desk):  # noqa: F811
    cid, who = skipped(desk, "Acme")
    since = desk.clock()
    desk.clock.at += 10
    desk.room.act("prospect_delete", {"id": cid, "ids": [who["Acme"]["id"]]})
    news = desk.out.people(since)
    assert [p["company"] for p in news if p["gone"]] == ["Acme"]

    class Mac:
        store, _seen = desk.store, {"campaigns": [{"id": cid}]}

    desk.store.put("people_there", {"at": 1, "rows": {who["Acme"]["id"]: {"id": who["Acme"]["id"], "campaign": cid}, "P2": {"id": "P2", "campaign": cid}}})
    office.Office._keep_people(Mac(), {"people": [p for p in news if p["gone"]], "people_at": 2})
    assert list(desk.store.get("people_there")["rows"]) == ["P2"]


# ---- reading the web ----


def test_addresses_that_cloudflare_hides_are_read():
    key, mail = 0x5A, "jobs@acme.example"
    code = f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in mail)
    page = f'<a href="/cdn-cgi/l/email-protection#{code}"><span data-cfemail="{code}">[email&#160;protected]</span></a>'
    assert lookup.shown([page]) == {mail} and lookup.pick_address([page], "acme.example", True) == mail
    assert lookup.shown(['<i data-cfemail="0123456789a"></i>']) == set()


@pytest.mark.parametrize(("said", "takes"), [({"Status": 0, "Answer": [{"type": 15, "data": "1 mx.acme.example."}]}, True), ({"Status": 3}, False), ({"Status": 0, "Answer": [{"type": 15, "data": "0 ."}]}, False), ({"Status": 0}, None), ("<html>", None), ([], None)])
def test_whether_a_domain_takes_mail(said, takes):
    class Answer(io.BytesIO):
        headers = {"Content-Type": "application/json"}

    asked = []
    web = WebTools(opener=lambda request, timeout=0: asked.append(request.full_url) or Answer((said if isinstance(said, str) else json.dumps(said)).encode()))
    assert web.takes_mail("acme.example") is takes and asked == ["https://dns.google/resolve?type=MX&name=acme.example"]


def test_a_sheet_of_people_keeps_its_order_among_those_on_the_website(desk):  # noqa: F811
    from_sheet(desk)
    pass_time(desk, 6 * 3600)
    assert to(desk) == ["priya@acme.example", "hr@bolt.example"]
