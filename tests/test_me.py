"""Your profile for letters (app/mail/me.py): resume, GitHub and your own site read into facts, and nothing in them that no source says."""

from __future__ import annotations

import base64
import json
import zlib

import pytest

from app.foundry.webtools import WebError
from app.mail import me, outreach
from app.mail.room import Mailroom
from app.mail.rules import MailError
from app.mail.store import MailStore
from tests.test_mail_cloud import Clock, Gmail

API = "https://api.github.com"
RESUME = """Sam Roy
B.Tech Computer Science, Delhi Technological University, 2023 - 2027, CGPA 8.9
+91 98765 43210 | sam@example.com
Backend intern at Bolt Labs: cut the time of the nightly report from 40 to 6 minutes with Go and PostgreSQL.
Winner, Smart India Hackathon 2025."""


class Web:
    def __init__(self):
        self.pages = {f"{API}/users/sam-roy": json.dumps({"name": "Sam Roy", "bio": "I build voice things"}),
                      f"{API}/users/sam-roy/repos?per_page=100&sort=pushed": json.dumps([
                          {"name": "fork", "fork": True, "description": "not mine"}, {"name": "notes", "language": "Markdown", "stargazers_count": 0},
                          {"name": "echo", "language": "Python", "stargazers_count": 31, "description": "A voice assistant"}]),
                      f"{API}/repos/sam-roy/echo/readme": json.dumps({"content": base64.b64encode(b"# Echo\n![badge](https://x/y.svg) [docs](https://x)\nAnswers in 0.4 s.\n```\ncode\n```").decode()}),
                      "https://sam.example": "<title>Sam Roy</title><p>I am Sam and I build backends that stay up at night so that people can sleep well.</p><a href='/projects'>Projects</a>",
                      "https://sam.example/projects": "<h1>Projects</h1><p>Tidepool, a queue that moved 2 million jobs in a week.</p>"}
        self.asked, self.spent = [], {}

    def markup(self, url, _key=""):
        self.asked.append(url)
        if url not in self.pages:
            raise WebError("That page answered with an error (404).")
        return self.pages[url]

    script = markup


class Model:
    def __init__(self, facts, name="Sam Roy"):
        self.said, self.asked = {"name": name, "facts": facts}, []

    def chat_json(self, messages, **_):
        self.asked.append(messages)
        return self.said


def pdf(text="resume", links=()):
    inside = zlib.compress(b"".join(b"<</URI (" + link.encode() + b")>>" for link in links))
    return b"%PDF-1.7\n1 0 obj <<>> stream\n" + inside + b"\nendstream\n" + text.encode()


def given(data, name="Sam_Resume.pdf"):
    return {"name": name, "data": base64.b64encode(data).decode()}


@pytest.fixture
def room(tmp_path):
    clock = Clock(1_800_000_000)
    store = MailStore(tmp_path, clock)
    room = Mailroom(store, Gmail(), lambda: room.brain, clock=clock)
    room.brain, room.web = Model([]), Web()
    room.outreach = outreach.Outreach(room, lambda: room.web, wait=True, read_pdf=lambda _data: RESUME)
    yield room
    store.close()


FACTS = ["Studies Computer Science at Delhi Technological University, from 2023 to 2027.", "Cut a nightly report at Bolt Labs from 40 to 6 minutes with Go and PostgreSQL.",
         "Built Echo, a voice assistant that answers in 0.4 s.", "Moved 2 million jobs in a week with Tidepool."]


def test_everything_you_gave_is_read_and_becomes_facts(room):
    room.brain.said["facts"] = [*FACTS, "Led a team of 12 at Google.", "Call Sam on +91 98765 43210.", "Speaks fluent Japanese at Kyoto level."]
    got = room.act("me_read", {"links": {"github": "sam-roy", "site": "sam.example", "linkedin": "in/sam-roy"}, "resume": given(pdf())})
    assert got["me_read"]["about"].split("\n") == FACTS  # a number, a phone number or a name that no source has is left out
    assert [(s["what"], s["ok"]) for s in got["me_read"]["sources"]] == [("Sam_Resume.pdf", True), ("GitHub", True), ("Your site", True)]
    assert got["me"]["about"].split("\n") == FACTS and got["me"]["resume"] == "Sam_Resume.pdf" and got["settings"]["name"] == "Sam Roy"
    asked = room.brain.asked[0][1]["content"]
    assert "98765" not in asked and "sam@example.com" not in asked  # a phone number and an address are not for a model
    assert "2023 - 2027" in asked and "Answers in 0.4 s." in asked and "badge" not in asked and "not mine" not in asked and "2 million jobs" in asked


def test_facts_you_changed_are_never_written_over(room):
    room.act("me", {"about": "I wrote this myself."})
    room.brain.said["facts"] = FACTS
    got = room.act("me_read", {"links": {"site": "sam.example"}})
    assert got["me_read"]["about"] and got["me"]["about"] == "I wrote this myself."


def test_the_links_in_your_resume_are_found(room):
    room.brain.said["facts"] = FACTS[:1]
    data = pdf(links=["https://github.com/sam-roy/echo", "https://www.linkedin.com/in/sam-roy-1a2b/", "https://bolt.example/", "https://samroy.dev"])
    room.web.pages["https://samroy.dev"] = room.web.pages["https://sam.example"]
    links = room.act("me_read", {"resume": given(data)})["me"]["links"]
    assert links == {"site": "", "github": "https://github.com/sam-roy", "linkedin": "https://www.linkedin.com/in/sam-roy-1a2b"}  # whose site it is needs your name
    room.act("settings", {"name": "Sam Roy"})
    assert room.act("me_read", {})["me"]["links"]["site"] == "https://samroy.dev"
    assert room.act("me", {"links": {"site": "", "github": "other", "linkedin": ""}})["me"]["links"]["github"] == "https://github.com/other"
    assert room.act("me_read", {})["me"]["links"]["github"] == "https://github.com/other"  # yours goes before the resume's


def test_a_page_built_by_scripts_is_read_from_its_scripts(room):
    room.web.pages["https://app.example"] = '<title>Sam</title><div id="root"></div><script type="module" src="/assets/index.js"></script><script src="https://cdn.elsewhere/x.js"></script>'
    room.web.pages["https://app.example/assets/index.js"] = 'const a="flex rounded-lg text-white px-4";t("h1",{children:"I build backends that stay up at night"});x(`Tidepool moved two million jobs in a week, it\\\'s fast`);y="function(e){return e}"'
    text = me.own_site(room.web, "https://app.example")
    assert "I build backends that stay up at night" in text and "Tidepool moved two million jobs in a week, it's fast" in text and "rounded" not in text and "return" not in text
    assert "https://cdn.elsewhere/x.js" not in room.web.asked


@pytest.mark.parametrize("p, why", [({}, "add your resume"), ({"links": {"github": "nobody"}}, "GitHub: could not be read: that page"), ({"resume": given(b"MZ")}, "PDF"), ({"links": {"site": "nope"}}, "looks like")])
def test_what_goes_wrong_is_said(room, p, why):
    with pytest.raises(MailError, match=why):
        room.act("me_read", p)


def test_a_server_cannot_read_a_pdf_but_reads_the_rest(room):
    room.outreach._read_pdf = None
    room.brain.said["facts"] = ["Built Echo, a voice assistant that answers in 0.4 s."]
    got = room.act("me_read", {"links": {"github": "sam-roy"}, "resume": given(pdf())})
    assert [(s["ok"], s["say"]) for s in got["me_read"]["sources"]][0] == (False, "a PDF can only be read on your Mac: open Mail there") and got["me"]["reads_pdf"] is False
    assert got["me"]["about"].startswith("Built Echo")


def test_your_facts_go_to_the_server_and_come_back(tmp_path):
    a, b = MailStore(tmp_path / "a"), MailStore(tmp_path / "b")
    room = Mailroom(a, Gmail(), lambda: None)
    room.act("me", {"about": "Built Echo.", "links": {"github": "sam-roy"}, "resume": given(pdf())})
    b.unpack(json.loads(json.dumps(a.pack())))
    there = Mailroom(b, Gmail(), lambda: None)
    assert there.outreach.me()["about"] == "Built Echo." and there.outreach.attachment({"attach": "Sam_Resume.pdf", "kind": "reply", "prospect": ""})[1].startswith(b"%PDF")
    a.close()
    b.close()
