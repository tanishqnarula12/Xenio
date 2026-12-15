"""2026-12-12: the speed drill (app/teacher/speed.py: only on what has been studied, the current topic mixed with the earlier ones) and the
interview replay (app/teacher/replay.py: the round on a timeline, its quiet moments and what a strong candidate might have said)."""

import json

import pytest

from app.teacher import speed
from app.teacher.engine import TeachError
from tests.test_dsa import SOLUTION, fake_sandbox, made, world  # noqa: F401 - the DSA tests' coach, fake model and fake sandbox


def study(coach, stage, idea, reached=3):
    coach.store.execute("INSERT OR REPLACE INTO dsa_lessons (stage, idea, body, reached, created) VALUES (?, ?, '{}', ?, ?)",
                        (stage, idea, reached, coach._now()))


def cards_for(asked_text):
    """What a model would write for each card asked for: one per line of the request."""
    out = []
    for line in asked_text.splitlines():
        ref = line.split(":")[0] if line.startswith("c") else ":".join(line.split(":")[:4])
        out.append({"ref": ref, "title": "Own one", "statement": f"Given a list of numbers, answer a question about it quickly ({ref}). Example: [1, 2] gives 3.",
                    "constraints": "1 <= n <= 10^5", "time": "O(n)", "space": "O(n)", "idea": "Keep what you have seen so each lookup is O(1)."})
    return {"cards": out}


class Writer:
    """A fake model that writes the cards it is asked for (and remembers what it was asked)."""
    def __init__(self, nabh):
        self.asked = []
        nabh.chat_json = self

    def __call__(self, messages, **kw):
        text = messages[-1]["content"]
        self.asked.append(text)
        if "speed drill: for each card" in messages[0]["content"]:
            return {"cards": [{"i": 0, "ok": True, "tip": "Yes: remember what you've seen."}]}
        return cards_for(text)


class TestSpeedDrillOnlyOnWhatWasStudied:
    def test_nothing_studied_means_no_drill(self, world):
        coach, _, _ = world
        with pytest.raises(TeachError, match="only asks about what you have studied"):
            coach.speed.start()

    def test_a_lesson_only_opened_does_not_count_and_nothing_unstudied_is_ever_asked(self, world):
        coach, nabh, _ = world
        study(coach, "arrays", "Counting with a hash map")
        study(coach, "arrays", "Prefix sums", reached=0)  # opened, not studied yet
        w = Writer(nabh)
        drill = coach.speed.start()
        assert drill["topics"] == {"current": ["Counting with a hash map"], "earlier": []}
        assert all("pattern: Counting with a hash map" in line for line in w.asked[0].splitlines())
        assert "Two Sum" in w.asked[0] and "Prefix" not in w.asked[0] and "Palindrome" not in w.asked[0]
        assert len(drill["cards"]) == speed.PER_IDEA and all(c["patterns"] == [] for c in drill["cards"])  # one pattern: no pattern question
        assert all(len(c["times"]) == 4 for c in drill["cards"])

    def test_the_current_topic_is_mixed_with_the_earlier_ones_and_choices_are_only_studied_patterns(self, world):
        coach, nabh, _ = world
        for idea in ("Counting with a hash map", "Prefix sums"):
            study(coach, "arrays", idea)
        study(coach, "two_pointers", "Pointers from both ends")
        Writer(nabh)
        drill = coach.speed.start()
        assert drill["topics"] == {"current": ["Pointers from both ends"], "earlier": ["Counting with a hash map", "Prefix sums"]}
        topics = [c["topic"] for c in drill["cards"]]
        assert len(topics) == speed.CARDS and topics.count("current") == 4 and topics.count("earlier") == 6
        allowed = {"Counting with a hash map", "Prefix sums", "Pointers from both ends", speed.BRUTE}
        for c in drill["cards"]:
            assert set(c["patterns"]) <= allowed and speed.BRUTE in c["patterns"] and len(c["patterns"]) == 4
        assert "statement" in drill["cards"][0] and "idea" not in drill["cards"][0] and "title" not in drill["cards"][0]  # nothing given away

    def test_answers_are_marked_at_once_and_the_spoken_idea_is_read_at_the_end(self, world):
        coach, nabh, _ = world
        study(coach, "arrays", "Counting with a hash map")
        study(coach, "two_pointers", "Pointers from both ends")
        Writer(nabh)
        drill = coach.speed.start()
        first = drill["cards"][0]
        stored = json.loads(coach.store.one("SELECT cards FROM dsa_speed")["cards"])[0]
        out = coach.speed.answer(drill["id"], 0, stored["idea"], "O(n)", 12, said="keep a set of what I've seen")
        assert out["result"]["pattern_ok"] and out["result"]["time_ok"] and out["result"]["points"] == 4  # 2 + 1 + fast
        assert out["result"]["idea"] == stored["idea"] and out["result"]["title"]
        wrong = coach.speed.answer(drill["id"], 1, speed.BRUTE, "O(n^2)", 50)
        assert not wrong["result"]["pattern_ok"] and wrong["result"]["points"] == 0
        assert first["patterns"]
        done = coach.speed.finish(drill["id"])
        assert done["finished"] and done["score"] == 4 and done["summary"]["max"] == 4 * len(done["cards"])
        assert json.loads(coach.store.one("SELECT answers FROM dsa_speed")["answers"])["0"]["tip"].startswith("Yes")
        hist = coach.speed.history()
        assert hist["drills"][0]["score"] == 4 and hist["studied"]["current"] == ["Pointers from both ends"]

    def test_a_card_that_names_the_problem_is_never_kept(self, world):
        coach, nabh, _ = world
        study(coach, "arrays", "Counting with a hash map")
        nabh.chat_json = lambda messages, **kw: {"cards": [{"ref": "c1", "statement": "This is Two Sum: find two numbers that add up to the target value given.",
                                                            "time": "O(n)", "space": "O(n)", "idea": "x"}]}
        with pytest.raises(TeachError, match="not enough problems"):
            coach.speed.start()
        assert coach.store.one("SELECT COUNT(*) AS n FROM dsa_speed_cards")["n"] == 0


class TestInterviewReplay:
    def test_the_round_on_a_timeline_with_its_quiet_moments_and_advice(self, world):
        coach, nabh, clock = world
        nabh.answers.append(made())
        pid = coach.today()["id"]
        coach.interview(pid, "start")
        coach.interviewer(pid, "open")
        nabh.chat = lambda messages, **kw: "Good. What would you do first?"
        clock.now += 20
        coach.interviewer(pid, "turn", "I'd add them up", code="import sys\n# TODO")
        clock.now += 30
        coach.interviewer(pid, "snap", code="import sys\nprint(1)")
        clock.now += 200  # blank for over three minutes
        coach.interviewer(pid, "event", verdict="quiet", code="import sys\nprint(1)")
        clock.now += 40
        coach.interviewer(pid, "turn", "maybe a running total", code="import sys\ntotal = 0\n")
        with pytest.raises(TeachError, match="once the round is over"):
            coach.interviewer(pid, "replay")
        clock.now += 30
        coach.submit(pid, "python", SOLUTION, typed=100, mode="interview")
        asked = []
        nabh.chat_json = lambda messages, **kw: (asked.append(messages[-1]["content"]),
                                                 {"moments": [{"i": 0, "say": "Let me try the first example by hand: 1 + 2 + 3.", "why": "It gets you unstuck."}]})[1]
        r = coach.interviewer(pid, "replay")["replay"]
        kinds = [e["kind"] for e in r["events"]]
        assert kinds.count("you") == 2 and "submit" in kinds and kinds.count("code") >= 3 and r["length"] >= 320
        quiet = [q for q in r["quiet"] if q["seconds"] >= 200]
        assert len(quiet) == 1 and quiet[0]["said_before"] == "I'd add them up" and quiet[0]["say"].startswith("Let me try the first example")
        assert "Their last words before: I'd add them up" in asked[0]
        nabh.chat_json = lambda messages, **kw: (_ for _ in ()).throw(AssertionError("advice is kept"))
        again = coach.interviewer(pid, "replay")["replay"]
        assert again["quiet"][0]["say"] == quiet[0]["say"]
        assert coach.interviewer(pid, "rounds")["rounds"][0]["id"] == r["id"]
        assert r["snaps"][-1] == SOLUTION  # the final code is kept when the round ends

    def test_snapshots_only_while_the_round_is_on(self, world):
        coach, nabh, _ = world
        nabh.answers.append(made())
        pid = coach.today()["id"]
        with pytest.raises(TeachError, match="during an interview round"):
            coach.interviewer(pid, "snap", code="x")
        with pytest.raises(TeachError, match="no interview round with the interviewer"):
            coach.interviewer(pid, "replay")
