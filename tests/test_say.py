"""What you ask about your outreach (app/mail/say.py): answered at once, from what happened, and never for a question about something else."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import datetime

import pytest

from app.fastpath import FastPath
from app.mail import say
from app.mail.office import known
from tests.test_outreach import DAY, IST, answer, begin, desk, from_sheet, pass_time  # noqa: F401 - the made-up companies

ROWS = [["Company", "Contact name", "Email", "Role"], ["Acme", "Priya Sharma", "priya@acme.example", "Backend intern"], ["Bolt", "", "hr@bolt.example", "Data intern"], ["Cedar", "", "hr@cedar.example", ""],
        ["Nowhere Ltd", "", "", ""]]


def ask(d, text):
    return say.reply(text, lambda: known(d.store, d.room, False))


@pytest.fixture
def busy(desk):  # noqa: F811
    from_sheet(desk, ROWS)
    pass_time(desk, 5 * 3600)
    answer(desk, "a1", "Acme", verdict={"stance": "question", "summary": "Priya asks when you can start.", "reply": "Thank you! I can start in May.\nSam"})
    answer(desk, "a2", "Bolt", verdict={"stance": "no", "summary": "They have no internships", "reply": "", "needs_reply": False})
    return desk


@pytest.mark.parametrize("text", ["who replied?", "Has anyone answered yet?", "any new replies from the companies", "did any HR reply", "who answered my cold mails?", "which companies responded"])
def test_who_answered(busy, text):
    said = ask(busy, text)
    assert said.startswith("2 companies answered.") and "Acme, today: Priya asks when you can start." in said and "Bolt, today: They have no internships." in said
    assert said.endswith("My reply to Acme is ready for your yes.")


@pytest.mark.parametrize("text", ["how is my outreach going?", "what's the status of the cold emails", "give me an update on my campaign, any news?", "how are the company mails going"])
def test_how_it_goes(busy, text):
    said = ask(busy, text)
    assert "Internships: I wrote to 3 of 4, and 2 answered: Acme has a question and Bolt said no. 1 reply is ready for your yes." in said and "Waiting for you: 1 without an address I could find." in said


@pytest.mark.parametrize("text, part", [
    ("what did Acme say?", "I wrote to Priya Sharma at Acme today about the Backend intern role. They answered today: Priya asks when you can start. My reply is ready for your yes, on the Mail page."),
    ("Did Priya Sharma reply?", "I wrote to Priya Sharma at Acme"), ("has bolt answered yet?", "They answered today: They have no internships. I will not write to them again."),
    ("any news from Cedar?", "I wrote to Cedar today. No answer yet. I follow up on Sunday if they stay quiet."), ("did you write to Nowhere Ltd?", "I have not written to Nowhere Ltd yet: XENIO did not find its own website."),
    ("what about Cedar", "No answer yet"),
])
def test_one_company(busy, text, part):
    assert part in ask(busy, text)


@pytest.mark.parametrize("text", [
    "start my outreach", "make a campaign for internships", "write a cold email to Acme", "please pause the outreach campaign", "who answered on whatsapp?", "what did the president say?", "did it rain yesterday?",
    "what about dinner", "play cold mail by whoever", "what is cold email deliverability and how do I set up SPF for my domain when I have three mailboxes and a very long list of people that I want to reach by next week?",
    "did you like Acme's instagram post", "how are you?", "what does this error say"])
def test_other_questions_are_left_alone(busy, text):
    assert ask(busy, text) == ""


def test_before_there_is_anything(desk):  # noqa: F811
    assert ask(desk, "who replied?") == "" and "There is no outreach yet" in ask(desk, "how is my outreach going?")
    begin(desk, start=False)
    assert "Ready to write to 4 companies." in ask(desk, "status of my campaign") and "waits for you to press Start" in ask(desk, "what about Acme")
    assert ask(desk, "who replied?") == ""


def test_the_story_of_one_who_stayed_quiet(desk):  # noqa: F811
    begin(desk, "Acme")
    pass_time(desk, 25 * DAY, 3600)
    assert ask(desk, "any news from Acme?") == "I wrote to Acme on 23 December and followed up twice, the last time on 4 January. They have not answered, and I do not write again."


def test_days_are_said_the_way_people_say_them():
    now = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    assert [say.day(now.timestamp() + n * 86400, now) for n in (-9, -2, -1, 0, 1, 3)] == ["on 14 December", "on Monday", "yesterday", "today", "tomorrow", "on Saturday"]


def test_the_chat_answers_without_the_model(busy, tmp_path):
    from app.safety.policy import PathPolicy

    fast = FastPath(PathPolicy(workspace=tmp_path))
    fast.outreach = lambda text: ask(busy, text)
    reply = asyncio.run(fast.handle("who replied to my mails?"))
    assert reply.ok and reply.text.startswith("2 companies answered.")
    fast.outreach = lambda _text: 1 / 0
    assert asyncio.run(fast._outreach("who replied?")) is None


# ---- the chat's tool ----

@pytest.fixture
def tool(tmp_path, monkeypatch):
    from app.integrations import base
    from app.safety.policy import PathPolicy
    from app.tools import personal
    from app.tools.base import ToolContext

    monkeypatch.setattr(base, "data_dir", lambda: tmp_path / "data")
    ctx = ToolContext(paths=PathPolicy(workspace=tmp_path))
    return lambda **args: personal.outreach(args, ctx)


def test_the_tool_takes_the_whole_sheet_and_tells_about_one_company(tool, tmp_path):
    path = tmp_path / "hr list.csv"
    out = io.StringIO()
    csv.writer(out).writerows([["Company", "HR", "Mail"], *([f"Firm {i}", "", f"hr@firm{i}.co"] for i in range(120))])
    path.write_text(out.getvalue())
    made = tool(action="create", goal="An internship", about="A student.", file=str(path))
    assert made.success and "120 people" in made.message and "NOTHING is sent yet" in made.message
    assert "Ready" in tool(action="status").message or "looking up" in tool(action="status").message
    assert "I am still looking up where to write to Firm 7." == tool(action="status", company="firm 7").message
    assert "in none of the campaigns" in tool(action="status", company="Zed").message
    assert not tool(action="create", goal="x", about="y", file=str(tmp_path / "none.csv")).success


def test_a_secret_file_is_not_a_sheet(tmp_path):
    from app.safety.policy import PathPolicy, classify_tool_call

    paths = PathPolicy(workspace=tmp_path, home=tmp_path)
    assert classify_tool_call("xenio_outreach", {"action": "create", "file": str(tmp_path / ".ssh/id_rsa")}, paths).blocked
    assert not classify_tool_call("xenio_outreach", {"action": "create", "file": str(tmp_path / "Downloads/list.xlsx")}, paths).blocked


def test_a_sheet_in_the_chat_is_read_and_says_how_to_use_it_whole(tmp_path):
    from app.foundry.deliverables import make_spreadsheet
    from app.ui.uploads import Uploads

    make_spreadsheet(tmp_path / "a.xlsx", [{"name": "HR", "rows": [["Company", "Mail ID"], ["Acme", "p@acme.co"]]}])
    up = Uploads(tmp_path / "up", nabh_factory=lambda: None)
    info = up.get(up.save("a.xlsx", (tmp_path / "a.xlsx").read_bytes())["id"])
    read = up.read(info)
    assert info["kind"] == "sheet" and "Acme | p@acme.co" in read["text"] and "xenio_outreach action=create" in read["note"]
    plain = up.read(up.get(up.save("b.csv", b"day,steps\nMon,4000\n")["id"]))
    assert "xenio_outreach" not in plain["note"]

