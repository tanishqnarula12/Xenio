"""The step-through visualizer (2026-12-11): "run the code in the sandbox and animate the real values (arrays, two pointers, hash map filling,
recursion tree), no AI".

The learner's Python `class Solution` method runs once, on one testcase, in the same macOS sandbox as the judge (app/teacher/sandbox.py).
Python's own tracer (sys.settrace) records, before each line runs, the line number and every local variable of every frame of the
learner's code: lists, dicts, sets, linked lists and trees as their real values. Each call and return is kept too, which is the recursion
tree. Nothing is guessed or written by a model: what the page animates is what the code did.

C++ (2026-12-11) is traced by app/teacher/stepper_cpp.py: clang's syntax tree, a recorder before each statement, the same step shape.
JavaScript is not traced, and the page says so.
"""

from __future__ import annotations

import json

from app.teacher import judge, sandbox

MAX_STEPS = 400         # lines recorded; after that the run stops and the page says it was cut
MAX_CALLS = 200         # calls kept for the recursion tree
MAX_ITEMS = 40          # elements of one list, set or dict kept per step
MAX_STR = 120
CPU = 8
_MARK = "\x1e"

_DRIVER = r'''import sys, json, io, os
from collections import deque
SIG = json.loads(%(sig)s)
SOURCE = %(source)s
PRELUDE = %(prelude)s
ARGS = json.loads(%(args)s)
MAX_STEPS, MAX_CALLS, MAX_ITEMS, MAX_STR = %(limits)s
MARK = "\x1e"

def split(kind):
    base = kind.replace("[]", "")
    return base, (len(kind) - len(base)) // 2

def make(value, kind, ns):
    base, dims = split(kind)
    if dims:
        return [make(v, base + "[]" * (dims - 1), ns) for v in value]
    if base == "ListNode":
        head = None
        for v in reversed(value):
            head = ns["ListNode"](v, head)
        return head
    if base == "TreeNode":
        if not value:
            return None
        root = ns["TreeNode"](value[0]); q = deque([root]); i = 1
        while q and i < len(value):
            node = q.popleft()
            if i < len(value) and value[i] is not None:
                node.left = ns["TreeNode"](value[i]); q.append(node.left)
            i += 1
            if i < len(value) and value[i] is not None:
                node.right = ns["TreeNode"](value[i]); q.append(node.right)
            i += 1
        return root
    return value

NS = {"__name__": "__solution__"}
exec(PRELUDE, NS)

def plain(v, depth=0):
    """A value as JSON the page can draw: numbers, text, lists, maps; anything deeper or stranger as its short text."""
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, float):
        return v if v == v and v not in (float("inf"), float("-inf")) else str(v)
    if isinstance(v, str):
        return v[:MAX_STR]
    if depth >= 2:
        return {"repr": repr(v)[:MAX_STR]}
    if isinstance(v, (list, tuple, deque)):
        return [plain(x, depth + 1) for x in list(v)[:MAX_ITEMS]]
    if isinstance(v, (set, frozenset)):
        return [plain(x, depth + 1) for x in sorted(v, key=repr)[:MAX_ITEMS]]
    if isinstance(v, dict):
        return [[plain(k, depth + 1), plain(x, depth + 1)] for k, x in list(v.items())[:MAX_ITEMS]]
    return {"repr": repr(v)[:MAX_STR]}

def nodes(v):
    out, seen = [], set()
    while v is not None and len(out) < MAX_ITEMS:
        if id(v) in seen:
            return out, True
        seen.add(id(v)); out.append(plain(v.val, 1)); v = v.next
    return out, False

def tree(v):
    out, q, n = [], deque([v]), 0
    while q and n < 63:
        node = q.popleft(); n += 1
        if node is None:
            out.append(None); continue
        out.append(plain(node.val, 1)); q.append(node.left); q.append(node.right)
    while out and out[-1] is None:
        out.pop()
    return out

def shown(v):
    if isinstance(v, NS["ListNode"]):
        vals, cycle = nodes(v)
        return {"kind": "linked", "value": vals, "cycle": cycle}
    if isinstance(v, NS["TreeNode"]):
        return {"kind": "tree", "value": tree(v)}
    if isinstance(v, bool):
        return {"kind": "bool", "value": v}
    if v is None:
        return {"kind": "none", "value": None}
    if isinstance(v, (int, float)):
        return {"kind": "num", "value": plain(v)}
    if isinstance(v, str):
        return {"kind": "str", "value": plain(v), "length": len(v)}
    if isinstance(v, (list, tuple, deque)):
        return {"kind": "list", "value": plain(v), "length": len(v), "type": type(v).__name__}
    if isinstance(v, (set, frozenset)):
        return {"kind": "set", "value": plain(v), "length": len(v)}
    if isinstance(v, dict):
        return {"kind": "dict", "value": plain(v), "length": len(v), "type": type(v).__name__}
    return {"kind": "other", "value": repr(v)[:MAX_STR]}

steps, calls, frames, out = [], [], {}, io.StringIO()
state = {"cut": False}

def scope(frame):
    got = {}
    for name, v in frame.f_locals.items():
        if name == "self" or name.startswith("__") or callable(v) and not isinstance(v, (NS["ListNode"], NS["TreeNode"])) or type(v).__name__ == "module":
            continue
        got[name] = shown(v)
    return got

def stack(frame):
    chain = []
    while frame is not None:
        if frame in frames:
            chain.append(frame)
        frame = frame.f_back
    chain.reverse()  # outermost first; only the innermost few frames carry their variables (a deep recursion would be huge)
    return [{"call": frames[f], "fn": f.f_code.co_name, "line": f.f_lineno, "vars": scope(f) if i >= len(chain) - 4 else None} for i, f in enumerate(chain)]

def finish():
    sys.settrace(None)
    sys.__stdout__.write("\n" + MARK + "T " + json.dumps({"steps": steps, "calls": calls, "cut": state["cut"], "stdout": out.getvalue()[:4000]}, default=str) + "\n")
    sys.__stdout__.flush()

def record(frame, event, extra=None):
    if len(steps) >= MAX_STEPS:
        state["cut"] = True
        finish()
        os._exit(0)
    steps.append({"line": frame.f_lineno, "event": event, "call": frames.get(frame), "stack": stack(frame), "out": len(out.getvalue()), **(extra or {})})

def local(frame, event, arg):
    if event == "line":
        record(frame, "line")
    elif event == "return":
        cid = frames.get(frame)
        if cid is not None and cid < len(calls):
            calls[cid]["ret"] = shown(arg)
            calls[cid]["done"] = len(steps)
        record(frame, "return", {"ret": shown(arg)})
        frames.pop(frame, None)
    elif event == "exception":
        kind, value, _ = arg
        record(frame, "exception", {"error": kind.__name__ + ": " + str(value)[:200]})
    return local

def tracer(frame, event, arg):
    if event != "call" or frame.f_code.co_filename != "solution.py":
        return None
    parent = frame.f_back
    while parent is not None and parent not in frames:
        parent = parent.f_back
    cid = len(calls)
    frames[frame] = cid
    if cid < MAX_CALLS:
        args = {n: shown(frame.f_locals[n]) for n in frame.f_code.co_varnames[:frame.f_code.co_argcount] if n != "self" and n in frame.f_locals}
        calls.append({"id": cid, "parent": frames.get(parent) if parent is not None else None, "fn": frame.f_code.co_name, "args": args, "start": len(steps)})
    record(frame, "call")
    return local

def main():
    try:
        code = compile(SOURCE, "solution.py", "exec")
        exec(code, NS)
    except BaseException as exc:
        sys.__stdout__.write("\n" + MARK + "X " + json.dumps(type(exc).__name__ + ": " + str(exc)[:300]) + "\n")
        return
    solution = NS.get("Solution")
    if solution is None or not callable(getattr(solution, SIG["function"], None)):
        sys.__stdout__.write("\n" + MARK + "X " + json.dumps("there is no class Solution with a method named " + SIG["function"]) + "\n")
        return
    args = [make(v, p["type"], NS) for v, p in zip(ARGS, SIG["params"])]
    error = ""
    sys.stdout = out
    sys.settrace(tracer)
    try:
        got = getattr(solution(), SIG["function"])(*args)
        if SIG["returns"] == "void":
            got = args[[p["name"] for p in SIG["params"]].index(SIG["inplace"])]
    except RecursionError:
        got, error = None, "RecursionError: the recursion went too deep"
    except BaseException as exc:
        got, error = None, type(exc).__name__ + ": " + str(exc)[:300]
    sys.settrace(None)
    sys.stdout = sys.__stdout__
    if error:
        steps.append({"line": steps[-1]["line"] if steps else 0, "event": "error", "call": None, "stack": steps[-1]["stack"] if steps else [], "out": len(out.getvalue()), "error": error})
    finish()
    sys.__stdout__.write("\n" + MARK + "R " + json.dumps(shown(got) if not error else None, default=str) + "\n")

sys.setrecursionlimit(3000)
main()
'''


class StepError(Exception):
    pass


def trace(sig: dict, language: str, code: str, args: list) -> dict:
    """{"steps": [...], "calls": [...], "cut": bool, "stdout", "result": {kind, value} or None, "error": ""}. Each step: the line about to run
    (or the return / error), the call it is in, and the stack: every frame of the learner's code with its variables."""
    if sandbox.language_of(language) == "cpp":
        from app.teacher import stepper_cpp
        return stepper_cpp.trace(sig, str(code or ""), args)
    if sandbox.language_of(language) != "python":
        raise StepError("step-through runs Python and C++: switch the language to watch your code run")
    if not str(code or "").strip():
        raise StepError("there is no code to step through")
    program = _DRIVER % {"sig": repr(json.dumps(sig)), "source": repr(str(code)), "prelude": repr(judge._PY_PRELUDE), "args": repr(json.dumps(args)),
                         "limits": repr((MAX_STEPS, MAX_CALLS, MAX_ITEMS, MAX_STR))}
    done = sandbox.run_many("python", program, [""], cpu=CPU, wall=CPU * 2 + 5, max_input=judge.MAX_JUDGE_INPUT, max_output=judge.MAX_JUDGE_OUTPUT)[0]
    traced, result, failed = None, None, ""
    for chunk in (done.get("stdout") or "").split("\n" + _MARK)[1:]:
        head, _, rest = chunk.partition(" ")
        body = rest.split("\n", 1)[0]
        try:
            if head == "T":
                traced = json.loads(body)
            elif head == "R":
                result = json.loads(body)
            elif head == "X":
                failed = json.loads(body)
        except ValueError:
            continue
    if failed:
        return {"steps": [], "calls": [], "cut": False, "stdout": "", "result": None, "error": failed}
    if traced is None:
        if done.get("timed_out"):
            raise StepError("it ran out of time before the first steps could be kept: a loop that never ends?")
        raise StepError((done.get("stderr") or "the program stopped before it could be traced").strip()[-600:])
    error = next((s["error"] for s in traced["steps"] if s.get("event") == "error"), "")
    return {**traced, "result": result, "error": error}
