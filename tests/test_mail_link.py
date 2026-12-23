"""A campaign that follows a Google Sheet (app/mail/link.py, outreach.py). Google, the web and the models are made up."""

from __future__ import annotations

import io
import json
import re
import urllib.error
from email.message import Message

import pytest

from app.integrations import google
from app.integrations.base import IntegrationError
from app.mail import link, outreach, sheet
from app.mail.room import MailError
from tests.test_outreach import ABOUT, DAY, GOAL, begin, desk, pass_time  # noqa: F401 - the fixture

DOC = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdefg"
URL = f"https://docs.google.com/spreadsheets/d/{DOC}/edit?gid=77#gid=77"
HEAD = ["Company", "Contact name", "Email", "Role", "Website", "Note"]


def row(name, **more):
    x = {"Company": name, "Email": f"careers@{name.lower()}.example", "Website": f"{name.lower()}.example", **more}
    return [x.get(h, "") for h in HEAD]


@pytest.fixture(autouse=True)
def _real_companies(monkeypatch):
    """The made-up companies of these tests end in .example, like the rows of the sample sheet that are left out."""
    monkeypatch.setattr(sheet, "EXAMPLES", re.compile("(?!)"))


class Book:
    """The sheet somebody else fills."""

    def __init__(self, d, *names):
        self.rows, self.fail, self.asked = [row(n) for n in names], None, []
        d.out.open_sheet = self.read

    def read(self, doc, gid="", sure=False):
        self.asked.append((doc, gid, sure))
        if self.fail:
            raise self.fail
        return {**sheet.pick([("Companies", [HEAD, *self.rows])], "Bangalore outreach", limit=link.DEEP), "gid": gid or "77"}


def names(d, cid):
    return [p["company"] for p in d.room.act("campaign", {"id": cid})["campaign"]["people"]]


def test_a_link_is_found_the_way_people_paste_one():
    assert link.find(f"see {URL} please")[1:] == (DOC, "77")
    assert link.find(f"docs.google.com/spreadsheets/u/1/d/{DOC}/edit")[1:] == (DOC, "")
    assert link.find("https://docs.google.com/document/d/abc") is None and link.find(None) is None


def test_the_page_sees_the_columns_first_and_then_only_new_companies_are_added(desk):  # noqa: F811
    book = Book(desk, "Acme", "Bolt")
    shown = desk.room.act("sheet", {"url": URL})["sheet"]
    kinds = [c["kind"] for c in shown["columns"]]
    assert kinds[0] == "company" and "address" in kinds
    cid = begin(desk, "", sheet={"kinds": kinds, "rows": shown["rows"]}, link={"url": shown["url"], "gid": shown["gid"], "name": shown["name"], "tab": shown["tab"], "kinds": {c["title"]: c["kind"] for c in shown["columns"]}})
    assert names(desk, cid) == ["Acme", "Bolt"]
    c = desk.room.state()["campaigns"][0]
    assert c["sheet"]["name"] == "Bangalore outreach" and c["sheet"]["url"].endswith(f"{DOC}/edit#gid=77") and c["sheet"]["problem"] == ""
    pass_time(desk, 2 * 3600)
    assert names(desk, cid) == ["Acme", "Bolt"] and book.asked[-1] == (DOC, "77", True)

    # Monday: two more, and the old ones stand there in other words
    book.rows = [row("ACME", Role="Something else"), *book.rows[1:], row("Cedar"), row("Delta")]
    pass_time(desk, 2 * 3600)
    assert names(desk, cid) == ["Acme", "Bolt", "Cedar", "Delta"]
    assert [t for t, _ in desk.told if "in your sheet" in t] == ["2 new companies in your sheet"]
    pass_time(desk, DAY)
    assert sorted(m["To"] for m, _ in desk.gmail.sent) == [f"careers@{n}.example" for n in ("acme", "bolt", "cedar", "delta")]


def test_rows_that_are_still_being_written_are_waited_for(desk):  # noqa: F811
    book = Book(desk, "Acme")
    cid = begin(desk, URL)
    assert names(desk, cid) == ["Acme"]  # the link alone, typed or said in the chat, is enough
    desk.clock.at += 3601
    book.rows.append(row("Bolt", Email="", Website=""))
    desk.room.step()
    book.rows[-1] = row("Bolt")
    desk.clock.at += 301
    desk.room.step()
    assert names(desk, cid) == ["Acme"]
    desk.clock.at += 301
    desk.room.step()
    assert names(desk, cid) == ["Acme", "Bolt"]
    assert {p["address"] for p in desk.room.act("campaign", {"id": cid})["campaign"]["people"]} == {"careers@acme.example", "careers@bolt.example"}


def test_an_address_you_changed_here_does_not_bring_the_old_one_back(desk):  # noqa: F811
    Book(desk, "Acme", "Bolt")
    cid = begin(desk, URL, start=False)
    p = desk.room.act("campaign", {"id": cid})["campaign"]["people"][1]
    desk.room.act("prospect", {"id": p["id"], "address": "priya@bolt.example"})
    pass_time(desk, 3 * 3600)
    assert names(desk, cid) == ["Acme", "Bolt"]


def test_it_goes_on_when_everybody_is_written_to_until_you_end_it(desk):  # noqa: F811
    book = Book(desk, "Acme")
    cid = begin(desk, URL, follow=0)
    pass_time(desk, 14 * DAY, every=1800)
    c = desk.room.state()["campaigns"][0]
    assert c["state"] == "running" and "every 10 minutes for new companies" in c["outlook"]
    book.rows.append(row("Bolt"))
    pass_time(desk, 2 * DAY, every=300)
    assert [m["To"] for m, _ in desk.gmail.sent] == ["careers@acme.example", "careers@bolt.example"]
    desk.room.act("campaign_end", {"id": cid})
    n = len(book.asked)
    pass_time(desk, DAY, every=1800)
    assert len(book.asked) == n and desk.room.state()["campaigns"][0]["sheet"] is None


def test_you_can_look_now_and_stop_following(desk):  # noqa: F811
    book = Book(desk, "Acme")
    cid = begin(desk, URL)
    book.rows.append(row("Bolt"))
    desk.room.act("campaign_sheet", {"id": cid})
    assert names(desk, cid) == ["Acme", "Bolt"] and desk.room.state()["campaigns"][0]["sheet"]["added"] == 1
    desk.room.act("campaign_sheet", {"id": cid, "off": True})
    book.rows.append(row("Cedar"))
    pass_time(desk, 3 * 3600)
    assert names(desk, cid) == ["Acme", "Bolt"]


def test_a_sheet_that_cannot_be_read_is_said_once_and_picked_up_again(desk):  # noqa: F811
    book = Book(desk, "Acme")
    cid = begin(desk, URL)
    book.fail = link.Locked("XENIO may not open that sheet yet")
    pass_time(desk, 5 * 3600)
    assert [t for t, _ in desk.told].count("I cannot read your sheet any more") == 1
    state = desk.room.state()
    assert state["campaigns"][0]["sheet"]["locked"] and any(x["kind"] == "sheet" and x["do"] == "allow" for x in state["digest"]["needs"])
    with pytest.raises(MailError, match="may not open"):
        desk.room.act("campaign_sheet", {"id": cid})
    book.fail = IntegrationError("Could not reach Google")
    pass_time(desk, 3600)
    book.fail = None
    book.rows.append(row("Bolt"))
    pass_time(desk, 2 * 3600)
    state = desk.room.state()
    assert names(desk, cid) == ["Acme", "Bolt"] and state["campaigns"][0]["sheet"]["problem"] == "" and not any(x["kind"] == "sheet" for x in state["digest"]["needs"])


def test_a_full_campaign_says_so_once(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sheet, "MAX_ROWS", 2)
    book = Book(desk, "Acme")
    cid = begin(desk, URL)
    book.rows += [row("Bolt"), row("Cedar")]
    pass_time(desk, 6 * 3600)
    assert names(desk, cid) == ["Acme", "Bolt"] and [t for t, _ in desk.told].count("“Internships” is full") == 1


def test_a_list_from_the_chat_takes_its_link_along_to_the_server(tmp_path):
    from app.mail.office import Office
    from app.mail.store import MailStore
    from tests.test_mail_cloud import Gmail

    o = Office(tmp_path, Gmail(), lambda: None, tell=lambda *a, **_k: None, changed=lambda: None, line=lambda _h: None)
    o.room.outreach.open_sheet = lambda *a: {**sheet.pick([("Companies", [HEAD, row("Acme"), row("Bolt")])], "Mine"), "gid": "77"}
    o.room.outreach.act("campaign_new", {"goal": GOAL, "about": ABOUT, "companies": URL})
    text = o._as_text(o.store._all("SELECT * FROM campaigns")[0])
    there = MailStore(tmp_path / "server")
    room = type(o.room)(there, Gmail(), lambda: None, lambda *a, **k: None)
    room.outreach.act("campaign_new", json.loads(json.dumps(text)))
    kept = there.get(f"sheet_{there._all('SELECT id FROM campaigns')[0]['id']}")
    assert kept["doc"] == DOC and kept["seen"] == ["careers@acme.example", "careers@bolt.example"] and kept["name"] == "Mine"
    o._seen = {"on": True, "campaigns": []}  # it says nothing of sheets
    o.link = {"host": "x"}
    with pytest.raises(MailError, match="Update the server"):
        o._there("campaign_add", {"id": "K", "link": {"url": URL}})
    o.store.close()
    there.close()


def test_the_name_in_your_resume_goes_to_the_server_too(tmp_path):
    from app.mail.office import Office
    from tests.test_mail_cloud import Gmail

    o, sent = Office(tmp_path, Gmail(), lambda: None, tell=lambda *a, **_k: None, changed=lambda: None, line=lambda _h: None), []
    o.link, there = {"host": "x"}, {"on": True, "campaigns": [], "settings": {"name": ""}}

    def ask(_method, path, body=None, _timeout=0):
        if path == "/api/mail":
            sent.append(body)
            there["settings"] = {"name": body["name"]}
            return dict(there)
        return {"mail": dict(there)} if path == "/api/mac" else {}

    o._ask = ask
    o.hello()
    assert sent == []  # nobody knows it yet
    o._named = False
    o.store.put("settings", {"name": "Sam Roy"})
    o.hello()
    o.hello()
    assert sent == [{"name": "Sam Roy", "op": "settings"}]
    there["settings"] = {"name": ""}  # taken away by you
    o.hello()
    assert len(sent) == 1
    o.store.close()


# ---- Google ----

class Client:
    def __init__(self, answers, scopes=(google.SHEETS_SCOPE,)):
        self.answers, self.asked = answers, []
        self.auth = type("Auth", (), {"has_scope": lambda _s, x: x in scopes, "load": lambda _s: {"client_id": "4242-x.apps", "account": "me@example.com"}, "access_token": lambda _s, **_k: "secret-token"})()

    def get(self, url, params=None):
        self.asked.append((url, params))
        got = self.answers[0 if not url.endswith("batchGet") else 1]
        if isinstance(got, Exception):
            raise got
        return got


BOOK = {"properties": {"title": "Bangalore outreach"}, "sheets": [{"properties": {"title": "Companies"}}, {"properties": {"sheetId": 77, "title": "How to fill it in"}}, {"properties": {"sheetId": 9, "title": "Old", "hidden": True}}]}


def test_the_right_tab_is_taken_also_when_the_link_shows_another():
    how = [["Column", "Needed?", "What to put there"], ["Company", "Yes", "The name"]]
    c = Client([BOOK, {"valueRanges": [{"values": how}, {"values": [HEAD, row("Acme"), ["Bolt"]]}]}])
    got = link.read(c, DOC, "77")
    assert got["gid"] == "0" and got["tab"] == "Companies" and got["name"] == "Bangalore outreach" and [r[0] for r in got["rows"]] == ["Acme", "Bolt"]
    assert c.asked[1][1]["ranges"] == ["'How to fill it in'!A1:AN3000", "'Companies'!A1:AN3000"]
    c = Client([BOOK, {"valueRanges": [{"values": [HEAD, row("Acme")]}]}])
    assert link.read(c, DOC, "0", True)["gid"] == "0" and c.asked[1][1]["ranges"] == ["'Companies'!A1:AN3000"]
    with pytest.raises(MailError, match="not in that sheet any more"):
        link.read(Client([BOOK, {}]), DOC, "5", True)


class Answer(io.BytesIO):
    def __init__(self, text, kind="text/csv", file=""):
        super().__init__(text.encode())
        self.headers = Message()
        self.headers["Content-Type"] = kind
        if file:
            self.headers["Content-Disposition"] = f"attachment; filename=\"x.csv\"; filename*=UTF-8''{file}"


def test_a_sheet_that_everybody_may_see_needs_no_permission(monkeypatch):
    asked = []

    def opened(req, timeout=0):
        asked.append((req.full_url, dict(req.headers)))
        return Answer("Column,Needed?\nCompany,Yes\n" if "gid=77" in req.full_url else "Company,Email\nAcme,careers@acme.example\n", file="My%20list%20-%20Companies.csv")

    monkeypatch.setattr(link, "URLOPEN", opened)
    got = link.read(Client([], scopes=()), DOC, "77")
    assert got["name"] == "My list" and got["rows"] == [["Acme", "careers@acme.example"]] and len(asked) == 2 and not any("Authorization" in h for _, h in asked)


@pytest.mark.parametrize("answer, error, words", [
    (urllib.error.HTTPError("u", 401, "no", Message(), None), link.Locked, "may not open"), (Answer("<html>", "text/html"), link.Locked, "may not open"),
    (urllib.error.HTTPError("u", 404, "no", Message(), None), MailError, "no sheet behind"), (urllib.error.URLError("down"), IntegrationError, "Could not reach"), (Answer("\n"), MailError, "empty")])
def test_why_a_sheet_cannot_be_read(monkeypatch, answer, error, words):
    def opened(_req, timeout=0):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(link, "URLOPEN", opened)
    with pytest.raises(error, match=words):
        link.read(None, DOC)


@pytest.mark.parametrize("said, words", [
    ("Google refused the request (HTTP 403: Google Sheets API has not been used in project 4242 before or it is disabled).", "press Enable"),
    ("Google refused the request (HTTP 403: The caller does not have permission).", "me@example.com cannot open"), ("Google request failed (HTTP 404: Requested entity was not found.).", "cannot open"),
    ("Google request failed (HTTP 400: This operation is not supported for this document).", "Save as Google Sheets")])
def test_what_you_can_do_about_it_is_said(monkeypatch, said, words):
    def refused(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 401, "no", Message(), None)

    monkeypatch.setattr(link, "URLOPEN", refused)
    with pytest.raises(MailError, match=words):
        link.read(Client([IntegrationError(said)]), DOC)


def test_the_sign_in_is_never_shown_outside_google():
    guard, req = link._InsideGoogle(), link.urllib.request.Request("https://docs.google.com/x", headers={"Authorization": "Bearer s"})
    assert guard.redirect_request(req, None, 307, "", Message(), "https://doc-0c-sheets.googleusercontent.com/export/a")
    for bad in ("https://evil.example/", "http://docs.google.com/x", "https://notgoogle.com/"):
        with pytest.raises(urllib.error.HTTPError):
            guard.redirect_request(req, io.BytesIO(), 307, "", Message(), bad)


def test_looking_twice_at_once_adds_nobody_twice(desk):  # noqa: F811
    import threading

    book = Book(desk, "Acme")
    cid = begin(desk, URL)
    book.rows.append(row("Bolt"))
    c = desk.store.one("campaigns", cid)
    all_ = [threading.Thread(target=desk.out._look_in, args=(c, True)) for _ in range(6)]
    for t in all_:
        t.start()
    for t in all_:
        t.join()
    assert names(desk, cid) == ["Acme", "Bolt"] and isinstance(desk.out, outreach.Outreach)
