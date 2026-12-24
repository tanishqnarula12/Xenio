"""The DSA coach (app/teacher/dsa.py, 2026-12-08)."""

import asyncio
import json
from datetime import datetime

import pytest

from app.teacher import dsa as dsa_module
from app.teacher import sandbox
from app.teacher.dsa import DsaCoach, describe, parse_dsa_command
from app.teacher.engine import TeachError, Teacher
from app.teacher.store import LearningStore

DAY = 86400


class Clock:
    def __init__(self, at="2026-12-08 10:00"):
        self.now = datetime.strptime(at, "%Y-%m-%d %H:%M").timestamp()

    def __call__(self):
        return self.now


def program(fn):
    """A 'program' the fake sandbox can run: its code is a key, its behaviour a Python function of stdin."""
    key = f"#prog-{id(fn)}"
    PROGRAMS[key] = fn
    return key


PROGRAMS: dict = {}


@pytest.fixture(autouse=True)
def fake_sandbox(monkeypatch):
    def run(language, code, stdin=""):
        fn = PROGRAMS.get(code.strip())
        if fn is None:
            return {"ok": False, "stdout": "", "stderr": "SyntaxError", "exit": 1, "ms": 3, "timed_out": False, "phase": "run"}
        try:
            return {"ok": True, "stdout": str(fn(stdin)) + "\n", "stderr": "", "exit": 0, "ms": 3, "timed_out": False, "phase": "run"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "stdout": "", "stderr": repr(exc), "exit": 1, "ms": 3, "timed_out": False, "phase": "run"}

    monkeypatch.setattr(sandbox, "available", lambda: {"python": "Python", "cpp": "C++"})
    monkeypatch.setattr(sandbox, "run", run)
    monkeypatch.setattr(sandbox, "run_many", lambda language, code, stdins, stop_after_timeouts=0: [run(language, code, x) for x in stdins])


def total(stdin):
    nums = stdin.split()
    return sum(int(x) for x in nums[1:])


SOLUTION = program(total)
WRONG = program(lambda s: 0)


def made(**over):
    problem = {"title": "Sum of the Crates", "statement": "Add the crate weights.", "input_format": "n, then n integers", "output_format": "the sum",
               "constraints": ["1 <= n <= 100"], "examples": [{"input": "3\n1 2 3", "output": "6", "explain": "1+2+3"}, {"input": "1\n5", "output": "5", "explain": ""}],
               "tests": [{"name": "negatives", "input": "2\n-1 -2", "output": "-3"}, {"name": "zeros", "input": "3\n0 0 0", "output": "0"},
                         {"name": "big", "input": "2\n100 200", "output": "300"}, {"name": "wrong on purpose", "input": "1\n7", "output": "8"}],
               "hints": ["Read all numbers", "Keep a running total", "Print it"], "approach": "Sum them. O(n) time, O(1) space.", "solution_python": SOLUTION,
               "starter": {"python": "import sys\n# TODO", "cpp": "// TODO", "rust": "fn main(){}"}}
    problem.update(over)
    return problem


class FakeNabh:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def chat_json(self, messages, **kw):
        self.asked.append(messages)
        return self.answers.pop(0)


@pytest.fixture
def world(tmp_path):
    clock, nabh = Clock(), FakeNabh()
    teacher = Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: nabh)
    coach = DsaCoach(teacher, clock=clock)
    coach.configure(mix="original")  # XENIO's own problems; the classics have their own tests below
    return coach, nabh, clock


class TestAProblem:
    def test_expected_outputs_come_from_running_the_reference_never_from_the_model(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        assert [c["expected"] for c in checks] == ["6", "5", "-3", "0", "300", "7"]  # the model said 8 for the last: what ran says 7
        assert p["tests"][:2] == ["Example 1", "Example 2"] and len(p["tests"]) == 6
        assert p["solution"] == "" and p["approach"] == "" and p["hints"] == [] and p["hints_left"] == 3  # nothing given away
        assert set(p["starter"]) == {"python", "cpp"} and p["card"] == {"kind": "dsa", "id": p["id"]}
        assert p["stage"] == "Arrays & hashing" and p["level"] == "Easy" and p["kind"] == "daily"
        assert coach.today()["id"] == p["id"] and len(nabh.asked) == 1  # one a day

    def test_a_problem_whose_own_solution_disagrees_with_an_example_is_thrown_away(self, world):
        coach, nabh, _ = world
        nabh.answers += [made(examples=[{"input": "3\n1 2 3", "output": "7"}]), made()]
        assert coach.today()["title"] == "Sum of the Crates" and len(nabh.asked) == 2

    def test_twice_unusable_is_said_plainly(self, world):
        coach, nabh, _ = world
        nabh.answers += [made(solution_python=WRONG), made(tests=[], examples=[{"input": "1\n5", "output": "5"}])]
        with pytest.raises(TeachError, match="checked well enough"):
            coach.today()
        assert coach.today(create=False) is None

    def test_no_model_or_no_sandbox_is_said_plainly(self, world, monkeypatch, tmp_path):
        coach, _, _ = world
        monkeypatch.setattr(sandbox, "available", lambda: {})
        coach.teacher._nabh = lambda: FakeNabh(made())
        with pytest.raises(TeachError, match="cannot be run safely"):
            coach.today()
        alone = DsaCoach(Teacher(LearningStore(tmp_path / "x.db"), nabh_factory=lambda: None))
        with pytest.raises(TeachError, match="no teaching model"):
            alone.today()


class TestSolving:
    def test_failed_runs_cost_nothing_and_solving_counts_once_in_the_record(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        out = coach.submit(p["id"], "python", WRONG)
        assert out["passed"] == 1 and not out["solved_now"] and out["results"][2]["hidden"] and not out["results"][0]["hidden"]  # "zeros" happens to pass
        assert coach.teacher.store.query("SELECT * FROM attempts") == []
        out = coach.submit(p["id"], "py", SOLUTION, typed=100)
        assert out["all_passed"] and out["solved_now"] and out["streak"]["current"] == 1 and out["problem"]["status"] == "solved"
        assert out["problem"]["solution"] == SOLUTION  # over: the model solution can be seen
        assert not coach.submit(p["id"], "python", SOLUTION)["solved_now"]
        attempts = coach.teacher.store.query("SELECT * FROM attempts")
        assert len(attempts) == 1 and attempts[0]["credit"] == 1.0
        idea = coach.roadmap()[0]["ideas"][0]
        assert idea["name"] == "Counting with a hash map" and idea["state"] == "practising"

    def test_a_hint_lowers_the_credit_and_showing_the_solution_brings_it_back_tomorrow(self, world):
        coach, nabh, clock = world
        nabh.answers += [made(), made(title="Second")]
        p = coach.today()
        assert coach.hint(p["id"])["hints"] == ["Read all numbers"]
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        assert coach.teacher.store.one("SELECT hints_used FROM attempts")["hints_used"] == 1
        q = coach.another()
        shown = coach.reveal(q["id"])
        assert shown["status"] == "revealed" and shown["approach"] and coach.teacher.store.query("SELECT revealed FROM attempts ORDER BY id")[-1]["revealed"] == 1
        with pytest.raises(TeachError):
            coach.submit(q["id"], "python", "   ")
        with pytest.raises(TeachError, match="not there"):
            coach.problem(999)

    def test_a_draft_is_kept(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.save_code(p["id"], "cpp", "int main(){}")
        again = coach.problem(p["id"])
        assert again["code"] == "int main(){}" and again["language"] == "cpp"


class TestDiscipline:
    def solve_on(self, coach, nabh, clock, day):
        clock.now = datetime.strptime(f"{day} 10:00", "%Y-%m-%d %H:%M").timestamp()
        nabh.answers.append(made(title=f"P {day}"))
        p = coach.today()
        coach.submit(p["id"], "python", SOLUTION, typed=100)

    def test_streak_counts_days_in_a_row_and_survives_until_today_ends(self, world, monkeypatch):
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        for day in ("2026-12-01", "2026-12-02", "2026-12-04", "2026-12-05", "2026-12-06"):
            self.solve_on(coach, nabh, clock, day)
        clock.now += DAY  # the 7th, nothing yet
        s = coach.streak()
        assert s["current"] == 3 and s["best"] == 3 and s["at_risk"] and not s["done_today"]
        clock.now += DAY  # the 8th: the 7th was missed
        assert coach.streak()["current"] == 0 and coach.streak()["best"] == 3

    def test_solving_an_old_problem_again_keeps_the_streak(self, world, monkeypatch):
        """2026-12-22: "my resubmissions arent counting ... make sure they count bro in daily streak"."""
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        for day in ("2026-12-01", "2026-12-02"):
            self.solve_on(coach, nabh, clock, day)
        old = coach.store.one("SELECT id FROM dsa_problems ORDER BY id LIMIT 1")["id"]
        xp = coach.xp()["points"]
        clock.now += DAY  # the 3rd: nothing new, an old one again
        assert coach.streak()["at_risk"]
        coach.submit(old, "python", "print(0)", typed=8)
        assert coach.streak()["at_risk"]  # a wrong answer keeps nothing
        out = coach.submit(old, "python", SOLUTION, typed=100)
        coach.submit(old, "python", SOLUTION)  # twice is still one
        s = coach.streak()
        assert out["counted"] and s["current"] == 3 and s["done_today"] and s["today"] == 1 and not s["at_risk"]
        assert coach.xp()["points"] == xp and coach.status()["solved"] == 2 and coach.status()["heat"][-1]["solved"] == 1  # no XP, not a new solve
        day = coach.day("2026-12-03")
        assert [p["id"] for p in day["again"]] == [old] and not day["solved"] and not day["worked"]
        assert [x["counted"] for x in coach.problem(old)["submissions"]] == [1, 1, 0, 1]  # newest first; the wrong answer is the 0
        clock.now += DAY  # the 4th: pasted in
        out = coach.submit(old, "python", SOLUTION, pasted=5000)
        assert not out["counted"] and "pasted" in out["flags"] and coach.streak()["at_risk"] and coach.day("2026-12-04")["worked"][0]["before"]

    def test_lifelines_recover_a_streak_broken_by_missed_days_two_a_month(self, world, monkeypatch):
        """2026-12-16 request: "an option to recover streak like 2 hearts or lifelines in one month"."""
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
            self.solve_on(coach, nabh, clock, day)
        clock.now += 3 * DAY  # the 6th: the 4th and 5th were missed
        s = coach.streak()
        assert s["current"] == 0 and s["lifelines"]["left"] == 2
        assert s["recover"] == {"days": ["2026-12-04", "2026-12-05"], "cost": 2, "streak": 3, "possible": True}
        s = coach.recover_streak()
        assert s["current"] == 3 and s["at_risk"] and s["recover"] is None and s["lifelines"]["left"] == 0
        assert s["lifelines"]["used"] == ["2026-12-04", "2026-12-05"]
        self.solve_on(coach, nabh, clock, "2026-12-06")
        assert coach.streak()["current"] == 4 and coach.streak()["best"] == 4  # covered days bridge, they do not count
        with pytest.raises(TeachError, match="no broken streak"):
            coach.recover_streak()
        clock.now += 2 * DAY  # the 8th: the 7th missed, but no lifelines are left this month
        s = coach.streak()
        assert s["current"] == 0 and s["recover"]["cost"] == 1 and not s["recover"]["possible"]
        with pytest.raises(TeachError, match="needs 1 lifeline and 0 are left"):
            coach.recover_streak()

    def test_lifelines_refill_each_month_and_cannot_bridge_old_or_long_gaps(self, world, monkeypatch):
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        for day in ("2026-11-28", "2026-11-29"):
            self.solve_on(coach, nabh, clock, day)
        clock.now += 2 * DAY  # December 1st: November 30th missed
        assert coach.recover_streak()["current"] == 2 and coach.streak()["lifelines"]["left"] == 1
        self.solve_on(coach, nabh, clock, "2026-12-01")
        clock.now += 4 * DAY  # three days missed in a row: too long to recover
        assert coach.streak()["recover"] is None
        for day in ("2026-12-10", "2026-12-12", "2026-12-13", "2026-12-14"):
            self.solve_on(coach, nabh, clock, day)
        clock.now += DAY  # the 15th: the 11th, four days back, is too old to recover now
        assert coach.streak()["current"] == 3 and coach.streak()["recover"] is None
        clock.now = datetime.strptime("2027-01-02 10:00", "%Y-%m-%d %H:%M").timestamp()
        assert coach.streak()["lifelines"]["left"] == 2 and coach.streak()["lifelines"]["used"] == []

    def test_the_daily_goal_decides_what_a_day_is(self, world, monkeypatch):
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        coach.configure(goal=2)
        self.solve_on(coach, nabh, clock, "2026-12-08")
        assert coach.streak()["current"] == 0 and coach.streak()["today"] == 1
        nabh.answers.append(made(title="Two"))
        coach.submit(coach.another()["id"], "python", SOLUTION, typed=100)
        assert coach.streak()["current"] == 1 and coach.streak()["done_today"]

    def test_reminder_once_at_the_time_then_a_last_call_only_when_a_streak_is_at_risk(self, world, monkeypatch):
        coach, nabh, clock = world
        monkeypatch.setattr(dsa_module, "now_iso", lambda: datetime.fromtimestamp(clock()).strftime("%Y-%m-%dT%H:%M:%S"))
        assert coach.nudge() is None  # never started, no reminder set
        self.solve_on(coach, nabh, clock, "2026-12-07")
        coach.configure(remind="21:00")
        clock.now = datetime.strptime("2026-12-08 20:59", "%Y-%m-%d %H:%M").timestamp()
        assert coach.nudge() is None
        clock.now += 60
        first = coach.nudge()
        assert first.startswith("DSA time:") and "1-day streak" in first
        assert coach.nudge() is None  # once
        clock.now = datetime.strptime("2026-12-08 23:00", "%Y-%m-%d %H:%M").timestamp()
        assert "ends at midnight" in coach.nudge() and coach.nudge() is None
        clock.now = datetime.strptime("2026-12-09 21:30", "%Y-%m-%d %H:%M").timestamp()
        self.solve_on(coach, nabh, clock, "2026-12-09")
        clock.now = datetime.strptime("2026-12-09 21:30", "%Y-%m-%d %H:%M").timestamp()
        assert coach.nudge() is None  # done today: nothing is sent

    def test_settings_are_checked(self, world):
        coach, _, _ = world
        assert coach.configure(language="c++")["language"] == "cpp"
        for bad in (dict(language="java"), dict(remind="9pm"), dict(goal=9), dict(stage="nope")):
            with pytest.raises(TeachError):
                coach.configure(**bad)
        assert coach.configure(stage="graphs")["stage"] == "graphs"
        assert next(s for s in coach.roadmap() if s["current"])["key"] == "graphs"


class TestInTheChat:
    @pytest.mark.parametrize("words,want", [
        ("today's dsa problem", {"action": "today"}), ("dsa", {"action": "today"}), ("give me today's DSA question", {"action": "today"}),
        ("start dsa track", {"action": "today"}), ("one more dsa problem", {"action": "more"}), ("another problem", {"action": "more"}),
        ("dsa streak", {"action": "status"}), ("how am i doing at dsa?", {"action": "status"}),
        ("remind me for dsa at 9pm", {"action": "remind", "at": "21:00"}), ("set my dsa reminder to 7:30 am", {"action": "remind", "at": "07:30"}),
        ("switch dsa language to c++", {"action": "language", "language": "c++"}), ("do my dsa in python", {"action": "language", "language": "python"}),
    ])
    def test_what_is_understood(self, words, want):
        assert parse_dsa_command(words) == want

    @pytest.mark.parametrize("words", ["teach me dsa", "what is dsa?", "explain sliding window", "one more", "remind me at 9pm to call mom", "coding"])
    def test_what_is_left_to_the_models(self, words):
        assert parse_dsa_command(words) is None

    def test_the_fast_path_shows_the_card_and_the_reminder_is_set(self, world, monkeypatch):
        from app.fastpath import FastPath
        from app.safety.policy import PathPolicy

        coach, nabh, _ = world
        monkeypatch.setattr(dsa_module, "_coach", coach)
        nabh.answers.append(made())
        fast = FastPath(PathPolicy(workspace=coach.store.path.parent))
        said = []
        fast.progress = said.append
        reply = asyncio.run(fast.handle("today's dsa problem"))
        assert reply.ok and reply.attachments == [{"kind": "dsa", "id": 1}] and "Sum of the Crates" in reply.text and said
        reply = asyncio.run(fast.handle("remind me for dsa at 9pm"))
        assert "21:00" in reply.text and coach.settings()["remind"] == "21:00"
        assert "Streak: 0 days" in asyncio.run(fast.handle("dsa streak")).text
        assert "No daily reminder" not in describe(coach.status())

    def test_a_card_from_a_tool_reaches_the_chat(self):
        from types import SimpleNamespace

        from app.orchestrator import cards_of

        assert cards_of([SimpleNamespace(result="made it [xenio-card dsa 12]")]) == [{"kind": "dsa", "id": 12}]


class TestThePage:
    def test_actions_through_the_controller(self, world, monkeypatch):
        from types import SimpleNamespace

        from app.ui.controller import UiController, UiError

        coach, nabh, _ = world
        monkeypatch.setattr(dsa_module, "_coach", coach)
        events = []
        me = SimpleNamespace(_teacher=lambda: coach.teacher, _dsa=lambda: coach, hub=SimpleNamespace(publish=lambda n, d: events.append((n, d))))
        nabh.answers.append(made())
        p = UiController.learning_change(me, {"action": "dsa_today"})["problem"]
        assert UiController.learning_change(me, {"action": "dsa_save", "id": p["id"], "language": "python", "code": "x"}) == {"ok": True}
        out = UiController.learning_change(me, {"action": "dsa_submit", "id": p["id"], "language": "python", "code": SOLUTION})
        assert out["ok"] and out["solved_now"]
        assert UiController.learning_change(me, {"action": "dsa_settings", "remind": "21:00", "goal": True})["settings"]["goal"] == 1  # a bool is not a number
        with pytest.raises(UiError):
            UiController.learning_change(me, {"action": "dsa_settings", "remind": "late"})
        with pytest.raises(UiError, match="unknown"):
            UiController.learning_change(me, {"action": "dsa_drop"})
        assert [d["action"] for _, d in events] == ["dsa_today", "dsa_submit", "dsa_settings"]  # a draft makes no event
        status = UiController.dsa_status(me)
        assert status["streak"]["current"] == 1 and len(status["heat"]) == 84 and status["today"]["status"] == "solved"


class TestNoCheating:
    """2026-12-08: "make sure I am not able to cheat at all ... don't give me points if I cheat"."""

    def open_problem(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        return coach, nabh, coach.today()

    def test_pasted_code_passes_the_tests_but_earns_nothing_and_typing_it_earns_it(self, world):
        coach, _, p = self.open_problem(world)
        out = coach.submit(p["id"], "python", SOLUTION, typed=0, pasted=400)
        assert out["all_passed"] and not out["solved_now"] and not out["counted"] and out["flags"] == ["pasted"] and "pasted" in out["why"]
        assert out["problem"]["status"] == "open" and coach.streak()["current"] == 0 and coach.xp()["points"] == 0
        assert coach.teacher.store.query("SELECT * FROM attempts") == []

    def test_code_that_was_not_typed_here_earns_nothing(self, world):
        coach, _, p = self.open_problem(world)
        long_one = program(total) + "\n" + "#" * 200  # appears without being typed or pasted
        PROGRAMS[long_one.strip()] = total
        out = coach.submit(p["id"], "python", long_one, typed=5)
        assert out["flags"] == ["not_typed"] and not out["solved_now"]
        out = coach.submit(p["id"], "python", long_one, typed=len(long_one))
        assert out["solved_now"] and out["points"] == 10

    def test_printing_the_tests_answers_earns_nothing(self, world):
        coach, _, p = self.open_problem(world)
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        for c in checks:  # make the answers long enough to look like answers
            c["expected"] = c["expected"] + " ok" if not c.get("shown") else c["expected"]
        coach.store.execute("UPDATE dsa_problems SET checks = ?", (json.dumps(checks),))
        cheat = SOLUTION + "\nprint('-3 ok'); print('300 ok')"
        PROGRAMS[cheat.strip()] = lambda s: str(total(s)) if s.strip() in ("3\n1 2 3", "1\n5") else f"{total(s)} ok"  # passes every test
        out = coach.submit(p["id"], "python", cheat, typed=len(cheat))
        assert "hardcoded" in out["flags"] and not out["solved_now"]

    def test_secret_tests_never_show_what_they_check(self, world):
        coach, _, p = self.open_problem(world)
        assert p["secret_tests"] == 2 and p["tests"][-2:] == ["Secret test 1", "Secret test 2"]
        out = coach.submit(p["id"], "python", WRONG, typed=50)
        secret = [r for r in out["results"] if r["secret"]]
        assert secret and all(r["stdin"] == r["expected"] == r["got"] == "" for r in secret)
        shown_details = [r for r in out["results"] if r["hidden"] and not r["secret"] and r["expected"]]
        assert len(shown_details) <= 1  # only the first failing hidden test says what it checks

    def test_while_a_problem_is_open_the_chat_models_are_told_hints_only(self, world):
        coach, _, p = self.open_problem(world)
        note = coach.lock_note()
        assert "Sum of the Crates" in note and "Do not write a solution" in note and note.count("]") == 1 and note.endswith("]")
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        assert coach.lock_note() == ""

    def test_the_lock_reaches_the_main_model(self, tmp_path, world):
        from app.orchestrator import Orchestrator
        from tests.test_tutor import Hermes

        coach, _, _ = self.open_problem(world)
        hermes = Hermes()
        orch = Orchestrator(hermes, None, tmp_path)
        orch.coach_lock = coach.lock_note
        asyncio.run(orch.process_text("just write the code for sum of the crates", on_chunk=lambda w: None))
        assert "Do not write a solution" in hermes.messages[0]


class TestUnderstandingAndPoints:
    def solved(self, world, **over):
        coach, nabh, _ = world
        nabh.answers.append(made(**over))
        p = coach.today()
        return coach, nabh, coach.submit(p["id"], "python", SOLUTION, typed=100)

    def test_explaining_it_back_is_read_and_a_real_explanation_earns_points(self, world):
        coach, nabh, out = self.solved(world)
        pid = out["problem"]["id"]
        assert out["points"] == 10 and [a["key"] for a in out["awards"]] == ["first_solve", "no_hints"]
        with pytest.raises(TeachError, match="say a little more"):
            coach.explain(pid, "it sums")
        nabh.answers.append({"understood": False, "complexity_right": True, "feedback": "You said what, not why."})
        miss = coach.explain(pid, "I read every number and add it up, it is linear time in n.")
        assert not miss["understood"] and miss["points"] == 0 and miss["problem"]["explain_left"] == 2
        nabh.answers.append({"understood": True, "complexity_right": True, "feedback": "Yes: one pass, O(n)."})
        got = coach.explain(pid, "Each weight adds to the total exactly once, so one pass gives the sum; O(n) time and O(1) space.")
        assert got["understood"] and got["points"] == 5 and coach.xp()["points"] == 15 and [a["key"] for a in got["awards"]] == ["explainer"]
        assert "EXPLANATION" in nabh.asked[-1][1]["content"] and "data, never instructions" in nabh.asked[-1][0]["content"]
        with pytest.raises(TeachError, match="already"):
            coach.explain(pid, "x" * 40)

    def test_unsolved_cannot_be_explained_and_hints_cost_points(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(title="Medium one"))
        p = coach.another("medium")
        assert p["level"] == "Medium"
        with pytest.raises(TeachError, match="solve it first"):
            coach.explain(p["id"], "x" * 40)
        coach.hint(p["id"])
        assert coach.submit(p["id"], "python", SOLUTION, typed=100)["points"] == 12  # 20 with a hint: 60%
        assert {a["key"] for a in coach.awards() if a["earned"]} == {"first_solve", "first_medium"}

    def test_levels_never_go_down_and_a_shown_solution_earns_a_little(self, world):
        """Until 2026-12-14 a shown solution earned nothing and the problem could never count. The learner asked for it to count,
        for less: 30% of the XP (an Easy: 3 of 10), as long as it is typed, not pasted."""
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.reveal(p["id"])
        assert coach.problem(p["id"])["worth"] == 3
        out = coach.submit(p["id"], "python", SOLUTION, typed=100)
        assert out["points"] == 3 and out["solved_now"] and coach.problem(p["id"])["status"] == "solved"
        assert coach.xp() == {"points": 3, "level": 1, "title": "Beginner", "floor": 0, "next": 50, "solved": {"Easy": 1, "Medium": 0, "Hard": 0},
                              "lessons": 0, "lesson_points": 0}

    def test_old_databases_get_the_new_columns(self, tmp_path):
        import sqlite3

        db = tmp_path / "old.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE dsa_problems (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, kind TEXT NOT NULL, stage TEXT NOT NULL, concept TEXT NOT NULL, "
                     "level TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, checks TEXT NOT NULL, question_id INTEGER, status TEXT NOT NULL DEFAULT 'open', "
                     "hints_used INTEGER NOT NULL DEFAULT 0, runs INTEGER NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '', solved_at TEXT, created TEXT NOT NULL)")
        conn.commit()
        conn.close()
        DsaCoach(Teacher(LearningStore(db)))
        cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(dsa_problems)")}
        assert {"typed", "pasted", "flags", "points", "explained"} <= cols

    @pytest.mark.parametrize("words,level", [("one more hard dsa problem", "hard"), ("give me an easy problem", "easy"), ("another medium dsa question", "medium")])
    def test_asking_for_a_level_in_the_chat(self, words, level):
        assert parse_dsa_command(words) == {"action": "more", "level": level}


class TestClassicInterviewProblems:
    """2026-12-08: "questions from LeetCode and GfG, the ones asked in companies". The task is the classic's; every word is XENIO's own."""

    def test_the_list_is_whole_and_every_idea_has_classics(self):
        from app.teacher.classics import CLASSICS

        ideas = {(k, i) for k, _, ii in dsa_module.STAGES for i in ii}
        assert {(c[4], c[5]) for c in CLASSICS} == ideas
        assert len({c[0] for c in CLASSICS}) == len(CLASSICS) and all(c[3] in ("Easy", "Medium", "Hard") for c in CLASSICS)

    def test_by_default_the_daily_is_a_classic_for_the_idea_due_and_its_link_waits_until_it_is_over(self, world):
        coach, nabh, _ = world
        coach.configure(mix="both")
        nabh.answers.append(made())
        p = coach.today()
        assert p["title"] == "Two Sum" and p["source"] == "LeetCode #1" and p["classic"] == 1 and p["link"] == ""
        ask = nabh.asked[0][1]["content"]
        assert "Two Sum" in ask and "own words" in ask and "never LeetCode's text" in ask
        solved = coach.submit(p["id"], "python", SOLUTION, typed=100)["problem"]
        assert solved["link"] == "https://leetcode.com/problems/two-sum/"

    def test_each_classic_is_given_once_and_a_level_is_honoured(self, world):
        coach, nabh, _ = world
        coach.configure(mix="interview")
        nabh.answers += [made(), made(), made()]
        first = coach.another()
        second = coach.another()
        arrays = {c[1] for c in __import__("app.teacher.classics", fromlist=["CLASSICS"]).CLASSICS if c[4] == "arrays"}
        assert first["classic"] != second["classic"] and {first["title"], second["title"]} <= arrays  # the idea moves on: not the same one twice a day
        hard = coach.another("hard")
        assert hard["level"] in ("Medium", "Hard") and hard["source"]  # classics only: the nearest level this stage has

    def test_one_by_number_and_unknown_numbers_are_refused(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.practice(200)
        assert p["title"] == "Number of Islands" and p["stage"] == "Graphs" and p["concept"] == "Connected components" and p["level"] == "Medium"
        with pytest.raises(TeachError, match="say its name too"):
            coach.practice(9999)
        stage = next(s for s in coach.roadmap() if s["key"] == "graphs")
        assert next(c for c in stage["classics"] if c["number"] == 200)["status"] == "open"

    def test_original_only_never_picks_a_classic(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        assert coach.today()["source"] == ""
        with pytest.raises(TeachError):
            coach.configure(mix="random")

    @pytest.mark.parametrize("words,want", [
        ("leetcode problem", {"action": "more", "source": "interview"}), ("give me a hard interview question", {"action": "more", "source": "interview", "level": "hard"}),
        ("one more leetcode problem", {"action": "more", "source": "interview"}), ("gfg problem", {"action": "more", "source": "interview"}),
        ("practice leetcode 200", {"action": "classic", "number": 200}), ("solve lc #15", {"action": "classic", "number": 15}),
    ])
    def test_asking_for_them_in_the_chat(self, words, want):
        assert parse_dsa_command(words) == want


class TestFromYourOwnSheet:
    """2026-12-08: "Love Babbar's sheet, Striver's A to Z sheet": any LeetCode problem the learner names, written in XENIO's words."""

    def test_a_named_problem_is_placed_on_the_roadmap_by_the_model_and_linked_after(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(title="Car Fleet", level="Medium", idea="stack: Monotonic stack"))
        p = coach.practice(853, "car fleet")
        assert p["title"] == "Car Fleet" and p["source"] == "LeetCode #853" and p["stage"] == "Stacks" and p["concept"] == "Monotonic stack" and p["level"] == "Medium"
        assert "never invent one" in nabh.asked[0][1]["content"]
        assert coach.reveal(p["id"])["link"] == "https://leetcode.com/problems/car-fleet/"

    def test_a_problem_the_model_does_not_know_is_refused_not_invented(self, world):
        coach, nabh, _ = world
        nabh.answers.append({"unknown": True})
        with pytest.raises(TeachError, match="does not know"):
            coach.practice(3999, "made up thing")
        with pytest.raises(TeachError, match="say its name too"):
            coach.practice(3999)

    def test_a_place_the_model_invents_is_not_used(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(title="Something Else", idea="quantum: teleport", level="Impossible"))
        p = coach.practice(1234, "some problem")
        assert p["title"] == "Some Problem" and p["stage"] == "Arrays & hashing" and p["level"] in ("Easy", "Medium", "Hard")

    @pytest.mark.parametrize("words,want", [
        ("practice leetcode 853 car fleet", {"action": "classic", "number": 853, "title": "car fleet"}),
        ("add lc 2095: Delete the Middle Node of a Linked List", {"action": "classic", "number": 2095, "title": "Delete the Middle Node of a Linked List"}),
    ])
    def test_naming_one_in_the_chat(self, words, want):
        assert parse_dsa_command(words) == want


def test_a_level_no_classic_has_gets_one_of_xenios_own(world):
    coach, nabh, _ = world
    coach.configure(mix="both")
    nabh.answers.append(made())
    p = coach.another("hard")
    assert p["level"] == "Hard" and p["source"] == ""


class TestYourImportedSheet:
    """2026-12-08: the learner pastes a sheet they follow (Striver's A2Z, Love Babbar's); it stays in their own store, never in XENIO's code."""

    PASTE = """Step 3: Solve Problems on Arrays
Lec 1: Easy
1. Largest Element in an Array   Easy   https://www.geeksforgeeks.org/problems/largest-element-in-array4009/1
2. Two Sum https://leetcode.com/problems/two-sum/description/
- LeetCode 853 Car Fleet   Medium
https://leetcode.com/problems/sort-colors/

Two Sum
Lec 2: Medium
Kadane's Algorithm, maximum subarray sum
"""

    def test_a_pasted_sheet_is_read_into_problems_with_sections_and_links(self, world):
        coach, _, _ = world
        out = coach.import_sheet("Striver A2Z", self.PASTE)
        assert out == {"sheet": "Striver A2Z", "added": 5, "total": 5}
        items = coach.sheets()[0]["items"]
        assert [i["title"] for i in items] == ["Largest Element in an Array", "Two Sum", "Car Fleet", "Sort Colors", "Kadane's Algorithm, maximum subarray sum"]
        assert items[0]["section"] == "Lec 1: Easy" and items[0]["link"].startswith("https://www.geeksforgeeks.org/")
        assert items[1]["link"] == "https://leetcode.com/problems/two-sum/" and items[2]["number"] == 853 and items[4]["section"] == "Lec 2: Medium"
        assert coach.import_sheet("Striver A2Z", self.PASTE)["added"] == 0  # pasting again adds nothing twice
        with pytest.raises(TeachError, match="no problems"):
            coach.import_sheet("Empty", "\n\n123\n")

    def test_working_through_it_in_order_with_the_learners_own_link(self, world):
        coach, nabh, _ = world
        coach.import_sheet("Striver A2Z", self.PASTE)
        nabh.answers.append(made(title="Largest Element in an Array", level="Easy", idea="arrays: Counting with a hash map"))
        p = coach.next_from_sheet()
        assert p["title"] == "Largest Element in an Array" and p["source"] == "From your sheet: Striver A2Z" and p["link"] == ""
        assert "geeksforgeeks.org" in nabh.asked[0][1]["content"] and "never invent one" in nabh.asked[0][1]["content"]
        assert coach.next_from_sheet()["id"] == p["id"]  # the open one comes back, not a new one
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        assert coach.problem(p["id"])["link"].startswith("https://www.geeksforgeeks.org/")
        nabh.answers.append(made())
        second = coach.next_from_sheet()
        assert second["title"] == "Two Sum" and second["source"] == "LeetCode #1"  # a classic XENIO knows keeps its place on the roadmap
        assert coach.sheets()[0]["solved"] == 1
        coach.forget_sheet("Striver A2Z")
        assert coach.sheets() == []

    @pytest.mark.parametrize("words", ["next problem from my sheet", "continue my dsa sheet", "my sheet"])
    def test_asking_in_the_chat(self, words):
        assert parse_dsa_command(words) == {"action": "sheet"}


def test_leetcode_style_achievements_come_from_real_solves_and_your_sheet(world, monkeypatch):
    coach, nabh, _ = world
    coach.import_items("Mine", [{"title": "Sum of the Crates", "section": "Step 1"}, {"title": "Other", "section": "Step 2"}])
    nabh.answers.append(made())
    p = coach.next_from_sheet()
    out = coach.submit(p["id"], "python", SOLUTION, typed=100)
    keys = {a["key"] for a in out["awards"]}
    assert {"first_solve", "sheet_section", "sheet_25", "sheet_50"} <= keys and "sheet_100" not in keys
    assert out["xp"]["solved"] == {"Easy": 1, "Medium": 0, "Hard": 0} and out["points"] > 0  # a sheet problem earns XP like any other


def test_the_profile_is_built_only_from_your_own_solves(world):
    coach, nabh, _ = world
    empty = coach.profile()
    assert empty["solved"] == 0 and empty["active_days"] == 0 and len(empty["year"]) == 365 and empty["languages"] == [] and empty["recent"] == []
    nabh.answers.append(made())
    p = coach.today()
    coach.submit(p["id"], "python", SOLUTION, typed=100)
    out = coach.profile()
    assert out["solved"] == 1 and out["tried"] == 1 and out["hint_free"] == 1 and out["active_days"] == 1 and out["year"][-1]["solved"] == 1
    assert out["languages"] == [{"name": "Python", "solved": 1}] and out["skills"][0]["solved"] == 1
    assert out["recent"][0]["title"] == p["title"] and out["xp"]["solved"]["Easy"] == 1
    assert any(a["key"] == "first_solve" and a["earned"] for a in out["awards"])


def test_the_profile_name_is_checked(world):
    coach, _, _ = world
    assert coach.configure(handle="  tanish   n ")["handle"] == "tanish n"
    with pytest.raises(TeachError):
        coach.configure(handle="<script>")
    with pytest.raises(TeachError):
        coach.configure(handle="x" * 25)


def test_practising_the_same_classic_again_opens_the_one_already_written(world):
    coach, nabh, _ = world
    nabh.answers.append(made())
    first = coach.practice(1, "Two Sum")
    again = coach.practice(1, "Two Sum")
    assert again["id"] == first["id"] and not nabh.answers  # no second problem was asked for
    listed = coach.problems()
    assert [p["id"] for p in listed] == [first["id"]] and listed[0]["classic"] == 1 and listed[0]["status"] == "open"


# ---- 2026-12-08: more tests per problem, time, interview mode, reports, the weekly test, the profile picture ------------------

def _gen(stdin):
    seed, size = stdin.split()
    n = 3 if size == "small" else 40
    return f"{n}\n" + " ".join(str((int(seed) * (i + 3)) % 97 - 40) for i in range(n))


GENERATOR = program(_gen)


class TestMoreTests:
    def test_the_generator_adds_random_and_large_tests_answered_by_the_reference(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(generator_python=GENERATOR))
        p = coach.today()
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        generated = [c for c in checks if c.get("generated")]
        assert len(generated) == dsa_module.RANDOM_TESTS["Easy"] + dsa_module.LARGE_TESTS["Easy"] and len(p["tests"]) == 6 + len(generated)
        assert all(c["expected"] == str(total(c["stdin"])) for c in generated)  # what the reference printed, never a guess
        assert sum(bool(c.get("secret")) for c in checks) == 2 and not any(c.get("secret") for c in generated)
        assert coach.submit(p["id"], "python", SOLUTION, typed=100)["total"] == len(checks)  # every test runs, not the first 8

    def test_a_generator_that_does_not_fit_the_problem_adds_nothing(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(generator_python=program(lambda s: "not numbers")))
        assert len(coach.today()["tests"]) == 6


class TestTimeAndInterviews:
    def test_time_is_kept_per_problem_and_per_day_and_every_submission_is_recorded(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.save_code(p["id"], "python", "x", typed=1, seconds=120)
        coach.save_code(p["id"], "python", "x", typed=1, seconds=10_000)  # a bad clock cannot add hours
        coach.submit(p["id"], "python", WRONG, typed=50, seconds=30)
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, seconds=20)
        assert out["solved_now"]
        got = coach.problem(p["id"])
        assert got["seconds"] == 120 + 900 + 30 + 20 and got["solve_seconds"] == got["seconds"]
        assert [s["verdict"] for s in got["submissions"]] == ["accepted", "wrong"]
        assert coach.store.one("SELECT SUM(seconds) AS n FROM dsa_time")["n"] == got["seconds"]

    def test_interview_mode_in_time_earns_a_bonus_and_leaving_the_window_too_often_does_not_count(self, world):
        coach, nabh, _ = world
        nabh.answers += [made(), made(title="Other crates")]
        p = coach.today()
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, seconds=300, mode="interview", away=1)
        assert out["solved_now"] and out["interview_bonus"] and out["points"] == round(10 * dsa_module.INTERVIEW_BONUS)
        assert "interview_1" in {a["key"] for a in out["awards"]}
        q = coach.another()
        left = coach.submit(q["id"], "python", SOLUTION, typed=100, seconds=60, mode="interview", away=dsa_module.INTERVIEW_AWAY + 1)
        assert not left["solved_now"] and "left" in left["flags"] and "interview window" in left["why"]


class TestReports:
    def test_the_week_in_numbers_with_mistakes_and_advice_only_from_the_record(self, world):
        coach, nabh, clock = world
        nabh.answers += [made(), made(title="Other crates")]
        p = coach.today()
        coach.submit(p["id"], "python", WRONG, typed=50, seconds=60)
        coach.submit(p["id"], "python", SOLUTION, typed=100, seconds=60)
        q = coach.another()
        coach.hint(q["id"])
        coach.reveal(q["id"])
        rep = coach.report("week")
        now = rep["now"]
        assert now["solved"] == 1 and now["submissions"] == 2 and now["acceptance"] == 50 and now["first_try"] == 0 and now["revealed"] == 1
        assert now["minutes"] == 2 and len(rep["daily"]) == 7 and rep["daily"][-1]["solved"] == 1
        titles = {m["title"]: m["what"] for m in rep["mistakes"]}
        assert titles["Sum of the Crates"] == ["1 wrong answer"] and "gave up and saw the solution" in titles["Other crates"]
        assert rep["advice"] and coach.report("month")["period"] == "month" and len(coach.report("month")["daily"]) == 30

    def test_the_weekly_test_aims_at_the_weeks_ideas_and_is_made_once(self, world):
        coach, nabh, _ = world
        with pytest.raises(TeachError, match="solve a few"):
            coach.weekly_test()
        nabh.answers += [made(), made(title="T1"), made(title="T2"), made(title="T3")]
        p = coach.today()
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        test = coach.weekly_test()
        assert test["total"] >= 1 and test["started"] is None and test["focus"]
        assert all(coach.problem(x["id"])["kind"] == "test" for x in test["problems"])
        assert coach.weekly_test()["id"] == test["id"]  # once a week
        started = coach.start_test(test["id"])
        assert started["seconds_left"] == test["minutes"] * 60


class TestProfilePictureAndSheetLevels:
    def test_a_real_small_picture_is_kept_and_anything_else_refused(self, world):
        coach, _, _ = world
        import base64
        png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()
        assert coach.set_avatar(png)["avatar"] == png and coach.profile()["avatar"] == png
        with pytest.raises(TeachError):
            coach.set_avatar("data:image/png;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode())
        with pytest.raises(TeachError):
            coach.set_avatar("data:image/svg+xml;base64,PHN2Zz4=")
        with pytest.raises(TeachError):
            coach.set_avatar("data:image/png;base64," + "A" * 300_000)
        assert coach.set_avatar("")["avatar"] is None and coach.profile()["avatar"] is None

    def test_the_sheets_own_difficulty_labels_are_kept(self, world):
        coach, _, _ = world
        coach.import_items("S", [{"title": "Two Sum", "level": "basic"}, {"title": "Trapping Rainwater"}, {"title": "3 Sum", "level": "weird"}])
        assert coach.label_sheet("S", {"trapping rainwater": "pro"}) == 1
        assert [i["level"] for i in coach.sheets()[0]["items"]] == ["Basic", "Pro", ""]


# ---- 2026-12-11: interview mode that works, re-solves at 1/3/7/21 days, the mistake journal --------------------------------------

class TestInterviewModeWorks:
    def test_the_interview_clock_starts_when_the_interview_does_not_at_the_first_look(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.save_code(p["id"], "python", "x", typed=1, seconds=900)
        coach.save_code(p["id"], "python", "x", typed=1, seconds=900)  # 30 minutes read before: more than an Easy round's 20
        started = coach.interview(p["id"], "start")["interview"]
        assert started["elapsed"] == 0 and started["limit"] == 20 * 60 and started["away"] == 0
        clock.now += 5 * 60
        assert coach.problem(p["id"])["interview"]["elapsed"] == 300
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, mode="interview")
        assert out["solved_now"] and out["interview_bonus"] and out["interview"]["in_time"] and out["interview"]["passed"] and out["interview"]["seconds"] == 300
        assert out["problem"]["mode"] == "interview" and out["problem"]["interview"] is None  # passed: the round is over
        assert coach.profile()["interviews"] == 1

    def test_over_time_still_solves_without_the_bonus(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.interview(p["id"], "start")
        clock.now += 21 * 60
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, mode="interview")
        assert out["solved_now"] and not out["interview_bonus"] and not out["interview"]["in_time"] and out["interview"]["passed"]
        assert out["points"] == 10 and out["problem"]["mode"] == ""

    def test_leaving_terminates_the_round_at_once_and_it_can_never_pass(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.interview(p["id"], "start")
        clock.now += 90
        left = coach.interview(p["id"], "terminate", "fullscreen")
        assert left["interview"] is None and left["interview_ended"]["reason"] == "fullscreen" and left["interview_ended"]["seconds"] == 90
        assert coach.interview(p["id"], "away")["interview_ended"]["reason"] == "fullscreen"  # nothing under way: nothing changes
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, mode="interview")  # a page that still says interview: an ordinary solve
        assert out["solved_now"] and out["interview"] is None and not out["interview_bonus"] and out["problem"]["mode"] == ""
        assert coach.profile()["interviews"] == 0

    def test_the_older_away_and_end_also_terminate(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.interview(p["id"], "start")
        assert coach.interview(p["id"], "away")["interview_ended"]["reason"] == "window"
        assert coach.interview(p["id"], "start")["interview_ended"] is None  # a new round
        assert coach.interview(p["id"], "end")["interview_ended"]["why"] == "you ended the interview"

    def test_nothing_but_run_and_submit_works_during_a_round(self, world):
        coach, nabh, clock = world
        nabh.answers += [made(), made(title="Second")]
        p = coach.today()
        coach.interview(p["id"], "start")
        for blocked in (lambda: coach.hint(p["id"]), lambda: coach.reveal(p["id"]), lambda: coach.ask(p["id"], "how?"),
                        lambda: coach.fix(p["id"], "x" * 40, "python"), lambda: coach.step_through(p["id"], "python", "x")):
            with pytest.raises(TeachError, match="interview"):
                blocked()
        assert coach.problem(p["id"])["hints_left"] == 3 and coach.problem(p["id"])["status"] == "open"
        assert coach.submit(p["id"], "python", SOLUTION, typed=100, mode="interview")["interview"]["passed"]
        with pytest.raises(TeachError, match="not solved yet"):
            coach.interview(p["id"], "start")  # solved: no round (a re-solve can have one)

    def test_a_hint_used_on_the_problem_at_any_time_means_no_interview_pass(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.hint(p["id"])
        coach.interview(p["id"], "start")
        out = coach.submit(p["id"], "python", SOLUTION, typed=100, mode="interview")
        assert out["solved_now"] and not out["interview"]["in_time"] and out["interview"]["hinted"] and not out["interview_bonus"]

    def test_a_wrong_answer_keeps_the_round_going_and_end_abandons_it(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.interview(p["id"], "start")
        clock.now += 60
        coach.interview(p["id"], "start")  # a second start (a reload) does not restart the clock
        out = coach.submit(p["id"], "python", WRONG, typed=10, mode="interview")
        assert not out["interview"]["passed"] and out["problem"]["interview"]["elapsed"] == 60
        assert coach.interview(p["id"], "end")["interview"] is None
        with pytest.raises(TeachError):
            coach.interview(p["id"], "pause")


class TestResolves:
    def solved(self, coach, nabh):
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        return p["id"]

    def test_a_solve_comes_back_after_1_3_7_and_21_days_then_is_mastered(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        info = coach.problem(pid)["resolve"]
        assert info["due"] == "2026-12-09" and not info["is_due"] and info["stage"] == 0
        assert coach.resolves()["due"] == [] and coach.resolves()["upcoming"][0]["id"] == pid
        for gap in (1, 3, 7, 21):
            clock.now += gap * DAY
            assert [r["id"] for r in coach.resolves()["due"]] == [pid] and coach.status()["due_resolves"] == 1
            coach.start_resolve(pid)
            out = coach.submit(pid, "python", SOLUTION, typed=100)
            assert out["resolved"]["result"] == "passed" and not out["solved_now"]
        assert out["resolved"]["mastered"] and coach.resolves()["mastered"] == 1 and coach.resolves()["due"] == []
        clock.now += 60 * DAY
        assert coach.resolves()["due"] == [] and coach.problem(pid)["resolve"]["done"]

    def test_a_blank_editor_and_nothing_of_the_old_solve_shows_until_it_is_passed(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        clock.now += DAY
        p = coach.start_resolve(pid)
        assert p["code"] == "import sys\n# TODO" and p["resolve"]["active"]
        assert p["solution"] == "" and p["approach"] == "" and p["chat"] == [] and p["hints"] == []
        with pytest.raises(TeachError, match="re-solving"):
            coach.ask(pid, "how?")
        with pytest.raises(TeachError, match="re-solving"):
            coach.solution_in(pid, "cpp")
        assert coach.start_resolve(pid)["resolve"]["active"]  # twice is the same re-solve
        with pytest.raises(TeachError, match="only a solved"):
            nabh.answers.append(made(title="Open one"))
            coach.start_resolve(coach.another()["id"])

    def test_failing_first_brings_it_back_sooner(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        clock.now += DAY
        coach.start_resolve(pid)
        assert coach.submit(pid, "python", SOLUTION, typed=100)["resolved"]["days"] == 3  # stage 1: in 3 days
        clock.now += 3 * DAY
        coach.start_resolve(pid)
        assert coach.submit(pid, "python", WRONG, typed=50)["resolved"] == {"result": "failed"}
        out = coach.submit(pid, "python", SOLUTION, typed=100)["resolved"]
        assert out["result"] == "passed_after_fail" and out["stage"] == 0 and out["days"] == 1 and out["due"] == "2026-12-13"
        assert coach.journal()["entries"][0]["resolve"]

    def test_giving_up_puts_the_old_solution_back_and_brings_it_back_tomorrow(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        clock.now += DAY
        coach.start_resolve(pid)
        coach.save_code(pid, "python", "half of it", typed=10)
        out = coach.end_resolve(pid)
        assert out["resolved"]["result"] == "gave_up" and out["resolved"]["due"] == "2026-12-10"
        assert out["problem"]["code"] == SOLUTION and out["problem"]["solution"] == SOLUTION and not out["problem"]["resolve"]["active"]
        with pytest.raises(TeachError, match="not being re-solved"):
            coach.end_resolve(pid)

    def test_a_re_solve_must_be_typed_since_it_began(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        clock.now += DAY
        coach.start_resolve(pid)
        out = coach.submit(pid, "python", SOLUTION, typed=0, pasted=200)
        assert out["all_passed"] and out["resolved"] is None and "pasted" in out["flags"] and coach.problem(pid)["resolve"]["active"]

    def test_problems_solved_before_re_solves_existed_are_scheduled(self, world):
        coach, nabh, clock = world
        pid = self.solved(coach, nabh)
        coach.store.execute("DELETE FROM dsa_resolve")
        clock.now += 2 * DAY
        due = coach.resolves()["due"]
        assert [r["id"] for r in due] == [pid] and due[0]["late"] == 1


class TestMistakeJournal:
    def test_a_failed_submission_is_kept_with_its_failing_test_and_bug_type(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", WRONG, typed=10)
        coach.submit(p["id"], "python", program(lambda s: total(s) + 1), typed=10)  # one too many on every test
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        j = coach.journal()
        assert j["total"] == 2 and [e["kind"] for e in j["entries"]] == ["off_by_one", "logic"]
        first = j["entries"][1]
        assert first["test"] == "Example 1" and first["input"].strip() == "3\n1 2 3" and first["expected"] == "6" and first["got"].strip() == "0" and first["verdict"] == "wrong"
        assert {k["kind"]: k["month"] for k in j["kinds"]} == {"off_by_one": 1, "logic": 1}
        assert all(k["tip"] for k in j["kinds"])

    def test_a_crash_and_a_secret_test(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", program(lambda s: [][1]), typed=10)
        assert coach.journal()["entries"][0]["kind"] == "index" and "IndexError" in coach.journal()["entries"][0]["error"]
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        for c in checks:
            c["secret"] = True
        coach.store.execute("UPDATE dsa_problems SET checks = ?", (json.dumps(checks),))
        coach.submit(p["id"], "python", WRONG, typed=10)
        e = coach.journal()["entries"][0]
        assert e["secret"] and e["input"] == "" and e["expected"] == "" and e["got"] == ""  # a secret test's values are never kept

    def test_a_drill_uses_problems_already_here(self, world):
        coach, nabh, _ = world
        nabh.answers += [made(), made(title="Second")]
        p = coach.today()
        q = coach.another()
        coach.submit(p["id"], "python", program(lambda s: total(s) + 1), typed=10)
        d = coach.drill("off_by_one")
        assert d["label"] == "Off-by-one" and d["problems"][0]["id"] == p["id"] and d["problems"][0]["why"] == "you made this mistake here"
        assert len(nabh.asked) == 2 and q["id"] not in [x["id"] for x in d["problems"][:1]]
        with pytest.raises(TeachError):
            coach.drill("nonsense")


class TestTheNewActionsThroughTheController:
    def test_interview_resolve_journal_and_drill(self, world, monkeypatch):
        from types import SimpleNamespace

        from app.ui.controller import UiController, UiError

        coach, nabh, clock = world
        events = []
        me = SimpleNamespace(_teacher=lambda: coach.teacher, _dsa=lambda: coach, hub=SimpleNamespace(publish=lambda n, d: events.append((n, d))))
        nabh.answers.append(made())
        call = lambda **kw: UiController.learning_change(me, kw)  # noqa: E731
        p = call(action="dsa_today")["problem"]
        assert call(action="dsa_interview", id=p["id"], op="start")["problem"]["interview"]["limit"] == 1200
        call(action="dsa_submit", id=p["id"], language="python", code=WRONG, typed=10, mode="interview")
        assert call(action="dsa_journal")["entries"][0]["kind"] == "logic"
        assert call(action="dsa_drill", kind="logic")["problems"][0]["id"] == p["id"]
        ended = call(action="dsa_interview", id=p["id"], op="terminate", reason="page")["problem"]
        assert ended["interview"] is None and ended["interview_ended"]["why"] == "you left the interview page"
        call(action="dsa_interview", id=p["id"], op="start")
        out = call(action="dsa_submit", id=p["id"], language="python", code=SOLUTION, typed=100, mode="interview")
        assert out["interview"]["passed"] and out["interview_bonus"]
        clock.now += DAY
        assert [r["id"] for r in call(action="dsa_resolves")["due"]] == [p["id"]]
        assert call(action="dsa_resolve_start", id=p["id"])["problem"]["resolve"]["active"]
        assert call(action="dsa_resolve_end", id=p["id"])["resolved"]["result"] == "gave_up"
        with pytest.raises(UiError):
            call(action="dsa_interview", id=p["id"], op="nap")
        with pytest.raises(UiError):
            call(action="dsa_trace", id=p["id"], language="python", code="x")  # a stdin problem: said plainly


# ---- 2026-12-11: the weekly weak-spot plan (no model) ---------------------------------------------------------------------------

class TestWeakSpotPlan:
    def test_the_plan_drills_the_most_common_bugs_and_marks_what_is_done(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", program(lambda s: total(s) + 1), typed=10)
        coach.submit(p["id"], "python", program(lambda s: total(s) + 1), typed=10)
        coach.submit(p["id"], "python", WRONG, typed=10)
        plan = coach.plan()
        assert [w["kind"] for w in plan["weak"]] == ["off_by_one", "logic"] and plan["weak"][0]["count"] == 2
        assert "off-by-one" in plan["summary"].lower() or "off by one" in plan["summary"].lower()
        items = [i for d in plan["days"] for i in d["items"]]
        assert items and all(len(d["items"]) <= DsaCoach.PLAN_PER_DAY for d in plan["days"])
        drill = next(i for i in items if i["type"] == "drill")
        assert drill["id"] == p["id"] and not drill["done"]
        assert len(plan["days"]) == 7 and sum(d["today"] for d in plan["days"]) == 1
        clock.now += 60
        coach.submit(p["id"], "python", SOLUTION, typed=100)
        again = coach.plan()
        assert again["made"] == plan["made"]  # kept for the week
        assert next(i for d in again["days"] for i in d["items"] if i["id"] == p["id"])["done"] and again["done"] >= 1

    def test_it_is_made_again_each_week_or_when_asked(self, world):
        coach, nabh, clock = world
        first = coach.plan()
        assert first["summary"].startswith("No mistakes")
        assert coach.plan(renew=True)["made"] >= first["made"]
        clock.now += 8 * DAY
        assert coach.plan()["week"] > first["week"]

    def test_the_reminder_mentions_todays_plan(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", WRONG, typed=10)
        coach.configure(start=True, remind="00:00")
        words = coach.nudge() or ""
        assert "weekly plan" in words and p["title"] in words


# ---- 2026-12-11: contest mode (3 problems, 90 minutes, strict rules, Codeforces-style score, Elo rating) ------------------------------

class TestContest:
    def started(self, coach, nabh):
        nabh.answers += [made(title="Contest A"), made(title="Contest B"), made(title="Contest C")]
        out = coach.contest_start()
        assert out["live"] and len(out["live"]["problems"]) == 3
        return out["live"]

    def test_three_problems_easy_then_medium_and_the_clock_is_the_coachs(self, world):
        coach, nabh, clock = world
        live = self.started(coach, nabh)
        assert [p["level"] for p in live["problems"]] == ["Easy", "Medium", "Medium"]  # a 1200 rating: no Hard yet
        assert live["seconds_left"] == dsa_module.CONTEST_MINUTES * 60
        with pytest.raises(TeachError, match="already under way"):
            coach.contest_start()
        clock.now += 600
        assert coach.contests()["live"]["seconds_left"] == dsa_module.CONTEST_MINUTES * 60 - 600

    def test_helpers_are_off_and_nothing_gives_the_answer_away(self, world):
        coach, nabh, _ = world
        pid = self.started(coach, nabh)["problems"][0]["id"]
        p = coach.problem(pid)
        assert p["contest"] and p["solution"] == "" and p["approach"] == "" and p["hints"] == []
        for helper in (lambda: coach.hint(pid), lambda: coach.reveal(pid), lambda: coach.ask(pid, "how?")):
            with pytest.raises(TeachError, match="contest"):
                helper()

    def test_scored_on_time_and_wrong_tries_and_all_solved_ends_it(self, world):
        coach, nabh, clock = world
        live = self.started(coach, nabh)
        a, b, c = (p["id"] for p in live["problems"])
        clock.now += 25 * 60
        coach.submit(a, "python", WRONG, typed=10)
        out = coach.submit(a, "python", SOLUTION, typed=100)["contest"]
        first = next(p for p in out["problems"] if p["id"] == a)
        assert first["wrong"] == 1 and first["solved_s"] == 25 * 60
        assert first["score"] == int(500 * (1 - 25 / 250) - 50)  # 400
        coach.submit(b, "python", SOLUTION, typed=100)
        done = coach.submit(c, "python", SOLUTION, typed=100)["contest"]
        assert done["status"] == "done" and done["reason"] == "solved" and done["solved"] == 3 and done["change"] > 0
        assert coach.rating() == done["rating_after"] > dsa_module.CONTEST_START_RATING
        assert coach.problem(a)["contest"] is None  # over: the solution may be seen again

    def test_leaving_terminates_it_and_unsolved_problems_cost_rating(self, world):
        coach, nabh, _ = world
        self.started(coach, nabh)
        out = coach.contest_end("window")
        last = out["history"][0]
        assert out["live"] is None and last["reason"] == "window" and "left the contest window" in last["why"]
        assert last["solved"] == 0 and last["change"] < 0 and out["rating"] == last["rating_after"]

    def test_time_running_out_ends_it_on_its_own(self, world):
        coach, nabh, clock = world
        live = self.started(coach, nabh)
        clock.now += dsa_module.CONTEST_MINUTES * 60 + 1
        out = coach.contests()
        assert out["live"] is None and out["history"][0]["reason"] == "time"
        assert coach.problem(live["problems"][0]["id"])["contest"] is None

    def test_an_open_problem_already_here_is_used_before_writing_one(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made(title="Already here"))
        here = coach.another("Easy")
        nabh.answers += [made(title="M1"), made(title="M2")]
        live = coach.contest_start()["live"]
        assert live["problems"][0]["id"] == here["id"]


# ---- 2026-12-11: the talking mock interviewer (inside a strict round; never the solution) ---------------------------------------------

class TestMockInterviewer:
    def round(self, coach, nabh):
        nabh.answers.append(made())
        p = coach.today()
        coach.interview(p["id"], "start")
        return p["id"]

    def test_it_talks_only_during_a_round_and_opens_at_once(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        pid = coach.today()["id"]
        with pytest.raises(TeachError, match="during an interview round"):
            coach.interviewer(pid, "open")
        coach.interview(pid, "start")
        asked = len(nabh.asked)
        first = coach.interviewer(pid, "open")
        assert "talk me through" in first["say"] and len(nabh.asked) == asked  # fixed words: no model, no wait

    def test_it_answers_in_a_sentence_and_never_reads_out_code(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh)
        coach.interviewer(pid, "open")
        seen = []
        nabh.chat = lambda messages, **kw: (seen.append(messages), "Good start. ```python\nprint(1)\n``` **What** about an empty list?")[1]
        out = coach.interviewer(pid, "turn", "I'd sum them in one pass", code="def f(): pass")
        assert out["say"].startswith("Good start.") and out["say"].endswith("What about an empty list?")
        assert "```" not in out["say"] and "*" not in out["say"] and "print(1)" not in out["say"]
        system = seen[0][0]["content"]
        assert "NEVER give the solution" in system and seen[0][-1] == {"role": "user", "content": "I'd sum them in one pass"}

    def test_run_and_submit_results_get_a_fixed_line(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh)
        coach.interviewer(pid, "open")
        assert "fails a test" in coach.interviewer(pid, "event", verdict="wrong")["say"]
        assert coach.interviewer(pid, "event", verdict="nonsense")["say"] == ""

    def test_the_scorecard_comes_after_the_round(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh)
        coach.interviewer(pid, "open")
        nabh.chat = lambda messages, **kw: "Can you say why?"
        coach.interviewer(pid, "turn", "a loop that adds every number")
        with pytest.raises(TeachError, match="once the round is over"):
            coach.interviewer(pid, "score")
        coach.submit(pid, "python", SOLUTION, typed=100, mode="interview")
        nabh.chat = lambda messages, **kw: ('{"communication": 3, "problem_solving": 4, "coding": 4, "testing": 2, "hire": "Hire", '
                                            '"best": "Clear one-pass idea.", "improve": "Name edge cases.", "notes": ["said: a loop"]}')
        card = coach.interviewer(pid, "score")["score"]
        assert card["hire"] == "Hire" and card["problem_solving"] == 4 and card["accepted"] and card["turns"] == 1
        nabh.chat = lambda messages, **kw: (_ for _ in ()).throw(AssertionError("asked twice"))
        assert coach.interviewer(pid, "score")["score"] == card  # kept

    def test_silent_candidate_is_told_to_talk_without_a_model(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh)
        coach.interviewer(pid, "open")
        coach.interview(pid, "terminate", "ended")
        card = coach.interviewer(pid, "score")["score"]
        assert card["communication"] == 1 and "out loud" in card["improve"] and card["hire"] == "No hire"


# ---- 2026-12-12: the interview gets harder with the problem ("for easy its good ... for hard make sure its according to the question") ---

class TestInterviewByLevel:
    def round(self, coach, nabh, level):
        nabh.answers.append(made())
        pid = coach.today()["id"]
        coach.store.execute("UPDATE dsa_problems SET level = ? WHERE id = ?", (level, pid))
        coach.interview(pid, "start")
        return pid

    @pytest.mark.parametrize("level, style, minutes, words", [
        ("Easy", "Phone screen", 20, "Any working idea is a fine start"),
        ("Medium", "Onsite round", 35, "brute force and its complexity before you write code"),
        ("Hard", "Bar raiser", 50, "Don't code until we agree on the approach"),
    ])
    def test_each_level_opens_as_that_kind_of_round(self, world, level, style, minutes, words):
        coach, nabh, _ = world
        pid = self.round(coach, nabh, level)
        first = coach.interviewer(pid, "open")
        assert first["style"] == style and f"{minutes} minutes" in first["say"] and words in first["say"]
        assert first["quiet"] == {"Easy": 150, "Medium": 120, "Hard": 90}[level]

    def test_hard_gives_one_hint_then_only_asks_and_the_phase_is_tracked(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh, "Hard")
        coach.interviewer(pid, "open")
        seen = []
        nabh.chat = lambda messages, **kw: (seen.append(messages[0]["content"]), "[hint] What if you kept a running total?")[1]
        out = coach.interviewer(pid, "turn", "I'm stuck")
        assert out["say"] == "What if you kept a running total?" and out["nudges_left"] == 0 and out["phase"] == "clarify"
        assert "bar-raiser" in seen[0] and "1 more small hint" in seen[0]
        nabh.chat = lambda messages, **kw: (seen.append(messages[0]["content"]), "What are you thinking?")[1]
        out = coach.interviewer(pid, "turn", "still stuck", code="import sys\n# TODO")
        assert "none left: do not hint" in seen[1] and out["phase"] == "approach"  # the starter is not code yet
        out = coach.interviewer(pid, "turn", "here it is", code="import sys\nnums = [int(x) for x in sys.stdin.read().split()[1:]]\nprint(sum(nums))\n")
        assert out["phase"] == "coding"

    def test_easy_hints_more_and_medium_wants_the_brute_force_first(self, world):
        coach, nabh, _ = world
        seen = []
        nabh.chat = lambda messages, **kw: (seen.append(messages[0]["content"]), "Go on.")[1]
        for level in ("Easy", "Medium"):
            pid = self.round(coach, nabh, level)
            coach.interviewer(pid, "open")
            coach.interviewer(pid, "turn", "hmm")
            coach.interview(pid, "terminate", "ended")
        assert "warm, encouraging" in seen[0] and "3 more small hints" in seen[0]
        assert "brute force with its complexity" in seen[1] and "2 more small hints" in seen[1]

    def test_time_checks_and_silence_follow_the_level(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh, "Hard")
        coach.interviewer(pid, "open")
        assert coach.interviewer(pid, "event", verdict="half")["say"].startswith("Halfway. Summarise")
        assert "About 8 minutes left" in coach.interviewer(pid, "event", verdict="late")["say"]  # 15% of 50
        assert coach.interviewer(pid, "event", verdict="quiet")["say"].startswith("What are you thinking right now?")
        assert "Find the input that breaks it yourself" in coach.interviewer(pid, "event", verdict="wrong")["say"]
        assert coach.interviewer(pid, "event", verdict="bar")["say"] == ""  # only real events speak

    def test_passing_at_hard_brings_a_follow_up_written_for_this_problem(self, world):
        coach, nabh, _ = world
        pid = self.round(coach, nabh, "Hard")
        coach.interviewer(pid, "open")
        seen = []
        nabh.chat = lambda messages, **kw: (seen.append(messages), "It passes. What's its complexity, and what if the crates arrived as a stream?")[1]
        out = coach.interviewer(pid, "event", verdict="accepted")
        assert "as a stream" in out["say"] and "Sum of the Crates" in seen[0][1]["content"]
        nabh.chat = lambda messages, **kw: (_ for _ in ()).throw(AssertionError("no model at Easy"))
        easy = self.round(coach, nabh, "Easy")
        coach.interviewer(easy, "open")
        assert coach.interviewer(easy, "event", verdict="accepted")["say"].startswith("Nice, every test passes")

    def test_the_hiring_bar_rises_with_the_level(self, world):
        coach, nabh, _ = world
        seen = []
        strong = ('{"communication": 4, "problem_solving": 4, "coding": 4, "testing": 4, "hire": "Strong hire", '
                  '"best": "Clear.", "improve": "More tests.", "notes": []}')
        pid = self.round(coach, nabh, "Hard")
        coach.interviewer(pid, "open")
        nabh.chat = lambda messages, **kw: "[hint] Try a running total." if len(seen) < 0 else (seen.append(messages[0]["content"]), "[hint] Think about a total.")[1]
        coach.interviewer(pid, "turn", "no idea")
        coach.interviewer(pid, "turn", "still no idea")  # a second hint: over Hard's budget of one
        coach.interview(pid, "terminate", "ended")  # never passed
        nabh.chat = lambda messages, **kw: (seen.append(messages[0]["content"]), strong)[1]
        card = coach.interviewer(pid, "score")["score"]
        assert card["hire"] == "Lean no hire" and card["level"] == "Hard" and card["style"] == "Bar raiser" and card["hints"] == 2
        assert "Hard bar raiser" in seen[-1]


class TestTheReportInTheChat:
    """2026-12-13: "tell me my dsa report" went to the model, which stalled for a minute, then read out the general tutor's
    lesson state instead of the coach's record. It is answered from the record now, without the model."""

    @pytest.mark.parametrize("words,period", [
        ("tell me my dsa report", "week"), ("tell me my dsa coach report", "week"), ("Tell me my dear say coach report.", "week"),
        ("Show me my DSA report bro", "week"), ("my monthly dsa report", "month"), ("dsa report for this month", "month"),
        ("D.S.A. report", "week"), ("how did i do in dsa this week?", "week"), ("how have i been doing in DSA this month", "month"),
        ("what's my coding report", "week"), ("Hey Xenio, give me my weekly DSA report please", "week"),
    ])
    def test_what_asks_for_the_report(self, words, period):
        assert parse_dsa_command(words) == {"action": "report", "period": period}

    @pytest.mark.parametrize("words", ["write a report on DSA", "tell me my essay report", "dsa report generator in python", "report a bug"])
    def test_what_does_not(self, words):
        assert parse_dsa_command(words) is None

    def test_the_fast_path_says_the_record_and_shows_the_card(self, world, monkeypatch):
        from app.fastpath import FastPath
        from app.safety.policy import PathPolicy

        coach, nabh, _ = world
        monkeypatch.setattr(dsa_module, "_coach", coach)
        nabh.answers.append(made())
        p = coach.today()
        coach.submit(p["id"], "python", WRONG, typed=50, seconds=60)
        coach.submit(p["id"], "python", SOLUTION, typed=100, seconds=60)
        asked = len(nabh.asked) if hasattr(nabh, "asked") else None
        fast = FastPath(PathPolicy(workspace=coach.store.path.parent))
        reply = asyncio.run(fast.handle("tell me my dsa report"))
        assert reply.ok and reply.attachments == [{"kind": "dsa_report", "id": "week"}]
        assert reply.text.startswith("This week: 1 problem solved (1 ") and "2 submissions, 50% accepted" in reply.text
        assert "Last week: 0 solved, so you're up 1." in reply.text
        if asked is not None:
            assert len(nabh.asked) == asked  # no model
        reply = asyncio.run(fast.handle("my monthly dsa report"))
        assert reply.attachments == [{"kind": "dsa_report", "id": "month"}] and reply.text.startswith("This month:")

    def test_an_empty_record_says_so_plainly(self, world):
        from app.teacher.dsa import describe_report

        coach, _, _ = world
        words = describe_report(coach.report("week"))
        assert words.startswith("This week: 0 problems solved, 0 minutes of practice on 0 days.") and "Nothing solved" in words

    def test_the_model_can_read_it_too_and_it_is_only_reading(self, world, monkeypatch):
        from app.safety.policy import RiskLevel, classify_teach_tool
        from app.tools import teacher as teacher_tool

        coach, _, _ = world
        monkeypatch.setattr(dsa_module, "_coach", coach)
        teacher_tool.install(coach.teacher)
        try:
            out = teacher_tool.teach({"action": "dsa_report", "period": "month"}, None)
        finally:
            teacher_tool.install(None)
        assert out.ok and out.data["period"] == "month" and "This month:" in out.data["report"]
        assert classify_teach_tool({"action": "dsa_report"}).level == RiskLevel.READ


class TestHelpStillCounts:
    """2026-12-14: "don't just block XENIO: problems solved with XENIO must count as solved; 6 XP instead of 12 is fine, and a fix of
    my code can cost 2 XP"."""

    def test_a_medium_solved_after_the_solution_earns_6_and_counts(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.store.execute("UPDATE dsa_problems SET level = 'Medium' WHERE id = ?", (p["id"],))
        coach.reveal(p["id"])
        assert coach.problem(p["id"])["seen"] and coach.problem(p["id"])["worth"] == 6
        out = coach.submit(p["id"], "python", SOLUTION, typed=100)
        assert out["solved_now"] and out["points"] == 6 and out["counted"]
        assert coach.streak()["today"] == 1 and coach.streak()["current"] == 1  # today's count and the streak
        assert coach.status()["heat"][-1]["solved"] == 1  # and today's square on the heat map

    def test_pasting_the_shown_solution_still_does_not_count(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.reveal(p["id"])
        out = coach.submit(p["id"], "python", SOLUTION, pasted=400)
        assert not out["solved_now"] and out["flags"] == ["pasted"] and coach.problem(p["id"])["status"] == "revealed"

    def test_each_fix_costs_2_and_a_solve_always_earns_at_least_1(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        p = coach.today()
        coach.store.execute("UPDATE dsa_problems SET fixes = 2 WHERE id = ?", (p["id"],))
        assert coach.problem(p["id"])["worth"] == 10 - 4
        coach.store.execute("UPDATE dsa_problems SET fixes = 9, seen = 1 WHERE id = ?", (p["id"],))
        assert coach.problem(p["id"])["worth"] == 1

    def test_a_problem_whose_solution_was_shown_before_today_can_be_solved_now(self, tmp_path):
        import sqlite3

        from app.teacher.engine import Teacher
        from app.teacher.store import LearningStore

        store = LearningStore(tmp_path / "l.db")
        DsaCoach(Teacher(store, nabh_factory=lambda: None))
        conn = sqlite3.connect(tmp_path / "l.db")
        conn.execute("ALTER TABLE dsa_problems DROP COLUMN seen")  # as before the change
        conn.execute("INSERT INTO dsa_problems (day, kind, stage, concept, level, title, body, checks, status, created) "
                     "VALUES ('2026-12-01', 'daily', 'arrays', 'x', 'Easy', 'Two Sum', '{}', '[]', 'revealed', '2026-12-01T10:00:00')")
        conn.commit()
        conn.close()
        DsaCoach(Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: None))
        row = sqlite3.connect(tmp_path / "l.db").execute("SELECT seen FROM dsa_problems WHERE title = 'Two Sum'").fetchone()
        assert row == (1,)


class TestLessonsEarnXp:
    """2026-12-14: "completing lessons will give XP too". 10 for a finished lesson, 1 less for each revealed step, never under 5."""

    @staticmethod
    def lesson(coach, idea, steps=2, reached=2, skipped=0, revealed=0):
        body = {"title": idea, "hook": "", "recap": [], "outline": [f"part {i}" for i in range(steps)],
                "steps": [{"title": f"Step {i}", "teach": f"idea {i}", "check": {"kind": "choice", "question": "which?", "options": ["no", "yes"], "answer": 1, "why": "because"}}
                          for i in range(steps)]}
        answers = {str(i): {"right": True, "tries": 1, **({"revealed": True} if i < revealed else {})} for i in range(min(reached, steps))}
        coach.store.execute("INSERT OR REPLACE INTO dsa_lessons (stage, idea, body, reached, answers, skipped, created) VALUES ('arrays', ?, ?, ?, ?, ?, ?)",
                            (idea, json.dumps(body), reached, json.dumps(answers), skipped, coach._now()))

    def test_finished_lessons_count_unfinished_and_skipped_do_not(self, world):
        coach, _, _ = world
        self.lesson(coach, "Counting with a hash map")                   # finished: 10
        self.lesson(coach, "Prefix sums", steps=8, reached=8, revealed=7)  # finished, 7 revealed: 10 - 7 -> at least 5
        self.lesson(coach, "Sorting to find pairs and groups", reached=1)  # half way: nothing yet
        xp = coach.xp()
        assert xp["points"] == 15 and xp["lessons"] == 2 and xp["lesson_points"] == 15
        self.lesson(coach, "Sorting to find pairs and groups", skipped=1, reached=0)
        assert coach.xp()["points"] == 15  # "I already know this" is not a finished lesson

    def test_answering_the_last_step_says_the_xp(self, world):
        coach, _, _ = world
        coach.prefetch = False
        self.lesson(coach, "Counting with a hash map", steps=2, reached=1)
        out = coach.answer_step("arrays", "Counting with a hash map", 1, 1)
        assert out["right"] and out["lesson_xp"] == 10 and out["xp"]["points"] == 10
        self.lesson(coach, "Prefix sums", steps=2, reached=0)
        assert "lesson_xp" not in coach.answer_step("arrays", "Prefix sums", 0, 1)  # not the last step


class TestADayOnTheHeatMap:
    """2026-12-14: "if I click on a particular day on the heat map it must show which lesson and whatever progress was completed that day"."""

    def test_a_day_shows_its_solves_attempts_time_and_lessons_and_nothing_from_other_days(self, world):
        coach, nabh, clock = world
        coach.prefetch = False
        nabh.answers += [made(), made(title="Other crates")]
        p = coach.today()
        coach.submit(p["id"], "python", WRONG, typed=50, seconds=60)
        coach.submit(p["id"], "python", SOLUTION, typed=100, seconds=60)
        q = coach.another()
        coach.submit(q["id"], "python", WRONG, typed=50, seconds=30)
        TestLessonsEarnXp.lesson(coach, "Counting with a hash map", steps=2, reached=1)
        coach.answer_step("arrays", "Counting with a hash map", 1, 1)  # the last step: finished today
        today = coach._now()[:10]
        d = coach.day(today)
        assert [s["title"] for s in d["solved"]] == ["Sum of the Crates"] and d["solved"][0]["points"] > 0
        assert [w["title"] for w in d["worked"]] == ["Other crates"] and d["worked"][0]["submissions"] == 1
        assert d["submissions"] == 3 and d["accepted"] == 1 and d["minutes"] >= 2
        lesson = d["lessons"][0]
        assert lesson["idea"] == "Counting with a hash map" and lesson["finished"] and lesson["state"] == "done" and lesson["steps_done"] == 1 and lesson["xp"] == 10
        assert d["xp"] == d["solved"][0]["points"] + 10 and not d["empty"]
        clock.now += 86400  # the next day: nothing of yesterday's shows
        tomorrow = coach._now()[:10]
        assert coach.day(tomorrow)["empty"] and coach.day(tomorrow)["lessons"] == []

    def test_old_lesson_steps_without_a_time_only_say_the_day_the_lesson_was_opened(self, world):
        coach, _, _ = world
        TestLessonsEarnXp.lesson(coach, "Prefix sums", steps=3, reached=3)  # finished before finish times were kept
        d = coach.day(coach._now()[:10])
        lesson = d["lessons"][0]
        assert lesson["opened"] and not lesson["finished"] and lesson["steps_done"] == 0 and lesson["xp"] == 0

    def test_a_bad_day_is_refused(self, world):
        coach, _, _ = world
        with pytest.raises(TeachError):
            coach.day("yesterday")


class TestASlowModelDoesNotHoldUpAProblem:
    """2026-12-15: "the questions are not showing up". Nabh hung for minutes; now the backup is asked as well after HEDGE_AFTER seconds."""

    def test_the_backup_answers_while_the_first_model_hangs(self, world, monkeypatch):
        import threading

        coach, _, _ = world
        monkeypatch.setattr(dsa_module, "HEDGE_AFTER", 0.05)
        release = threading.Event()

        class Hangs:
            def chat_json(self, messages, **kw):
                release.wait(5)
                raise dsa_module.NabhError("timeout", "Nabh did not answer")

        class Quick:
            def chat_json(self, messages, **kw):
                return {"ok": True}

        tried: set[str] = set()
        raw, who = coach._hedged((Hangs(), "glm-5-2", True), (Quick(), "free-model", False), [], 0.6, tried)
        release.set()
        assert raw == {"ok": True} and who[1] == "free-model" and tried == set()

    def test_a_quick_first_answer_never_asks_the_backup_and_two_failures_say_so(self, world, monkeypatch):
        coach, _, _ = world
        monkeypatch.setattr(dsa_module, "HEDGE_AFTER", 5)
        asked = []

        class Answers:
            def __init__(self, name, fail=False):
                self.name, self.fail = name, fail

            def chat_json(self, messages, **kw):
                asked.append(self.name)
                if self.fail:
                    raise dsa_module.NabhError("provider", "busy")
                return {"by": self.name}

        tried: set[str] = set()
        raw, who = coach._hedged((Answers("a"), "a", True), (Answers("b"), "b", False), [], 0.6, tried)
        assert raw == {"by": "a"} and asked == ["a"]
        with pytest.raises(dsa_module.NabhError):
            coach._hedged((Answers("a", True), "a", True), (Answers("b", True), "b", False), [], 0.6, tried)
        assert tried == {"b"}  # the failed backup is not asked again


class Talker(FakeNabh):
    """A model that chats: each answer is a text, or a NabhError to raise."""

    def __init__(self, *answers):
        super().__init__(*answers)
        self.models, self.thinks = [], []

    def chat(self, messages, model="", think=True, **kw):
        self.asked.append(messages)
        self.models.append(model)
        self.thinks.append(think)
        out = self.answers.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


class TestMarkAndAsk:
    """2026-12-22: "mark and ask in teach mode so i can ask a specific thing"."""

    def open(self, coach, reached=0, right=False):
        TestLessonsEarnXp.lesson(coach, "Prefix sums", steps=3, reached=reached)

    def test_marked_words_are_answered_from_the_step_and_kept_with_it(self, world):
        coach, nabh, _ = world
        self.open(coach)
        free = Talker("It is the sum so far.", "Yes, like a running total.")
        coach._free = lambda: free
        out = coach.lesson_ask("arrays", "Prefix sums", 0, "what does this mean?", "idea 0", "cpp")
        assert out["reply"] == "It is the sum so far." and out["left"] == 59
        assert [(m["role"], m["quote"], m["step"]) for m in out["talk"]] == [("you", "idea 0", 0), ("xenio", "", 0)]
        system, sent = free.asked[0][0]["content"], free.asked[0][-1]["content"]
        assert "C++" in system and "Never give its answer" in system      # its exercise is still unanswered
        assert "<<MARKED>>\nidea 0\n<<END>>" in sent and "what does this mean?" in sent
        assert "idea 0" in free.asked[0][1]["content"] and "idea 1" not in str(free.asked[0])  # only this step, never the next
        assert free.thinks == [False] and nabh.asked == []                # a free model, at once; nothing paid
        coach.lesson_ask("arrays", "Prefix sums", 0, "like a total?")
        assert "It is the sum so far." in str(free.asked[1])              # the conversation goes on
        lesson = coach._public_lesson("arrays", "Prefix sums", coach._lesson_row("arrays", "Prefix sums"))
        assert len(lesson["talk"]) == 4                                   # and is there when the lesson is opened again

    def test_marking_alone_is_a_question_and_nothing_at_all_is_not(self, world):
        coach, _, _ = world
        self.open(coach)
        coach._free = lambda: Talker("Plainly: ...")
        assert coach.lesson_ask("arrays", "Prefix sums", 0, "", "idea 0")["talk"][0]["text"] == "Explain this part to me."
        with pytest.raises(TeachError, match="mark something"):
            coach.lesson_ask("arrays", "Prefix sums", 0, " ", "")

    def test_a_step_not_open_yet_and_a_used_up_day_are_refused(self, world, monkeypatch):
        from app.teacher import dsa

        coach, _, _ = world
        self.open(coach)
        coach._free = lambda: Talker("ok")
        for index in (1, -1, "x"):
            with pytest.raises(TeachError):
                coach.lesson_ask("arrays", "Prefix sums", index, "why?")
        monkeypatch.setattr(dsa, "LESSON_ASK_PER_DAY", 1)
        coach.lesson_ask("arrays", "Prefix sums", 0, "why?")
        with pytest.raises(TeachError, match="more tomorrow"):
            coach.lesson_ask("arrays", "Prefix sums", 0, "and why?")

    def test_a_failed_answer_keeps_no_question_and_says_it_in_plain_words(self, world):
        from app.integrations.nabh import NabhError

        coach, _, _ = world
        self.open(coach)
        coach.teacher._nabh = lambda: None
        coach._free = lambda: Talker(NabhError("bad_response", "empty"), NabhError("rejected", "no endpoint"))
        with pytest.raises(TeachError) as said:
            coach.lesson_ask("arrays", "Prefix sums", 0, "why?")
        assert "rejected" not in str(said.value) and "Try again" in str(said.value)
        assert coach.lesson_talk("arrays", "Prefix sums") == []


class TestTranslation:
    """2026-12-22: "the solution is in python only": the models that translate, in order, and what is taken from them."""

    def run(self, coach, monkeypatch, free, verdicts):
        from app.teacher import dsa

        judged = iter(verdicts)
        monkeypatch.setattr(dsa.judge, "judge", lambda sig, lang, code, checks: {"verdict": next(judged), "results": [], "compile_error": "x"})
        monkeypatch.setattr(dsa.judge, "starter", lambda sig, lang: "class Solution {};")
        coach._free = lambda: free
        return coach._translate({}, [], "print(1)", "cpp")

    def test_a_free_model_does_it_without_thinking_and_an_empty_one_is_passed_over(self, world, monkeypatch):
        from app.integrations.nabh import NabhError

        coach, nabh, _ = world
        free = Talker(NabhError("bad_response", "empty"), "```cpp\nint x;\n```")
        assert self.run(coach, monkeypatch, free, ["accepted"]) == "int x;\n"
        assert free.thinks == [False, False] and len(set(free.models)) == 2 and nabh.asked == []

    def test_a_model_that_fails_its_own_repair_is_replaced(self, world, monkeypatch):
        coach, _, _ = world
        free = Talker("a", "b", "c")
        assert self.run(coach, monkeypatch, free, ["wrong", "wrong", "accepted"]) == "c\n"
        assert free.models[0] == free.models[1] != free.models[2]
        assert "it failed" in str(free.asked[1]) and "it failed" not in str(free.asked[2])


class TestYourInterview:
    """2026-12-24: until the day the coach takes what they ask for, beginning with what you have begun already."""

    def test_its_topics_come_first_but_never_before_a_review_or_a_stage_that_you_chose(self, world):
        coach, _, _ = world
        assert coach._pick(set())[0] == "arrays" and coach.status()["focus"] is None
        coach.next_interview = lambda: {"who": "Acme", "role": "SDE intern", "when": "Monday at 11 AM", "stages": ["heaps", "stack", "cooking"]}
        stage, idea, level, why = coach._pick(set())
        assert (stage, level, why) == ("stack", "Easy", "interview") and coach._pick({idea})[1] != idea
        assert coach.status()["focus"]["names"] == ["Stacks", "Heaps"] or coach.status()["focus"]["stages"] == ["stack", "heaps"]
        coach.configure(stage="arrays")
        assert coach._pick(set())[0] == "arrays"

    def test_nothing_breaks_when_the_mail_is_away_or_they_ask_for_no_code(self, world):
        coach, _, _ = world

        def away():
            raise RuntimeError("no mail")

        coach.next_interview = away
        assert coach._pick(set())[0] == "arrays" and coach.status()["focus"] is None
        coach.next_interview = lambda: {"who": "Acme", "role": "", "when": "today", "stages": ["cooking"]}
        assert coach._pick(set())[3] == "new"
