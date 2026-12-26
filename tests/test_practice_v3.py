"""2026-12-11, part 3: the complexity check on Accepted (ranked big-O; slower than expected comes back as a re-solve)."""

import pytest

from app.teacher import bigo
from tests.test_judge import PY, two_sum_problem, world  # noqa: F401 - fixture
from tests.where import walled


@pytest.mark.parametrize("mine,expected,verdict", [
    ("O(n)", "O(n)", "same"), ("O(N)", "O(n)", "same"), ("O(n^2)", "O(n)", "slower"), ("O(n²)", "O(n)", "slower"),
    ("O(n log n)", "O(n)", "slower"), ("O(n)", "O(n log n)", "faster"), ("O(n + m)", "O(n)", "same"), ("O(V+E)", "O(n)", "same"),
    ("O(2^n)", "O(n^2)", "slower"), ("O(n!)", "O(2^n)", "slower"), ("O(log n)", "O(1)", "slower"), ("O(sqrt(n))", "O(n)", "faster"),
    ("O(nums.length^2)", "O(n)", "slower"), ("O(len(s))", "O(n)", "same"), ("O(m·n)", "O(n*m)", "same"),
    ("O(n*k)", "O(n)", "unknown"),  # k may be 26 letters: not claimed
    ("whatever", "O(n)", "unknown"), ("O(n)", None, "unknown"),
])
def test_complexities_are_ranked_not_compared_as_text(mine, expected, verdict):
    assert bigo.compare(mine, expected) == verdict


def _accepted(world):
    coach, nabh = world
    nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
    p = coach.practice(1)
    assert coach.submit(p["id"], "python", PY, typed=len(PY))["all_passed"]
    return coach, nabh, p


@walled
def test_slower_than_expected_comes_back_as_a_re_solve_tomorrow(world):
    coach, nabh, p = _accepted(world)
    nabh.chat = lambda messages, **kw: "TIME: O(n^2)\nSPACE: O(1)\nWHY: two nested loops."
    out = coach.analyze(p["id"], PY, "python", auto=True)
    assert out["verdict"] == "slower" and out["optimise_due"]
    item = next(r for r in coach.resolves()["upcoming"] + coach.resolves()["due"] if r["id"] == p["id"])
    assert item["optimise"] is True and item["due"] == out["optimise_due"] and item["expected"] == "O(n)"
    assert coach.problem(p["id"])["cx"]["verdict"] == "slower"
    # written again at O(n): the flag goes
    nabh.chat = lambda messages, **kw: "TIME: O(n)\nSPACE: O(n)\nWHY: one pass."
    assert coach.analyze(p["id"], PY, "python", auto=True)["verdict"] == "same"
    item = next(r for r in coach.resolves()["upcoming"] + coach.resolves()["due"] if r["id"] == p["id"])
    assert item["optimise"] is False


@walled
def test_as_fast_as_expected_changes_no_schedule(world):
    coach, nabh, p = _accepted(world)
    before = {r["id"]: r["due"] for r in coach.resolves()["upcoming"]}
    nabh.chat = lambda messages, **kw: "TIME: O(n)\nSPACE: O(n)\nWHY: one pass."
    out = coach.analyze(p["id"], PY, "python", auto=True)
    assert out["verdict"] == "same" and out["optimise_due"] == ""
    assert {r["id"]: r["due"] for r in coach.resolves()["upcoming"]} == before
