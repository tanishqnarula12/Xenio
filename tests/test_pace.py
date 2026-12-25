"""Pace (2026-12-25, the learner: "I will know my level of discipline and read my own patterns, how I am doing at DSA")."""

import asyncio
from datetime import datetime, timedelta

import pytest

from app.teacher import dsa as dsa_module
from app.teacher.dsa import DsaCoach, parse_dsa_command
from app.teacher.engine import Teacher
from app.teacher.pace import describe_pace, pace
from app.teacher.store import LearningStore

TODAY = datetime(2026, 12, 25, 12, 0)  # a Friday


@pytest.fixture
def coach(tmp_path):
    return DsaCoach(Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: None), clock=lambda: TODAY.timestamp())


def solve(coach, ago, hour=20, level="Easy", hints=0, seconds=600, tries=1, title="Crates"):
    """A solve so many days ago, with the submissions before it."""
    at = TODAY.replace(hour=hour) - timedelta(days=ago)
    stamp = at.strftime("%Y-%m-%dT%H:%M:%S")
    coach.store.execute("INSERT INTO dsa_problems (day, kind, stage, concept, level, title, body, checks, status, hints_used, solved_at, created, points, solve_seconds) "
                        "VALUES (?, 'extra', 'arrays', 'Arrays: Counting', ?, ?, '{}', '[]', 'solved', ?, ?, ?, 10, ?)", (stamp[:10], level, title, hints, stamp, stamp, seconds))
    pid = coach.store.one("SELECT MAX(id) AS n FROM dsa_problems")["n"]
    for i in range(tries):
        send(coach, pid, at - timedelta(seconds=tries - 1 - i), i == tries - 1)
    return pid


def send(coach, pid, at, ok):
    coach.store.execute("INSERT INTO dsa_submissions (problem_id, at, language, passed, total, accepted, counted, verdict) VALUES (?, ?, 'python', 1, 1, ?, ?, '')",
                        (pid, at.strftime("%Y-%m-%dT%H:%M:%S"), int(ok), int(ok)))


def kinds(p):
    return {x["kind"]: x for x in p["patterns"]}


def test_nothing_on_the_record_and_the_first_days_are_said_plainly(coach):
    assert pace(coach) == {"started": False, "goal": 1} and "first DSA problem" in describe_pace(pace(coach))
    solve(coach, 1)
    solve(coach, 2)
    p = pace(coach)
    assert p["started"] and p["early"] and p["score"] is None and p["level"] == "" and p["days_needed"] == 3 and p["patterns"] == []
    assert "3 more days" in describe_pace(p)


def test_a_perfect_run_and_a_broken_one(coach):
    for ago in range(1, 29):
        solve(coach, ago)
    coach.store.execute("INSERT INTO dsa_resolve (problem_id, due, last, done) SELECT id, '2027-01-01', '2026-12-20T10:00:00', 0 FROM dsa_problems")
    p = pace(coach)
    assert p["score"] == 100 and p["level"] == "Disciplined" and p["window"] == 28 and p["change"] == 0 and p["next"] == "Keep doing exactly this."
    assert [x["key"] for x in p["parts"]] == ["days", "breaks", "own", "again"]  # today is not over: it is not a missed day
    coach.store.execute("DELETE FROM dsa_problems WHERE solved_at >= '2026-12-15'")
    coach.store.execute("DELETE FROM dsa_submissions WHERE at >= '2026-12-15'")
    p = pace(coach)
    days = {x["key"]: x for x in p["parts"]}
    assert days["days"]["text"] == "Goal met on 18 of 28 days" and days["breaks"]["score"] == 0 and "10 days" in days["breaks"]["text"]
    assert p["score"] < 70 and p["change"] < 0 and kinds(p)["break"]["title"] == "10 days off right now" and p["patterns"][0]["kind"] == "break"


def test_a_lifeline_is_no_break_but_no_day_either(coach):
    for ago in (1, 2, 4, 5, 6, 7):
        solve(coach, ago)
    assert "Longest break: 1 day" in str(pace(coach)["parts"])
    coach.store.execute("INSERT INTO dsa_lifelines (day, used) VALUES ('2026-12-22', '2026-12-23T09:00:00')")
    parts = {x["key"]: x for x in pace(coach)["parts"]}
    assert parts["breaks"]["score"] == 100 and parts["days"]["text"] == "Goal met on 6 of 7 days"


def test_help_and_overdue_re_solves_cost(coach):
    for ago in range(1, 9):
        solve(coach, ago, hints=ago % 2)
    p = {x["key"]: x for x in pace(coach)["parts"]}
    assert p["own"]["text"] == "4 of 8 solves with no hint, fix or solution" and p["own"]["score"] == 50
    assert p["again"]["score"] == 0 and "7 overdue" in p["again"]["text"]  # the one from yesterday is due today, not late
    assert "overdue" in pace(coach)["next"]


def test_patterns_need_enough_behind_them(coach):
    for ago in range(1, 8):
        solve(coach, ago)
    assert "time" not in kinds(pace(coach)) and "weekday" not in kinds(pace(coach)) and "speed" not in kinds(pace(coach))


def test_when_you_practise(coach):
    for ago in range(1, 29):
        when = TODAY - timedelta(days=ago)
        if when.weekday() == 6 and ago > 7:
            continue  # Sundays are missed, all but the last
        solve(coach, ago, hour=23 if ago % 2 else 8, tries=3 if ago % 2 else 1, seconds=1800 if ago > 14 else 900)
    found = kinds(pace(coach))
    assert found["time"]["title"] == "You are a night coder" and "Mornings go better: 100%" in found["time"]["text"]
    assert found["late"]["good"] is False and "after 11 pm" in found["late"]["text"]
    assert any(x["title"] == "Sundays slip" and "1 of 4" in x["text"] for x in pace(coach)["patterns"])
    assert found["speed"]["good"] is True and "About 15 min each lately, 30 min at the start." == found["speed"]["text"]
    assert found["back"]["good"] is True
    hours = {h["name"]: h for h in pace(coach)["hours"]}
    assert hours["night"]["sent"] > hours["morning"]["sent"] > 0 and hours["afternoon"]["sent"] == 0
    assert all(d["of"] == 4 for d in pace(coach)["weekday"])


def test_the_pace_itself_and_what_is_left(coach):
    for ago in range(1, 15):
        solve(coach, ago)
    coach.import_sheet("Mine", "Two Sum\nThree Sum\nFour Sum")
    p = pace(coach)
    assert p["per_week"] == pytest.approx(7 * 14 / 15, abs=0.05) and p["xp_per_week"] == 65 and p["left"][0] == {"name": "Mine", "left": 3} and p["left"][-1]["name"] == "Interview classics"
    assert p["weeks"][-1]["from"] == "2026-12-21" and sum(w["solved"] for w in p["weeks"]) == 14


def test_the_day_and_the_year_know_a_lifeline(coach):
    """2026-12-25: "the heatmap of profile is not showing lifeline"."""
    solve(coach, 4)
    coach.store.execute("INSERT INTO dsa_lifelines (day, used) VALUES ('2026-12-22', '2026-12-23T09:00:00')")
    year = {d["day"]: d for d in coach.profile()["year"]}
    assert year["2026-12-22"] == {"day": "2026-12-22", "solved": 0, "saved": True} and "saved" not in year["2026-12-21"] and len(year) == 365
    assert coach.day("2026-12-22")["lifeline"] == "2026-12-23" and coach.day("2026-12-21")["lifeline"] == ""


@pytest.mark.parametrize("said", ["what's my dsa pace", "my DSA pace", "show me my dsa pace please", "how disciplined am I in DSA?", "my dsa discipline", "what is my leetcode pace"])
def test_it_can_be_asked_for(said):
    assert parse_dsa_command(said) == {"action": "pace"}


@pytest.mark.parametrize("said", ["what's my pace", "how is my running pace", "play dsa pace song", "how disciplined was Gandhi"])
def test_other_paces_are_left_alone(said):
    assert parse_dsa_command(said) is None


def test_the_chat_answers_without_a_model_and_the_tool_only_reads(coach, monkeypatch):
    from app.fastpath import FastPath
    from app.safety.policy import PathPolicy, RiskLevel, classify_teach_tool
    from app.tools import teacher as teacher_tool

    for ago in range(1, 9):
        solve(coach, ago)
    monkeypatch.setattr(dsa_module, "_coach", coach)
    reply = asyncio.run(FastPath(PathPolicy(workspace=coach.store.path.parent)).handle("what's my dsa pace"))
    assert reply.ok and reply.attachments == [{"kind": "dsa_pace", "id": "pace"}] and reply.text.startswith("Your DSA discipline is ")
    assert "out of 100" in reply.text and "Goal met on 8 of 8 days" in reply.text
    teacher_tool.install(coach.teacher)
    try:
        assert "out of 100" in teacher_tool.teach({"action": "dsa_pace"}, None).data["pace"]
    finally:
        teacher_tool.install(None)
    assert classify_teach_tool({"action": "dsa_pace"}).level == RiskLevel.READ
