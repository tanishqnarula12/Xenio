"""Step-through for C++ (2026-12-11: "cant i have this with c++ too!? ... make sure it can work with every problem").

C++ has no tracer like Python's sys.settrace, so the learner's code is instrumented instead, from clang's own syntax tree, never by a
model and never by guessing with regular expressions:

1. clang parses the code (in the same macOS sandbox as the judge) and dumps its syntax tree as JSON.
2. From that tree, before every statement a small recorder is inserted that writes the line about to run and every variable in scope
   (parameters, locals declared so far, the class's fields). Each function gets a guard that records the call (its arguments) and the
   return (its value): that is the recursion tree. Loop bodies record the loop's header line each time round, as Python's tracer does.
3. The instrumented code is built and run by the judge's own C++ harness (app/teacher/judge.py: -O2, AddressSanitizer, UBSan), on
   one testcase, and the recorder streams the steps back on stdout.

The steps have exactly the shape app/teacher/stepper.py gives for Python, so the page draws arrays, maps, sets, linked lists, trees
and the recursion tree the same way. Every value is one the program really had. Lines are the learner's own: the recorder is inserted
on the same lines, and each records the line number clang gave the statement.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from app.teacher import judge, sandbox
from app.teacher.stepper import StepError

MAX_STEPS = 400
MAX_CALLS = 200
MAX_ITEMS = 40
MAX_STR = 120
CPU = 8
_MARK = "\x1e"
_NS = "xenio_user"

# ---- the recorder, compiled in front of the learner's code ---------------------------------------------------------------------

_RUNTIME = r'''#include <unistd.h>
extern "C" void* __asan_region_is_poisoned(void* beg, size_t size);
namespace xenio_t {
static const long MAX_STEPS = %(steps)d, MAX_CALLS = %(calls)d;
static const size_t MAX_ITEMS = %(items)d, MAX_STR = %(str)d;
static long steps = 0, calls = 0;
struct Frame { long call; std::string fn; int line; std::string vars; };
static std::vector<Frame>& stack() { static std::vector<Frame> s; return s; }
static std::string retv;
static bool gone(const void* p, size_t n) { return !p || __asan_region_is_poisoned(const_cast<void*>(p), n) != nullptr; }
static void esc(std::string& o, const std::string& s) {
    o += '"'; size_t n = 0;
    for (unsigned char c : s) {
        if (++n > MAX_STR) { o += "..."; break; }
        if (c == '"') o += "\\\""; else if (c == '\\') o += "\\\\"; else if (c == '\n') o += "\\n"; else if (c == '\t') o += "\\t"; else if (c == '\r') o += "\\r";
        else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%%04x", c); o += b; } else o += (char)c;
    }
    o += '"';
}
static void put(const char* tag, const std::string& body) {
    std::cout.flush(); fflush(stdout);
    std::string m = "\n\x1e"; m += tag; m += ' '; m += body; m += '\n';
    const char* p = m.data(); size_t left = m.size();
    while (left) { ssize_t w = ::write(1, p, left); if (w <= 0) break; p += w; left -= (size_t)w; }
}
template <class T, class = void> struct is_iter : std::false_type {};
template <class T> struct is_iter<T, std::void_t<decltype(std::begin(std::declval<const T&>())), decltype(std::end(std::declval<const T&>()))>> : std::true_type {};
template <class T, class = void> struct is_map : std::false_type {};
template <class T> struct is_map<T, std::void_t<typename T::key_type, typename T::mapped_type>> : std::true_type {};
template <class T, class = void> struct is_set : std::false_type {};
template <class T> struct is_set<T, std::void_t<typename T::key_type>> : std::bool_constant<!is_map<T>::value> {};
template <class T, class = void> struct is_pair : std::false_type {};
template <class T> struct is_pair<T, std::void_t<typename T::first_type, typename T::second_type>> : std::true_type {};
template <class T, class = void> struct is_adaptor : std::false_type {};
template <class T> struct is_adaptor<T, std::void_t<typename T::container_type>> : std::true_type {};
template <class T> struct is_fn : std::false_type {};
template <class S> struct is_fn<std::function<S>> : std::true_type {};
template <class T> struct is_tuple : std::false_type {};
template <class... A> struct is_tuple<std::tuple<A...>> : std::true_type {};
template <class T> struct is_pq : std::false_type {};
template <class A, class B, class C> struct is_pq<std::priority_queue<A, B, C>> : std::true_type {};
template <class T> struct is_stack : std::false_type {};
template <class A, class B> struct is_stack<std::stack<A, B>> : std::true_type {};
template <class T> struct is_umap : std::false_type {};
template <class... A> struct is_umap<std::unordered_map<A...>> : std::true_type {};
template <class T> struct is_vec : std::false_type {};
template <class... A> struct is_vec<std::vector<A...>> : std::true_type {};
template <class T> struct is_deque : std::false_type {};
template <class... A> struct is_deque<std::deque<A...>> : std::true_type {};
template <class A> struct peek : A {
    static const typename A::container_type& items(const A& a) { return a.*(&peek::c); }
};
template <class A> struct peek_cmp : A {
    static auto cmp(const A& a) { return a.*(&peek_cmp::comp); }
};
template <class T> using bare = std::remove_cv_t<std::remove_reference_t<T>>;
template <class T> constexpr bool texty() { using U = bare<T>; return std::is_same_v<U, std::string> || std::is_same_v<U, std::string_view> || std::is_same_v<U, const char*> || std::is_same_v<U, char*>; }
template <class T> constexpr bool scalar() { using U = bare<T>; return std::is_arithmetic_v<U> || std::is_enum_v<U>; }

template <class T> void plain(std::string& o, const T& v, int d);

template <class T> void num(std::string& o, const T& v) {
    using U = bare<T>;
    if constexpr (std::is_same_v<U, bool>) o += v ? "true" : "false";
    else if constexpr (std::is_same_v<U, char>) esc(o, std::string(1, v));
    else if constexpr (std::is_enum_v<U>) o += std::to_string((long long)v);
    else if constexpr (std::is_floating_point_v<U>) {
        if (std::isfinite((double)v)) { char b[40]; snprintf(b, sizeof b, "%%.10g", (double)v); o += b; } else esc(o, std::isnan((double)v) ? "nan" : v > 0 ? "inf" : "-inf");
    } else if constexpr (std::is_unsigned_v<U>) {
        unsigned long long x = v; if (x > (1ULL << 53)) esc(o, std::to_string(x)); else o += std::to_string(x);
    } else {
        long long x = (long long)v; if (x > (1LL << 53) || x < -(1LL << 53)) esc(o, std::to_string(x)); else o += std::to_string(x);
    }
}
template <class P> void node_repr(std::string& o, P p) {
    if (!p) { o += "null"; return; }
    if (gone(p, sizeof *p)) { o += "{\"repr\":\"(freed)\"}"; return; }
    o += "{\"repr\":"; esc(o, "node(" + std::to_string(p->val) + ")"); o += '}';
}
template <class T, class = void> struct elem { using type = bare<decltype(*std::begin(std::declval<const T&>()))>; };
template <class T> struct elem<T, std::enable_if_t<is_vec<T>::value>> { using type = typename T::value_type; };  // vector<bool>: bool, not its proxy
template <class T> void seq(std::string& o, const T& v, int d, bool sort_it) {
    using E = typename elem<T>::type;
    o += '['; size_t n = 0;
    if constexpr (scalar<E>() || std::is_same_v<E, std::string>) {
        if (sort_it && (size_t)std::distance(std::begin(v), std::end(v)) <= 5000) {
            std::vector<E> all(std::begin(v), std::end(v)); std::sort(all.begin(), all.end());
            for (const auto& x : all) { if (n++ >= MAX_ITEMS) break; if (n > 1) o += ','; plain(o, x, d + 1); }
            o += ']'; return;
        }
    }
    for (const auto& x : v) { if (n++ >= MAX_ITEMS) break; if (n > 1) o += ','; const E& y = x; plain(o, y, d + 1); }
    o += ']';
}
template <class T> void entries(std::string& o, const T& v, int d) {
    using K = std::decay_t<typename T::key_type>;
    std::vector<const typename T::value_type*> all;
    for (const auto& kv : v) { all.push_back(&kv); if (all.size() > 5000) break; }
    if constexpr (scalar<K>() || std::is_same_v<K, std::string>) {
        if (is_umap<T>::value && all.size() <= 5000) std::sort(all.begin(), all.end(), [](auto a, auto b) { return a->first < b->first; });
    }
    o += '['; size_t n = 0;
    for (auto kv : all) { if (n++ >= MAX_ITEMS) break; if (n > 1) o += ','; o += '['; plain(o, kv->first, d + 1); o += ','; plain(o, kv->second, d + 1); o += ']'; }
    o += ']';
}
template <class A> auto drained(const A& a) {
    using C = typename A::container_type;
    if constexpr (is_pq<A>::value) {
        C all = peek<A>::items(a);
        if (all.size() <= 5000) { auto c = peek_cmp<A>::cmp(a); std::sort(all.begin(), all.end(), [&](const auto& x, const auto& y) { return c(y, x); }); }
        return all;
    } else return C(peek<A>::items(a));
}
template <class T> void plain(std::string& o, const T& v, int d) {
    using U = bare<T>;
    if constexpr (scalar<U>()) num(o, v);
    else if constexpr (texty<U>()) { if constexpr (std::is_pointer_v<U>) { if (!v) { o += "null"; return; } } esc(o, std::string(v)); }
    else if constexpr (std::is_pointer_v<U>) {
        using P = std::remove_cv_t<std::remove_pointer_t<U>>;
        if constexpr (std::is_same_v<P, ListNode> || std::is_same_v<P, TreeNode>) node_repr(o, v);
        else o += v ? "{\"repr\":\"pointer\"}" : "null";
    }
    else if (d >= 2) {  // deeper than two levels: its text, as Python shows repr()
        std::string t; plain(t, v, -1000);
        o += "{\"repr\":"; esc(o, t); o += '}';
    }
    else if constexpr (is_pair<U>::value) { o += '['; plain(o, v.first, d + 1); o += ','; plain(o, v.second, d + 1); o += ']'; }
    else if constexpr (is_tuple<U>::value) {
        o += '['; bool first = true;
        std::apply([&](const auto&... x) { ((o += first ? "" : ",", first = false, plain(o, x, d + 1)), ...); }, v);
        o += ']';
    }
    else if constexpr (is_adaptor<U>::value) { auto all = drained(v); seq(o, all, d, false); }
    else if constexpr (is_map<U>::value) entries(o, v, d);
    else if constexpr (is_iter<U>::value) seq(o, v, d, is_set<U>::value);
    else o += "{\"repr\":\"{...}\"}";
}
template <class N> void linked(std::string& o, N* h) {
    std::vector<const void*> seen; bool cycle = false; size_t n = 0;
    o += "{\"kind\":\"linked\",\"value\":[";
    for (N* p = h; p && n < MAX_ITEMS; p = p->next) {
        if (gone(p, sizeof *p)) break;
        if (std::find(seen.begin(), seen.end(), (const void*)p) != seen.end()) { cycle = true; break; }
        seen.push_back(p); if (n++) o += ','; num(o, p->val);
    }
    o += "],\"cycle\":"; o += cycle ? "true" : "false"; o += '}';
}
template <class N> void tree(std::string& o, N* r) {
    std::vector<N*> q{r}; std::vector<std::string> out; size_t i = 0;
    while (i < q.size() && i < 63) {
        N* t = q[i++];
        if (!t || gone(t, sizeof *t)) { out.push_back("null"); continue; }
        std::string s; num(s, t->val); out.push_back(s); q.push_back(t->left); q.push_back(t->right);
    }
    while (!out.empty() && out.back() == "null") out.pop_back();
    o += "{\"kind\":\"tree\",\"value\":[";
    for (size_t k = 0; k < out.size(); k++) { if (k) o += ','; o += out[k]; }
    o += "]}";
}
template <class T> std::string type_name() {
    using U = bare<T>;
    if constexpr (is_vec<U>::value) return "vector"; else if constexpr (is_deque<U>::value) return "deque";
    else if constexpr (is_stack<U>::value) return "stack"; else if constexpr (is_pq<U>::value) return "priority_queue";
    else if constexpr (is_adaptor<U>::value) return "queue"; else if constexpr (is_umap<U>::value) return "unordered_map";
    else if constexpr (is_map<U>::value) return "map"; else if constexpr (is_pair<U>::value) return "pair";
    else if constexpr (std::is_array_v<std::remove_reference_t<T>>) return "array"; else return "list";
}
template <class T> size_t count(const T& v) {
    if constexpr (is_adaptor<T>::value) return v.size(); else return (size_t)std::distance(std::begin(v), std::end(v));
}
template <class T> void shown(std::string& o, const T& v) {
    using U = bare<T>;
    if constexpr (std::is_same_v<U, bool>) { o += "{\"kind\":\"bool\",\"value\":"; o += v ? "true" : "false"; o += '}'; }
    else if constexpr (std::is_same_v<U, char>) { o += "{\"kind\":\"str\",\"value\":"; esc(o, std::string(1, v)); o += ",\"length\":1}"; }
    else if constexpr (scalar<U>()) { o += "{\"kind\":\"num\",\"value\":"; num(o, v); o += '}'; }
    else if constexpr (texty<U>()) {
        if constexpr (std::is_pointer_v<U>) { if (!v) { o += "{\"kind\":\"none\",\"value\":null}"; return; } }
        std::string s(v); o += "{\"kind\":\"str\",\"value\":"; esc(o, s); o += ",\"length\":" + std::to_string(s.size()) + "}";
    }
    else if constexpr (std::is_pointer_v<U>) {
        using P = std::remove_cv_t<std::remove_pointer_t<U>>;
        if (!v) { o += "{\"kind\":\"none\",\"value\":null}"; return; }
        if constexpr (std::is_same_v<P, ListNode>) linked(o, v);
        else if constexpr (std::is_same_v<P, TreeNode>) tree(o, v);
        else o += "{\"kind\":\"other\",\"value\":\"pointer\"}";
    }
    else if constexpr (is_pair<U>::value || is_tuple<U>::value) {
        o += "{\"kind\":\"list\",\"value\":"; plain(o, v, 0); o += ",\"length\":" + std::to_string(is_pair<U>::value ? 2 : std::tuple_size_v<U>) + ",\"type\":\"pair\"}";
    }
    else if constexpr (is_map<U>::value) {
        o += "{\"kind\":\"dict\",\"value\":"; plain(o, v, 0); o += ",\"length\":" + std::to_string(v.size()) + ",\"type\":\"" + type_name<T>() + "\"}";
    }
    else if constexpr (is_set<U>::value) {
        o += "{\"kind\":\"set\",\"value\":"; plain(o, v, 0); o += ",\"length\":" + std::to_string(v.size()) + "}";
    }
    else if constexpr (is_adaptor<U>::value || is_iter<U>::value) {
        o += "{\"kind\":\"list\",\"value\":"; plain(o, v, 0); o += ",\"length\":" + std::to_string(count(v)) + ",\"type\":\"" + type_name<T>() + "\"}";
    }
    else o += "{\"kind\":\"other\",\"value\":\"{...}\"}";
}
struct Vars {
    std::string o = "{"; bool any = false;
    template <class T> void add(const char* name, const T& v) {
        using U = std::remove_cv_t<std::remove_reference_t<T>>;
        if constexpr (is_fn<U>::value) return;
        else if constexpr (std::is_class_v<U> && !std::is_copy_assignable_v<U> && !std::is_move_assignable_v<U>) return;  // a lambda
        else {
            if (any) o += ','; any = true;
            esc(o, name); o += ':';
            if (gone(&v, sizeof(U))) { o += "{\"kind\":\"other\",\"value\":\"(freed)\"}"; return; }
            if constexpr (std::is_same_v<U, bool>) { unsigned char b; memcpy(&b, &v, 1); shown(o, b != 0); }  // never a UBSan load of a bad bool
            else if constexpr (std::is_enum_v<U>) { std::underlying_type_t<U> x; memcpy(&x, &v, sizeof x); shown(o, x); }
            else shown(o, v);
        }
    }
    std::string done() const { return o + "}"; }
};
static void cut() { put("Z", "{}"); _exit(0); }
static void step(const char* event, const std::string* ret = nullptr) {
    if (steps >= MAX_STEPS) cut();
    auto& s = stack();
    std::string o = "{\"line\":" + std::to_string(s.back().line) + ",\"event\":\"" + event + "\",\"call\":" + (s.back().call < MAX_CALLS ? std::to_string(s.back().call) : "null") + ",\"stack\":[";
    size_t n = s.size();
    for (size_t i = 0; i < n; i++) {
        if (i) o += ',';
        o += "{\"call\":" + std::to_string(s[i].call) + ",\"fn\":"; esc(o, s[i].fn);
        o += ",\"line\":" + std::to_string(s[i].line) + ",\"vars\":" + (i + 4 >= n ? s[i].vars : std::string("null")) + "}";
    }
    o += "]";
    if (ret) { o += ",\"ret\":"; o += *ret; }
    o += "}";
    put("T", o);
    steps++;
}
static void line(int ln, const Vars& v) {
    auto& s = stack();
    if (s.empty()) return;
    s.back().line = ln; s.back().vars = v.done();
    step("line");
}
struct Guard {
    Guard(const char* fn, int ln, const Vars& args) {
        auto& s = stack(); long id = calls++;
        std::string a = args.done();
        if (id < MAX_CALLS) {
            std::string o = "{\"id\":" + std::to_string(id) + ",\"parent\":" + (s.empty() || s.back().call >= MAX_CALLS ? std::string("null") : std::to_string(s.back().call)) + ",\"fn\":";
            esc(o, fn); o += ",\"args\":" + a + ",\"start\":" + std::to_string(steps) + "}";
            put("C", o);
        }
        s.push_back({id, fn, ln, a});
        retv.clear();
        step("call");
    }
    ~Guard() {
        auto& s = stack();
        std::string r = retv.empty() ? std::string("{\"kind\":\"none\",\"value\":null}") : retv;
        retv.clear();
        if (s.back().call < MAX_CALLS) put("D", "{\"id\":" + std::to_string(s.back().call) + ",\"ret\":" + r + ",\"done\":" + std::to_string(steps) + "}");
        step("return", &r);
        s.pop_back();
    }
};
template <class T> T&& fwd(T&& v) { std::string o; shown(o, v); retv = o; return std::forward<T>(v); }
template <class R> R ret(R v) { std::string o; shown(o, v); retv = o; return static_cast<R&&>(v); }
}
'''

RUNTIME = _RUNTIME % {"steps": MAX_STEPS, "calls": MAX_CALLS, "items": MAX_ITEMS, "str": MAX_STR}


# ---- reading clang's syntax tree ---------------------------------------------------------------------------------------------

def _syntax_tree(code: str) -> tuple[dict | None, str, int]:
    """clang's JSON syntax tree of the learner's code (wrapped in a namespace so only their code is dumped), from inside the sandbox."""
    clang = sandbox.clang_cpp()
    if clang is None:
        raise StepError("stepping through C++ needs clang on this computer (for example: sudo apt install clang). Run and Submit work without it.")
    head = judge._CPP_PRELUDE + f"namespace {_NS} {{\n" + '#line 1 "solution.cpp"\n'
    source = head + code + "\n}\n"
    with tempfile.TemporaryDirectory(prefix="xenio-ast-") as raw:
        work = os.path.realpath(raw)
        (Path(work) / "main.cpp").write_text(source, encoding="utf-8")
        (Path(work) / "bits").mkdir()
        (Path(work) / "bits" / "stdc++.h").write_text(sandbox.STDCXX, encoding="utf-8")
        argv = [clang, *sandbox._sdk(), "-std=c++17", "-I.", "-fsyntax-only", "-w", "-Xclang", "-ast-dump=json", "-Xclang", f"-ast-dump-filter={_NS}", "main.cpp"]
        done = sandbox._sandboxed(argv, work, "", sandbox.COMPILE_SECONDS)
    if done["timed_out"]:
        raise StepError("clang took too long to read the code")
    if done["exit"] != 0:
        return None, done["stderr"], 0
    text = done["stdout"]
    start = text.find("{")
    if start < 0:
        raise StepError("there is no code to step through")
    try:
        tree = json.loads(text[start:])
    except ValueError:
        raise StepError("XENIO could not read clang's view of this code") from None
    return tree, "", len(head.encode("utf-8"))


_CONTROL = {"IfStmt", "ForStmt", "WhileStmt", "CXXForRangeStmt", "DoStmt", "SwitchStmt"}
_LOOPS = {"ForStmt", "WhileStmt", "CXXForRangeStmt"}
_LABELS = {"CaseStmt", "DefaultStmt", "LabelStmt", "AttributedStmt"}
_WRAPPERS = {"ExprWithCleanups", "CXXConstructExpr", "MaterializeTemporaryExpr", "ImplicitCastExpr", "CXXBindTemporaryExpr", "CXXFunctionalCastExpr"}
_SKIP_FN = re.compile(r"^(main|xenio_\w*|operator\W.*|operator)$")


class _Instrumenter:
    def __init__(self, code: str, base: int):
        self.src = code.encode("utf-8")
        self.base = base
        self.edits: dict[tuple[int, int, str, int], None] = {}  # one per (place, text, statement): the same code seen twice is inserted once
        self.fields: dict[str, list[str]] = {}

    # locations
    def at(self, loc: dict | None) -> tuple[int | None, bool]:
        """(offset in the learner's code, inside a macro?)"""
        if not loc:
            return None, False
        macro = "expansionLoc" in loc or "spellingLoc" in loc
        if "expansionLoc" in loc:
            loc = loc["expansionLoc"]
        off = loc.get("offset")
        if off is None:
            return None, macro
        off -= self.base
        if not 0 <= off <= len(self.src):
            return None, macro
        return off, macro

    def begin(self, node: dict) -> tuple[int | None, bool]:
        return self.at((node.get("range") or {}).get("begin"))

    def end_after(self, node: dict, semicolon: bool = True) -> int | None:
        """Just past the node's last token (and its ';' when one follows): where a closing brace goes."""
        end = (node.get("range") or {}).get("end") or {}
        if "expansionLoc" in end or "spellingLoc" in end:
            return None
        off, _ = self.at(end)
        if off is None or end.get("tokLen") is None:
            return None
        pos = off + int(end["tokLen"])
        if semicolon:
            i = self._skip_space(pos)
            if i < len(self.src) and self.src[i:i + 1] == b";":
                return i + 1
        return pos

    def _skip_space(self, i: int) -> int:
        while i < len(self.src):
            if self.src[i:i + 1].isspace():
                i += 1
            elif self.src[i:i + 2] == b"//":
                while i < len(self.src) and self.src[i:i + 1] != b"\n":
                    i += 1
            elif self.src[i:i + 2] == b"/*":
                j = self.src.find(b"*/", i + 2)
                i = len(self.src) if j < 0 else j + 2
            else:
                break
        return i

    def line_of(self, off: int) -> int:
        return self.src.count(b"\n", 0, off) + 1

    def insert(self, off: int, order: int, text: str, owner: int = -1) -> None:
        self.edits[(off, order, text, owner)] = None

    def apply(self) -> str:
        out, last = [], 0
        for off, _order, text, _owner in sorted(self.edits, key=lambda e: (e[0], e[1])):
            out.append(self.src[last:off])
            out.append(text.encode("utf-8"))
            last = off
        out.append(self.src[last:])
        return b"".join(out).decode("utf-8", "replace")

    # the recorder's code
    @staticmethod
    def vars_code(names: list[tuple[str, str]], var: str) -> str:
        return "".join(f'{var}.add("{shown}", {expr}); ' for shown, expr in names)

    def record(self, line: int, scope: list[tuple[str, str]]) -> str:
        return "{ xenio_t::Vars xv_; " + self.vars_code(_dedupe(scope), "xv_") + f"xenio_t::line({line}, xv_); }} "

    # declarations
    @staticmethod
    def declared(node: dict) -> list[tuple[str, str]]:
        """The names a DeclStmt (or a condition's variable) brings into scope, as (shown name, expression)."""
        out = []
        decls = node.get("inner", []) if node.get("kind") == "DeclStmt" else [node]
        for d in decls:
            kind = d.get("kind")
            if kind == "VarDecl":
                name, qual = d.get("name") or "", (d.get("type") or {}).get("qualType", "")
                if not name or name.startswith("__") or d.get("isImplicit") or "(lambda at" in qual:
                    continue
                if "init" not in d and ("*" in qual):  # an uninitialised pointer: following it would crash the recorder, not the code
                    continue
                out.append((name, name))
            elif kind == "DecompositionDecl":
                out += [(b["name"], b["name"]) for b in d.get("inner", []) if b.get("kind") == "BindingDecl" and b.get("name")]
        return out

    # walking
    def run(self, tree: dict) -> None:
        self.decls(tree, None)

    def decls(self, node: dict, record: str | None) -> None:
        kind = node.get("kind")
        if kind in ("NamespaceDecl", "LinkageSpecDecl", "TranslationUnitDecl"):
            for child in node.get("inner", []):
                self.decls(child, None)
        elif kind == "CXXRecordDecl" and not node.get("isImplicit"):
            fields = [f["name"] for f in node.get("inner", []) if f.get("kind") == "FieldDecl" and f.get("name") and not f.get("isImplicit")]
            fields += [v["name"] for v in node.get("inner", []) if v.get("kind") == "VarDecl" and v.get("name")]  # static members
            for child in node.get("inner", []):
                if child.get("kind") in ("CXXMethodDecl", "FunctionTemplateDecl", "CXXRecordDecl", "ClassTemplateDecl"):
                    self.decls(child, ",".join(fields) if child.get("kind") != "CXXRecordDecl" else None)
        elif kind == "ClassTemplateDecl":
            pattern = next((c for c in node.get("inner", []) if c.get("kind") == "CXXRecordDecl"), None)
            if pattern:
                self.decls(pattern, None)
        elif kind == "FunctionTemplateDecl":
            pattern = next((c for c in node.get("inner", []) if c.get("kind") in ("FunctionDecl", "CXXMethodDecl")), None)
            if pattern:
                self.decls(pattern, record)
        elif kind in ("FunctionDecl", "CXXMethodDecl"):
            self.function(node, record)

    def function(self, node: dict, record: str | None) -> None:
        name = node.get("name") or ""
        if node.get("isImplicit") or node.get("constexpr") or node.get("consteval") or _SKIP_FN.match(name):
            return
        body = next((c for c in reversed(node.get("inner", [])) if c.get("kind") == "CompoundStmt"), None)
        if body is None:
            return
        params = [(p["name"], p["name"]) for p in node.get("inner", []) if p.get("kind") == "ParmVarDecl" and p.get("name")]
        fields = []
        if record and node.get("kind") == "CXXMethodDecl" and node.get("storageClass") != "static":
            fields = [(f, f"this->{f}") for f in record.split(",") if f]
        loc, _ = self.at(node.get("loc"))
        self.body(body, name, self.line_of(loc) if loc is not None else 1, params, fields)

    def body(self, body: dict, name: str, line: int, params: list, fields: list) -> None:
        start, macro = self.begin(body)
        if start is None or macro:
            return
        guard = ("xenio_t::Vars xa_; " + self.vars_code(params, "xa_") +
                 f'xenio_t::Guard xenio_g_("{name}", {line}, xa_); ')
        self.insert(start + 1, 0, guard)
        self.compound(body, fields + params)

    def compound(self, node: dict, scope: list) -> None:
        own, mine_macro = self.begin(node)
        scope = list(scope)
        for child in node.get("inner", []):
            target = child
            while target.get("kind") in _LABELS and target.get("inner"):
                target = target["inner"][-1]
            off, macro = self.begin(target)
            if off is not None and (not macro or (own is not None and not mine_macro)) and target.get("kind") not in ("NullStmt",):
                self.insert(off, 2, self.record(self.line_of(off), scope))
            self.statement(child, scope)
            if child.get("kind") == "DeclStmt":
                scope += self.declared(child)

    def statement(self, node: dict, scope: list) -> None:
        kind = node.get("kind")
        if not kind:
            return
        if kind == "CompoundStmt":
            self.compound(node, scope)
            return
        if kind == "ReturnStmt":
            self.returned(node)
        if kind == "DeclStmt":
            for d in node.get("inner", []):
                lam = _lambda_in(d) if d.get("kind") == "VarDecl" else None
                if lam is not None:
                    self.lambda_(lam, d.get("name") or "lambda", scope)
                else:
                    for c in d.get("inner", []):
                        self.statement(c, scope)
            return
        if kind == "LambdaExpr":  # an unnamed lambda (a comparator passed to sort...): left as it is, or the steps fill with its calls
            return
        if kind in _CONTROL:
            self.control(node, scope)
            return
        for child in node.get("inner", []):
            if isinstance(child, dict):
                self.statement(child, scope)

    def control(self, node: dict, scope: list) -> None:
        kind = node["kind"]
        inner = node.get("inner", [])
        inner_scope = list(scope)
        for child in inner:
            if child.get("kind") in ("DeclStmt", "VarDecl"):
                inner_scope += self.declared(child)
        head, _ = self.begin(node)
        head_line = self.line_of(head) if head is not None else None
        if kind == "IfStmt":
            n = int(bool(node.get("hasInit"))) + int(bool(node.get("hasVar")))
            bodies = inner[n + 1:n + 3]
        elif kind == "DoStmt":
            bodies = inner[:1]
        else:
            bodies = inner[-1:]
        for child in inner:
            if not isinstance(child, dict) or not child.get("kind"):
                continue
            if any(child is b for b in bodies):
                self.branch(child, inner_scope, head_line, kind in _LOOPS)
            else:
                self.statement(child, inner_scope)

    def branch(self, node: dict, scope: list, head_line: int | None, loop: bool) -> None:
        """A body of an if, loop or switch. A loop's body records its header line each time round; a body without braces gets them."""
        kind = node.get("kind")
        loop_line = head_line if loop else None
        start, macro = self.begin(node)
        if kind == "CompoundStmt":
            if loop_line is not None and start is not None and not macro:
                self.insert(start + 1, 1, self.record(loop_line, scope))
            self.compound(node, scope)
            return
        if kind == "NullStmt" or start is None or macro:
            self.statement(node, scope)
            return
        end = self.end_after(node)
        if end is None:
            self.statement(node, scope)
            return
        line = self.line_of(start)
        opening = "{ " + (self.record(loop_line, scope) if loop_line is not None else "")
        if line != head_line:  # `if (x) continue;` on one line is one step, as in Python
            opening += self.record(line, scope)
        self.insert(start, 2, opening)
        self.insert(end, -1, " }", start)  # nested bodies without braces close at the same place: each keeps its own brace
        self.statement(node, scope)

    def returned(self, node: dict) -> None:
        inner = [c for c in node.get("inner", []) if c.get("kind")]
        if not inner:
            return
        expr = inner[0]
        qual = (expr.get("type") or {}).get("qualType", "")
        start, macro = self.begin(expr)
        end = self.end_after(expr, semicolon=False)
        if start is None or macro or end is None or qual == "void":
            return
        core = expr
        while core.get("kind") in _WRAPPERS and core.get("inner"):
            core = core["inner"][0]
        braced = core.get("kind") == "InitListExpr" or self.src[start:start + 1] == b"{"
        if braced:
            if not qual or "dependent" in qual or "lambda" in qual or "anonymous" in qual:
                return
            self.insert(start, 3, f"xenio_t::ret<{qual}>(")
        else:
            self.insert(start, 3, "xenio_t::fwd((")
        self.insert(end, -2, ")" if braced else "))")

    def lambda_(self, lam: dict, name: str, scope: list) -> None:
        start, macro = self.begin(lam)
        body = next((c for c in reversed(lam.get("inner", [])) if c.get("kind") == "CompoundStmt"), None)
        if start is None or macro or body is None:
            return
        record = next((c for c in lam.get("inner", []) if c.get("kind") == "CXXRecordDecl"), {})
        call = None
        for c in record.get("inner", []):
            if c.get("kind") == "CXXMethodDecl" and c.get("name") == "operator()":
                call = c
            elif c.get("kind") == "FunctionTemplateDecl":
                call = next((m for m in c.get("inner", []) if m.get("kind") == "CXXMethodDecl"), call)
        params = [(p["name"], p["name"]) for p in (call or {}).get("inner", []) if p.get("kind") == "ParmVarDecl" and p.get("name")]
        # what the lambda can see of the code around it: everything with a default capture, else only what it names
        close = self.src.find(b"]", start)
        intro = self.src[start + 1:close].decode("utf-8", "replace") if close > start else ""
        parts = [p.strip() for p in intro.split(",") if p.strip()]
        outer: list = []
        if parts and parts[0] in ("&", "="):
            outer = [s for s in scope if not s[1].startswith("this->")]
        else:
            named = {re.sub(r"^[&*]?\s*", "", p).split("=")[0].strip() for p in parts}
            outer = [s for s in scope if s[0] in named and not s[1].startswith("this->")]
        self.body(body, name, self.line_of(start), params, outer)


def _lambda_in(var: dict) -> dict | None:
    """The lambda a variable is initialised with (auto dfs = [&](...) {...}, or a std::function made from one), if it is one."""
    node = var
    for _ in range(8):
        kids = [c for c in node.get("inner", []) if c.get("kind")]
        if not kids:
            return None
        node = kids[0]
        if node.get("kind") == "LambdaExpr":
            return node
        if node.get("kind") not in _WRAPPERS:
            return None
    return None


def _dedupe(scope: list) -> list:
    """Inner names hide outer ones, as in C++: the last declared wins, shown once."""
    seen: dict[str, tuple[str, str]] = {}
    for shown, expr in scope:
        seen.pop(shown, None)
        seen[shown] = (shown, expr)
    return list(seen.values())


def instrument(code: str) -> str:
    tree, error, base = _syntax_tree(code)
    if tree is None:
        raise _CompileError(error)
    work = _Instrumenter(code, base)
    work.run(tree)
    return work.apply()


class _CompileError(Exception):
    pass


# ---- running it --------------------------------------------------------------------------------------------------------------

def _value(value, kind: str) -> dict | None:
    """The judge's JSON answer drawn as a step-through value (the same shapes app/teacher/stepper.py gives)."""
    base, dims = judge._split(kind)
    if value is None:
        return {"kind": "none", "value": None}
    if dims:
        return {"kind": "list", "value": _clip(value), "length": len(value), "type": "vector"}
    if base == "ListNode":
        return {"kind": "linked", "value": value[:MAX_ITEMS], "cycle": False}
    if base == "TreeNode":
        return {"kind": "tree", "value": value[:63]}
    if base == "bool":
        return {"kind": "bool", "value": bool(value)}
    if base in ("string", "char"):
        return {"kind": "str", "value": str(value)[:MAX_STR], "length": len(str(value))}
    return {"kind": "num", "value": value}


def _clip(value, depth: int = 0):
    if isinstance(value, list):
        if depth >= 2:
            return {"repr": json.dumps(value)[:MAX_STR]}
        return [_clip(v, depth + 1) for v in value[:MAX_ITEMS]]
    return value


def trace(sig: dict, code: str, args: list) -> dict:
    """{"steps", "calls", "cut", "stdout", "result", "error"}: the same as app/teacher/stepper.trace gives for Python."""
    if not str(code or "").strip():
        raise StepError("there is no code to step through")
    try:
        marked = instrument(str(code))
    except _CompileError as exc:
        return {"steps": [], "calls": [], "cut": False, "stdout": "", "result": None, "error": judge._clean(str(exc).replace("main.cpp", "solution.cpp"))}
    program = RUNTIME + '#line 1 "solution.cpp"\n' + marked
    built, files, flags = judge._build(sig, "cpp", program)
    stdin = judge.compact(args) + "\n"
    done = sandbox.run_many("cpp", built, [stdin], files=files, flags=flags, cpu=CPU, wall=CPU * 2 + 5,
                            max_input=judge.MAX_JUDGE_INPUT, max_output=judge.MAX_JUDGE_OUTPUT)[0]
    if done["phase"] == "compile":
        said = judge._clean(done["stderr"])
        if "xenio_t" in said or "xv_" in said or "xa_" in said:
            raise StepError("XENIO could not trace this code (its recorder did not fit it): Run and Submit still work. " + said[:400])
        return {"steps": [], "calls": [], "cut": False, "stdout": "", "result": None, "error": said}
    steps, calls, printed = [], {}, []
    result, cut, crashed = None, False, False
    kind = sig["returns"] if sig["returns"] != "void" else next(p["type"] for p in sig["params"] if p["name"] == sig.get("inplace"))
    for chunk in (done.get("stdout") or "").split("\n" + _MARK)[1:]:
        head, _, rest = chunk.partition("\n")
        tag, _, body = head.partition(" ")
        try:
            if tag == "T":
                step = json.loads(body)
                step["out"] = len("".join(printed))
                steps.append(step)
            elif tag == "C":
                call = json.loads(body)
                calls[call["id"]] = call
            elif tag == "D":
                ended = json.loads(body)
                if ended["id"] in calls:
                    calls[ended["id"]].update(ret=ended["ret"], done=ended["done"])
            elif tag == "R":
                _, _, text = body.partition(" ")
                result = _value(json.loads(text), kind)
            elif tag == "Z":
                cut = True
            elif tag == "E":
                crashed = True
        except (ValueError, KeyError):
            continue
        if rest:
            printed.append(rest)
    stdout = "".join(printed)
    error = ""
    if not cut and result is None:
        error = judge._clean(done.get("stderr") or "")
        if done.get("timed_out"):
            error = "it ran out of time: a loop that never ends?"
        elif not error:
            error = judge._SIGNALS.get(done.get("exit"), f"the program stopped with exit code {done.get('exit')}") if not crashed else "an exception was thrown and not caught"
        if not steps:
            return {"steps": [], "calls": [], "cut": False, "stdout": stdout[:4000], "result": None, "error": error}
        last = steps[-1]
        steps.append({"line": last["line"], "event": "error", "call": None, "stack": last["stack"], "out": len(stdout), "error": error})
    return {"steps": steps, "calls": [calls[k] for k in sorted(calls)], "cut": cut, "stdout": stdout[:4000], "result": result if not cut else None, "error": error}
