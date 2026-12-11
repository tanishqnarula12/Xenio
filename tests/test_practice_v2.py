"""2026-12-11: the mistake journal's bug types (app/teacher/mistakes.py), the step-through visualizer (app/teacher/stepper.py) on the real
sandbox, and both on a real LeetCode-style problem judged for real."""

import pytest

from app.teacher import mistakes, sandbox, stepper
from app.teacher.engine import TeachError
from tests.test_judge import CPP, PY, TWO_SUM, two_sum_problem, world  # noqa: F401 - the judge tests' coach with a real Two Sum

REAL = pytest.mark.skipif("python" not in sandbox.available(), reason="needs the macOS sandbox with Python")


class TestBugTypes:
    @pytest.mark.parametrize("verdict, kw, kind", [
        ("compile", {"error": "SyntaxError"}, "compile"),
        ("time", {"args": [[1, 2], 3]}, "loop"),
        ("time", {"args": [list(range(5000)), 3]}, "slow"),
        ("error", {"error": "IndexError: list index out of range"}, "index"),
        ("error", {"error": "AddressSanitizer: heap-buffer-overflow  (an index past the end of an array, vector or string)"}, "index"),
        ("error", {"error": "AttributeError: 'NoneType' object has no attribute 'next'"}, "null"),
        ("error", {"error": "TypeError: Cannot read properties of undefined (reading 'val')"}, "null"),
        ("error", {"error": "RecursionError: maximum recursion depth exceeded"}, "recursion"),
        ("error", {"error": "ZeroDivisionError: division by zero"}, "zero"),
        ("error", {"error": "KeyError: 5"}, "key"),
        ("error", {"error": "runtime error: signed integer overflow: 2147483647 + 1"}, "overflow"),
        ("error", {"error": "something odd"}, "runtime"),
        ("wrong", {"expected": "5", "got": "4", "args": [[1, 2, 3]]}, "off_by_one"),
        ("wrong", {"expected": "[1,2,3]", "got": "[1,2]", "args": [[1, 2, 3]]}, "off_by_one"),
        ("wrong", {"expected": "3000000000", "got": "-1294967296", "args": [[1]], "language": "cpp"}, "overflow"),
        ("wrong", {"expected": "[1,2,3]", "got": "[3,2,1]", "args": [[3, 1, 2]]}, "order"),
        ("wrong", {"expected": "[0,1]", "got": "[0,2]", "args": [[2, 7, 11, 15], 9]}, "off_by_one"),
        ("wrong", {"expected": "[1,2]", "got": "null", "args": [[1, 2]]}, "shape"),
        ("wrong", {"expected": "0", "got": "7", "args": [[]], "before": [[[1, 2]]]}, "empty"),
        ("wrong", {"expected": "9", "got": "7", "args": [[9]], "before": [[[1, 2]]]}, "single"),
        ("wrong", {"expected": "-1", "got": "7", "args": [[-1, -4]], "before": [[[1, 2]]]}, "negative"),
        ("wrong", {"expected": "2", "got": "7", "args": [[2, 2, 5]], "before": [[[1, 2]]]}, "duplicates"),
        ("wrong", {"expected": "2", "got": "7", "args": [[2, 3, 5]], "before": [[[1, 2]]]}, "logic"),
        ("wrong", {"expected": "6", "got": "5", "stdin": "3\n1 2 3"}, "off_by_one"),
        ("wrong", {"expected": "0", "got": "9", "stdin": "0\n", "before": ["3\n1 2 3"]}, "empty"),
    ])
    def test_each_bug_type_from_what_really_happened(self, verdict, kw, kind):
        assert mistakes.classify(verdict, **kw) == kind
        assert kind in mistakes.KINDS and kind in mistakes.TIPS

    def test_an_edge_the_passed_tests_already_had_is_not_the_missed_edge(self):
        assert mistakes.classify("wrong", expected="2", got="7", args=[[2, 2, 5]], before=[[[1, 1, 3]]]) == "logic"


@REAL
class TestStepThrough:
    def test_two_sum_the_hash_map_fills_and_the_answer_comes_back(self):
        out = stepper.trace(TWO_SUM, "python", PY, [[2, 7, 11, 15], 9])
        assert out["result"] == {"kind": "list", "value": [0, 1], "length": 2, "type": "list"} and not out["cut"] and out["error"] == ""
        seen = [s["stack"][-1]["vars"].get("seen", {}).get("value") for s in out["steps"] if s["stack"] and s["stack"][-1]["vars"]]
        assert [] in seen and [[2, 0]] in seen
        assert out["steps"][0]["event"] == "call" and out["steps"][-1]["event"] == "return"
        assert {s["line"] for s in out["steps"] if s["event"] == "line"} <= set(range(1, 9))

    def test_recursion_is_a_tree_of_calls_with_their_returns(self):
        sig = {"function": "fib", "params": [{"name": "n", "type": "int"}], "returns": "int"}
        code = "class Solution:\n    def fib(self, n):\n        if n < 2:\n            return n\n        return self.fib(n - 1) + self.fib(n - 2)\n"
        out = stepper.trace(sig, "python", code, [4])
        calls = [(c["parent"], c["args"]["n"]["value"], c["ret"]["value"]) for c in out["calls"]]
        assert len(calls) == 9 and calls[0] == (None, 4, 3) and calls[1] == (0, 3, 2) and out["result"]["value"] == 3

    def test_a_loop_that_never_ends_is_cut_and_a_crash_is_shown(self):
        sig = {"function": "f", "params": [{"name": "n", "type": "int"}], "returns": "int"}
        cut = stepper.trace(sig, "python", "class Solution:\n    def f(self, n):\n        while True:\n            n += 1\n", [1])
        assert cut["cut"] and len(cut["steps"]) == stepper.MAX_STEPS
        crash = stepper.trace(sig, "python", "class Solution:\n    def f(self, n):\n        return [0][n]\n", [3])
        assert crash["error"].startswith("IndexError") and crash["steps"][-1]["event"] == "error" and crash["result"] is None
        broken = stepper.trace(sig, "python", "class Solution:\n    def f(self, n)\n", [3])
        assert broken["error"].startswith("SyntaxError") and broken["steps"] == []

    def test_javascript_is_not_traced_and_says_so_plainly(self):
        with pytest.raises(stepper.StepError, match="Python and C\\+\\+"):
            stepper.trace(TWO_SUM, "javascript", "var twoSum = function(nums, target) {};", [[1], 1])

    def test_on_a_real_problem_in_cpp_too(self, world):  # noqa: F811
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 10, "medium": 5, "large": 0}))
        p = coach.today()
        out = coach.step_through(p["id"], "cpp", CPP)
        assert out["expected"] == [0, 1] and out["result"]["value"] == [0, 1] and out["steps"][0]["event"] == "call"
        m = [s["stack"][-1]["vars"].get("m", {}).get("value") for s in out["steps"] if s["stack"][-1]["vars"]]
        assert [[2, 0]] in m  # the C++ map filling, read from the running program

    def test_on_a_real_problem_with_the_reference_answer_beside_it(self, world):  # noqa: F811
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 10, "medium": 5, "large": 0}))
        p = coach.today()
        out = coach.step_through(p["id"], "python", PY)
        assert out["expected"] == [0, 1] and out["result"]["value"] == [0, 1] and out["input"] == ["nums = [2,7,11,15]", "target = 9"]
        own = coach.step_through(p["id"], "python", PY, ["[3,3]", "6"])
        assert own["expected"] == [0, 1] and own["result"]["value"] == [0, 1]
        with pytest.raises(TeachError, match="should be"):
            coach.step_through(p["id"], "python", PY, ["[3,x]", "6"])


@REAL
class TestJournalOnARealJudge:
    def test_an_off_by_one_on_a_hidden_test_is_kept_with_that_test(self, world):  # noqa: F811
        coach, nabh = world
        nabh.answers.append(two_sum_problem({"small": 10, "medium": 5, "large": 0}))
        p = coach.today()
        buggy = PY.replace("return [seen[target - x], i]", "return [seen[target - x], i + 1]")
        out = coach.submit(p["id"], "python", buggy, typed=len(buggy))
        assert out["verdict"] == "wrong"
        e = coach.journal()["entries"][0]
        assert e["kind"] == "off_by_one" and e["test"] == "Example 1" and e["input"] == "nums = [2,7,11,15]\ntarget = 9" and e["expected"] == "[0,1]" and e["got"] == "[0,2]"


CPP_REAL = pytest.mark.skipif("cpp" not in sandbox.available(), reason="needs the macOS sandbox with clang")


@CPP_REAL
class TestStepThroughCpp:
    """2026-12-11: "cant i have this with c++ too!? ... make sure it can work with every problem": C++ instrumented from clang's syntax tree."""

    def vars_at(self, out, name):
        return [s["stack"][-1]["vars"][name]["value"] for s in out["steps"] if (s["stack"][-1]["vars"] or {}).get(name)]

    def test_the_hash_map_fills_the_braced_answer_returns_and_lines_are_the_learners_own(self):
        out = stepper.trace(TWO_SUM, "cpp", CPP, [[2, 7, 11, 15], 9])
        assert out["result"] == {"kind": "list", "value": [0, 1], "length": 2, "type": "vector"} and not out["cut"] and out["error"] == ""
        assert [] in self.vars_at(out, "m") and [[2, 0]] in self.vars_at(out, "m")
        assert out["steps"][0]["event"] == "call" and out["steps"][-1]["event"] == "return" and out["steps"][-1]["ret"]["value"] == [0, 1]
        assert {s["line"] for s in out["steps"]} <= set(range(1, CPP.count("\n") + 1))
        assert out["steps"][-1]["stack"][-1]["vars"]["nums"] == {"kind": "list", "value": [2, 7, 11, 15], "length": 4, "type": "vector"}

    def test_recursion_is_a_tree_of_calls_with_their_returns(self):
        sig = {"function": "fib", "params": [{"name": "n", "type": "int"}], "returns": "int"}
        code = "class Solution {\npublic:\n    int fib(int n) {\n        if (n < 2) return n;\n        return fib(n - 1) + fib(n - 2);\n    }\n};\n"
        out = stepper.trace(sig, "cpp", code, [4])
        calls = [(c["parent"], c["args"]["n"]["value"], c["ret"]["value"]) for c in out["calls"]]
        assert len(calls) == 9 and calls[0] == (None, 4, 3) and calls[1] == (0, 3, 2) and out["result"]["value"] == 3

    def test_every_way_of_writing_it_traces(self):
        """Lambdas (std::function and auto self), a helper struct with fields, macros, a free function with its own main, nested loops
        without braces, structured bindings, a priority queue, linked lists and trees: each traced and each answer right."""
        islands = ("class Solution {\n    int rows = 0, cols = 0;\npublic:\n    int numIslands(vector<vector<char>>& grid) {\n"
                   "        rows = grid.size(); cols = grid[0].size();\n        int count = 0;\n"
                   "        function<void(int, int)> dfs = [&](int r, int c) {\n"
                   "            if (r < 0 || c < 0 || r >= rows || c >= cols || grid[r][c] != '1') return;\n"
                   "            grid[r][c] = '0';\n            dfs(r + 1, c); dfs(r - 1, c); dfs(r, c + 1); dfs(r, c - 1);\n        };\n"
                   "        for (int r = 0; r < rows; r++)\n            for (int c = 0; c < cols; c++)\n"
                   "                if (grid[r][c] == '1') { count++; dfs(r, c); }\n        return count;\n    }\n};\n")
        out = stepper.trace({"function": "numIslands", "params": [{"name": "grid", "type": "char[][]"}], "returns": "int"}, "cpp", islands,
                            [[["1", "1", "0"], ["0", "1", "0"], ["0", "0", "1"]]])
        assert out["result"]["value"] == 2 and any(c["fn"] == "dfs" for c in out["calls"]) and 2 in self.vars_at(out, "count")
        assert 3 in self.vars_at(out, "rows")  # the class's own fields are shown too
        free = ("#include <bits/stdc++.h>\nusing namespace std;\n#define rep(i, n) for (int i = 0; i < (n); i++)\n"
                "int total(vector<int>& nums) {\n    int s = 0;\n    rep(i, (int)nums.size()) s += nums[i];\n    return s;\n}\n"
                "int main() { vector<int> v = {1}; cout << total(v) << endl; }\n")
        assert stepper.trace({"function": "total", "params": [{"name": "nums", "type": "int[]"}], "returns": "int"}, "cpp", free, [[1, 2, 3]])["result"]["value"] == 6
        top = ("class Solution {\npublic:\n    vector<int> topK(vector<int>& nums, int k) {\n        map<int, int> freq;\n"
               "        for (int x : nums) freq[x]++;\n        priority_queue<pair<int, int>> pq;\n        for (auto& [v, f] : freq) pq.push({f, v});\n"
               "        vector<int> out;\n        auto take = [&](auto&& self, int left) -> void {\n            if (left == 0) return;\n"
               "            out.push_back(pq.top().second); pq.pop();\n            self(self, left - 1);\n        };\n"
               "        take(take, k);\n        return out;\n    }\n};\n")
        out = stepper.trace({"function": "topK", "params": [{"name": "nums", "type": "int[]"}, {"name": "k", "type": "int"}], "returns": "int[]"}, "cpp", top,
                            [[1, 1, 1, 2, 2, 3], 2])
        assert out["result"]["value"] == [1, 2] and [[3, 1], [2, 2], [1, 3]] in self.vars_at(out, "pq")  # the heap in the order it pops
        rev = ("class Solution {\npublic:\n    ListNode* reverseList(ListNode* head) {\n        ListNode* prev = nullptr;\n"
               "        while (head) { ListNode* nxt = head->next; head->next = prev; prev = head; head = nxt; }\n        return prev;\n    }\n};\n")
        out = stepper.trace({"function": "reverseList", "params": [{"name": "head", "type": "ListNode"}], "returns": "ListNode"}, "cpp", rev, [[1, 2, 3]])
        assert out["result"] == {"kind": "linked", "value": [3, 2, 1], "cycle": False} and [2, 1] in self.vars_at(out, "prev")
        depth = "class Solution {\npublic:\n    int maxDepth(TreeNode* root) {\n        if (!root) return 0;\n        return 1 + max(maxDepth(root->left), maxDepth(root->right));\n    }\n};\n"
        out = stepper.trace({"function": "maxDepth", "params": [{"name": "root", "type": "TreeNode"}], "returns": "int"}, "cpp", depth, [[3, 9, 20, None, None, 15, 7]])
        assert out["result"]["value"] == 3 and out["calls"][0]["args"]["root"] == {"kind": "tree", "value": [3, 9, 20, None, None, 15, 7]}

    def test_a_loop_that_never_ends_is_cut_a_crash_is_shown_and_a_compile_error_is_the_compilers(self):
        sig = {"function": "f", "params": [{"name": "nums", "type": "int[]"}], "returns": "int"}
        cut = stepper.trace(sig, "cpp", "class Solution {\npublic:\n    int f(vector<int>& nums) {\n        while (true) { nums[0]++; }\n    }\n};\n", [[1]])
        assert cut["cut"] and len(cut["steps"]) == 400 and cut["result"] is None
        crash = stepper.trace(sig, "cpp", "class Solution {\npublic:\n    int f(vector<int>& nums) {\n        int t = 0;\n"
                                          "        for (int i = 0; i <= nums.size(); i++) t += nums[i];\n        return t;\n    }\n};\n", [[1, 2]])
        assert "heap-buffer-overflow" in crash["error"] and crash["steps"][-1]["event"] == "error" and crash["steps"][-1]["line"] == 5
        assert "=>" not in crash["error"]  # no raw shadow memory
        broken = stepper.trace(sig, "cpp", "class Solution {\npublic:\n    int f(vector<int>& nums) {\n        int x = 0\n        return x;\n    }\n};\n", [[1]])
        assert broken["steps"] == [] and "solution.cpp:4" in broken["error"] and "expected ';'" in broken["error"]

    def test_freed_memory_and_unset_variables_never_crash_the_recorder(self):
        sig = {"function": "g", "params": [{"name": "head", "type": "ListNode"}], "returns": "ListNode"}
        code = ("class Solution {\npublic:\n    ListNode* g(ListNode* head) {\n        bool found;\n        ListNode* p;\n        ListNode* gone = head;\n"
                "        head = head->next;\n        delete gone;\n        found = true;\n        p = head;\n        return p;\n    }\n};\n")
        out = stepper.trace(sig, "cpp", code, [[1, 2, 3]])
        assert out["error"] == "" and out["result"]["value"] == [2, 3]
        assert "p" not in (out["steps"][2]["stack"][-1]["vars"] or {})  # an unset pointer is not followed
