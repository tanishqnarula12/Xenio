"""What works in your letters. XENIO writes them in a few different ways on purpose, sees which ones companies answer, and writes more of those.

Only counting, no model, so nothing here is a guess dressed up as a finding: a way is called better only when the numbers make it at least 90 % sure (95 % where there are more than two to
choose from), and a letter counts only when the company had six days to answer. Until then it says that it is too early."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from math import exp, lgamma

from app.mail import say

SETTLED = 6 * 86400  # a letter is judged when they had so long to answer
AT_LEAST = 15  # letters on each side
ANSWERS = 4  # and so many answers on both sides together
SURE, SURER = 0.9, 0.95
NEVER_ALL = 0.8  # the better way gets at most so much: the other one is still tried, for things change
PRIOR = (1, 9)  # before anything is known: one letter in ten is answered
SHORT = 90  # words: the short ones come out at 70 to 84, the others at 100 to 126 (measured 2026-12-24)
YOURSELF = "You wrote to them yourself."

# the ways a first letter is written (reader.first_letter); the second one is how it was always done
WAYS = {"length": ("short", "full"), "opening": ("them", "you"), "subject": ("fact", "plain")}
_SAID = {("length", "short"): "Short letters", ("length", "full"): "Longer letters", ("opening", "them"): "Letters that begin with the company", ("opening", "you"): "Letters that begin with who you are",
         ("subject", "fact"): "Subjects with a fact about you", ("subject", "plain"): "Plain subjects that name the role", ("time", "morning"): "Letters sent before noon", ("time", "afternoon"): "Letters sent after noon"}
_WHO = {"hr": "People in HR and hiring", "boss": "Founders and heads", "team": "People in the team itself", "general": "General addresses"}
_KINDS_OF_WORK = (("full-stack", r"full[- ]?stack|\bmern\b|\bmean\b"), ("AI and machine learning", r"\bai\b|\bml\b|machine learning|deep learning|\bllm\b|gen ?ai|computer vision|\bnlp\b"), ("data", r"\bdata\b|analytics|analyst"),
                  ("backend", r"back[- ]?end|\bapi\b|\bjava\b|python|golang|node"), ("frontend", r"front[- ]?end|react|\bui\b|web dev"), ("mobile", r"android|\bios\b|mobile|flutter"), ("DevOps and cloud", r"dev ?ops|cloud|\bsre\b|platform"),
                  ("testing", r"\bqa\b|test|sdet"), ("design", r"design|\bux\b"), ("product", r"product"), ("marketing", r"marketing|growth|content|seo"), ("software", r"software|\bsde\b|\bswe\b|developer|engineer|programmer"))


def work(role: str) -> str:
    """"Backend Developer Intern (Python)" and "Back-end internship" are the same kind of work."""
    return next((name for name, words in _KINDS_OF_WORK if re.search(words, role, re.IGNORECASE)), "")


def who(p: dict) -> str:
    title, box = p.get("title") or "", (p.get("address") or "").partition("@")[0]
    if re.search(r"\b(founder|co-?founder|ceo|cto|coo|chief|owner|director|vp|vice president|president|head)\b", title, re.IGNORECASE) and not re.search(r"\b(hr|people|talent|recruit\w*|hiring)\b", title, re.IGNORECASE):
        return "boss"
    if re.search(r"\b(hr|human resources?|people|talent|recruit\w*|hiring|staffing)\b", title, re.IGNORECASE) or re.search(r"^(hr|careers?|jobs?|hiring|talent|recruit\w*|people|internships?)\b", box, re.IGNORECASE):
        return "hr"
    if title:
        return "team"
    return "general" if re.search(r"^(info|hello|hi|contact|support|team|office|admin|mail|hey)\b", box, re.IGNORECASE) else ""


def way(text: str) -> dict[str, str]:
    """"length=short opening=them" as it is kept with each letter."""
    pairs = dict(x.split("=", 1) for x in str(text or "").split() if "=" in x)
    return {k: pairs[k] if pairs.get(k) in options else options[1] for k, options in WAYS.items()}


def words(body: str) -> int:
    return sum(len(line.split()) for line in body.splitlines() if "http" not in line and "www." not in line)


def better(good: int, of: int, other: int, other_of: int) -> float:
    """How sure it is that the first is answered more often than the second, 0 to 1, after ``good`` answers to ``of`` letters against ``other`` to ``other_of``."""
    a, b, c, d = good + PRIOR[0], of - good + PRIOR[1], other + PRIOR[0], other_of - other + PRIOR[1]
    beta = lambda x, y: lgamma(x) + lgamma(y) - lgamma(x + y)  # noqa: E731
    return min(1.0, sum(exp(beta(c + i, b + d) - beta(1 + i, b) - beta(c, d)) / (b + i) for i in range(a)))


def judged(rows: Iterable[dict], now: float) -> list[dict]:
    """The first letters that can be counted. ``rows``: prospects with "went" (when the first letter went), "wrote" (its words) and "hour"."""
    return [{**p, "good": p["state"] == "answered" and p["stance"] != "no", "work": work(p["role"] or ""), "who": who(p), "time": "morning" if p["hour"] < 12 else "afternoon", **way(p["way"]),
             "length": "short" if words(p["wrote"]) <= SHORT else "full"} for p in rows if p["state"] != "bounced" and p["answer"] != YOURSELF and p["went"] <= now - SETTLED]


def count(letters: list[dict], what: str) -> dict[str, tuple[int, int]]:
    """{"short": (answered, letters)}. Letters in your own words say nothing about how XENIO's begin."""
    out: dict[str, tuple[int, int]] = {}
    for x in letters:
        if x[what] and not (x["own"] and what in ("opening", "subject")):
            good, of = out.get(x[what], (0, 0))
            out[x[what]] = (good + x["good"], of + 1)
    return out


def findings(letters: list[dict]) -> list[dict]:
    """What is clearly better, the surest first."""
    out = []
    for what in ("work", "who", *WAYS, "time"):
        counted = count(letters, what)
        good, of = sum(g for g, _ in counted.values()), sum(n for _, n in counted.values())
        best = max(((better(g, n, good - g, of - n), name, g, n) for name, (g, n) in counted.items() if n >= AT_LEAST and of - n >= AT_LEAST), default=None)
        if best and good >= ANSWERS and best[0] >= (SURE if len(counted) == 2 else SURER):
            sure, name, g, n = best
            out.append({"what": what, "best": name, "good": g, "of": n, "rest_good": good - g, "rest_of": of - n, "sure": round(sure, 3), "text": _told(what, name, g, n, good - g, of - n)})
    return sorted(out, key=lambda x: -x["sure"])


def _told(what: str, name: str, good: int, of: int, rest: int, rest_of: int) -> str:
    whom = f"Companies answer most for {name} roles" if what == "work" else f"{_WHO[name]} answer most" if what == "who" else f"{_SAID[(what, name)]} are answered most"
    does = "I write to those first" if what in ("work", "who") else "good to know for the hours of your campaign" if what == "time" else "most of my letters are like that now"
    return f"{whom}: {good} of {of}, against {rest} of {rest_of} for the others, so {does}." if what != "time" else f"{whom}: {good} of {of}, against {rest} of {rest_of}."


def choose(letters: list[dict], dice: Callable[[], float]) -> str:
    """How the next letter is written: what is answered more often gets more of the letters, and the other one never stops being tried."""
    out = []
    for what, (one, two) in WAYS.items():
        counted = count(letters, what)
        share = better(*counted.get(one, (0, 0)), *counted.get(two, (0, 0)))
        out.append(f"{what}={one if dice() < min(NEVER_ALL, max(1 - NEVER_ALL, share)) else two}")
    return " ".join(out)


def first_ones(found: list[dict]) -> Callable[[dict], int]:
    """A sort key: who is most likely to answer is written to first. The order of your list decides among equals."""
    best = {x["what"]: x["best"] for x in found if x["what"] in ("work", "who")}
    return lambda p: -((best.get("work") == work(p["role"] or "")) + (best.get("who") == who(p))) if best else 0


def summary(letters: list[dict], found: list[dict]) -> str:
    """What works, in plain sentences."""
    if found:
        return " ".join(x["text"] for x in found[:3])
    if len(letters) < 2 * AT_LEAST:
        return f"It is too early to say what works best: {say._many(len(letters), 'letter is', 'letters are') if letters else 'no letter is'} old enough to judge, and I need at least {2 * AT_LEAST}. I write them in a few different ways, so I can tell."
    good = sum(x["good"] for x in letters)
    return f"{good} of {len(letters)} letters were answered, and no way of writing is clearly better so far. I keep trying a few."


def week(this: dict, before: dict, late: int, learned: str, ahead: str) -> str:
    """The report on Sunday. ``this`` and ``before``: {"first", "follow", "answered", "good"} of these seven days and of the seven before; ``late``: answers that came after a follow-up."""
    many = lambda n: say._many(n, "company", "companies")  # noqa: E731
    did = [x for x in (f"wrote to {many(this['first'])}" if this["first"] else "", f"followed up with {this['follow']}" if this["follow"] else "") if x]
    text = f"This week I {say.and_(did)}. " if did else "This week no letter was due. "
    text += "Nobody answered yet." if not this["answered"] else f"{many(this['answered'])} answered" + (f", {'all' if this['good'] == this['answered'] and this['good'] > 1 else this['good']} with interest" if this["good"] else "") + "."
    if late:
        text += f" {late} of the answers came after a follow-up."
    if before["first"]:
        text += f" The week before it was {before['first']} and {before['answered']}."
    return " ".join(x for x in (text, learned, ahead) if x)
