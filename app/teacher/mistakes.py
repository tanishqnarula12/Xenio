"""The mistake journal's sorting (2026-12-11): "every Wrong Answer, time-limit failure or crash logged with the exact failing test and the bug type".

No model: a failed submission is put in one bug type by plain rules over what really happened, in this order:
- the judge's own verdict: a compile error, or a run past the time limit (a tiny input that still runs out of time is a loop that never ends);
- a crash: the error text the language printed (Python's IndexError, C++'s AddressSanitizer report, JavaScript's TypeError ...);
- a wrong answer: the expected and the returned value side by side (one apart is off-by-one, a number past 2^31 in C++ is overflow, the same
  values in another order is order), then what the failing test has that every test passed before it lacked (an empty input, one element,
  negatives, duplicates): the edge case that was missed. Anything else is the logic itself.
"""

from __future__ import annotations

import json
import re

KINDS: dict[str, str] = {
    "compile": "Compile or syntax error",
    "loop": "Loop that never ends",
    "slow": "Too slow for big inputs",
    "index": "Index out of range",
    "null": "Null / None used as a value",
    "recursion": "Recursion too deep",
    "zero": "Division by zero",
    "key": "Missing key in a map",
    "overflow": "Integer overflow",
    "off_by_one": "Off-by-one",
    "empty": "Edge case: empty input",
    "single": "Edge case: one element",
    "negative": "Edge case: negatives or zero",
    "duplicates": "Edge case: duplicates",
    "order": "Right values, wrong order",
    "shape": "Returned nothing, or the wrong type",
    "logic": "Wrong logic",
    "runtime": "Crash (other)",
}

# what each bug type is trained by: roadmap stages (dsa.STAGES keys) whose problems make the same mistake easy to make
DRILLS: dict[str, tuple[str, ...]] = {
    "off_by_one": ("binary_search", "two_pointers", "sliding_window"), "index": ("arrays", "two_pointers", "sliding_window"),
    "overflow": ("bits", "dp1", "arrays"), "null": ("linked_list", "trees"), "recursion": ("recursion", "trees", "dp1"),
    "slow": ("arrays", "sliding_window", "binary_search", "heaps"), "loop": ("two_pointers", "binary_search", "linked_list"),
    "empty": ("arrays", "two_pointers", "stack"), "single": ("arrays", "two_pointers", "binary_search"), "negative": ("arrays", "sliding_window", "dp1"),
    "duplicates": ("arrays", "two_pointers", "binary_search"), "order": ("arrays", "greedy", "heaps"), "key": ("arrays",), "zero": ("bits",),
}

TIPS: dict[str, str] = {
    "compile": "Read the first error line only: it names the line. Missing colons, brackets and semicolons are most of them.",
    "loop": "On a tiny input it still ran out of time: some loop or recursion never reaches its end. Check that every loop moves towards it.",
    "slow": "Right idea, too slow for the big tests: look for a nested loop a hash map, two pointers or sorting would remove.",
    "index": "Before every a[i], know why i is inside the array. Loop bounds (< n or <= n) and i+1 / i-1 lookups are the usual cause.",
    "null": "Something was None (null) when it was used: an empty list, the end of a linked list, a missing tree child. Check it first.",
    "recursion": "The recursion goes too deep or never stops: check the base case is reached on every path.",
    "zero": "A division or % by something that can be 0: guard it, or rethink what is divided.",
    "key": "A key was read before it was put in the map: use get() with a default, or check membership first.",
    "overflow": "The answer outgrew a 32-bit int: use long long (C++), or take the modulo the problem asks for at every step.",
    "off_by_one": "One more or one less than right: check < vs <=, where a loop starts and ends, and mid +/- 1 in binary search.",
    "empty": "The empty input broke it: decide what an empty list, string or tree should return, and return it first.",
    "single": "One element broke it: trace your loop by hand on a list of length 1.",
    "negative": "Negatives or zero broke it: a max that starts at 0, or a sum assumed to only grow, are the usual causes.",
    "duplicates": "Repeated values broke it: check what happens when two values are equal (< vs <=, skipping repeats).",
    "order": "The right values in the wrong order: check what order the problem asks for, and whether you sorted when you should not have.",
    "shape": "It returned nothing, or the wrong kind of value: check every path ends with a return of the right type.",
    "logic": "The idea itself is wrong on this test: work it by hand, step by step, and compare with the expected answer.",
    "runtime": "It crashed: read the error's last line and the line number it names.",
}

_ERRORS = [
    ("recursion", r"RecursionError|stack-overflow|Maximum call stack|Stack overflow|recursion too deep"),
    ("index", r"IndexError|index out of range|out_of_range|heap-buffer-overflow|stack-buffer-overflow|global-buffer-overflow|string index|list index"),
    ("zero", r"ZeroDivisionError|division by zero|Floating point exception|integer divide"),
    ("overflow", r"signed integer overflow|OverflowError|out of range for type"),
    ("key", r"KeyError"),
    ("null", r"NoneType|null pointer|SEGV|Segmentation fault|Cannot read propert(y|ies) of (null|undefined)|is not a function|undefined is not|AttributeError"),
]
INT32 = 2**31 - 1
_SAFE_JS = 2**53 - 1


def _load(text):
    if text is None:
        return None, False
    try:
        return json.loads(text), True
    except (TypeError, ValueError):
        return text, False


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _size(value) -> int:
    if isinstance(value, (list, str, dict)):
        return len(value) + sum(_size(v) for v in value if isinstance(v, list))
    return 1


def _features(args) -> set[str]:
    """What one test's input has: an empty or one-element list or string, negatives or zero, a repeated value."""
    out: set[str] = set()

    def walk(v, top=False):
        if isinstance(v, (list, str)):
            if len(v) == 0:
                out.add("empty")
            elif len(v) == 1 and top:
                out.add("single")
            if isinstance(v, list):
                flat = [x for x in v if not isinstance(x, (list, dict))]
                keys = [json.dumps(x) for x in flat if x is not None]
                if len(keys) != len(set(keys)):
                    out.add("duplicates")
                for x in v:
                    walk(x)
        elif _number(v) and v <= 0:
            out.add("negative")

    for a in args if isinstance(args, list) else []:
        walk(a, top=True)
    return out


def _stdin_features(text: str) -> set[str]:
    """The same for a stdin problem: the numbers in its input (the first is usually a count)."""
    nums = re.findall(r"-?\d+", text or "")
    out: set[str] = set()
    if nums and nums[0] == "0" or not (text or "").strip():
        out.add("empty")
    elif nums and nums[0] == "1":
        out.add("single")
    if any(n.startswith("-") or n == "0" for n in nums[1:]):
        out.add("negative")
    rest = nums[1:]
    if len(rest) != len(set(rest)):
        out.add("duplicates")
    return out


def _wrap(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >= 1 << (bits - 1) else value


def _compare(expected, got, language: str) -> str | None:
    if got is None or (expected is not None and type(expected) is not type(got) and not (_number(expected) and _number(got))):
        return "shape"
    if _number(expected) and _number(got):
        if isinstance(expected, int) and (language == "cpp" and abs(expected) > INT32 or language == "javascript" and abs(expected) > _SAFE_JS
                                          or isinstance(got, int) and got in (_wrap(expected, 32), _wrap(expected, 64)) and got != expected):
            return "overflow"
        if abs(expected - got) == 1:
            return "off_by_one"
        return None
    if isinstance(expected, (list, str)) and isinstance(got, type(expected)):
        if isinstance(expected, list) and len(expected) == len(got) and expected != got:
            if sorted(map(json.dumps, expected)) == sorted(map(json.dumps, got)):
                return "order"
            apart = [abs(e - g) for e, g in zip(expected, got) if e != g]  # every value that differs is one away: an index or bound one off
            if all(_number(e) and _number(g) for e, g in zip(expected, got)) and apart and all(d == 1 for d in apart):
                return "off_by_one"
        if abs(len(expected) - len(got)) == 1:
            short, long_ = (expected, got) if len(expected) < len(got) else (got, expected)
            if long_[:len(short)] == short or long_[1:] == short:
                return "off_by_one"
    return None


def classify(verdict: str, *, error: str = "", expected: str | None = None, got: str | None = None, args=None, stdin: str = "",
             before=(), language: str = "") -> str:
    """One bug type (a KINDS key) for one failed submission. `args`: the failing test's arguments (a function-style problem) or None;
    `stdin`: its input (a stdin problem); `before`: the inputs of the tests passed before it, in the same form."""
    if verdict == "compile":
        return "compile"
    if verdict == "time":
        small = _size(args) <= 24 if args is not None else len(stdin or "") <= 60
        return "loop" if small else "slow"
    if verdict == "error":
        for kind, pattern in _ERRORS:
            if re.search(pattern, error or "", re.IGNORECASE):
                return kind
        return "runtime"
    exp, exp_json = _load(expected)
    got_v, got_json = _load(got)
    if args is not None:
        if got is None or got == "" or (got_json and got_v is None and exp is not None):
            return "shape"
        found = _compare(exp if exp_json else expected, got_v if got_json else got, language)
    else:  # a stdin program: one number each, or text
        e, g = (expected or "").strip(), (got or "").strip()
        if not g and e:
            return "shape"
        found = None
        if re.fullmatch(r"-?\d+", e) and re.fullmatch(r"-?\d+", g):
            found = _compare(int(e), int(g), language)
    if found:
        return found
    if args is not None:
        mine, seen = _features(args), set()
        for b in before:
            seen |= _features(b)
    else:
        mine, seen = _stdin_features(stdin), set()
        for b in before:
            seen |= _stdin_features(b)
    for kind in ("empty", "single", "negative", "duplicates"):
        if kind in mine and kind not in seen:
            return kind
    return "logic"
