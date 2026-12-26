"""The LeetCode-style judge (2026-12-08): "i need real test cases like test cases passed 10/200 ... see class solution and all".

How the big sites run a submission, and so how this does:
- The learner writes one method of `class Solution` (a function in JavaScript). They never read input or print the answer.
- A driver the learner never sees is put around their code. It reads every testcase (one JSON value per parameter, LeetCode's own
  format), builds the arguments (a ListNode from [1,2,3], a TreeNode from [1,null,2]), calls the method, and writes the return value back
  as JSON.
- All testcases run in ONE process, built once (C++ compiled once), under one time limit for the whole run, in the same macOS sandbox
  as every other run (app/teacher/sandbox.py): no network, no home folder.
- The judge compares each answer with the expected one (the verified reference solution's), in order, and stops at the first wrong
  one: "Wrong Answer · 37 / 150 testcases passed", with that input, the output, the expected output and what the code printed.

Driver lines are told apart from the learner's own prints by a control character (0x1E) at the start of a line.
"""

from __future__ import annotations

import json
import keyword
import math
import re

from app import host
from app.teacher import sandbox

LANGUAGES = {"python": "Python", "cpp": "C++", "javascript": "JavaScript"}
SCALARS = ("int", "long", "double", "bool", "string", "char")
NODES = ("ListNode", "TreeNode")
COMPARES = ("exact", "any_order")
CPU = {"python": 10, "javascript": 10, "cpp": 5}   # seconds of CPU for ALL the testcases of one run together
MAX_JUDGE_INPUT = 6_000_000
MAX_JUDGE_OUTPUT = 12_000_000
MAX_SHOWN = 3000          # characters of one input or output shown back
MAX_STDOUT = 2000         # characters of the learner's own prints kept per testcase
FLOAT_TOLERANCE = 1e-5
_MARK = "\x1e"
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")
_RESERVED = set(keyword.kwlist) | {
    "alignas", "alignof", "and", "asm", "auto", "bool", "break", "case", "catch", "char", "class", "const", "constexpr", "continue", "default", "delete",
    "do", "double", "else", "enum", "explicit", "export", "extern", "false", "float", "for", "friend", "goto", "if", "inline", "int", "long", "main",
    "mutable", "namespace", "new", "noexcept", "not", "nullptr", "operator", "or", "private", "protected", "public", "register", "return", "short",
    "signed", "sizeof", "static", "struct", "switch", "template", "this", "throw", "true", "try", "typedef", "typename", "union", "unsigned", "using",
    "virtual", "void", "volatile", "while", "xor", "arguments", "await", "debugger", "eval", "function", "in", "instanceof", "let", "null", "of",
    "super", "typeof", "var", "with", "yield", "undefined", "NaN", "Infinity", "Solution", "ListNode", "TreeNode", "string", "vector", "std", "xj"}


class JudgeError(Exception):
    pass


# ---- types ----------------------------------------------------------------------------------------------------------------

def _split(kind: str) -> tuple[str, int]:
    base = kind.replace("[]", "")
    return base, (len(kind) - len(base)) // 2


def valid_type(kind: str, returning: bool = False) -> bool:
    if returning and kind == "void":
        return True
    if not isinstance(kind, str) or kind.replace("[]", "") + "[]" * ((len(kind) - len(kind.replace("[]", ""))) // 2) != kind:
        return False
    base, dims = _split(kind)
    return (base in SCALARS and dims <= 2) or (base in NODES and dims <= 1)


def describe(kind: str) -> str:
    base, dims = _split(kind)
    word = {"int": "an integer", "long": "an integer", "double": "a number", "bool": "true or false", "string": 'a string in double quotes',
            "char": 'one character in double quotes', "ListNode": "a linked list written as a list, like [1,2,3]",
            "TreeNode": "a tree in level order, like [1,null,2]"}[base]
    if base in NODES and dims:
        return f"a list of {'linked lists' if base == 'ListNode' else 'trees'}, like [[1,2],[3]]"
    return word if not dims else ("a list, like [1,2,3]" if dims == 1 else "a list of lists, like [[1,2],[3]]")


def valid_value(value, kind: str) -> bool:
    base, dims = _split(kind)
    if dims:
        return isinstance(value, list) and all(valid_value(v, base + "[]" * (dims - 1)) for v in value)
    if base == "int":
        return isinstance(value, int) and not isinstance(value, bool) and -2**31 <= value < 2**31
    if base == "long":
        return isinstance(value, int) and not isinstance(value, bool) and -2**63 <= value < 2**63
    if base == "double":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if base == "bool":
        return isinstance(value, bool)
    if base == "string":
        return isinstance(value, str)
    if base == "char":
        return isinstance(value, str) and len(value) == 1
    if base == "ListNode":
        return isinstance(value, list) and all(valid_value(v, "int") for v in value)
    if base == "TreeNode":
        return isinstance(value, list) and (not value or value[0] is not None) and all(v is None or valid_value(v, "int") for v in value)
    return False


def signature(raw) -> dict | None:
    """The method the learner writes, checked: names that are identifiers in every language, types the drivers know."""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("function") or "")
    params = raw.get("params") if isinstance(raw.get("params"), list) else []
    returns = str(raw.get("returns") or "")
    if not _NAME.match(name) or name in _RESERVED or not (1 <= len(params) <= 6) or not valid_type(returns, returning=True):
        return None
    clean, seen = [], set()
    for p in params:
        if not isinstance(p, dict):
            return None
        pname, kind = str(p.get("name") or ""), str(p.get("type") or "")
        if not _NAME.match(pname) or pname in _RESERVED or pname in seen or pname == name or not valid_type(kind):
            return None
        seen.add(pname)
        clean.append({"name": pname, "type": kind})
    out = {"function": name, "params": clean, "returns": returns, "compare": raw.get("compare") if raw.get("compare") in COMPARES else "exact"}
    if returns == "void":
        inplace = str(raw.get("inplace") or "")
        if inplace not in seen:
            return None
        out["inplace"] = inplace
    return out


def result_type(sig: dict) -> str:
    if sig["returns"] != "void":
        return sig["returns"]
    return next(p["type"] for p in sig["params"] if p["name"] == sig["inplace"])


def arguments(sig: dict, given) -> list | None:
    """A testcase's arguments in the signature's order, from {"nums": [...], "target": 9} or [[...], 9]; None if any is the wrong type."""
    if isinstance(given, dict):
        if set(given) != {p["name"] for p in sig["params"]}:
            return None
        values = [given[p["name"]] for p in sig["params"]]
    elif isinstance(given, list) and len(given) == len(sig["params"]):
        values = list(given)
    else:
        return None
    return values if all(valid_value(v, p["type"]) for v, p in zip(values, sig["params"])) else None


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def shown(text: str) -> str:
    return text if len(text) <= MAX_SHOWN else text[:MAX_SHOWN] + " … (cut)"


def display(sig: dict, args: list, sep: str = "\n") -> str:
    """LeetCode's way of writing a testcase: nums = [2,7,11,15], target = 9."""
    return sep.join(f"{p['name']} = {shown(compact(v))}" for p, v in zip(sig["params"], args))


# ---- comparing ------------------------------------------------------------------------------------------------------------

def _canon(value, any_order: bool):
    if isinstance(value, list):
        items = [_canon(v, any_order) for v in value]
        return sorted(items, key=lambda v: json.dumps(v, sort_keys=True)) if any_order else items
    return value


def _equal(a, b, floats: bool) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(_equal(x, y, floats) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if floats and isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b or abs(a - b) <= FLOAT_TOLERANCE * max(1.0, abs(a), abs(b))
    return a == b


def same(sig: dict, expected: str, got: str | None) -> bool:
    if got is None:
        return False
    try:
        e, g = json.loads(expected), json.loads(got)
    except ValueError:
        return False
    any_order = sig.get("compare") == "any_order"
    return _equal(_canon(e, any_order), _canon(g, any_order), _split(result_type(sig))[0] == "double")


# ---- starters: what the learner sees, as on LeetCode ----------------------------------------------------------------------

def _py_type(kind: str) -> str:
    base, dims = _split(kind)
    out = {"int": "int", "long": "int", "double": "float", "bool": "bool", "string": "str", "char": "str",
           "ListNode": "Optional[ListNode]", "TreeNode": "Optional[TreeNode]"}[base]
    for _ in range(dims):
        out = f"List[{out}]"
    return out


def _cpp_type(kind: str) -> str:
    base, dims = _split(kind)
    out = {"int": "int", "long": "long long", "double": "double", "bool": "bool", "string": "string", "char": "char",
           "ListNode": "ListNode*", "TreeNode": "TreeNode*"}[base]
    for _ in range(dims):
        out = f"vector<{out}>"
    return out


def _js_type(kind: str) -> str:
    base, dims = _split(kind)
    return {"int": "number", "long": "number", "double": "number", "bool": "boolean", "string": "string", "char": "character",
            "ListNode": "ListNode", "TreeNode": "TreeNode"}[base] + "[]" * dims


def _uses(sig: dict, node: str) -> bool:
    return any(_split(t)[0] == node for t in [sig["returns"], *(p["type"] for p in sig["params"])])


_DEFS = {
    "python": {"ListNode": "# Definition for singly-linked list.\n# class ListNode:\n#     def __init__(self, val=0, next=None):\n#         self.val = val\n#         self.next = next\n",
               "TreeNode": "# Definition for a binary tree node.\n# class TreeNode:\n#     def __init__(self, val=0, left=None, right=None):\n#         self.val = val\n#         self.left = left\n#         self.right = right\n"},
    "cpp": {"ListNode": "/**\n * Definition for singly-linked list.\n * struct ListNode {\n *     int val;\n *     ListNode *next;\n *     ListNode() : val(0), next(nullptr) {}\n *     ListNode(int x) : val(x), next(nullptr) {}\n *     ListNode(int x, ListNode *next) : val(x), next(next) {}\n * };\n */\n",
            "TreeNode": "/**\n * Definition for a binary tree node.\n * struct TreeNode {\n *     int val;\n *     TreeNode *left;\n *     TreeNode *right;\n *     TreeNode() : val(0), left(nullptr), right(nullptr) {}\n *     TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}\n *     TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}\n * };\n */\n"},
    "javascript": {"ListNode": "/**\n * Definition for singly-linked list.\n * function ListNode(val, next) {\n *     this.val = (val===undefined ? 0 : val)\n *     this.next = (next===undefined ? null : next)\n * }\n */\n",
                   "TreeNode": "/**\n * Definition for a binary tree node.\n * function TreeNode(val, left, right) {\n *     this.val = (val===undefined ? 0 : val)\n *     this.left = (left===undefined ? null : left)\n *     this.right = (right===undefined ? null : right)\n * }\n */\n"},
}


def starter(sig: dict, language: str) -> str:
    head = "".join(_DEFS[language][n] for n in NODES if _uses(sig, n))
    fn, params = sig["function"], sig["params"]
    if language == "python":
        args = ", ".join(["self", *(f"{p['name']}: {_py_type(p['type'])}" for p in params)])
        back = "None" if sig["returns"] == "void" else _py_type(sig["returns"])
        note = f'\n        """\n        Do not return anything, modify {sig["inplace"]} in-place instead.\n        """' if sig["returns"] == "void" else ""
        return f"{head}class Solution:\n    def {fn}({args}) -> {back}:{note}\n        \n"
    if language == "cpp":
        def param(p):
            t = _cpp_type(p["type"])
            return f"{t}& {p['name']}" if _split(p["type"])[1] or p["type"] == "string" else f"{t} {p['name']}"
        back = "void" if sig["returns"] == "void" else _cpp_type(sig["returns"])
        return f"{head}class Solution {{\npublic:\n    {back} {fn}({', '.join(param(p) for p in params)}) {{\n        \n    }}\n}};\n"
    doc = "".join(f" * @param {{{_js_type(p['type'])}}} {p['name']}\n" for p in params)
    back = "void} Do not return anything, modify " + sig["inplace"] + " in-place instead." if sig["returns"] == "void" else _js_type(sig["returns"]) + "}"
    return f"{head}/**\n{doc} * @return {{{back}\n */\nvar {fn} = function({', '.join(p['name'] for p in params)}) {{\n    \n}};\n"


def starters(sig: dict) -> dict[str, str]:
    return {lang: starter(sig, lang) for lang in LANGUAGES}


# ---- drivers: put around the learner's code, never shown ------------------------------------------------------------------

_PY_PRELUDE = '''from typing import *
import collections, heapq, bisect, itertools, functools, math, string, re, random, operator, sys
from collections import *
from heapq import *
from bisect import *
from itertools import *
from functools import *
from math import *
class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next
class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right
'''

_PY_DRIVER = r'''import sys, json, traceback, threading, linecache
from collections import deque
SIG = json.loads(%(sig)s)
SOURCE = %(source)s
PRELUDE = %(prelude)s
MARK = "\x1e"
LIMIT = 10**6

def out(tag, rest=""):
    sys.stdout.write("\n" + MARK + tag + (" " + rest if rest else "") + "\n")
    sys.stdout.flush()

def trace():
    kind, value, tb = sys.exc_info()
    frames = [f for f in traceback.extract_tb(tb) if f.filename == "solution.py"]
    sys.stderr.write("".join(traceback.format_list(frames)) + "".join(traceback.format_exception_only(kind, value)))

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

def dump(value, kind):
    base, dims = split(kind)
    if dims:
        if value is None:
            return None
        return [dump(v, base + "[]" * (dims - 1)) for v in value]
    if base == "ListNode":
        out_, n = [], 0
        while value is not None:
            out_.append(value.val); value = value.next; n += 1
            if n > LIMIT:
                raise ValueError("the returned linked list has a cycle, or is far too long")
        return out_
    if base == "TreeNode":
        out_, q, n = [], deque([value]), 0
        while q:
            node = q.popleft(); n += 1
            if n > 2 * LIMIT:
                raise ValueError("the returned tree has a cycle, or is far too big")
            if node is None:
                out_.append(None); continue
            out_.append(node.val); q.append(node.left); q.append(node.right)
        while out_ and out_[-1] is None:
            out_.pop()
        return out_
    if base in ("int", "long") and isinstance(value, float) and value.is_integer():
        return int(value)
    if base == "bool" and isinstance(value, int):
        return bool(value)
    if base == "double" and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    return value

def main():
    ns = {"__name__": "__solution__"}
    exec(PRELUDE, ns)
    linecache.cache["solution.py"] = (len(SOURCE), None, SOURCE.splitlines(True), "solution.py")
    try:
        code = compile(SOURCE, "solution.py", "exec")
    except SyntaxError:
        out("C"); trace(); return 1
    try:
        exec(code, ns)
    except BaseException:
        out("E", "0"); trace(); return 1
    solution = ns.get("Solution")
    if solution is None and callable(ns.get(SIG["function"])):  # a plain function, as the question says "write a function"
        solution = type("Solution", (), {SIG["function"]: staticmethod(ns[SIG["function"]])})
    if solution is None or not callable(getattr(solution, SIG["function"], None)):
        out("E", "0")
        sys.stderr.write("NameError: there is no class Solution with a method named " + SIG["function"] + "\n")
        return 1
    kinds = [p["type"] for p in SIG["params"]]
    names = [p["name"] for p in SIG["params"]]
    back = SIG["returns"]
    where = names.index(SIG["inplace"]) if back == "void" else -1
    if where >= 0:
        back = kinds[where]
    for i, line in enumerate(sys.stdin.read().split("\n")[:-1]):
        args = [make(v, k, ns) for v, k in zip(json.loads(line), kinds)]
        out("S", str(i))
        try:
            got = getattr(solution(), SIG["function"])(*args)
            if where >= 0:
                got = args[where]
            text = json.dumps(dump(got, back), separators=(",", ":"))
        except BaseException:
            out("E", str(i)); trace(); return 1
        out("R", str(i) + " " + text)
    return 0

sys.setrecursionlimit(10**6)
done = []
try:
    threading.stack_size(256 * 1024 * 1024)
    worker = threading.Thread(target=lambda: done.append(main()))
    worker.start(); worker.join()
except (ValueError, RuntimeError):
    done.append(main())
sys.stdout.flush()
sys.exit(done[0] if done else 1)
'''

_CPP_PRELUDE = r'''#include <bits/stdc++.h>
using namespace std;
struct ListNode { int val; ListNode *next; ListNode() : val(0), next(nullptr) {} ListNode(int x) : val(x), next(nullptr) {} ListNode(int x, ListNode *next) : val(x), next(next) {} };
struct TreeNode { int val; TreeNode *left; TreeNode *right; TreeNode() : val(0), left(nullptr), right(nullptr) {} TreeNode(int x) : val(x), left(nullptr), right(nullptr) {} TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {} };
'''

_CPP_JSON = r'''extern "C" const char* __asan_default_options() { return "detect_leaks=0:symbolize=0:print_legend=0"; }
namespace xj {
struct In { const char* p; };
static void ws(In& in) { while (*in.p && isspace((unsigned char)*in.p)) in.p++; }
static void sep(In& in) { ws(in); if (*in.p == ',' || *in.p == '[' || *in.p == ']') in.p++; }
static void rd(In& in, long long& v) { ws(in); char* e; v = strtoll(in.p, &e, 10); in.p = e; }
static void rd(In& in, int& v) { long long x; rd(in, x); v = (int)x; }
static void rd(In& in, double& v) { ws(in); char* e; v = strtod(in.p, &e); in.p = e; }
static void rd(In& in, bool& v) { ws(in); if (!strncmp(in.p, "true", 4)) { v = true; in.p += 4; } else { v = false; in.p += 5; } }
static void utf8(string& s, unsigned c) {
    if (c < 0x80) s += (char)c; else if (c < 0x800) { s += (char)(0xC0 | (c >> 6)); s += (char)(0x80 | (c & 63)); }
    else { s += (char)(0xE0 | (c >> 12)); s += (char)(0x80 | ((c >> 6) & 63)); s += (char)(0x80 | (c & 63)); }
}
static void rd(In& in, string& v) {
    ws(in); in.p++; v.clear();
    while (*in.p && *in.p != '"') {
        if (*in.p == '\\') {
            in.p++; char c = *in.p;
            if (c == 'n') v += '\n'; else if (c == 't') v += '\t'; else if (c == 'r') v += '\r'; else if (c == 'b') v += '\b'; else if (c == 'f') v += '\f';
            else if (c == 'u') { utf8(v, (unsigned)strtoul(string(in.p + 1, 4).c_str(), nullptr, 16)); in.p += 4; }
            else v += c;
            in.p++;
        } else v += *in.p++;
    }
    if (*in.p) in.p++;
}
static void rd(In& in, char& v) { string s; rd(in, s); v = s.empty() ? '\0' : s[0]; }
static bool null_next(In& in) { ws(in); if (!strncmp(in.p, "null", 4)) { in.p += 4; return true; } return false; }
static void rd(In& in, ListNode*& head) {
    ws(in); in.p++; ListNode dummy; ListNode* tail = &dummy; ws(in);
    while (*in.p && *in.p != ']') { int x; rd(in, x); tail->next = new ListNode(x); tail = tail->next; ws(in); if (*in.p == ',') in.p++; ws(in); }
    if (*in.p) in.p++; head = dummy.next;
}
static void rd(In& in, TreeNode*& root) {
    ws(in); in.p++; vector<TreeNode*> all; ws(in);
    while (*in.p && *in.p != ']') { if (null_next(in)) all.push_back(nullptr); else { int x; rd(in, x); all.push_back(new TreeNode(x)); } ws(in); if (*in.p == ',') in.p++; ws(in); }
    if (*in.p) in.p++;
    root = all.empty() ? nullptr : all[0];
    size_t i = 1;
    for (size_t k = 0; k < all.size() && i < all.size(); k++) {
        if (!all[k]) continue;
        if (i < all.size()) all[k]->left = all[i++];
        if (i < all.size()) all[k]->right = all[i++];
    }
}
template <class T> static void rd(In& in, vector<T>& v) {
    ws(in); in.p++; v.clear(); ws(in);
    while (*in.p && *in.p != ']') { T x; rd(in, x); v.push_back(x); ws(in); if (*in.p == ',') in.p++; ws(in); }
    if (*in.p) in.p++;
}
static void wr(ostream& o, long long v) { o << v; }
static void wr(ostream& o, int v) { o << v; }
static void wr(ostream& o, double v) {
    if (std::isnan(v)) { o << "NaN"; return; } if (std::isinf(v)) { o << (v > 0 ? "Infinity" : "-Infinity"); return; }
    char b[64]; snprintf(b, sizeof b, "%.12g", v); o << b;
}
static void wr(ostream& o, bool v) { o << (v ? "true" : "false"); }
static void wr(ostream& o, const string& s) {
    o << '"';
    for (unsigned char c : s) {
        if (c == '"') o << "\\\""; else if (c == '\\') o << "\\\\"; else if (c == '\n') o << "\\n"; else if (c == '\t') o << "\\t"; else if (c == '\r') o << "\\r";
        else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o << b; } else o << c;
    }
    o << '"';
}
static void wr(ostream& o, char c) { wr(o, string(1, c)); }
static void wr(ostream& o, ListNode* h) {
    o << '['; long n = 0;
    for (ListNode* p = h; p; p = p->next) { if (++n > 1000000) throw runtime_error("the returned linked list has a cycle, or is far too long"); if (p != h) o << ','; o << p->val; }
    o << ']';
}
static void wr(ostream& o, TreeNode* r) {
    vector<TreeNode*> q; q.push_back(r); size_t last = 0;
    for (size_t i = 0; i < q.size(); i++) { if (q.size() > 2000000) throw runtime_error("the returned tree has a cycle, or is far too big"); if (q[i]) { last = i; q.push_back(q[i]->left); q.push_back(q[i]->right); } }
    o << '[';
    if (r) for (size_t i = 0; i <= last; i++) { if (i) o << ','; if (q[i]) o << q[i]->val; else o << "null"; }
    o << ']';
}
template <class T> static void wr(ostream& o, const vector<T>& v) {
    o << '['; bool first = true;
    for (const auto& x : v) { if (!first) o << ','; first = false; wr(o, (const T&)x); }
    o << ']';
}
static void wr(ostream& o, const vector<bool>& v) { o << '['; for (size_t i = 0; i < v.size(); i++) { if (i) o << ','; wr(o, (bool)v[i]); } o << ']'; }
}
'''

_JS_DRIVER = r'''
;(function () {
  "use strict";
  const SIG = JSON.parse(%(sig)s);
  const USER_LINES = %(lines)d;
  if (typeof globalThis.ListNode === "undefined") globalThis.ListNode = function ListNode(val, next) { this.val = (val === undefined ? 0 : val); this.next = (next === undefined ? null : next); };
  if (typeof globalThis.TreeNode === "undefined") globalThis.TreeNode = function TreeNode(val, left, right) { this.val = (val === undefined ? 0 : val); this.left = (left === undefined ? null : left); this.right = (right === undefined ? null : right); };
  const LN = (typeof ListNode !== "undefined") ? ListNode : globalThis.ListNode;
  const TN = (typeof TreeNode !== "undefined") ? TreeNode : globalThis.TreeNode;
  const out = (tag, rest) => process.stdout.write("\n\x1e" + tag + (rest === undefined ? "" : " " + rest) + "\n");
  const split = (k) => { const base = k.replace(/\[\]/g, ""); return [base, (k.length - base.length) / 2]; };
  const make = (v, k) => {
    const [base, dims] = split(k);
    if (dims) return v.map((x) => make(x, base + "[]".repeat(dims - 1)));
    if (base === "ListNode") { let head = null; for (let i = v.length - 1; i >= 0; i--) head = new LN(v[i], head); return head; }
    if (base === "TreeNode") {
      if (!v.length) return null;
      const root = new TN(v[0]); const q = [root]; let i = 1, h = 0;
      while (h < q.length && i < v.length) {
        const n = q[h++];
        if (i < v.length && v[i] !== null) { n.left = new TN(v[i]); q.push(n.left); } i++;
        if (i < v.length && v[i] !== null) { n.right = new TN(v[i]); q.push(n.right); } i++;
      }
      return root;
    }
    return v;
  };
  const dump = (v, k) => {
    const [base, dims] = split(k);
    if (dims) return v == null ? null : Array.from(v, (x) => dump(x, base + "[]".repeat(dims - 1)));
    if (base === "ListNode") { const o = []; let n = 0; while (v) { o.push(v.val); v = v.next; if (++n > 1e6) throw new Error("the returned linked list has a cycle, or is far too long"); } return o; }
    if (base === "TreeNode") {
      const o = [], q = [v]; let h = 0;
      while (h < q.length) { const n = q[h++]; if (q.length > 2e6) throw new Error("the returned tree has a cycle, or is far too big"); if (!n) { o.push(null); continue; } o.push(n.val); q.push(n.left, n.right); }
      while (o.length && o[o.length - 1] === null) o.pop();
      return o;
    }
    if (typeof v === "bigint") return Number(v);
    if (base === "bool" && typeof v === "number") return v !== 0;
    return v;
  };
  const trace = (e) => {
    const text = String((e && e.stack) || e).split("\n");
    const keep = [text[0], ...text.slice(1).filter((l) => { const m = /main\.js:(\d+)/.exec(l); return m && Number(m[1]) <= USER_LINES; })];
    process.stderr.write(keep.join("\n").replace(/main\.js/g, "solution.js") + "\n");
  };
  let fn = (typeof %(fn)s === "function") ? %(fn)s : null;
  if (!fn && typeof Solution === "function") { const s = new Solution(); if (typeof s.%(fn)s === "function") fn = (...a) => s.%(fn)s(...a); }
  if (!fn) { out("E", "0"); process.stderr.write("ReferenceError: there is no function named %(fn)s\n"); process.exitCode = 1; return; }
  const kinds = SIG.params.map((p) => p.type);
  const where = SIG.returns === "void" ? SIG.params.findIndex((p) => p.name === SIG.inplace) : -1;
  const back = where >= 0 ? kinds[where] : SIG.returns;
  const lines = require("fs").readFileSync(0, "utf8").split("\n").slice(0, -1);
  for (let i = 0; i < lines.length; i++) {
    const args = JSON.parse(lines[i]).map((v, j) => make(v, kinds[j]));
    out("S", String(i));
    let text;
    try {
      let got = fn(...args);
      if (where >= 0) got = args[where];
      text = JSON.stringify(dump(got, back));
      if (text === undefined) text = "null";
    } catch (e) { out("E", String(i)); trace(e); process.exitCode = 1; return; }
    out("R", i + " " + text);
  }
})();
'''


_CPP_OWN_MAIN = re.compile(r"\b(int|signed|void)\s+main\s*\(")
_CPP_SOLUTION = re.compile(r"\b(class|struct)\s+Solution\b")


def _build(sig: dict, language: str, code: str) -> tuple[str, dict, tuple]:
    """The program that really runs: the learner's code with the driver around it, files beside it, compiler flags."""
    if language == "python":
        return (_PY_DRIVER % {"sig": repr(json.dumps(sig)), "source": repr(code), "prelude": repr(_PY_PRELUDE)}), {}, ()
    if language == "javascript":
        return code + "\n" + _JS_DRIVER % {"sig": json.dumps(json.dumps(sig)), "lines": code.count("\n") + 1, "fn": sig["function"]}, {}, ()
    kinds = [_cpp_type(p["type"]) for p in sig["params"]]
    reads = "".join(f"        {t} a{i}{{}}; xj::rd(in, a{i}); xj::sep(in);\n" for i, t in enumerate(kinds))
    call = f"s->{sig['function']}({', '.join(f'a{i}' for i in range(len(kinds)))})"
    if sig["returns"] == "void":
        where = next(i for i, p in enumerate(sig["params"]) if p["name"] == sig["inplace"])
        run = f"            {call};\n            auto& r = a{where};\n"
    else:
        run = f"            {_cpp_type(sig['returns'])} r = {call};\n"
    main = (_CPP_JSON + "int main() {\n    std::string line; long i = -1;\n    while (std::getline(std::cin, line)) {\n        if (line.empty()) continue;\n        ++i;\n"
            "        xj::In in{line.c_str()}; xj::ws(in); in.p++;\n" + reads +
            '        std::cout << "\\n\\036S " << i << "\\n" << std::flush;\n'
            "        try {\n            Solution* s = new Solution();\n" + run +
            '            std::ostringstream o; xj::wr(o, r);\n            std::cout << "\\n\\036R " << i << " " << o.str() << "\\n" << std::flush;\n'
            '        } catch (const std::exception& e) { std::cout << "\\n\\036E " << i << "\\n" << std::flush; std::cerr << "terminate called after throwing an instance of std::exception\\n  what():  " << e.what() << "\\n"; return 1; }\n'
            '        catch (...) { std::cout << "\\n\\036E " << i << "\\n" << std::flush; std::cerr << "terminate called after throwing an exception\\n"; return 1; }\n'
            "    }\n    return 0;\n}\n")
    # 2026-12-11: a learner's own main() (to test it, as on their laptop) would clash with the judge's: it is renamed and never called.
    code = _CPP_OWN_MAIN.sub(r"\1 xenio_learners_main(", code)
    if not _CPP_SOLUTION.search(code):  # a plain function, as "write a function that…" asks: the judge calls it through a Solution
        fn = sig["function"]
        code += (f"\nstruct Solution {{ template <class... A> auto {fn}(A&&... a) -> decltype(::{fn}(std::forward<A>(a)...)) "
                 f"{{ return ::{fn}(std::forward<A>(a)...); }} }};\n")
    program = _CPP_PRELUDE + '#line 1 "solution.cpp"\n' + code + '\n#line 1 "xenio_judge.cpp"\n' + main
    # as LeetCode: -O2 with AddressSanitizer and UndefinedBehaviorSanitizer, so a null pointer or an index out of range is a Runtime Error
    # with the line, not a wrong answer by luck (without them, -O2 optimises such code into garbage that "works")
    return program, {}, ("-O2", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer",
                         *(("-Wl,-stack_size,0x3F00000",) if host.MAC else ()))  # on Linux the stack is a limit of the process (app/teacher/sandbox.py)


_SIGNALS = {-11: "Segmentation fault: the code read or wrote memory it should not (an index out of range, or a null pointer)",
            -10: "Bus error: the code read or wrote memory it should not",
            -6: "Aborted: an assertion failed, or an exception was not caught",
            -8: "Floating point exception: often a division by zero",
            -4: "Illegal instruction: often a function that should return a value but reached its end without one",
            -5: "Stack overflow: recursion that never ends, or goes far too deep"}


def execute(sig: dict, language: str, code: str, cases: list[list], cpu: int | None = None) -> dict:
    """Runs the method on every case, in one process. {"phase": "compile" | "run", "outputs": [json text or None per case],
    "stdouts": [...], "failed_at": the case that crashed or ran out of time (else None), "timed_out", "error", "ms"}."""
    lang = sandbox.language_of(language)
    if lang not in LANGUAGES:
        raise JudgeError(f"LeetCode-style problems are solved in {', '.join(LANGUAGES.values())}")
    program, files, flags = _build(sig, lang, code)
    stdin = "".join(compact(c) + "\n" for c in cases)
    seconds = cpu or CPU[lang]
    done = sandbox.run_many(lang, program, [stdin], files=files, flags=flags, cpu=seconds, wall=seconds * 2 + 5,
                            max_input=MAX_JUDGE_INPUT, max_output=MAX_JUDGE_OUTPUT)[0]
    blank = {"outputs": [None] * len(cases), "stdouts": [""] * len(cases), "failed_at": None, "timed_out": False, "ms": done["ms"]}
    if done["phase"] == "compile":
        return {**blank, "phase": "compile", "error": _clean(done["stderr"])}
    outputs, stdouts = blank["outputs"], blank["stdouts"]
    started, crashed, syntax = None, None, False
    for chunk in done["stdout"].split("\n" + _MARK)[1:]:
        head, _, rest = chunk.partition("\n")
        tag, _, value = head.partition(" ")
        if tag == "S":
            started = int(value)
            stdouts[started] = rest.rstrip("\n")[:MAX_STDOUT]
        elif tag == "R":
            index, _, text = value.partition(" ")
            outputs[int(index)] = text
        elif tag == "E":
            crashed = int(value)
        elif tag == "C":
            syntax = True
    if syntax or (lang == "javascript" and started is None and done["exit"] != 0 and "SyntaxError" in done["stderr"]):
        return {**blank, "phase": "compile", "error": _clean(done["stderr"])}
    finished = all(o is not None for o in outputs)
    failed_at = crashed
    if failed_at is None and not finished:
        failed_at = next(i for i, o in enumerate(outputs) if o is None)
    error = _clean(done["stderr"])
    if failed_at is not None and not done["timed_out"] and not error:
        error = _SIGNALS.get(done["exit"], f"the program stopped with exit code {done['exit']}")
    return {"phase": "run", "outputs": outputs, "stdouts": stdouts, "failed_at": failed_at, "timed_out": bool(done["timed_out"]) and not finished,
            "error": error if failed_at is not None else "", "ms": done["ms"]}


_ASAN_WORDS = {"heap-buffer-overflow": "an index past the end of an array, vector or string", "stack-buffer-overflow": "an index past the end of a local array",
               "heap-use-after-free": "memory used after it was freed", "stack-overflow": "recursion too deep (or never ending)",
               "SEGV": "a null or invalid pointer", "global-buffer-overflow": "an index past the end of a global array"}


def _clean(text: str) -> str:
    """What a compiler or a sanitizer said, kept to the lines a person reads: no process ids, addresses or symbolizer noise."""
    text = re.sub(r"(?m)^.*xenio_judge\.cpp.*note:.*$\n?", "", text or "")
    if "Sanitizer" in text:
        keep = []
        for line in text.splitlines():
            line = re.sub(r"^==\d+==", "", line).strip()
            if line.startswith(("WARNING", "#", "Shadow", "0x", "=>", "=====", "HINT", "This frame", "Address 0x", "[", "allocated by", "freed by", "previously allocated")) or not line:
                continue
            if line.startswith("SUMMARY: AddressSanitizer"):
                continue
            if "AddressSanitizer:" in line:
                kind = next((k for k in _ASAN_WORDS if k in line), "")
                line = re.sub(r" on (unknown )?address 0x[0-9a-f]+.*$", "", line).replace("ERROR: ", "")
                if kind:
                    line += f"  ({_ASAN_WORDS[kind]})"
            line = re.sub(r" at 0x[0-9a-f]+ thread T\d+", "", line)
            keep.append(line)
        text = "\n".join(dict.fromkeys(keep))
    if "reached the end of a value-returning function" in text:  # the empty starter, or a path with no return
        text = ("Your function ended without returning anything: add a return (for example, return best;) at the end.\n\n" + text)
    return text.strip()[:4000]


def judge(sig: dict, language: str, code: str, checks: list[dict]) -> dict:
    """A submission: every test, in order, stopping at the first wrong one as LeetCode does. Same shape as sandbox.check."""
    cases = [json.loads(c["args"]) for c in checks]
    ran = execute(sig, language, code, cases)
    total = len(checks)
    if ran["phase"] == "compile":
        return {"passed": 0, "total": total, "results": [], "all_passed": False, "verdict": "compile", "compile_error": ran["error"], "ms": ran["ms"]}
    results, passed, first = [], 0, None
    for i, (check, args) in enumerate(zip(checks, cases)):
        base = {"name": check.get("name") or f"Test {i + 1}", "stdin": "", "expected": "", "got": "", "error": "", "stdout": "", "timed_out": False}
        if first is not None:
            results.append({**base, "passed": False, "skipped": True})
            continue
        got = ran["outputs"][i]
        if same(sig, check["expected"], got):
            passed += 1
            results.append({**base, "passed": True})
            continue
        first = i
        timed = ran["timed_out"] and ran["failed_at"] == i
        results.append({**base, "stdin": display(sig, args), "expected": shown(check["expected"]), "got": shown(got or ""), "stdout": ran["stdouts"][i],
                        "error": ran["error"] if ran["failed_at"] == i and not timed else "", "timed_out": timed, "passed": False})
    verdict = "accepted" if first is None else "time" if results[first]["timed_out"] else "error" if results[first]["error"] else "wrong"
    return {"passed": passed, "total": total, "results": results, "all_passed": first is None and total > 0, "verdict": verdict, "ms": ran["ms"],
            "time_limit": CPU[sandbox.language_of(language)]}
