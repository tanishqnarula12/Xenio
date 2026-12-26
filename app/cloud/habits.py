"""What you do every day, or on certain days (2026-12-25, the user: "some tasks can be daily also bro like walking running gym so xenio must auto classify or can ask"): once it is known, it stands in
every plan by itself, and a day without a plan still has it. XENIO notices such things in what you plan and asks once, never again; "every day" in your own words needs no question.
What is not done is not carried to the next day: it is there the next day anyway. Plain rules, no model."""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta

from app.cloud import placing
from app.cloud.placing import clock as at_clock
from app.mail import say

MOST, KEPT = 12, 400
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
ALL = list(range(7))
MILESTONES = (3, 5, 7, 10, 14, 21, 30, 50, 75, 100, 150, 200, 300, 365)
OFTEN_ENOUGH = 2  # other days on which you planned the same, and it is worth a question whatever it is

# what people do again and again: (what you may call it, how XENIO says it)
_KNOWN = {
    "gym": (r"gym|work ?out|working out|exercis(?:e|es|ing)|weights|leg day|push ?ups?", "the gym"), "walk": (r"walk(?:s|ing)?", "walking"), "run": (r"run(?:s|ning)?|jog(?:s|ging)?", "running"),
    "yoga": (r"yoga|surya namaskar", "yoga"), "meditation": (r"meditat(?:e|ion|ing)|pranayam(?:a)?", "meditation"), "stretching": (r"stretch(?:es|ing)?", "stretching"),
    "swim": (r"swim(?:ming)?", "swimming"), "cycling": (r"cycl(?:e|ing)|bike ride", "cycling"), "reading": (r"read(?:ing)?(?: a book| books| some pages)?", "reading"), "journal": (r"journal(?:ing)?|diary", "journaling"),
    "prayer": (r"pray(?:er|ers|ing)?|pooja|puja|namaz", "prayer"), "skincare": (r"skin ?care", "skincare"), "tuition": (r"tuitions?", "tuition"),
}
_SMALL = r"(?:go(?:ing)?|do(?:ing)?|hit(?:ting)?|to|for|a|an|the|my|some|evening|morning|night|afternoon|daily|quick|long|short|little|early|session|time|out|outside|in|at|home|class|practice)"  # around it
_IS = {key: re.compile(rf"\W*(?:{_SMALL}\W+)*(?:{words})(?:\W+{_SMALL})*\W*", re.IGNORECASE) for key, (words, _) in _KNOWN.items()}
_IN = {key: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for key, (words, _) in _KNOWN.items()}
_IN_ANY = lambda title: any(r.search(title) for r in _IN.values())  # noqa: E731
_WHEN = re.compile(r"\b(morning|evening|night|afternoon)\b", re.IGNORECASE)

_D = r"(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)s?"
_SOME = rf"{_D}(?:\s*(?:,|and|&|or|/|\s)\s*(?:and )?{_D})*"
_EVERY = re.compile(r"\b(?:every ?day|every single day|each day|daily|all days|rozana|roz|har (?:roz|din)|every (?:morning|evening|night|afternoon))\b", re.IGNORECASE)
_WORK = re.compile(r"\b(?:every |on )?(?:week ?days?|working days?)\b", re.IGNORECASE)
_FREE = re.compile(r"\b(?:every |on )?week ?ends?\b", re.IGNORECASE)
_SPAN = re.compile(rf"\b(?P<a>{_D}) (?:to|till|through|until) (?P<b>{_D})\b", re.IGNORECASE)
_NAMED = re.compile(rf"\b(?:(?P<every>every|each|on) )?(?P<days>{_SOME})\b", re.IGNORECASE)
_BUT = re.compile(rf"\b(?:except|but not|not|without|leave out|apart from)(?: on)?(?: the)? (?P<days>{_SOME}|week ?ends?)\b", re.IGNORECASE)
_OTHER_DAY = re.compile(r"\b(?:every (?:other|second|alternate) day|alternate days?|ek din chhod ke)\b", re.IGNORECASE)

_HEY = r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|so|and|now|can (?:you|we)|could (?:you|we)|bro|sir)\W+)*"
_LIST = r"(?:(?:daily|every ?day|regular)(?: (?:routine|habits?|things?|tasks?|list|plan))?|routine|habits?)"
_ADD = re.compile(_HEY + rf"(?:(?:add|put|include|keep|save|set|make)) (?P<what>.{{2,80}}?) (?:to|in|into|as|a) (?:(?:my|the|a) )?{_LIST}\b(?P<rest>.*)", re.IGNORECASE)
OUT = re.compile(_HEY + rf"(?:(?:remove|stop|drop|delete|take|cancel|forget|no more) (?:my |the )?(?P<a>.{{2,60}}?) (?:out of|from|off|as)?\s*(?:(?:my|the|a) )?{_LIST}|(?:my |the )?(?P<b>.{{2,60}}?) is (?:not|no longer)(?: an?)? {_LIST}(?: any ?more)?|i (?:don['’]?t|do not) (?P<c>.{{2,60}}?) {_LIST} any ?more)\W*(?:(?:any ?more|please|bro|xenio|sir|now)\W*)*", re.IGNORECASE)
SHOW = re.compile(_HEY + rf"(?:(?:what(?:['’]?s| is| are)|show(?: me)?|tell me|how(?:['’]?s| is| are)|read) )?my (?:(?:daily|every ?day|regular) (?:routine|habits?|things?|tasks?)|routine|habits?|(?:habit )?streaks)(?: (?:going|look(?:ing)?(?: like)?|doing))?\W*(?:(?:please|bro|xenio|sir|now)\W*)*", re.IGNORECASE)
_ELSE = re.compile(_HEY + r"(?:remind|wake|call|ring|tell|play|open|send|mail|write|text|what|how|why|when|who|should|shall|do i|does|is|are|did|was|were|search|find|show|turn|set (?:a|an|my) (?:alarm|timer|reminder))\b", re.IGNORECASE)
_STORY = re.compile(r"\b(?:but|because|last (?:week|month|year)|yesterday|used to|if|when)\b", re.IGNORECASE)
_SAYING = re.compile(r"^\W*(?:(?:i(?:['’]?ll| will| have to| need to| want to| usually| always)?|also|and|please|xenio|bro|so|okay|ok|from now on|to|go(?:ing)? (?:to|for)|do|the|a|my|plan|make|keep|put|add)\b\W*)+", re.IGNORECASE)


def key(title: str) -> str:
    """"gym", "walk:morning"; "" for something that people do once. "Read chapter 5" is no habit, "read" is one."""
    base = next((k for k, r in _IS.items() if r.fullmatch(title)), "")
    part = _WHEN.search(title)
    return base and base + (f":{part[1].lower()}" if part else "")


def same(a: str, b: str) -> bool:
    """A walk is the morning walk, unless you have an evening one too (that one has a key of its own)."""
    (x, _, p), (y, _, q) = a.partition(":"), b.partition(":")
    return bool(x) and x == y and (not p or not q or p == q)


def noun(title: str) -> str:
    k = key(title)
    if not k:
        return say.small(re.sub(r"\bmy\b", "your", title, flags=re.IGNORECASE)).rstrip(".")
    named = re.search(r"\b(?:morning|afternoon|evening|night) \w+", title.lower())
    return f"your {named[0]}" if named else _KNOWN[k.partition(":")[0]][1]


def _numbers(text: str) -> list[int]:
    return sorted({next(i for i, d in enumerate(DAYS) if d.startswith(m[0].lower()[:3])) for m in re.finditer(_D, text, re.IGNORECASE)})


def days_of(text: str, loose: bool = False) -> list[int] | None:
    """The days of the week that you mean, Monday is 0. ``loose``: one day alone is enough ("Monday"), because XENIO asked which. None: none."""
    out: list[int] | None = None
    if _OTHER_DAY.search(text):
        out = [0, 2, 4, 6]
    elif m := _SPAN.search(text):
        a, b = _numbers(m["a"])[0], _numbers(m["b"])[0]
        out = sorted((a + i) % 7 for i in range((b - a) % 7 + 1))
    elif _EVERY.search(text):
        out = list(ALL)
    elif _WORK.search(text):
        out = [0, 1, 2, 3, 4]
    without = _BUT.search(text)
    if out is None and not without:
        if _FREE.search(text) and (loose or re.search(r"weekends|every week ?end", text, re.IGNORECASE)):
            out = [5, 6]
        for m in _NAMED.finditer(text) if out is None else ():
            named = _numbers(m["days"])
            if loose or (m["every"] or "").lower() in ("every", "each") or len(named) > 1 or re.search(r"days\b", m["days"], re.IGNORECASE):
                out = sorted({*(out or []), *named})
    if without:
        gone = [5, 6] if without["days"].lower().startswith("week") else _numbers(without["days"])
        out = [d for d in (out if out is not None else ALL if loose else []) if d not in gone]
    return out or None


def in_words(days: list[int]) -> str:
    if len(days) == 7:
        return "every day"
    if days == [0, 1, 2, 3, 4]:
        return "on weekdays"
    if days == [5, 6]:
        return "on weekends"
    names = [DAYS[d].capitalize() for d in days]
    return f"every day but {next(DAYS[d].capitalize() for d in ALL if d not in days)}" if len(days) == 6 else f"on {say.and_(names)}"


def without_days(text: str) -> str:
    for r in (_BUT, _OTHER_DAY, _SPAN, _EVERY, _WORK, _FREE, re.compile(rf"\b(?:every|each|on) {_SOME}\b", re.IGNORECASE)):
        text = r.sub(lambda m: f" in the {w[1]} " if (w := _WHEN.search(m[0])) else " ", text)
    return " ".join(text.split())


def wanted(text: str) -> tuple[list[dict], list[int]] | None:
    """"I go to the gym every day at 6", "add walking to my daily routine": the things and their days. None: it is no such sentence."""
    if text.rstrip().endswith("?") or _ELSE.match(text) or OUT.fullmatch(text) or len(text.split()) > 24:
        return None
    m = _ADD.fullmatch(text)
    if m:
        what, days = f"{m['what']} {m['rest']}", days_of(m["rest"]) or list(ALL)
    elif (days := days_of(text)) and not _STORY.search(text) and _IN_ANY(text):
        what = text
    else:
        return None
    items = things(what)
    return (items, days) if items and (m or all(key(x["title"]) or _IN_ANY(x["title"]) for x in items)) else None  # "gym every day and call the bank": only a part of that is daily, so this is no such sentence


def plain(title: str) -> str:
    """"Go to the gym" as "Gym"."""
    title = _SAYING.sub("", title).strip() or title
    return title[:1].upper() + title[1:]


def things(text: str) -> list[dict]:
    """Gyms and walks without the "I go to" and "every day" around them."""
    out = []
    for x in placing.cut(without_days(text)):
        if len(re.findall(r"\w", title := plain(x["title"]))) >= 3:
            out.append({**x, "title": title})
    return out


class Habits:
    def __init__(self, store, today, clock):
        self.store, self.today, self.clock = store, today, clock

    def all(self) -> list[dict]:
        kept = self.store.get("habits", [])
        return kept if isinstance(kept, list) else []

    def on(self, day: date) -> list[dict]:
        return [h for h in self.all() if day.weekday() in h["days"]]

    def one(self, habit_id: str) -> dict:
        h = next((h for h in self.all() if h["id"] == habit_id), None)
        if h is None:
            raise ValueError("that is not one of your daily things any more")
        return h

    def match(self, title: str, day: date | None = None) -> dict | None:
        k, t = key(title), title.lower().strip(" .")
        hits = [h for h in self.all() if h["title"].lower().strip(" .") == t] or [h for h in self.all() if k and same(k, key(h["title"]))]
        return next((h for h in hits if day and day.weekday() in h["days"]), hits[0] if hits else None)

    def _keep(self, h: dict) -> dict:
        rows = self.all()
        self.store.put("habits", [h if x["id"] == h["id"] else x for x in rows] if any(x["id"] == h["id"] for x in rows) else [*rows, h])
        return h

    def take(self, item: dict, days: list[int], plans: dict[str, dict]) -> dict:
        """From now on it is there on these days. The same thing again: its days and its time change. What you did of it before counts."""
        old = self.match(item["title"])
        if old is None and len(self.all()) >= MOST:
            raise ValueError(f"{MOST} daily things are the most: take one out first")
        k, t = key(item["title"]), item["title"].lower()
        did = {d for d, p in plans.items() for x in p["items"] if x["state"] == "done" and (x["title"].lower() == t or k and same(k, key(x["title"])))}
        fixed = item.get("at") if item.get("fixed", item.get("at") is not None) else None
        return self._keep({**(old or {"id": secrets.token_hex(3), "title": item["title"], "made": self.clock(), "done": sorted(did)}), "minutes": item["minutes"], "kind": item["kind"], "days": sorted(days),
                           "at": fixed if fixed is not None else (old or {}).get("at"), "part": item.get("part") or (old or {}).get("part") or ""})

    def change(self, habit_id: str, **new) -> dict:
        return self._keep({**self.one(habit_id), **new})

    def drop(self, habit_id: str) -> dict:
        h = self.one(habit_id)
        self.store.put("habits", [x for x in self.all() if x["id"] != habit_id])
        return h

    # ---- the question, once ----

    def offers(self, items: list[dict], plans: dict[str, dict], day: str) -> list[dict]:
        """What you may do every day, of what you have just planned, and were never asked about."""
        asked, out = set(self.store.get("habits_asked", [])), []
        for x in placing.whole(items):
            k, mark = key(x["title"]), self._mark(x["title"])
            if x.get("habit") or x.get("auto") or x.get("again") or mark in asked or self.match(x["title"]):
                continue
            if k or x.get("often") or sum(d != day and any(self._mark(y["title"]) == mark and not y.get("again") for y in p["items"]) for d, p in plans.items()) >= OFTEN_ENOUGH:
                out.append({f: x[f] for f in ("title", "minutes", "at", "fixed", "part", "kind")})
        return out[:3]

    @staticmethod
    def _mark(title: str) -> str:
        """"Study system design" and "learn system design" are one question."""
        return key(title).partition(":")[0] or re.sub(r"^(?:(?:study|learn|practi[sc]e|read|revise|do|the|basics? of|some)(?:ing)?\b\s*)+", "", title.lower()).strip() or title.lower()

    def was_asked(self, offers: list[dict]) -> None:
        marks = [self._mark(x["title"]) for x in offers]
        self.store.put("habits_asked", [*dict.fromkeys([*self.store.get("habits_asked", []), *marks])][-60:])

    @staticmethod
    def question(offers: list[dict]) -> tuple[str, dict]:
        names = say.and_([noun(x["title"]) for x in offers])
        return f"Shall I put {names} in every day, sir?", {"id": f"H{secrets.token_hex(5)}", "text": f"Put {names} in every day?", "yes": "Every day", "no": "Only this time", "habit": offers, "title": "Every day"}

    # ---- how it goes ----

    def saw(self, plan: dict) -> None:
        """What is done in this plan, and a day off, which breaks no streak."""
        day, rows = plan["day"], {x["habit"]: x["state"] == "done" for x in plan["items"] if x.get("habit")}
        off = set(self.store.get("days_off", []))
        now = off | {day} if plan["chill"] else off - {day}
        if now != off:
            self.store.put("days_off", sorted(now)[-KEPT:])
        for h in self.all():
            did = {*h["done"], day} if rows.get(h["id"]) else set(h["done"]) - ({day} if h["id"] in rows else set())
            if did != set(h["done"]):
                self._keep({**h, "done": sorted(did)[-KEPT:]})

    def streak(self, h: dict) -> int:
        done, off, n = set(h["done"]), set(self.store.get("days_off", [])), 0
        day = self.today()
        for back in range(KEPT):
            iso = (day - timedelta(days=back)).isoformat()
            if iso in done:
                n += 1
            elif back and iso not in off and (day - timedelta(days=back)).weekday() in h["days"]:
                break
        return n

    def when(self, h: dict) -> str:
        """"every day at 6 PM"."""
        return in_words(h["days"]) + (f" at {at_clock(h['at'])}" if h["at"] is not None else f" in the {h['part']}" if h["part"] in ("morning", "afternoon", "evening") else " at night" if h["part"] == "night" else "")

    def in_a_row(self) -> str:
        """What you hear when you ask for them."""
        rows = self.all()
        if not rows:
            return "Nothing is daily yet, sir. Say it like: gym every day at 6."
        streaks = [(n, h) for h in rows if (n := self.streak(h)) >= 2]
        best = max(streaks, key=lambda s: s[0], default=None)
        return f"Your daily things: {say.and_([noun(h['title']) + ' ' + self.when(h) for h in rows])}." + (f" {noun(best[1]['title'])[:1].upper()}{noun(best[1]['title'])[1:]} is at {best[0]} in a row." if best else "")

    def proud(self, day: str) -> str:
        """In the evening, when a streak is worth a word."""
        rows = [(n, h) for h in self.all() if day in h["done"] and (n := self.streak(h)) in MILESTONES]
        return " ".join(f"That is {n} in a row for {noun(h['title'])}." for n, h in sorted(rows, key=lambda r: -r[0])[:2])

    def shown(self) -> list[dict]:
        out, today = [], self.today()
        for h in self.all():
            made = datetime.fromtimestamp(h["made"]).date()
            week = [today - timedelta(days=i) for i in range(6, -1, -1)]
            out.append({**{k: h[k] for k in ("id", "title", "minutes", "at", "days", "kind")}, "when": self.when(h), "streak": self.streak(h),
                        "week": [{"day": d.isoformat(), "on": d.weekday() in h["days"] and d >= made, "done": d.isoformat() in h["done"]} for d in week]})
        return out


__all__ = ["ALL", "Habits", "OUT", "SHOW", "days_of", "in_words", "key", "noun", "plain", "same", "things", "wanted", "without_days"]
