"""The LeetCode-style judge (app/teacher/judge.py): real code, really run in the macOS sandbox. Only the teaching model is a stand-in."""

import json
import threading
import time

import pytest

from app.integrations.nabh import NabhError
from app.teacher import dsa, judge, sandbox
from app.teacher.dsa import DsaCoach
from app.teacher.engine import TeachError, Teacher
from app.teacher.store import LearningStore

pytestmark = pytest.mark.skipif(not {"python", "cpp", "javascript"} <= set(sandbox.available()), reason="needs the macOS sandbox with Python, C++ and Node")

TWO_SUM = judge.signature({"function": "twoSum", "params": [{"name": "nums", "type": "int[]"}, {"name": "target", "type": "int"}], "returns": "int[]"})
PY = "class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:\n        seen = {}\n        for i, x in enumerate(nums):\n            if target - x in seen:\n                return [seen[target - x], i]\n            seen[x] = i\n"
CPP = ("class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        unordered_map<int, int> m;\n"
       "        for (int i = 0; i < (int)nums.size(); i++) { if (m.count(target - nums[i])) return {m[target - nums[i]], i}; m[nums[i]] = i; }\n        return {};\n    }\n};\n")
JS = "var twoSum = function(nums, target) {\n    const m = new Map();\n    for (let i = 0; i < nums.length; i++) { if (m.has(target - nums[i])) return [m.get(target - nums[i]), i]; m.set(nums[i], i); }\n};\n"
CASES = [[[2, 7, 11, 15], 9], [[3, 2, 4], 6], [[3, 3], 6]]


def checks(cases, answers):
    return [{"name": f"Test {i + 1}", "args": judge.compact(c), "expected": a} for i, (c, a) in enumerate(zip(cases, answers))]


class TestTheJudge:
    @pytest.mark.parametrize("language,code", [("python", PY), ("cpp", CPP), ("javascript", JS)])
    def test_each_language_writes_only_the_method_and_every_case_runs_in_one_process(self, language, code):
        out = judge.judge(TWO_SUM, language, code, checks(CASES, ["[0,1]", "[1,2]", "[0,1]"]))
        assert out["verdict"] == "accepted" and out["passed"] == out["total"] == 3

    def test_it_stops_at_the_first_wrong_answer_and_shows_that_case_as_leetcode_does(self):
        wrong = PY.replace("return [seen[target - x], i]", "return [i, i] if x == 11 else [seen[target - x], i]")
        cases = [[[1, 2], 3], [[2, 7, 11, 15], 18], [[3, 3], 6]]
        out = judge.judge(TWO_SUM, "python", wrong, checks(cases, ["[0,1]", "[1,2]", "[0,1]"]))
        assert out["verdict"] == "wrong" and out["passed"] == 1 and out["total"] == 3
        failing = out["results"][1]
        assert failing["stdin"] == "nums = [2,7,11,15]\ntarget = 18" and failing["got"] == "[2,2]" and failing["expected"] == "[1,2]"
        assert out["results"][2].get("skipped") is True  # not judged after the first wrong one

    def test_prints_are_the_learners_own_stdout_never_mixed_into_the_answer(self):
        code = PY.replace("        seen = {}\n", "        seen = {}\n        print('looking at', nums)\n")
        ran = judge.execute(TWO_SUM, "python", code, CASES[:1])
        assert ran["outputs"] == ["[0,1]"] and ran["stdouts"] == ["looking at [2, 7, 11, 15]"]

    def test_runtime_errors_point_at_the_learners_own_line(self):
        out = judge.judge(TWO_SUM, "python", "class Solution:\n    def twoSum(self, nums, target):\n        return [nums[99]]\n", checks(CASES, ["[0,1]"] * 3))
        assert out["verdict"] == "error" and 'File "solution.py", line 3' in out["results"][0]["error"] and "IndexError" in out["results"][0]["error"]

    def test_cpp_is_built_with_sanitizers_so_memory_bugs_are_runtime_errors_not_luck(self):
        for code, said in (("int* p = nullptr; return {*p};", "null pointer"), ("return {nums[50]};", "heap-buffer-overflow")):
            src = "class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        " + code + "\n    }\n};\n"
            out = judge.judge(TWO_SUM, "cpp", src, checks(CASES, ["[0,1]"] * 3))
            assert out["verdict"] == "error" and said in out["results"][0]["error"]

    def test_bits_stdcxx_works_as_on_the_judge_sites(self):
        out = judge.judge(TWO_SUM, "cpp", "#include <bits/stdc++.h>\nusing namespace std;\n" + CPP, checks(CASES, ["[0,1]", "[1,2]", "[0,1]"]))
        assert out["verdict"] == "accepted"

    def test_compile_errors_and_time_limits(self):
        out = judge.judge(TWO_SUM, "cpp", CPP.replace("return {};", "return nope;"), checks(CASES, ["[0,1]"] * 3))
        assert out["verdict"] == "compile" and "solution.cpp" in out["compile_error"]
        assert judge.judge(TWO_SUM, "javascript", "var twoSum = function(n, t) { return [0, 1 };", checks(CASES, ["[0,1]"] * 3))["verdict"] == "compile"
        slow = "class Solution:\n    def twoSum(self, nums, target):\n        while True:\n            pass\n"
        out = judge.judge(TWO_SUM, "python", slow, checks(CASES, ["[0,1]"] * 3))
        assert out["verdict"] == "time" and out["results"][0]["timed_out"]

    def test_trees_lists_in_place_any_order_and_doubles(self):
        tree = judge.signature({"function": "invertTree", "params": [{"name": "root", "type": "TreeNode"}], "returns": "TreeNode"})
        for lang, code in (("python", "class Solution:\n    def invertTree(self, root):\n        if root:\n            root.left, root.right = self.invertTree(root.right), self.invertTree(root.left)\n        return root\n"),
                           ("cpp", "class Solution { public: TreeNode* invertTree(TreeNode* r) { if (r) { swap(r->left, r->right); invertTree(r->left); invertTree(r->right); } return r; } };"),
                           ("javascript", "var invertTree = function(r) { if (r) { [r.left, r.right] = [invertTree(r.right), invertTree(r.left)]; } return r; };")):
            assert judge.execute(tree, lang, code, [[[4, 2, 7, 1, 3, 6, 9]], [[2, None, 3]], [[]]])["outputs"] == ["[4,7,2,9,6,3,1]", "[2,3]", "[]"], lang
        rev = judge.signature({"function": "reverseList", "params": [{"name": "head", "type": "ListNode"}], "returns": "ListNode"})
        code = "class Solution { public: ListNode* reverseList(ListNode* h) { ListNode* p = nullptr; while (h) { auto n = h->next; h->next = p; p = h; h = n; } return p; } };"
        assert judge.execute(rev, "cpp", code, [[[1, 2, 3]]])["outputs"] == ["[3,2,1]"]
        inplace = judge.signature({"function": "sortColors", "params": [{"name": "nums", "type": "int[]"}], "returns": "void", "inplace": "nums"})
        assert judge.starter(inplace, "python").count("in-place") == 1
        assert judge.execute(inplace, "python", "class Solution:\n    def sortColors(self, nums):\n        nums.sort()\n", [[[2, 0, 1]]])["outputs"] == ["[0,1,2]"]
        groups = judge.signature({"function": "groupAnagrams", "params": [{"name": "strs", "type": "string[]"}], "returns": "string[][]", "compare": "any_order"})
        assert judge.same(groups, '[["bat"],["nat","tan"]]', '[["tan","nat"],["bat"]]') and not judge.same(groups, '[["bat"]]', '[["tab"]]')
        avg = judge.signature({"function": "average", "params": [{"name": "a", "type": "int[]"}], "returns": "double"})
        assert judge.same(avg, "2.3333333333", "2.333333") and not judge.same(avg, "2.33", "2.4")
        assert not judge.same(TWO_SUM, "[0,1]", "[1,0]")  # exact unless the problem says any order

    def test_signatures_and_values_are_checked(self):
        assert judge.signature({"function": "class", "params": [{"name": "a", "type": "int"}], "returns": "int"}) is None
        assert judge.signature({"function": "f", "params": [{"name": "a", "type": "map"}], "returns": "int"}) is None
        assert judge.signature({"function": "f", "params": [{"name": "a", "type": "int[]"}], "returns": "void"}) is None  # void needs inplace
        assert judge.arguments(TWO_SUM, {"nums": [1, 2], "target": 3}) == [[1, 2], 3]
        assert judge.arguments(TWO_SUM, {"nums": [1, 2.5], "target": 3}) is None and judge.arguments(TWO_SUM, {"nums": [1]}) is None
        assert "vector<int>& nums, int target" in judge.starter(TWO_SUM, "cpp") and "var twoSum = function(nums, target)" in judge.starter(TWO_SUM, "javascript")


GENERATOR = """import sys, random, json
seed, count, size = sys.stdin.read().split()
random.seed(int(seed))
n_max = {"small": 8, "medium": 1000, "large": 20000}[size]
made = 0
while made < int(count):
    n = random.randint(2, n_max)
    nums = random.sample(range(-10**6, 10**6), n)
    i, j = random.sample(range(n), 2)
    target, seen = nums[i] + nums[j], set(nums)
    if sum(1 for x in nums if target - x in seen and x < target - x) != 1:
        continue  # exactly one answer, as the constraints promise
    made += 1
    print(json.dumps({"nums": nums, "target": target}))
"""


def two_sum_problem(plan=None):
    return {"title": "Two Sum", "statement": "Return the indices of the two numbers in `nums` that add up to `target`, smaller index first.",
            "signature": {"function": "twoSum", "params": [{"name": "nums", "type": "int[]"}, {"name": "target", "type": "int"}], "returns": "int[]"},
            "constraints": ["2 <= nums.length <= 2 * 10^4", "values are distinct", "exactly one answer"],
            "examples": [{"input": {"nums": [2, 7, 11, 15], "target": 9}, "output": [0, 1], "explain": "2 + 7 = 9"},
                         {"input": {"nums": [3, 2, 4], "target": 6}, "output": [1, 2], "explain": ""}],
            "tests": [{"name": "negatives", "input": {"nums": [-3, 4, 3, 90], "target": 0}, "output": [0, 2]},
                      {"name": "two only", "input": {"nums": [1, 5], "target": 6}, "output": [0, 1]},
                      {"name": "at the end", "input": {"nums": [1, 2, 3, 9], "target": 12}, "output": [2, 3]},
                      {"name": "zero", "input": {"nums": [0, 4, 3, 1], "target": 4}, "output": [0, 1]}],
            "test_plan": plan or {"small": 120, "medium": 40, "large": 3}, "hints": ["a", "b", "c"], "approach": "A hash map of seen values. O(n).",
            "complexity": {"time": "O(n)", "space": "O(n)"},
            "solution_python": PY, "generator_python": GENERATOR}


class FakeNabh:
    def __init__(self, *answers):
        self.answers, self.asked, self.chats = list(answers), [], []

    def chat_json(self, messages, **kw):
        self.asked.append(messages)
        return self.answers.pop(0)

    def chat(self, messages, **kw):
        self.chats.append(messages)
        return "Think about what you need to have seen before index i."


@pytest.fixture
def world(tmp_path):
    nabh = FakeNabh()
    coach = DsaCoach(Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: nabh))
    coach.configure(mix="original")
    return coach, nabh


class TestLeetCodeStyleProblems:
    def test_a_problem_gets_the_number_of_tests_its_plan_says_every_answer_the_references(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem())
        p = coach.today()
        assert p["style"] == "function" and p["signature"]["function"] == "twoSum" and set(p["languages"]) <= {"python", "cpp", "javascript"}
        assert p["examples"][0]["input"] == "nums = [2,7,11,15], target = 9" and p["examples"][0]["args"] == ["[2,7,11,15]", "9"]
        assert "class Solution" in p["starter"]["python"] and "class Solution" in p["starter"]["cpp"]
        assert 150 <= len(p["tests"]) <= 169 and sum(t.startswith("Large test") for t in p["tests"]) == 3
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        assert len({c["args"] for c in checks}) == len(checks)  # no test twice

    def test_no_test_breaks_the_stated_ranges(self, world):
        # 2026-12-08: a generated Two Sum target of -1261861791 made a correct C++ answer overflow; LeetCode keeps target within 10^9
        coach, nabh = world
        raw = two_sum_problem({"small": 60, "medium": 30, "large": 0})
        raw["constraints"] = ["2 <= nums.length <= 10^4", "-10^6 <= nums[i] <= 10^6", "-10^5 <= target <= 10^5", "exactly one answer"]
        raw["tests"].append({"name": "too big", "input": {"nums": [1, 999999], "target": 1000000}, "output": [0, 1]})
        nabh.answers.append(raw)
        p = coach.today()
        checks = json.loads(coach.store.one("SELECT checks FROM dsa_problems")["checks"])
        assert len(checks) > 20 and all(abs(json.loads(c["args"])[1]) <= 10**5 for c in checks) and len(p["tests"]) == len(checks)

    def test_a_tiny_plan_gives_few_tests(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 6, "medium": 0, "large": 1}))
        assert len(coach.today()["tests"]) == 2 + 4 + 6 + 1

    def test_submit_says_how_many_passed_and_run_compares_with_the_reference(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 30, "medium": 10, "large": 2}))
        p = coach.today()
        quadratic = "class Solution:\n    def twoSum(self, nums, target):\n        for i in range(len(nums)):\n            for j in range(i + 1, len(nums)):\n                if nums[i] + nums[j] == target:\n                    return [i, j]\n"
        out = coach.submit(p["id"], "cpp", CPP, typed=len(CPP))
        assert out["all_passed"] and out["solved_now"] and out["passed"] == out["total"] == len(p["tests"])
        out = coach.submit(p["id"], "python", quadratic, typed=len(quadratic))  # O(n^2) on 20 000 numbers: in time or not, it is judged
        assert out["verdict"] in ("time", "accepted") and out["total"] == len(p["tests"])
        ran = coach.run_cases(p["id"], "python", PY.replace("return [seen[target - x], i]", "return [i, seen[target - x]]"), [["[2,7,11,15]", "9"], ["[1,5]", "6"]])
        assert ran["cases"][0]["output"] == "[1,0]" and ran["cases"][0]["expected"] == "[0,1]" and not ran["all_passed"]
        with pytest.raises(TeachError, match="nums should be"):
            coach.run_cases(p["id"], "python", PY, [["[1, 2.5]", "3"]])

    def test_ask_xenio_coaches_while_open_and_counts_as_a_hint(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.today()
        out = coach.ask(p["id"], "I'm stuck, where do I start?", code="class Solution: pass", language="python")
        assert out["counted_as_hint"] and out["problem"]["hints_left"] == 2 and [m["role"] for m in out["problem"]["chat"]] == ["you", "xenio"]
        system = nabh.chats[-1][0]["content"]
        assert "Never write the solution, the full algorithm" in system and "Reference solution" not in nabh.chats[-1][1]["content"]
        assert "Answer exactly what they asked, first" in system and "One step at a time" in system
        coach.reveal(p["id"])
        assert not coach.ask(p["id"], "Break it down step by step")["counted_as_hint"]
        assert "Reference solution" in nabh.chats[-1][1]["content"] and "truly understand it, in depth" in nabh.chats[-1][0]["content"]

    def test_ask_xenio_has_a_limit_a_problem_and_a_day(self, world, monkeypatch):
        coach, nabh = world
        monkeypatch.setattr(dsa, "ASK_WHILE_OPEN", 2)
        monkeypatch.setattr(dsa, "ASK_AFTER", 1)
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.today()
        assert p["asks"]["problem"] == 2 and p["asks"]["problem_limit"] == 2
        coach.ask(p["id"], "one")
        assert coach.ask(p["id"], "two")["problem"]["asks"]["problem"] == 0
        with pytest.raises(TeachError, match="no questions left on this problem"):
            coach.ask(p["id"], "three")
        assert len(nabh.chats) == 2
        coach.reveal(p["id"])
        assert coach.problem(p["id"])["asks"]["problem"] == 1  # the walkthrough gets its own few
        monkeypatch.setattr(dsa, "ASK_PER_DAY", 3)
        coach.ask(p["id"], "walk me through it")
        with pytest.raises(TeachError, match="no questions left|today's 3 questions"):
            coach.ask(p["id"], "more")

    def test_an_old_stdin_problem_can_be_rewritten_and_its_draft_is_kept(self, world):
        coach, nabh = world
        nabh.answers.append({"title": "Old", "statement": "Sum.", "input_format": "n then n", "output_format": "sum", "constraints": [],
                             "examples": [{"input": "2\n1 2", "output": "3"}], "tests": [{"input": "1\n5", "output": "5"}, {"input": "2\n0 0", "output": "0"}, {"input": "1\n7", "output": "7"}],
                             "hints": [], "approach": "", "solution_python": "import sys; print(sum(map(int, sys.stdin.read().split()[1:])))"})
        try:
            p = coach.today()
        except TeachError:
            pytest.skip("the stdin stand-in problem did not verify")
        coach.save_code(p["id"], "python", "my old draft")
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        q = coach.upgrade(p["id"])
        assert q["id"] == p["id"] and q["style"] == "function" and q["code"] == ""
        assert json.loads(coach.store.one("SELECT body FROM dsa_problems")["body"])["previous_code"] == "my old draft"


BUGGY = CPP.replace("{\n", "\n", 1).replace("m.count(", "mm.count(")  # the learner's slips: a missing brace and a wrong name


class TestXenioHelpsWithTheCode:
    def test_a_small_fix_is_written_into_the_code_and_checked_on_the_examples(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), "```cpp\n" + CPP + "```\nCHANGES:\n- line 3: added the missing brace\n- line 5: mm -> m\nNOTE: nothing")[1]
        out = coach.fix(p["id"], BUGGY, "cpp")
        assert out["code"].strip() == CPP.strip() and out["changed"] <= 3 and [c["line"] for c in out["changes"]] == [3, 5]
        assert out["check"] == {"compiles": True, "passed": 2, "total": 2, "error": ""}
        # 2026-12-14: a fix is no longer a hint (that cost 40% of the XP); each fix costs 2 XP instead
        assert not out["counted_as_hint"] and out["cost"] == 2 and out["problem"]["fixes"] == 1 and out["problem"]["hints_left"] == len(p["hints"]) + p["hints_left"]
        assert out["problem"]["worth"] == dsa.POINTS[p["level"]] - 2 and "costs 2 XP" in out["problem"]["chat"][-1]["text"]
        assert out["problem"]["chat"][-1]["text"].startswith("Fixed 2 small mistakes") and out["problem"]["asks"]["problem"] == dsa.ASK_WHILE_OPEN - 1

    def test_while_solving_a_fix_that_writes_the_solution_is_refused(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        starter = p["starter"]["cpp"] + "\n// my idea: use a map\n"
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), "```cpp\n" + CPP + "```\nCHANGES:\n- line 3: wrote it")[1]
        with pytest.raises(TeachError, match="more than a small fix"):
            coach.fix(p["id"], starter, "cpp")
        assert coach.store.one("SELECT COUNT(*) AS n FROM dsa_chat")["n"] == 0  # nothing kept, nothing counted
        coach.reveal(p["id"])
        assert coach.fix(p["id"], starter, "cpp")["code"].strip() == CPP.strip()  # once it is over, any fix

    THREE_SUM = ("class Solution {\npublic:\n    vector<vector<int>> threeSum(vector<int>& nums) {\n        sort(nums.begin(), nums.end());\n        vector<vector<int>> r;\n"
                 "        for(int i=0;i<nums.size();i++)\n        int l= i+1, h=nums.size()-1;\n        while(l<h) {\n             int s=nums[i]+nums[l]+nums[h];\n"
                 "             if(s<0) l++;\n             else if(s>0) h--;\n             else{\n                 r.push_back({nums[i],nums[l++],nums[h--]});\n"
                 "                 while(l<h && nums[l]==nums[l-1]) l++;\n                 while(l<h && nums[h]==nums[h+1]) h--;\n             }\n             }\n        }\n"
                 "        return r;\n    }\n};\n")

    def test_a_missing_brace_is_put_back_by_the_compiler_and_no_model(self):
        """2026-12-22, "stuck on this window": this very code waited minutes for a model."""
        body = {"style": "function", "signature": {"function": "threeSum", "params": [{"name": "nums", "type": "int[]"}], "returns": "int[][]", "compare": "any_order"},
                "examples": [{"args": ["[1,2,-3,7]"], "output": "[[-3,1,2]]"}]}
        started = time.monotonic()
        fixed, change = DsaCoach._slip(body, "cpp", self.THREE_SUM)
        assert change == {"line": "6", "what": 'added the missing "{"'} and fixed == self.THREE_SUM.replace("i++)\n", "i++) {\n") and time.monotonic() - started < 15
        semi = fixed.replace("vector<vector<int>> r;", "vector<vector<int>> r")
        assert DsaCoach._slip(body, "cpp", semi) == (fixed, {"line": "5", "what": 'added the missing ";"'})
        assert DsaCoach._slip(body, "cpp", fixed) is None and DsaCoach._slip(body, "python", "def f(:") is None  # nothing to put back; not ours

    def test_a_slip_is_fixed_and_counted_without_asking_anyone(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        out = coach.fix(p["id"], CPP.replace(") {\n", ")\n", 1), "cpp")
        assert not nabh.chats and out["check"]["compiles"] and out["check"]["passed"] == 2 and out["cost"] == 2 and out["changes"][0]["what"] == 'added the missing "{"'

    def test_a_silent_model_keeps_nobody_waiting(self, world):
        coach, _ = world

        class Models:
            def chat(self, messages, model="", **kw):
                if model == "hangs":
                    time.sleep(5)
                return {"empty": "", "good": "the answer"}.get(model, "late")
        models = Models()
        coach._models = lambda job, avoid="": [(models, m, False) for m in ("empty", "hangs", "good")]
        ask = lambda client, model: client.chat([], model=model)  # noqa: E731
        started = time.monotonic()
        assert coach._race("ask", ask, "to answer", lambda t: bool(t), 0.2, 3) == "the answer" and coach.used == "good" and time.monotonic() - started < 2
        coach._models = lambda job, avoid="": [(models, "hangs", False)]
        started = time.monotonic()
        with pytest.raises(TeachError, match="taking too long"):
            coach._race("ask", ask, "to answer", lambda t: bool(t), 0.2, 0.5)
        assert time.monotonic() - started < 2

    def test_code_is_formatted_by_a_real_formatter_without_a_model(self):
        assert dsa.format_code("cpp", "class Solution{public:int f(vector<int>&a){return a.size();}};") == (
            "class Solution {\npublic:\n    int f(vector<int>& a) {\n        return a.size();\n    }\n};\n")
        assert dsa.format_code("python", "class Solution:\n  def f(self,a):\n        return [x*2 for x in a ]\n") == (
            "class Solution:\n    def f(self, a):\n        return [x * 2 for x in a]\n")
        with pytest.raises(TeachError, match="fix the syntax first"):
            dsa.format_code("python", "def f(:\n")

    def test_complexity_is_read_only_where_it_is_said_plainly(self):
        assert dsa._complexity("Time complexity is O(n) and space complexity is O(n) for the map.") == {"time": "O(n)", "space": "O(n)"}
        assert dsa._complexity("This runs in O(n) time and O(1) extra space.") == {"time": "O(n)", "space": "O(1)"}
        assert dsa._complexity("It takes O(n log n) expected time and O(n) space.") == {"time": "O(n log n)", "space": "O(n)"}
        assert dsa._complexity("Each lookup is O(1).") is None  # unclear: nothing guessed
        assert dsa._complexity_given({"time": "O(n)", "space": "fast"}) is None

    def test_analyze_complexity_of_your_code(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        assert p["complexity"] == {"time": "O(n)", "space": "O(n)"}  # the model gave it
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), "TIME: O(n)\nSPACE: O(n)\nWHY: one pass; the map holds up to n values.")[1]
        out = coach.analyze(p["id"], CPP, "cpp")
        assert (out["time"], out["space"], out["expected"]) == ("O(n)", "O(n)", {"time": "O(n)", "space": "O(n)"}) and "one pass" in out["why"]
        assert "Never suggest a better algorithm" in nabh.chats[-1][0]["content"]


def taught(first: str) -> str:
    """A step's teaching as a real lesson is long: the first sentence, then a traced example and a Key idea line (about 130 words)."""
    trace = " ".join(f"After index {i} the running total is {i * (i + 1) // 2}, because we add {i} to what we had." for i in range(1, 9))
    return f"{first} {trace}\n\n**Key idea:** keep what you already computed instead of computing it again."


def a_plan():
    return {"title": "Prefix sums", "hook": "Range sums in O(1).", "recap": ["Precompute once, answer each range in O(1)."],
            "outline": [{"title": "The slow way", "covers": "Why summing each range again is slow.", "kind": "choice"},
                        {"title": "Running totals", "covers": "prefix[i+1] = prefix[i] + nums[i], traced on [1, 2, 3].", "kind": "short"},
                        {"title": "A claim", "covers": "prefix has n+1 entries.", "kind": "truefalse"},
                        {"title": "Write it", "covers": "Build the array in code.", "kind": "code"}]}


def a_step(n: int, short_answer="6", thin=False):
    steps = [
        {"title": "The slow way", "teach": "Adding a range again and again is slow.",
         "check": {"kind": "choice", "question": "Summing a range of length n each query costs?", "options": ["O(1)", "O(n)"], "answer": 1,
                   "why": "It touches every element.", "wrong": {"0": "That is after precomputing."}}},
        {"title": "Running totals", "teach": "prefix[i+1] = prefix[i] + nums[i].",
         "check": {"kind": "short", "question": "For nums = [1, 2, 3], what is prefix[3]?", "answer": short_answer, "accept": ["six"], "why": "1+2+3.",
                   "verify_python": "nums = [1, 2, 3]\np = [0]\nfor x in nums:\n    p.append(p[-1] + x)\nprint(p[3])"}},
        {"title": "A claim", "teach": "prefix has n+1 entries.",
         "check": {"kind": "truefalse", "question": "prefix has exactly n entries.", "answer": False, "why": "It has n+1: prefix[0] is 0."}},
        {"title": "Write it", "teach": "Build the array.",
         "check": {"kind": "code", "task": "Return the running totals of nums (n+1 values, starting with 0).",
                   "signature": {"function": "prefixSums", "params": [{"name": "nums", "type": "int[]"}], "returns": "int[]"},
                   "tests": [{"input": {"nums": [1, 2, 3]}}, {"input": {"nums": []}}, {"input": {"nums": [5]}}, {"input": [-1, 1]}],
                   "solution_python": "class Solution:\n    def prefixSums(self, nums):\n        p = [0]\n        for x in nums:\n            p.append(p[-1] + x)\n        return p\n",
                   "why": "One pass."}},
    ]
    step = json.loads(json.dumps(steps[n]))
    if not thin:
        step["teach"] = taught(step["teach"])
    return step


def a_whole_lesson():
    """Every model answer a whole lesson takes, in order: the plan, then each step (and the independent check of a choice or true/false)."""
    return [a_plan(), a_step(0), {"answers": [1]}, a_step(1), a_step(2), {"answers": [1]}, a_step(3)]


PREFIX_CPP = ("class Solution {\npublic:\n    vector<int> prefixSums(vector<int>& nums) {\n        vector<int> p = {0};\n"
              "        for (int x : nums) p.push_back(p.back() + x);\n        return p;\n    }\n};\n")


class TestTeachAndSolve:
    def test_a_pattern_is_taught_one_step_at_a_time_and_its_problems_wait_for_the_core_idea(self, world):
        coach, nabh = world
        path = coach.path()
        first = path["steps"][path["current"]]
        assert (first["stage_key"], first["idea"]) == ("arrays", "Counting with a hash map") and not first["learned"]
        assert not first["locked"] and all(s["locked"] for s in path["steps"][1:])  # one step at a time
        for later in (lambda: coach.learn("arrays", "Prefix sums"), lambda: coach.skip_lesson("arrays", "Prefix sums"),
                      lambda: coach.pattern_problem("arrays", "Prefix sums")):
            with pytest.raises(TeachError, match="one step at a time"):
                later()
        with pytest.raises(TeachError, match="lesson first"):
            coach.pattern_problem("arrays", "Counting with a hash map")
        nabh.answers += a_whole_lesson()
        lesson = coach.learn("arrays", "Counting with a hash map")
        assert "pattern 1 of" in nabh.asked[0][1]["content"] and "first pattern" in nabh.asked[0][1]["content"]  # it knows the roadmap
        assert len(nabh.asked) == 3  # the plan, step 1 and its check: nothing more before it opens
        assert len(lesson["steps"]) == 1 and lesson["total"] == 4 and lesson["reached"] == 0
        assert "answer" not in lesson["steps"][0]["check"] and "wrong" not in lesson["steps"][0]["check"]  # nothing given away
        out = coach.answer_step("arrays", "Counting with a hash map", 0, 0)
        assert not out["right"] and out["hint"] == "That is after precomputing." and len(out["lesson"]["steps"]) == 1
        with pytest.raises(TeachError, match="not open yet"):
            coach.answer_step("arrays", "Counting with a hash map", 1, "6")
        out = coach.answer_step("arrays", "Counting with a hash map", 0, 1)
        assert out["right"] and out["why"] == "It touches every element." and len(out["lesson"]["steps"]) == 2
        assert "Write step 2 now" in nabh.asked[3][1]["content"] and "Steps already taught: The slow way" in nabh.asked[3][1]["content"]
        assert coach.answer_step("arrays", "Counting with a hash map", 1, " Six. ")["right"]
        assert coach.answer_step("arrays", "Counting with a hash map", 2, 1)["right"]  # False
        code = coach.learn("arrays", "Counting with a hash map")["steps"][3]["check"]
        assert "class Solution" in code["starters"]["cpp"] and code["examples"][0] == {"input": "nums = [1,2,3]", "output": "[0,1,3,6]"}
        assert "solution_python" not in code and "checks" not in code
        bad = coach.answer_step("arrays", "Counting with a hash map", 3, {"code": PREFIX_CPP.replace("p.back() + x", "x"), "language": "cpp"})
        assert not bad["right"] and bad["result"]["failing"]["expected"] == "[0,1,3,6]"
        done = coach.answer_step("arrays", "Counting with a hash map", 3, {"code": PREFIX_CPP, "language": "cpp"})
        assert done["right"] and done["lesson"]["state"] == "done" and done["lesson"]["recap"] and len(nabh.asked) == 7
        step = next(s for s in coach.path()["steps"] if s["idea"] == "Counting with a hash map")
        assert step["learned"] and step["lesson"]["state"] == "done"
        assert [p["level"] for p in step["problems"]] == sorted([p["level"] for p in step["problems"]], key=["Easy", "Medium", "Hard"].index)  # small first

    def test_an_answer_that_does_not_check_out_is_fixed_before_it_is_shown(self, world):
        coach, nabh = world
        nabh.answers += [a_plan(), a_step(0), {"answers": [1]}, a_step(1, short_answer="7"), a_step(1), a_step(2), {"answers": [1]}]
        coach.learn("arrays", "Counting with a hash map")
        coach.answer_step("arrays", "Counting with a hash map", 0, 1)
        assert "printed '6', not the answer '7'" in nabh.asked[4][-1]["content"]
        assert coach.answer_step("arrays", "Counting with a hash map", 1, "6")["right"]  # the repaired answer, the one its own program prints

    def test_a_choice_another_model_disagrees_with_is_never_shown(self, world):
        coach, nabh = world
        nabh.answers += [a_plan(), a_step(0), {"answers": [0]}, a_step(0), {"answers": [0]}, a_step(1)]
        lesson = coach.learn("arrays", "Counting with a hash map")
        assert lesson["steps"][0]["check"]["kind"] == "short"  # the disputed question was replaced, never shown
        assert "or use a short or truefalse exercise instead" in nabh.asked[5][-1]["content"]

    def test_a_lesson_must_really_teach_and_an_old_one_is_written_again(self, world):
        coach, nabh = world
        nabh.answers += [a_plan(), a_step(0, thin=True), a_step(0), {"answers": [1]}]
        lesson = coach.learn("arrays", "Counting with a hash map")
        assert "words: teach it properly" in nabh.asked[2][-1]["content"]
        assert len(lesson["steps"][0]["teach"].split()) >= 110 and "**Key idea:**" in lesson["steps"][0]["teach"]
        body = json.loads(coach.store.one("SELECT body FROM dsa_lessons")["body"])
        body["v"] = 2
        coach.store.execute("UPDATE dsa_lessons SET body = ?, reached = 1", (json.dumps(body),))  # a lesson from before 2026-12-09's fixes
        nabh.answers += [a_plan(), a_step(0), {"answers": [1]}]
        again = coach.learn("arrays", "Counting with a hash map")
        assert again["reached"] == 0 and len(nabh.asked) == 7  # planned and written again in the new form

    def test_stuck_after_trying_shows_the_answer_and_explaining_again_is_kept(self, world):
        coach, nabh = world
        nabh.answers += [a_plan(), a_step(0), {"answers": [1]}, a_step(1)]
        coach.learn("arrays", "Counting with a hash map")
        with pytest.raises(TeachError, match="try it once first"):
            coach.reveal_step("arrays", "Counting with a hash map", 0)
        coach.answer_step("arrays", "Counting with a hash map", 0, 0)
        out = coach.reveal_step("arrays", "Counting with a hash map", 0)
        assert out["answer"] == "O(n)" and len(out["lesson"]["steps"]) == 2
        again = coach.explain_again("arrays", "Counting with a hash map", 1)
        assert again["text"] and again["lesson"]["steps"][1]["again"] == again["text"]
        assert "Do not answer the step's question" in nabh.chats[-1][0]["content"]

    def test_the_fast_model_writes_the_lesson_and_a_different_model_checks_it(self, tmp_path):
        class Recording(FakeNabh):
            def __init__(self, *answers):
                super().__init__(*answers)
                self.models = []

            def chat_json(self, messages, **kw):
                self.models.append(kw.get("model"))
                return super().chat_json(messages, **kw)

            def chat(self, messages, **kw):
                self.models.append(kw.get("model"))
                return super().chat(messages, **kw)

        paid, free = Recording(a_plan(), a_step(0)), Recording({"answers": [1]})
        coach = DsaCoach(Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: paid), free=lambda: free)
        coach.learn("arrays", "Counting with a hash map")
        assert paid.models == ["glm-5-2", "glm-5-2"] and free.models == [dsa.FREE_MODELS[0]]  # written by glm-5-2 (fastest), checked by another
        coach.explain_again("arrays", "Counting with a hash map", 0)
        assert paid.models[-1] == "glm-5-2"
        assert dsa.DsaCoach._models(coach, "check", avoid=dsa.FREE_MODELS[0])[0][1] == "glm-5-2"  # Nemotron wrote it: glm checks
        assert [m for _, m, _ in dsa.DsaCoach._models(coach, "check", avoid="glm-5-2")] == [dsa.FREE_MODELS[0], "deepseek-v4-1-flash"]  # glm wrote it

    def test_the_next_step_is_written_while_the_learner_reads(self, world):
        coach, nabh = world
        coach.prefetch = True
        nabh.answers += [a_plan(), a_step(0), {"answers": [1]}, a_step(1)]
        coach.learn("arrays", "Counting with a hash map")
        for _ in range(100):  # the background writer
            if len(json.loads(coach.store.one("SELECT body FROM dsa_lessons")["body"])["steps"]) == 2:
                break
            time.sleep(0.05)
        asked = len(nabh.asked)
        out = coach.answer_step("arrays", "Counting with a hash map", 0, 1)
        assert asked == 4 and len(nabh.asked) == 4 and len(out["lesson"]["steps"]) == 2  # already there: no wait for the model

    def test_opening_teach_and_solve_prepares_todays_lesson_only(self, world):
        coach, nabh = world
        coach.prefetch = True
        nabh.answers += [a_plan(), a_step(0), {"answers": [1]}]
        coach.warm_today()
        for _ in range(100):
            row = coach.store.one("SELECT body FROM dsa_lessons")
            if row and len(json.loads(row["body"])["steps"]) == 1:
                break
            time.sleep(0.05)
        rows = coach.store.query("SELECT stage, idea FROM dsa_lessons")
        assert [(r["stage"], r["idea"]) for r in rows] == [("arrays", "Counting with a hash map")]  # today's pattern, nothing later
        lesson = coach.learn("arrays", "Counting with a hash map")
        assert len(nabh.asked) == 3 and len(lesson["steps"]) == 1  # it opens with no wait for the model

    def test_i_already_know_it_opens_the_problems(self, world):
        coach, nabh = world
        coach.skip_lesson("arrays", "Counting with a hash map")
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.pattern_problem("arrays", "Counting with a hash map")
        assert p["id"] and next(s for s in coach.path()["steps"] if s["idea"] == "Counting with a hash map")["learned"]

    def test_complexity_after_an_accepted_submission_costs_no_question(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        with pytest.raises(TeachError, match="once it is accepted"):
            coach.analyze(p["id"], CPP, "cpp", auto=True)
        assert coach.submit(p["id"], "cpp", CPP, typed=len(CPP))["all_passed"]
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), "TIME: O(n)\nSPACE: O(n)\nWHY: one pass.")[1]
        out = coach.analyze(p["id"], CPP, "cpp", auto=True)
        assert out["time"] == "O(n)" and coach.problem(p["id"])["asks"]["problem"] == dsa.ASK_WHILE_OPEN + dsa.ASK_AFTER


class TestWhatItCosts:
    def test_nothing_is_written_ahead_and_a_problem_is_written_once_then_kept(self, world):
        coach, nabh = world
        coach.configure(start=True)
        coach.status()
        assert nabh.asked == [] and not any(t.name == "dsa-bank" for t in threading.enumerate())  # looking costs nothing
        nabh.answers.append(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        p = coach.practice(1)
        assert len(nabh.asked) == 1 and p["style"] == "function"
        again = coach.practice(1)
        coach.submit(p["id"], "python", PY)
        assert again["id"] == p["id"] and len(nabh.asked) == 1  # opened again and judged: no model call

    def test_a_problem_written_ahead_by_an_earlier_version_opens_without_a_model_call(self, world):
        coach, nabh = world
        coach.store.execute("INSERT INTO dsa_ready (key, created, stage, concept, level, title, body, checks) VALUES (?,?,?,?,?,?,?,?)",
                            ("classic:1", "2026-01-01T00:00:00", "arrays", "Counting with a hash map", "Easy", "Two Sum",
                             json.dumps(two_sum_problem({"small": 5, "medium": 0, "large": 0})), ""))
        assert coach.bank() == {"ready": 1}
        p = coach.practice(1)
        assert nabh.asked == [] and p["style"] == "function" and coach.bank() == {"ready": 0}  # paid for once: kept however old, then used

    def test_nabh_writes_first_and_the_free_model_when_nabh_cannot_or_todays_ceiling_is_reached(self, tmp_path, monkeypatch):
        class Busy(FakeNabh):
            def chat_json(self, messages, **kw):
                self.asked.append(kw.get("model"))
                raise NabhError("rate_limit", "this model is busy on Nabh right now")

        def make(name, paid, free):
            coach = DsaCoach(Teacher(LearningStore(tmp_path / name), nabh_factory=lambda: paid), free=lambda: free)
            coach.configure(mix="original")
            return coach

        paid, free = FakeNabh(two_sum_problem({"small": 5, "medium": 0, "large": 0})), FakeNabh()
        coach = make("a.db", paid, free)
        coach.practice(1)
        assert len(paid.asked) == 1 and free.asked == [] and coach.spending()["today"]["write"] == 1  # the fast one first

        busy, free = Busy(), FakeNabh(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        coach = make("b.db", busy, free)
        coach.practice(1)
        assert busy.asked == [dsa.PAID_MODEL] and len(free.asked) == 1  # Nabh busy: the free one

        monkeypatch.setitem(dsa.PAID_PER_DAY, "write", 0)
        paid, free = FakeNabh(), FakeNabh(two_sum_problem({"small": 5, "medium": 0, "large": 0}))
        coach = make("c.db", paid, free)
        coach.practice(1)
        assert paid.asked == [] and len(free.asked) == 1  # today's ceiling reached: free, never another paid call

    def test_ask_xenio_asks_the_free_model_first(self, tmp_path):
        paid, free = FakeNabh(two_sum_problem({"small": 5, "medium": 0, "large": 0})), FakeNabh()
        coach = DsaCoach(Teacher(LearningStore(tmp_path / "l.db"), nabh_factory=lambda: paid), free=lambda: free)
        coach.configure(mix="original")
        p = coach.practice(1)
        coach.ask(p["id"], "Fix my small mistakes", "class Solution {};", "cpp")
        assert len(free.chats) == 1 and paid.chats == [] and coach.spending()["today"]["ask"] == 0
        assert "Only SMALL slips may be corrected" in free.chats[0][0]["content"]

    def test_the_solution_is_shown_in_your_language_only_after_it_passed_every_test(self, world):
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 30, "medium": 5, "large": 0}))
        p = coach.practice(1)
        with pytest.raises(TeachError, match="when you finish"):
            coach.solution_in(p["id"], "cpp")
        coach.reveal(p["id"])
        wrong = "```cpp\nclass Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) { return {0, 1}; }\n};\n```"
        replies = iter([wrong, "Here it is:\n```cpp\n" + CPP + "```"])
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), next(replies))[1]
        q = coach.solution_in(p["id"], "cpp")
        assert q["solutions"]["cpp"].strip() == CPP.strip() and len(nabh.chats) == 2  # the wrong one was sent back with why, never shown
        assert "failed (wrong)" in nabh.chats[1][-1]["content"]
        assert coach.solution_in(p["id"], "cpp")["solutions"]["cpp"] and len(nabh.chats) == 2  # kept: no second model call
        assert coach.solution_in(p["id"], "python")["solutions"] == {"cpp": q["solutions"]["cpp"]}

    def test_paid_calls_stop_at_the_days_ceiling(self, world, monkeypatch):
        coach, nabh = world
        monkeypatch.setitem(dsa.PAID_PER_DAY, "write", 1)
        nabh.answers += [two_sum_problem({"small": 5, "medium": 0, "large": 0}) for _ in range(3)]
        coach.practice(1)
        with pytest.raises(TeachError, match="limit of paid model calls"):
            coach.practice(15)
        assert len(nabh.asked) == 1
        monkeypatch.setitem(dsa.PAID_PER_DAY, "ask", 0)
        with pytest.raises(TeachError, match="limit of paid model calls"):
            coach.ask(coach.problems()[0]["id"], "where do I start?")
        assert nabh.chats == []


class TestALearnerWritesItTheirOwnWay:
    """2026-12-11: a C++ learner failed a lesson's code step ten times (a free function, their own main) and was then shown Python."""

    PLAIN_CPP = "vector<int> prefixSums(vector<int>& nums) {\n    vector<int> p = {0};\n    for (int x : nums) p.push_back(p.back() + x);\n    return p;\n}\n"
    PLAIN_PY = "def prefixSums(nums):\n    p = [0]\n    for x in nums:\n        p.append(p[-1] + x)\n    return p\n"
    SIG = judge.signature({"function": "prefixSums", "params": [{"name": "nums", "type": "int[]"}], "returns": "int[]"})
    CASES = [[[1, 2, 3]], [[]], [[5]]]
    WANT = ["[0,1,3,6]", "[0]", "[0,5]"]

    @pytest.mark.parametrize("language,code", [
        ("cpp", PLAIN_CPP),
        ("cpp", PREFIX_CPP + "int main() { Solution s; vector<int> v = {1, 2}; s.prefixSums(v); return 0; }\n"),
        ("cpp", PLAIN_CPP + "int main() { vector<int> v = {1}; prefixSums(v); }\n"),
        ("python", PLAIN_PY),
    ])
    def test_a_plain_function_or_their_own_main_is_still_judged(self, language, code):
        out = judge.judge(self.SIG, language, code, checks(self.CASES, self.WANT))
        assert out["verdict"] == "accepted" and out["passed"] == 3

    def test_forgetting_the_return_says_so_in_plain_words(self):
        code = "class Solution {\npublic:\n    vector<int> prefixSums(vector<int>& nums) {\n        vector<int> p = {0};\n    }\n};\n"
        out = judge.judge(self.SIG, "cpp", code, checks(self.CASES, self.WANT))
        assert out["verdict"] == "error" and out["results"][0]["error"].startswith("Your function ended without returning anything")

    def test_running_a_snippet_with_no_main_says_it_compiles_instead_of_a_linker_error(self):
        out = sandbox.run("cpp", "int twice(int x) { return 2 * x; }\n")
        assert out.get("note", "").startswith("It compiles.") and "_main" not in str(out)
        broken = sandbox.run("cpp", "int twice(int x) { return 2 * x }\n")
        assert not broken.get("note") and "error" in str(broken).lower()

    def test_the_untouched_starter_is_not_counted_as_a_try(self, world):
        coach, nabh = world
        nabh.answers += a_whole_lesson()
        coach.learn("arrays", "Counting with a hash map")
        for i, answer in enumerate((1, "6", 1)):
            coach.answer_step("arrays", "Counting with a hash map", i, answer)
        starter = coach.learn("arrays", "Counting with a hash map")["steps"][3]["check"]["starters"]["cpp"]
        with pytest.raises(TeachError, match="write your code inside the function first"):
            coach.answer_step("arrays", "Counting with a hash map", 3, {"code": starter, "language": "cpp"})
        with pytest.raises(TeachError, match="try it once first"):
            coach.reveal_step("arrays", "Counting with a hash map", 3, "cpp")

    def test_the_revealed_answer_is_in_the_learners_language_checked_and_kept(self, world):
        coach, nabh = world
        nabh.answers += a_whole_lesson()
        coach.learn("arrays", "Counting with a hash map")
        for i, answer in enumerate((1, "6", 1)):
            coach.answer_step("arrays", "Counting with a hash map", i, answer)
        coach.answer_step("arrays", "Counting with a hash map", 3, {"code": PREFIX_CPP.replace("p.back() + x", "x"), "language": "cpp"})
        nabh.chat = lambda messages, **kw: (nabh.chats.append(messages), "```cpp\n" + PREFIX_CPP + "```")[1]
        out = coach.reveal_step("arrays", "Counting with a hash map", 3, "cpp")
        assert out["language"] == "cpp" and "class Solution" in out["answer"] and "def " not in out["answer"]
        body = json.loads(coach.store.one("SELECT body FROM dsa_lessons")["body"])
        assert body["steps"][3]["check"]["solutions"]["cpp"] == out["answer"]

    def test_a_translation_the_judge_rejects_falls_back_to_the_checked_python(self, world):
        coach, nabh = world
        nabh.answers += a_whole_lesson()
        coach.learn("arrays", "Counting with a hash map")
        for i, answer in enumerate((1, "6", 1)):
            coach.answer_step("arrays", "Counting with a hash map", i, answer)
        coach.answer_step("arrays", "Counting with a hash map", 3, {"code": PREFIX_CPP.replace("p.back() + x", "x"), "language": "cpp"})
        nabh.chat = lambda messages, **kw: PREFIX_CPP.replace("p.back() + x", "x")  # wrong: never shown as the answer
        out = coach.reveal_step("arrays", "Counting with a hash map", 3, "cpp")
        assert out["language"] == "python" and "def prefixSums" in out["answer"]
