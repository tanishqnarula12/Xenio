"""Your day, planned with you the evening before (2026-12-25, the user: "plan my day one night before ... we can have nothing for tomorrow also, chill day ... xenio must smartly plan my day").

You say what you want to get done, in any order. A small model only turns that into a list; where each thing goes is decided by plain rules (app/cloud/placing.py) around your calendar, and you
hear it before it is kept. The next day XENIO says when something begins, and the plan repairs itself: late, tired or done early, the rest is put again, and what does not fit goes to
tomorrow. On a chill day it leaves you alone. What it says about your plan is always read from the plan, never from the model."""

from __future__ import annotations

import functools
import logging
import re
import secrets
import threading
from datetime import date, datetime, time, timedelta

from app.cloud import habits, placing
from app.cloud.habits import Habits
from app.cloud.placing import clock as at_clock
from app.cloud.placing import long as how_long
from app.foundry.messages import neutral
from app.integrations.base import IntegrationError, clip
from app.integrations.nabh import NabhError
from app.mail import reader, say
from app.mail.meter import OverBudget
from app.mail.rules import inside

log = logging.getLogger("xenio.cloud")

KEPT_DAYS, CARRY_DAYS, MOST = 35, 7, 15
TAG = "plan-"  # of the note when something begins
TELL_WITHIN = 25  # minutes after it began; later than that nobody wants to hear it
AHEAD_BY = 20
BEGINS = 5 * 60  # of a day that nobody planned: from here on your daily things stand in it
NOTES, UNHEARD = 4, 2  # so many notes a day at most, and none any more once so many went by without a word from you
NIGHTFALL, END_OF_DAY = 20 * 60, 24 * 60 - 1  # from the first on, what finds no room any more was meant for tomorrow
TICKS = 6  # things that one question can hold
GIVE_UP = 3  # evenings without an answer, and XENIO does not ask for a plan any more
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

WISH = """You turn what {name} says about {day} into a list. Reply with one JSON object only:
{{"about": true when they say what they do, want or do not want on that day, or change the plan below; false for a question or anything else,
 "chill": true only when they want a free, restful day,
 "from": "HH:MM" only when they say when they get up or begin, else "" (getting up itself is no item),
 "until": "HH:MM" only when they say when they want to be finished, else "",
 "items": [{{"id": "p1 or t1 when it is one of those below, else empty",
   "title": "what it is, at most 7 words, as {name} would write it on a list, without its time and without how long",
   "minutes": how long it takes: what they said, else your honest guess,
   "at": "HH:MM" only when they named the clock time, else "",
   "then": true only when they say that it comes right after the item that you listed just before it ("then", "after that", "phir", "uske baad"),
   "part": "morning" | "afternoon" | "evening" | "night" | "" only when they said so,
   "kind": "focus" (needs a fresh head: study, code, write) | "move" (sport) | "people" (seeing somebody) | "light" (calls, chores, shopping, errands),
   "must": true only when they say that it has to be done that day,
   "often": true for what one does on many days: sport, a routine, or a subject that they begin to learn or prepare for; false for what is done once,
   "days": only when they say that they do it again and again: "daily", "weekdays" or the days like "mon,thu"; else ""}}]}}
They talk as it comes to mind, in one long sentence, with wrong spelling and without commas. Take it apart: every single thing that they want to do is an item of its own, also those without a time. "wake up at 7 then yoga and i wanna start learning spanish and a bit of guitar" is yoga, learn Spanish, practise guitar. Two subjects are two items.
List everything that they name, each thing once, and nothing that they do not name. What stands in the plan already (p1, p2 …) stays in the list with its id, unless they take it out. The time of day for "at 5" is the afternoon.
Their words come through speech recognition: where a word makes no sense, take the one that sounds like it and fits. Any language is fine; keep their words for a thing.
The calendar is there already: never list what stands in it.

The plan so far: {plan}
Their to-do list: {todo}
In the calendar that day: {events}"""

_S = r"(?:\W+(?:please|bro|xenio|sir|now|then|okay|ok|yaar|boss|today|tomorrow))*\W*"
_HEY = r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|so|and|now|can (?:you|we)|could (?:you|we)|bro|let(?:['’]?s| us|s)|help me(?: to)?|i (?:want|need|would like)(?: you)? to|i wanna|will you|just)\W+)*"
_DAYS = r"(?:today|tomorrow|tonight|" + "|".join(DAYS) + ")"
_PLAN = re.compile(_HEY + rf"(?:plan|organi[sz]e|schedule|sort out|set up)(?: out)? (?:(?:my|our|the) (?:whole )?(?:day|plan|schedule|(?P<d1>{_DAYS})(?:['’]?s)?(?: day)?)(?: (?:(?:for|of|on) )?(?P<d2>{_DAYS}))?|(?P<d3>{_DAYS}))(?!['’\w]|-| (?:trip|out|off|tour|pass|party|wise)\b)(?: with (?:me|you))?(?P<rest>.*)", re.IGNORECASE | re.DOTALL)
_FILLER = re.compile(rf"\s*(?:(?P<d>{_DAYS})\b)?" + r"(?:\W*(?:please|bro|xenio|sir|now|tonight|then|ok|okay|yaar)\b)*\W*", re.IGNORECASE)
_CHANGE = re.compile(_HEY + rf"(?:(?:change|update|edit) (?:my|the|today['’]?s|tomorrow['’]?s) plan\b|(?:add|put|move|take|remove|drop|delete)\b.{{2,120}}?\b(?:my|the|today['’]?s|tomorrow['’]?s) plan\b).*", re.IGNORECASE | re.DOTALL)
_SHOW = re.compile(_HEY + rf"(?:(?:what(?:['’]?s| is| does)|show(?: me)?|read(?: me)?|tell me|how does) )?(?:my|the|today['’]?s|tomorrow['’]?s) (?:day ?)?plan(?: (?:for|of|on) (?P<d>{_DAYS}))?(?: look like)?" + _S, re.IGNORECASE)
_CHILL_DAY = re.compile(_HEY + rf"(?:(?:make|keep|call|let) )?(?P<d>today|tomorrow)(?: (?:be|is|will be|should be))?(?: going to be)? (?:just )?(?:a |my )?(?:day off|chill(?:ing)?|rest(?:ing)?|free|lazy|off|relax(?:ing|ed)?|holiday)(?: day)?" + _S
                        + r"|" + _HEY + r"(?:(?:have|take|want) )?(?:to )?(?:a )?(?:chill|rest|relax|day off|off day|take it easy)(?: day)? (?P<d2>today|tomorrow)" + _S, re.IGNORECASE)
_CHILLS = re.compile(r"\W*(?:(?:no|yes|yeah|hmm+|um+|well|i think|so|bro|xenio|just|let(?:['’]?s| me| us)|i (?:want|need)(?: to)?|i(?:['’]?ll| will)|it(?:['’]?s| is)|make it|keep it|tomorrow(?: is|['’]?s)?|today(?: is|['’]?s)?|have|take|a|my|the|be)\W+)*"
                     r"(?:chill(?:ing)?|nothing(?: (?:much|special|at all|really|planned))?|rest(?:ing)?|relax(?:ing)?|(?:a )?(?:free|lazy|rest|chill|off) day|day off|holiday|no plans?|take it easy|sleep|kuch nahi+n?)(?: day)?(?: (?:for )?(?:tomorrow|today|only|day))*" + _S, re.IGNORECASE)
_DECIDE = re.compile(r"\W*(?:(?:yes|ok(?:ay)?|xenio|bro)\W+)*(?:you (?:decide|choose|plan(?: it)?|tell me|pick)|(?:it(?:['’]?s| is) )?up to you|whatever you (?:think|say|want)|surprise me|as you (?:like|think)|tum(?:hi)? (?:batao|decide karo))" + _S, re.IGNORECASE)
_NO_DSA = re.compile(r"\b(?:no|without|skip|not|don['’]?t (?:add|do|put))(?: any| the)? (?:dsa|leet ?code|gfg|coding)\b", re.IGNORECASE)
_GETS_UP = re.compile(r"\W*(?:to )?(?:(?:wake|get|waking|getting) ?up|wake|uthna|utho|jagna)(?: early)?(?: at [\d:. ]+(?:[ap]m)?)?\W*", re.IGNORECASE)
_DSA = re.compile(r"\b(?:dsa|leet ?code|gfg|geeks ?for ?geeks|coding problems?)\b", re.IGNORECASE)
_N = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "half an": 0.5, "half": 0.5}
_TIME = r"(?P<n>\d{1,3}|half an|" + "|".join(k for k in _N if " " not in k) + r")(?: free| more)? ?(?P<u>minutes?|mins?|hours?|hrs?)"
_LATE = re.compile(_HEY + rf"(?:i(?:['’]?m| am) (?:(?:about )?{_TIME} )?(?:running )?(?:late|behind)(?: (?:by )?{_TIME.replace('?P<n>', '?P<n2>').replace('?P<u>', '?P<u2>')})?|(?:push|move|shift) (?:everything|(?:all|the rest)(?: of (?:it|my day|the day|today))?|my (?:day|plan))(?: back)?(?: by)?(?: {_TIME.replace('?P<n>', '?P<n3>').replace('?P<u>', '?P<u3>')})?(?: later| back)?"
                   r"|i (?:overslept|(?:just )?(?:woke|got) up(?: late| just now| now)?)|(?:re-?plan|plan again|fix|repair)(?: (?:my|the))?(?: rest of(?: (?:my|the))?)?(?: day| plan| today))" + _S, re.IGNORECASE)
_EASY = re.compile(_HEY + r"(?:make (?:my |the )?(?:rest of (?:my |the )?)?(?:day|today|plan|it) (?:a bit |a little )?(?:easier|lighter)|i(?:['’]?m| am) (?:so |too |really |very )?(?:tired|exhausted|drained|done for (?:today|the day)|not feeling (?:well|good|it)|sick)(?: today)?|take it easy today|less (?:today|for today))" + _S, re.IGNORECASE)
_NEXT = re.compile(_HEY + r"(?:what(?:['’]?s| is) (?:next|now|up next|the next thing)|what now|what (?:should|do|must|shall) i (?:do|be doing)(?: right)?(?: (?:now|next))?|what comes next)" + _S, re.IGNORECASE)
_FREE = re.compile(_HEY + rf"i(?:['’]?ve| have)?(?: got| get)? {_TIME}(?: (?:free|to spare|left|of free time|to kill))?(?:\W+what (?:should|can|do|shall) i do(?: now| with it| then)?)?" + _S, re.IGNORECASE)
_DONE = re.compile(_HEY + r"(?:(?:i(?:['’]?m| am|['’]?ve| have)? )?(?:just )?(?:done|finished|completed|did)(?: with)?(?: (?:my |the |it|that|this)?(?P<what>.{0,60}?))?|(?:mark|tick)(?: off)? (?:my |the )?(?P<what2>.{2,60}?)(?: as)?(?: done| off| finished)|(?:my |the )?(?P<what3>.{2,60}?) is (?:done|finished|over))" + _S, re.IGNORECASE)
_LONGER = re.compile(_HEY + rf"(?:(?:i )?(?:need|give me|want|take)(?: a bit| a little| some)? (?:more time|longer|{_TIME}(?: more| longer)?|another {_TIME.replace('?P<n>', '?P<n2>').replace('?P<u>', '?P<u2>')})|{_TIME.replace('?P<n>', '?P<n3>').replace('?P<u>', '?P<u3>')}(?: more)?|another {_TIME.replace('?P<n>', '?P<n4>').replace('?P<u>', '?P<u4>')}|not (?:done|finished) yet)" + _S, re.IGNORECASE)
_NOT_NOW = re.compile(_HEY + r"(?:(?:do|move|push|put|shift) (?:(?:it|this|that)|(?:my |the )?(?P<what>.{2,60}?)) (?:later|(?:to |for )?(?P<day>tomorrow))(?: today)?|(?:not (?:the |my )?(?P<what2>[\w ]{3,40}?) (?:now|(?P<day2>today))))\W*(?:(?:please|bro|xenio|sir)\W*)*", re.IGNORECASE)
_TO = re.compile(_HEY + r"(?:move|shift|put|push|make|do) (?:my |the )?(?P<what>.{2,60}?) (?:to|at|for) (?P<h>\d{1,2})(?:[:. ](?P<m>[0-5]\d))?\s*(?P<half>[ap]\.?m\.?)?(?: ?o['’]?clock)?" + _S, re.IGNORECASE)
_GOAL = re.compile(_HEY + r"(?:my |the )?goal (?:for )?(?:this|the|next)? ?week(?: is|:| will be)? (?:to )?(?P<goal>\w.{2,150}?)[\s.!]*", re.IGNORECASE)
_TAKES_OUT = re.compile(r"\b(?:no|not|without|skip|remove|out|drop|cancel|delete|only|just|instead|forget|leave|nothing|don['’]?t|nahi[n]?|mat|hata\w*|chhod\w*)\b", re.IGNORECASE)
_TODAY = re.compile(r"\b(?:today|tonight|now|aaj|abhi|this (?:morning|afternoon|evening))\b", re.IGNORECASE)
_NAMES_DAY = re.compile(r"\b(today|tonight|tomorrow)\b", re.IGNORECASE)
_ONE = r"(?P<what>(?:(?!\b(?:and|then|also|but|aur)\b)[^,;.\n]){2,60}?)"
_REMOVE = re.compile(_HEY + r"(?:remove|delete|cancel|drop|skip|take out|get rid of|no more|no) (?:my |the )?" + _ONE + rf"(?: (?:from|out of|in|on) (?:(?:my|the|today['’]?s|tomorrow['’]?s) )?(?:plan|day|list|{_DAYS}))?" + _S, re.IGNORECASE)
_AT_TIME = re.compile(_HEY + r"(?:(?:move|shift|put|push|make|do|change|no) )?(?:my |the )?" + _ONE + r" (?:to|at|for) (?P<h>\d{1,2})(?:[:. ](?P<m>[0-5]\d))?\s*(?P<half>[ap]\.?m\.?)?(?: ?o['’]?clock)?(?: instead)?" + _S, re.IGNORECASE)
_LIST = re.compile(r"\b(?:list|to-?dos?|tasks?|everything|sab kuch)\b", re.IGNORECASE)
_WORDS = re.compile(r"\w+")
_EMPTY = {"the", "and", "for", "with", "your", "my", "today", "some", "do", "a", "to", "of", "go"}


def _alone(do):
    @functools.wraps(do)
    def run(self, *args, **more):
        with self._lock:
            return do(self, *args, **more)

    return run


def minutes_of(m: re.Match) -> int:
    """"half an hour" as 30."""
    given = m.groupdict()
    for n, u in (("n", "u"), ("n2", "u2"), ("n3", "u3"), ("n4", "u4")):
        said = given.get(n)
        if said:
            n_ = _N.get(said.lower())
            return int((n_ if n_ is not None else int(said)) * (60 if m[u].lower().startswith("h") else 1))
    return 0


def yours(title: str) -> str:
    """As XENIO says it to you, in the middle of a sentence."""
    return say.small(re.sub(r"\bmy\b", "your", title, flags=re.IGNORECASE)).rstrip(".")


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _hhmm(value: object) -> int | None:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(value or "").strip())
    return int(m[1]) * 60 + int(m[2]) if m else None


class DayPlan:
    def __init__(self, store, room, watch, calendar, clock):
        self.store, self.room, self.watch, self.calendar, self.clock = store, room, watch, calendar, clock
        self._lock = threading.RLock()
        self._read: dict[str, tuple[float, list[dict]]] = {}
        self.habits = Habits(store, self.today, clock)
        self.offers: list[dict] = []  # what you may do every day, of what was just planned
        self.short = ""  # what ``tell`` has to say beside the plan itself, for a page that shows it
        self.told = date.min  # the day that it was for in the end

    # ---- which day ----

    def today(self) -> date:
        return self.room.now().date()

    def minute(self) -> int:
        now = self.room.now()
        return now.hour * 60 + now.minute

    def day_of(self, word: str | None) -> date:
        """"tomorrow", "friday". At one in the night "tomorrow" is the day that has just begun. Without a word: today while there is some of it left."""
        now, word = self.room.now(), (word or "").lower()
        if word in ("today", "tonight"):
            return now.date()
        if word in DAYS:
            return now.date() + timedelta(days=(DAYS.index(word) - now.weekday()) % 7)
        if word == "tomorrow":
            return now.date() if now.hour < 4 else now.date() + timedelta(days=1)
        return now.date() if now.hour < 15 else now.date() + timedelta(days=1)

    def next_day(self) -> date:
        return self.day_of("tomorrow")

    def named(self, day: date) -> str:
        away = (day - self.today()).days
        return "today" if away == 0 else "tomorrow" if away == 1 else f"{day:%A}"

    def stamp(self, day: date, minute: int) -> float:
        return (datetime.combine(day, time(0), self.room.now().tzinfo) + timedelta(minutes=minute)).timestamp()

    # ---- what is kept ----

    def plans(self) -> dict[str, dict]:
        kept = self.store.get("dayplans", {})
        return kept if isinstance(kept, dict) else {}

    def get(self, day: date) -> dict | None:
        return self.plans().get(day.isoformat())

    def _save(self, plan: dict) -> dict:
        if not plan.get("alone"):
            self.store.put("plan_asked", [])
        self.habits.saw(plan)
        since = (self.today() - timedelta(days=KEPT_DAYS)).isoformat()
        self.store.put("dayplans", {**{k: v for k, v in self.plans().items() if k >= since}, plan["day"]: plan})
        return plan

    def asks(self) -> bool:
        """Shall the evening call ask for tomorrow? Not when it is planned, when you do not want it, or when you let it pass a few evenings in a row: then you say it when you want it."""
        return (self.store.get("evening") or {}).get("plan", True) and self.get(self.next_day()) is None and len(self._passed()) < GIVE_UP

    def _passed(self) -> list[str]:
        """The evenings on which it asked and you said nothing to it."""
        kept = self.store.get("plan_asked", [])
        return [d for d in kept if d != self.today().isoformat()] if isinstance(kept, list) else []

    def asked(self) -> None:
        """The evening call asked. An answer clears it (_save)."""
        self.store.put("plan_asked", [*self._passed(), self.today().isoformat()][-GIVE_UP:])

    # ---- what is there already ----

    def events(self, day: date) -> list[dict]:
        """Your calendar that day: {"title", "from", "until"}, in minutes since midnight."""
        try:
            if day == self.today():
                rows = self.watch.day()
            else:
                at, rows = self._read.get(day.isoformat(), (0.0, []))
                if self.clock() - at > 300:
                    rows = self.calendar.events("tomorrow" if (day - self.today()).days == 1 else day.isoformat(), 20, self.room.now()).get("events") or []
                    self._read = {day.isoformat(): (self.clock(), rows)}
        except IntegrationError as exc:
            log.info("The calendar could not be read for a plan: %s", exc)
            return []
        out, begins = [], self.stamp(day, 0)
        for e in rows:
            if e.get("all_day"):
                continue
            try:
                a, b = (round((datetime.fromisoformat(str(e.get(k) or e.get("start"))).timestamp() - begins) / 60) for k in ("start", "end"))
            except (TypeError, ValueError):
                continue
            if 0 <= a < 1440:
                out.append({"title": clip(e.get("title"), 70), "from": a, "until": max(b, a + 15)})
        return sorted(out, key=lambda x: x["from"])

    def carried(self, day: date) -> list[dict]:
        """What stayed open on the days before, once."""
        for back in range(1, CARRY_DAYS + 1):
            before = self.get(day - timedelta(days=back))
            if before and not before.get("alone") and (before["items"] or not before["chill"]):  # the newest one took along what was open before it; a chill day took nothing
                return [x for x in placing.whole([y for y in before["items"] if y["state"] in ("open", "moved")]) if not x.get("auto")]
        return []

    def _dsa(self, day: date | None = None) -> dict | None:
        dsa = (self.store.get("mac") or {}).get("dsa") or {}
        if not dsa.get("streak") or day == self.today() and dsa.get("done") and dsa.get("day") == day.isoformat():
            return None
        n = max(1, int(dsa.get("goal") or 1))
        return self._item({"title": "One DSA problem" if n == 1 else f"{n} DSA problems", "minutes": min(100, 45 * n), "kind": "focus"}) | {"auto": "dsa"}

    def _best(self) -> str:
        best = ((self.store.get("mac") or {}).get("dsa") or {}).get("best")
        return best if best in ("morning", "afternoon", "evening") else "morning"

    @staticmethod
    def _item(x: dict) -> dict:
        kind, at = x.get("kind"), x.get("at")
        kind = kind if kind in placing.KINDS else placing.kind(str(x.get("title") or ""))
        try:
            minutes = int(float(x.get("minutes") or 0))
        except (TypeError, ValueError):
            minutes = 0
        minutes = max(10, min(600, minutes or {"focus": 60, "move": 60, "people": 60, "light": 20}[kind]))
        title = " ".join(clip(x.get("title"), 80).split())
        title = re.sub(rf"^{placing._FOR.pattern}\W+(?:of )?(?=\w{{3}})", "", title, flags=re.IGNORECASE)  # "2 hrs maths"
        title = re.sub(r"^(?:start|begin)(?:ing)? (?:to )?(stud|learn|practi[sc])(?:y|e)?(?:ing)?\b", lambda m: {"s": "Study", "l": "Learn", "p": "Practise"}[m[1][0].lower()], title, flags=re.IGNORECASE)
        return {"id": secrets.token_hex(3), "title": title[:1].upper() + title[1:], "minutes": minutes, "at": at, "fixed": at is not None, "part": x.get("part") if x.get("part") in placing.PARTS else "", "kind": kind, "must": x.get("must") is True, "state": "open"}

    # ---- making it ----

    def fresh(self, day: date, dsa: bool = True) -> dict:
        """A new one: what stayed open, your daily things, and what of that day is behind you already."""
        gone = [x for x in (self.get(day) or {}).get("items", []) if x["state"] != "open"]
        items = [{**{k: v for k, v in x.items() if k not in ("done_at", "told")}, "at": None, "fixed": False, "state": "open", "id": secrets.token_hex(3), "again": True} for x in self.carried(day)]
        items += [x for x in ([self._dsa(day)] if dsa else []) if x and not any(_DSA.search(y["title"]) for y in items + gone)]
        items += [self._habit(h) for h in self.habits.on(day) if not any(y.get("habit") == h["id"] for y in gone)]
        return {"day": day.isoformat(), "chill": False, "items": [*gone, *items], "left": [], "from": None, "until": None, "made": self.clock()}

    def _habit(self, h: dict) -> dict:
        return self._item(h) | {"auto": "habit", "habit": h["id"]}

    def _daily(self, items: list[dict], day: date) -> list[dict]:
        """Marks what you do every day, and has each of them once: "gym at 7" is today's gym, and not a second one."""
        out: list[dict] = []
        for x in items:
            h = self.habits.match(x["title"], day) if not x.get("habit") else None
            x = x | {"auto": "habit", "habit": h["id"]} if h else x
            twin = next((y for y in out if x.get("habit") and y.get("habit") == x["habit"]), None)
            if twin is None:
                out.append(x)
            elif h:  # what you have just said counts, not what stood there
                out[out.index(twin)] = x | {"at": x["at"] if x["fixed"] else twin["at"], "fixed": x["fixed"] or twin["fixed"]}
        return out

    def _put(self, plan: dict, items: list[dict], from_: int | None = None) -> dict:
        """Gives everything its time. ``items``: as you said them, not split."""
        day = date.fromisoformat(plan["day"])
        start = plan["from"] if plan["from"] is not None else placing.START
        if day == self.today():
            start = max(start, self.minute() + 5 if from_ is None else from_)
        end = plan["until"] if plan["until"] is not None else max(placing.END, min(placing.LATEST, start + 120)) if day == self.today() else placing.END
        busy = [(e["from"], e["until"]) for e in self.events(day)]
        gone = [x for x in plan["items"] if x["state"] != "open"]
        placed, left = placing.arrange(items, busy, start, end, self._best())
        out = {y.get("whole") or y["id"] for y in left}  # half of something is not worth a day: it goes as a whole
        plan["items"] = sorted([*gone, *(x for x in placed if (x.get("whole") or x["id"]) not in out)], key=lambda x: x["at"] if x["at"] is not None else 0)
        plan["left"] = [x for x in placing.whole([*left, *(x for x in placed if (x.get("whole") or x["id"]) in out)])]
        return plan

    def _todo(self) -> list[dict]:
        return self.watch.tasks()

    def _wish(self, plan: dict, text: str) -> dict | None:
        """Your words as a list. None: they are about something else."""
        day, todo = date.fromisoformat(plan["day"]), self._todo()[:15]
        now = placing.whole([x for x in plan["items"] + plan["left"] if x["state"] == "open"])
        line = lambda k, x: f"{k}: {neutral(x['title'])}, {x['minutes']} minutes" + (f", at {x['at'] // 60:02d}:{x['at'] % 60:02d}" if x["fixed"] and x["at"] is not None else "")  # noqa: E731
        system = WISH.format(name=(self.store.settings()["name"] or "the user").split()[0], day=f"{self.named(day)} ({day:%A}, {day.day} {day:%B})", plan="; ".join(line(f"p{i}", x) for i, x in enumerate(now, 1)) or "empty",
                             todo="; ".join(f"t{i}: {neutral(t['title'])}" for i, t in enumerate(todo, 1)) or "empty", events="; ".join(f"{at_clock(e['from'])} to {at_clock(e['until'])} {neutral(e['title'])}" for e in self.events(day)) or "nothing")
        got = reader._ask(self.room.model(), [{"role": "system", "content": system}, {"role": "user", "content": f"<said>\n{inside(text[:3000])}\n</said>"}], 1100)
        if got.get("about") is not True:
            return None
        items, seen, from_, before = [], set(), _hhmm(got.get("from")), ""
        for x in (got.get("items") if isinstance(got.get("items"), list) else [])[:MOST]:
            if not isinstance(x, dict):
                continue
            key, at = str(x.get("id") or ""), _hhmm(x.get("at"))
            n = int(key[1:]) - 1 if re.fullmatch(r"[pt]\d{1,2}", key) else -1
            if key.startswith("p") and 0 <= n < len(now):
                old = now[n]
                x = {k: v for k, v in x.items() if v not in ("", None, 0)} | ({"part": old["part"]} if not x.get("part") and old["part"] and at is None else {})  # what it leaves empty stays as it was
                made = {**old, **{k: v for k, v in self._item({**old, **x, "title": x.get("title") or old["title"], "at": at if at is not None else old["at"] if old["fixed"] and not x.get("part") else None}).items() if k not in ("id", "state")}}
            else:
                if key.startswith("t") and 0 <= n < len(todo):
                    if not _LIST.search(text) and not {w for w in _WORDS.findall(todo[n]["title"].lower()) if len(w) > 2 and w not in _EMPTY} & set(_WORDS.findall(text.lower())):
                        continue  # you did not name it: a small model likes to add what it sees
                    x = {**x, "title": todo[n]["title"]}
                made = self._item({**x, "at": at})
            if isinstance(x.get("days"), str) and (days := habits.days_of(x["days"].replace("daily", "every day"), loose=True)) and not _DSA.search(made["title"]):
                made["days"] = days
            if _GETS_UP.fullmatch(made["title"]):
                from_, before = from_ if from_ is not None else at, "start"
                continue
            if x.get("then") is True and before and at is None:
                made["after"] = before
            if x.get("often") is True:
                made["often"] = True
            if len(_WORDS.findall(made["title"])) and made["title"].lower() not in seen:
                seen.add(made["title"].lower())
                items.append(made)
                before = made["id"]
        chill = got.get("chill") is True
        if not chill and not _TAKES_OUT.search(text):  # a small model forgets things that stood there: they only go when you say so
            there = {x["id"] for x in items}
            items = [*(x for x in now if x["id"] not in there and x["title"].lower() not in seen), *items]
        return {"chill": chill, "from": from_, "until": _hhmm(got.get("until")), "items": items}

    def _by_rule(self, plan: dict, text: str) -> dict | None:
        """The same without a model, when none answers: a plain list is understood all the same."""
        days = habits.days_of(text)
        found = [self._item(x) | ({"days": days} if days and habits.key(x["title"]) else {}) for x in placing.cut(habits.without_days(text) if days else text)]
        return {"chill": False, "from": None, "until": None, "items": [*placing.whole([x for x in plan["items"] + plan["left"] if x["state"] == "open"]), *found]} if found else None

    @_alone
    def tell(self, day: date, text: str) -> str | None:
        """You said what you want of that day. Back: how it looks now, in words; None when it was about something else."""
        plan = self.get(day)
        if plan is None or plan["chill"] or plan.get("alone"):
            plan = self.fresh(day, dsa=not _NO_DSA.search(text))
        before = {x["id"]: x["title"] for x in placing.whole([x for x in plan["items"] + plan["left"] if x["state"] == "open"])}
        self.short, self.told = "", day
        if _CHILLS.fullmatch(text):
            self.short = self.chill(day)
            return self.short
        if said := self._one_change(plan, day, text):
            self.short = said
            return said
        try:
            wish = self._wish(plan, text)
        except (OverBudget, NabhError) as exc:
            log.info("No model for the plan: %s", exc)
            wish = self._by_rule(plan, text) if not _REMOVE.fullmatch(text) else None
            if wish is None:
                return "No model answers just now, and I did not get that by myself. Say it as a plain list: gym at 6, assignment for two hours, call mom."
        if wish is None:
            return None
        if _NO_DSA.search(text):
            wish["items"] = [x for x in wish["items"] if x.get("auto") != "dsa"]
        if wish["chill"]:
            wish["items"] = [x for x in wish["items"] if x["id"] not in before]  # what they still want to do on it
            if not wish["items"]:
                self.short = self.chill(day)
                return self.short
        elif sum(bool(_DSA.search(x["title"])) for x in wish["items"]) > 1:
            wish["items"] = [x for x in wish["items"] if x.get("auto") != "dsa"]
        if not wish["items"]:
            return None if not before else self._empty(plan, day)
        often = [(x, x.pop("days")) for x in wish["items"] if x.get("days")]
        now_daily = [self._take(x, days) for x, days in often] if habits.days_of(text) else []  # a small model may only hear it where you said it
        wish["items"], lead = self._daily(wish["items"], day), ""
        new = [x for x in wish["items"] if x["id"] not in before]
        over = [x for x in new if x["fixed"] and day == self.today() and x["at"] + x["minutes"] <= self.minute()]
        if over and _TODAY.search(text):
            for x in over:  # today it is, and that time has gone by: the next gap
                x |= {"at": None, "fixed": False, "part": ""}
            over = []
        full = {"chill": wish["chill"], **{k: wish[k] for k in ("from", "until") if wish[k] is not None}}
        if not over:
            self._put(plan | full, wish["items"])  # plan | full is a new dict: this is only a try
        if day == self.today() and not _TODAY.search(text) and new and (over or self.minute() >= NIGHTFALL and self._left_out(plan | full, wish["items"], new)):
            lead = f"{at_clock(over[0]['at'])} is over for today, so I planned this for tomorrow. " if over else "Today is nearly over, so I planned this for tomorrow. "
            day = self.told = day + timedelta(days=1)
            plan = self.get(day)
            if plan is None or plan["chill"] or plan.get("alone"):
                plan = self.fresh(day, dsa=not _NO_DSA.search(text))
            before = {x["id"]: x["title"] for x in placing.whole([x for x in plan["items"] + plan["left"] if x["state"] == "open"])}
            named = {x["title"].lower() for x in new}
            wish["items"] = self._daily([*(x for x in placing.whole([x for x in plan["items"] if x["state"] == "open"]) if x["title"].lower() not in named and not (x.get("auto") == "dsa" and any(_DSA.search(y["title"]) for y in new))), *new], day)
            before = {k: t for k, t in before.items() if t.lower() not in named}
        plan |= full
        self._put(plan, wish["items"])
        self._save(plan)
        there = {x["id"] for x in placing.whole(plan["items"] + plan["left"])}
        out = [t for k, t in before.items() if k not in there and not (plan["chill"] and _DSA.search(t))]
        said = lead + self.read(plan, out)
        more = "".join(f" {habits.noun(h['title'])[:1].upper()}{habits.noun(h['title'])[1:]} is in it {self.habits.when(h)} from now on." for h in now_daily)
        self.short = " ".join(filter(None, [lead.strip() or f"Planned for {self.named(day)}.", *self._beside(plan, out), more.strip()]))
        self._list_left(plan)
        self.offers = [] if plan["chill"] else self.habits.offers(plan["items"], self.plans(), plan["day"])
        return said + more

    def _left_out(self, plan: dict, items: list[dict], new: list[dict]) -> bool:
        """Would something new find no place?"""
        ids = {x["id"] for x in new}
        return any((x.get("whole") or x["id"]) in ids for x in self._put({**plan, "items": list(plan["items"])}, items)["left"])

    def _one_change(self, plan: dict, day: date, text: str) -> str:
        """"Remove the jog", "jog at 7": one thing that stands there is taken out or gets another time, at once and for certain. "": it is more than that."""
        if self.get(day) is None:
            return ""
        if (m := _REMOVE.fullmatch(text)) and (x := self.find(m["what"], day)):
            return self.remove(day, x["id"])
        if (m := _AT_TIME.fullmatch(text)) and int(m["h"]) < 24 and (x := self.find(m["what"], day)):
            at = placing.hour(int(m["h"]), int(m["m"] or 0), m["half"] or "")
            if day > self.today() or at > self.minute():
                return self.edit(day, x["id"], at=at)
        return ""

    def _empty(self, plan: dict, day: date) -> str:
        plan |= {"items": [x for x in plan["items"] if x["state"] != "open"], "left": []}
        self._save(plan)
        return f"Then nothing is planned for {self.named(day)}."

    @_alone
    def suggest(self, day: date) -> str:
        """"You decide": what stayed open, what is due, and the oldest things on your list."""
        plan, todo = self.fresh(day), self._todo()
        due = [t for t in todo if t["due"] and t["due"][:10] <= day.isoformat()]
        more = [t for t in todo if not t["due"]][:max(0, 3 - len(due) - len(plan["items"]))]
        there = {x["title"].lower() for x in plan["items"]}
        items = [*(x for x in plan["items"] if x["state"] == "open"), *(self._item({"title": t["title"], "must": t in due}) for t in [*due[:5], *more] if t["title"].lower() not in there)]
        if not items:
            return ""
        self._save(self._put(plan, items))
        said = self.read(plan, [])
        self._list_left(plan)
        return said

    @_alone
    def chill(self, day: date) -> str:
        """A day off. What stayed open waits for the day after it."""
        before = self.get(day)
        self._save({"day": day.isoformat(), "chill": True, "items": [x for x in (before or {}).get("items", []) if x["state"] == "done"], "left": [], "from": None, "until": None, "made": self.clock()})
        there = [e for e in self.events(day) if day != self.today() or e["until"] > self.minute()]
        said = "Chill day it is, sir. " + (f"Only {say.and_([yours(e['title']) + ' at ' + at_clock(e['from']) for e in there[:3]])}, and otherwise I stay quiet." if there else "I stay quiet.")
        return said + (" One small problem keeps your DSA streak." if self._dsa() is not None else "")

    def _to_list(self, title: str) -> None:
        if not any(t["title"].lower() == title.lower() for t in self._todo()):
            try:
                self.watch.add_task(title)
            except ValueError as exc:
                log.info("Not onto the list: %s", exc)

    def _list_left(self, plan: dict) -> None:
        """What has no place goes on your list; of today, it goes to tomorrow, and you see that in the plan."""
        if plan["day"] == self.today().isoformat() and plan["left"]:
            plan["items"] += [{**x, "at": END_OF_DAY, "fixed": False, "state": "moved"} for x in plan["left"]]
            rows, plan["left"] = plan["left"], []
            self._save(plan)
            self._onward(rows)
            return
        for x in plan["left"]:
            if not x.get("auto"):
                self._to_list(x["title"])
        if plan["left"]:
            plan["left"] = []
            self._save(plan)

    @_alone
    def drop(self, day: date) -> None:
        self.store.put("dayplans", {k: v for k, v in self.plans().items() if k != day.isoformat()})

    # ---- in words ----

    @staticmethod
    def words(x: dict) -> str:
        return yours(x["title"])

    @staticmethod
    def _names(items: list[dict], most: int = 3) -> str:
        names = [yours(x["title"]) for x in items[:most]] + ([f"{len(items) - most} more"] if len(items) > most else [])
        said = say.and_(names)
        return said[:1].upper() + said[1:]

    def _spoken(self, x: dict) -> str:
        again = x.get("goes", 1)
        long = f" for {how_long(x['minutes'])}" if x["minutes"] >= 45 and x["kind"] in ("focus", "move") else ""
        return f"at {at_clock(x['at'])} {yours(x['title'])}{long}" + (f", in {again} goes" if again > 1 else "")

    def in_a_row(self, items: list[dict], most: int = 7) -> str:
        once: dict[str, dict] = {}
        for x in items:  # something in several goes is said once, where it begins
            key = x.get("whole") or x["id"]
            once[key] = {**once[key], "minutes": once[key]["minutes"] + x["minutes"], "goes": once[key]["goes"] + 1} if key in once else {**x, "goes": 1}
        items = list(once.values())
        told = [self._spoken(x) for x in items[:most]]
        said = say.and_(told) if len(items) <= most else ", ".join(told) + f", and {len(items) - most} more, in the app"
        return f"{said[:1].upper()}{said[1:]}."

    def read(self, plan: dict, out: list[str] | None = None) -> str:
        """The plan as you hear it, with what became of everything that you named."""
        day = date.fromisoformat(plan["day"])
        items = [x for x in plan["items"] if x["state"] == "open"]
        said = [("A chill day with this, sir. " if plan["chill"] else "Okay, sir. ") + (self.in_a_row(items) if items else f"Nothing has its place {self.named(day)} yet."), *self._beside(plan, out)]
        hard = sum(x["minutes"] for x in items if x["kind"] == "focus")
        last = max([x["at"] + x["minutes"] for x in items] + [e["until"] for e in self.events(day)], default=0)
        if hard >= 5 * 60:
            said.append("That is a full day, with breaks between.")
        elif items and last <= 18 * 60 + 30:
            said.append("The evening is yours.")
        return " ".join(said)

    def _beside(self, plan: dict, out: list[str] | None) -> list[str]:
        """What the list itself does not show."""
        day = date.fromisoformat(plan["day"])
        items = [x for x in plan["items"] if x["state"] == "open"]
        events, said = self.events(day), []
        for x in items:
            if other := placing.clash(x, [(e["from"], e["until"], e["title"]) for e in events]):
                said.append(f"Careful: {yours(x['title'])} runs into {yours(other)} in your calendar.")
        if out:
            said.append(f"{self._names([{'title': t} for t in out])} {'is' if len(out) == 1 else 'are'} out.")
        if again := [x for x in placing.whole(items) if x.get("again")]:
            said.append(f"{self._names(again)} {'is' if len(again) == 1 else 'are'} from before.")
        if plan["left"]:
            n = len(plan["left"])
            said.append(f"{self._names(plan['left'])} {'does' if n == 1 else 'do'} not fit in {'today' if day == self.today() else 'one day'}, so {'it goes' if n == 1 else 'they go'} {'to tomorrow' if day == self.today() else 'on your to-do list'}.")
        return said

    def line(self, day: date) -> str:
        """One sentence for the morning, or ""."""
        plan = self.get(day)
        if plan is None:
            return ""
        if plan["chill"] and not any(x["state"] == "open" for x in plan["items"]):
            return "It is your chill day: nothing is planned."
        items = [x for x in plan["items"] if x["state"] == "open"]
        if not items:
            return "Everything that you planned is done." if plan["items"] else ""
        first, more = items[0], len(items) - 1
        if plan.get("alone"):
            return f"As always: {say.and_([self._spoken(x) for x in items[:3]])}."
        return f"You planned {len(items)} thing{'s' if more else ''}: {self._spoken(first)}" + (f", then {yours(items[1]['title'])}" + (f" and {more - 1} more." if more > 1 else ".") if more else ".")

    def count(self, plan: dict) -> tuple[int, int]:
        """(done, planned), each thing once."""
        rows: dict[str, bool] = {}
        for x in plan["items"]:
            if x["state"] != "dropped":
                key = x.get("whole") or x["id"]
                rows[key] = rows.get(key, True) and x["state"] == "done"
        return sum(rows.values()), len(rows)

    def how_it_went(self, asks: bool = False) -> str:
        """For the evening: "You did 4 of the 5 things that you planned. Still open: the gym." ``asks``: it asks for what is open right after, so that is not told twice."""
        plan = self.get(self.today())
        if plan is None:
            return ""
        done, all_ = self.count(plan)
        if not all_:
            return "It was your chill day." if plan["chill"] else ""
        return f"{self._went(plan, done, all_, asks)} {self.habits.proud(plan['day'])}".strip()

    def _went(self, plan: dict, done: int, all_: int, asks: bool = False) -> str:
        if plan.get("alone"):  # nobody planned: only what is there every day
            rest = [x for x in plan["items"] if x["state"] in ("open", "moved")]
            return f"Your daily things: {done} of {all_} done." + (f" Still open: {say.and_([habits.noun(x['title']) for x in rest[:3]])}." if rest and done and not asks else "")
        rest = placing.whole([x for x in plan["items"] if x["state"] in ("open", "moved")])
        if done == all_:
            return f"You did {'the one thing' if all_ == 1 else f'all {all_} things'} that you planned."
        if asks and len(rest) <= len(self.unsure()):
            return f"You did {done} of the {all_} things that you planned." if done else ""
        return (f"You did {done} of the {all_} things that you planned. " if done else "") + f"Still open: {say.and_([yours(x['title']) for x in rest[:3]])}" + (f", and {len(rest) - 3} more." if len(rest) > 3 else ".")

    # ---- "did you do it?", in the evening (app/cloud/ticked.py reads the answer) ----

    def unsure(self) -> list[dict]:
        """What had its time today and nobody ticked, each thing once. Not your DSA problem: that is counted. Not what you put off yourself."""
        plan, now, rows = self.get(self.today()), self.minute(), {}
        for x in (plan or {}).get("items", []):
            if x["state"] == "open" and x.get("auto") != "dsa" and x["at"] is not None:
                rows.setdefault(x.get("whole") or x["id"], []).append(x)
        return placing.whole([x for pieces in rows.values() if all(p["at"] + p["minutes"] <= now for p in pieces) for x in pieces])[:TICKS]

    def asks_back(self) -> bool:
        """Shall the evening call ask what of it is done? Not when you do not want it, or let it pass a few evenings in a row."""
        passed = [d for d in self.store.get("ticks_asked", []) if d != self.today().isoformat()]
        return (self.store.get("evening") or {}).get("ticks", True) and len(passed) < GIVE_UP and bool(self.unsure())

    def asked_back(self) -> None:
        self.store.put("ticks_asked", [*(d for d in self.store.get("ticks_asked", []) if d != self.today().isoformat()), self.today().isoformat()][-GIVE_UP:])

    def did_you(self, items: list[dict], lead: bool = True) -> str:
        names, one = say.and_([yours(x["title"]) for x in items]), len(items) == 1
        return (f"Still open in your plan: {names}. " if lead else "") + ("Did you do it?" if one else "Did you do both, or only one?" if len(items) == 2 else "Did you do them all, or only some?")

    @_alone
    def mark(self, done: list[str], not_: list[str]) -> None:
        """Your answer, for whole things: "done" is ticked, on your list too; the others wait for tomorrow. It may turn round what you said a minute ago."""
        plan = self.get(self.today())
        if plan is None:
            return
        of, gone, ticked = lambda x: x.get("whole") or x["id"], [], set()
        for x in plan["items"]:
            if of(x) in done and x["state"] != "done":
                x |= {"state": "done", "done_at": self.clock()}
                ticked.add(x["title"].lower())
            elif of(x) in not_ and x["state"] != "moved":
                x["state"] = "moved"
                x.pop("done_at", None)
                gone.append(x)
        self.store.put("ticks_asked", [])
        self._save(plan)
        for t in [t for t in self._todo() if t["id"] and t["title"].lower() in ticked]:
            self.watch.finish_task(t["id"])
        back = lambda x: x["title"].lower() in ticked and bool(x.get("again") or x.get("from_today"))  # tomorrow had taken it along already  # noqa: E731
        if (ahead := self.get(self.today() + timedelta(days=1))) and any(back(x) for x in ahead["items"]):
            self._save(ahead | {"items": [x for x in ahead["items"] if not back(x)]})
        self._onward([x | {"from_today": True} for x in placing.whole(gone)])

    def question(self, day: date) -> tuple[str, dict]:
        """What XENIO asks you in the evening, and what a press on its card means."""
        word, old = self.named(day), self.carried(day)
        known = len(self.plans()) >= 2  # by then you know how it goes
        text = (f"What else for {word}, sir?" if old else f"What is the plan for {word}, sir?") if known else f"What do you want to get done {word}, sir? Tell me everything in one go, or say chill day."
        lead = f"I take along what is open: {say.and_([yours(x['title']) for x in old[:3]])}. " if old else ""
        return lead + text, self._ask(day, "tell", f"What do you want to get done {word}?", "You decide", "Chill day")

    @staticmethod
    def _ask(day: date, step: str, text: str, yes: str, no: str) -> dict:
        return {"id": f"Y{secrets.token_hex(5)}", "text": text, "yes": yes, "no": no, "plan": day.isoformat(), "step": step, "title": "Your plan"}

    # ---- the day itself ----

    def _live(self) -> dict | None:
        return self.get(self.today())

    def current(self) -> dict | None:
        """What you are at, by the plan: begun, and not over for longer than a quarter of an hour."""
        now = self.minute()
        return next((x for x in reversed((self._live() or {}).get("items", [])) if x["state"] == "open" and x["at"] <= now < x["at"] + x["minutes"] + 15), None)

    def upcoming(self) -> dict | None:
        now, cur = self.minute(), self.current()
        return next((x for x in (self._live() or {}).get("items", []) if x["state"] == "open" and x is not cur and x["at"] + x["minutes"] > now and (cur is None or x["id"] != cur["id"])), None)

    def find(self, words: str, day: date | None = None) -> dict | None:
        """The open thing that you mean."""
        mean, k = {w for w in _WORDS.findall(words.lower()) if len(w) > 2 and w not in _EMPTY}, habits.key(words)
        items = [x for x in (self.get(day or self.today()) or {}).get("items", []) if x["state"] == "open"]
        hits = [(max(len(mean & set(_WORDS.findall(x["title"].lower()))), int(habits.same(k, habits.key(x["title"])))), x) for x in items]
        best = max((n for n, _ in hits), default=0)
        found = [x for n, x in hits if n == best]
        return found[0] if best and len({x.get("whole") or x["id"] for x in found}) == 1 else None

    def _one(self, item_id: str, day: date | None = None) -> tuple[dict, dict]:
        plan = self.get(day or self.today())
        x = next((x for x in (plan or {}).get("items", []) if x["id"] == item_id), None)
        if plan is None or x is None:
            raise ValueError("that is not in your plan any more")
        return plan, x

    # ---- changing one thing, today's or tomorrow's ----

    def _makes_room(self, plan: dict, x: dict, day: date) -> list[dict]:
        """What stands where ``x`` is now goes to another gap; what you gave a time yourself stays. Back: what found none."""
        hit = [y for y in plan["items"] if y["state"] == "open" and y is not x and not y["fixed"] and y["at"] < x["at"] + x["minutes"] and y["at"] + y["minutes"] > x["at"]]
        plan["items"].sort(key=lambda y: y["at"])
        self._save(plan)
        return self._again(plan, hit, self._begins(plan, day), day) if hit else []

    def _begins(self, plan: dict, day: date) -> int:
        return self.minute() + 5 if day == self.today() else plan["from"] if plan["from"] is not None else placing.START

    @_alone
    def edit(self, day: date, item_id: str, title: str = "", at: int | None = None, minutes: int | None = None) -> str:
        """You change its name, its time or how long it takes."""
        plan, x = self._one(item_id, day)
        if at is not None and at != x["at"]:
            if day == self.today() and at + 5 < self.minute():
                raise ValueError(f"{at_clock(at)} is over for today")
            x |= {"at": at, "fixed": True}
            x.pop("told", None)
        if title := " ".join(clip(title, 80).split()):
            for y in plan["items"]:
                if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"]):
                    y["title"] = title
        if minutes is not None:
            x["minutes"] = max(5, min(600, minutes))
        left = self._makes_room(plan, x, day)
        said = f"{yours(x['title'])[:1].upper()}{yours(x['title'])[1:]}: {at_clock(x['at'])}, {how_long(x['minutes'])}."
        other = next((y["title"] for y in plan["items"] if y["state"] == "open" and y["id"] != x["id"] and y["fixed"] and y["at"] < x["at"] + x["minutes"] and y["at"] + y["minutes"] > x["at"]), "") or placing.clash(x | {"fixed": True}, [(e["from"], e["until"], e["title"]) for e in self.events(day)])
        return said + (f" Careful: that runs into {yours(other)}." if other else "") + (f" {self._names(placing.whole(left))} found no room any more and waits for the day after." if left else "")

    @_alone
    def remove(self, day: date, item_id: str) -> str:
        """Out of this day. ``restore`` brings it back."""
        plan, x = self._one(item_id, day)
        out = [y for y in plan["items"] if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"])]
        plan |= {"items": [y for y in plan["items"] if not any(y is z for z in out)], "out": out}
        self._save(plan)
        return f"{yours(x['title'])[:1].upper()}{yours(x['title'])[1:]} is out."

    @_alone
    def restore(self, day: date) -> str:
        plan = self.get(day)
        if plan is None or not plan.get("out"):
            raise ValueError("there is nothing to bring back")
        out = plan.pop("out")
        plan["items"] = sorted([*plan["items"], *out], key=lambda y: y["at"])
        self._save(plan)
        return f"{yours(out[0]['title'])[:1].upper()}{yours(out[0]['title'])[1:]} is back."

    @_alone
    def add(self, day: date, item: dict) -> str:
        """One more thing in that day, in the next gap that suits it. Raises when there is none."""
        plan = self.get(day) or self.fresh(day)
        x = {k: v for k, v in item.items() if k not in ("whole", "piece", "told", "done_at", "again")} | {"id": secrets.token_hex(3), "at": 0, "fixed": False, "state": "open"}
        before = [dict(y) for y in plan["items"]]
        if any(y["at"] is None for y in before):  # a day that begins with this
            self._put(plan, [y for y in before if y["state"] == "open"])
        if self._again(plan, [x], self._begins(plan, day), day):
            plan["items"] = [y for y in plan["items"] if y["id"] != x["id"]]
            self._save(plan)
            raise ValueError(f"there is no room left {self.named(day)}")
        at = next(y["at"] for y in plan["items"] if y["id"] == x["id"])
        return f"{yours(x['title'])[:1].upper()}{yours(x['title'])[1:]}: {self.named(day)} at {at_clock(at)}."

    @_alone
    def other_day(self, day: date, item_id: str) -> str:
        """Today's to tomorrow, tomorrow's to today."""
        if day == self.today():
            return self.skip(item_id)
        plan, x = self._one(item_id, day)
        said = self.add(self.today(), placing.whole([y for y in plan["items"] if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"])])[0])
        self.remove(day, item_id)
        return said

    def _onward(self, items: list[dict]) -> None:
        """What goes to tomorrow, when tomorrow is planned already. Else the next plan takes it along by itself."""
        day = self.today() + timedelta(days=1)
        plan = self.get(day)
        if plan is None or plan["chill"] or plan.get("alone"):
            return
        for x in items:
            if not x.get("auto") and not any(y["title"].lower() == x["title"].lower() for y in plan["items"]):
                try:
                    self.add(day, x)
                except ValueError:
                    self._to_list(x["title"])

    def _what_next(self) -> str:
        x = self.upcoming()
        if x is None:
            return "Nothing else is planned: the rest of the day is yours."
        return f"Next, {self._spoken(x)}."

    @_alone
    def done(self, item_id: str) -> str:
        plan, x = self._one(item_id)
        if x["state"] != "done":
            x |= {"state": "done", "done_at": self.clock()}
            self._save(plan)
            if all(y["state"] == "done" for y in plan["items"] if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"])):
                task = next((t for t in self._todo() if t["id"] and t["title"].lower() == x["title"].lower()), None)
                if task:
                    self.watch.finish_task(task["id"])
        n = self.habits.streak(self.habits.one(x["habit"])) if x.get("habit") and self.habits.match(x["title"]) else 0
        early, nxt = x["at"] + x["minutes"] - self.minute(), self.upcoming()
        ahead = f" You are {how_long(early - early % 5)} ahead." if nxt and AHEAD_BY <= early <= x["minutes"] and nxt["at"] > self.minute() else ""
        return f"Done: {yours(x['title'])}{f', {n} in a row' if n > 1 else ''}.{ahead} {self._what_next()}"

    @_alone
    def undo(self, item_id: str) -> str:
        plan, x = self._one(item_id)
        x["state"] = "open"
        x.pop("done_at", None)
        self._save(plan)
        return f"Open again: {yours(x['title'])}."

    @_alone
    def skip(self, item_id: str) -> str:
        """Not today."""
        plan, x = self._one(item_id)
        for y in plan["items"]:
            if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"]) and y["state"] == "open":
                y["state"] = "moved"
        self._save(plan)
        self._onward(placing.whole([y for y in plan["items"] if (y.get("whole") or y["id"]) == (x.get("whole") or x["id"])]))
        if x.get("habit"):
            return f"Okay, not today: {yours(x['title'])}. {self._what_next()}"
        return f"Okay, {yours(x['title'])} goes to tomorrow. {self._what_next()}"

    def _again(self, plan: dict, rest: list[dict], from_: int, day: date | None = None) -> list[dict]:
        """Puts the rest of the day once more. Back: what does not fit any more; it goes to the day after."""
        stay = [x for x in plan["items"] if not any(x is y for y in rest)]
        ready = [{**x, "fixed": x["fixed"] and x["at"] >= from_, "part": x["part"] if x["part"] in placing.PARTS and placing.PARTS[x["part"]][1] - from_ >= x["minutes"] else ""} for x in rest]
        busy = [(e["from"], e["until"]) for e in self.events(day or self.today())] + [(x["at"], x["at"] + x["minutes"]) for x in stay if x["state"] == "open"]
        end = max(plan["until"] or placing.END, min(placing.LATEST, from_ + 90))
        placed, left = placing.place(ready, busy, from_, end, self._best())
        plan["items"] = sorted([*stay, *placed, *({**x, "at": y["at"], "state": "moved"} for x in left for y in rest if y["id"] == x["id"])], key=lambda x: x["at"])
        for x in placed:
            x.pop("told", None)
        self._save(plan)
        if left and (day or self.today()) == self.today():
            self._onward(placing.whole(left))
        return left

    def _told_again(self, left: list[dict]) -> str:
        items = [x for x in (self._live() or {}).get("items", []) if x["state"] == "open" and x["at"] + x["minutes"] > self.minute()]
        said = f"Now it goes like this: {say.small(self.in_a_row(items))}" if items else "Nothing else is left for today."
        gone = placing.whole(left)
        return said + (f" {self._names(gone)} {'goes' if len(gone) == 1 else 'go'} to tomorrow." if gone else "")

    @_alone
    def late(self, minutes: int = 0) -> str:
        """You are behind, or have just got up: the rest of the day is put once more, from now on."""
        plan = self._live()
        rest = [x for x in (plan or {}).get("items", []) if x["state"] == "open"]
        if plan is None or not rest:
            return "Nothing is open in your plan for today, so there is nothing to move."
        left = self._again(plan, rest, self.minute() + max(5, minutes))
        return f"No problem, sir. {self._told_again(left)}"

    @_alone
    def more(self, item_id: str, minutes: int = 15) -> str:
        """You need longer: what comes after it makes room."""
        plan, x = self._one(item_id)
        until = max(x["at"] + x["minutes"], self.minute()) + minutes
        x["minutes"] = until - x["at"]
        after = [y for y in plan["items"] if y["state"] == "open" and y is not x and y["at"] >= x["at"]]
        runs_into = any(y["at"] < until + 5 for y in after if not y["fixed"])
        left = self._again(plan, [y for y in after if not y["fixed"]], until + 10) if runs_into else []
        if not runs_into:
            self._save(plan)
        said = f"Okay, until {at_clock(until)}."
        if runs_into:
            said += f" {self._told_again(left)}" if left else f" {self._what_next_after(x)}"
        hit = next((y for y in after if y["fixed"] and y["at"] < until), None) or next(({"title": e["title"]} for e in self.events(self.today()) if e["from"] < until and e["until"] > until), None)
        return said + (f" Careful: that runs into {yours(hit['title'])}." if hit else "")

    def _what_next_after(self, x: dict) -> str:
        nxt = next((y for y in (self._live() or {}).get("items", []) if y["state"] == "open" and y["at"] > x["at"]), None)
        return f"{yours(nxt['title'])[:1].upper()}{yours(nxt['title'])[1:]} moves to {at_clock(nxt['at'])}." if nxt else ""

    @_alone
    def move(self, item_id: str, at: int) -> str:
        """You name another time."""
        plan, x = self._one(item_id)
        x |= {"at": at, "fixed": True}
        x.pop("told", None)
        self._save(plan)
        rest = [y for y in plan["items"] if y["state"] == "open" and y is not x and not y["fixed"] and y["at"] + y["minutes"] > self.minute()]
        hit = any(y["at"] < at + x["minutes"] and y["at"] + y["minutes"] > at for y in rest)
        left = self._again(plan, rest, self.minute() + 5) if hit else []
        plan["items"].sort(key=lambda y: y["at"])
        self._save(plan)
        return f"Okay, {yours(x['title'])} at {at_clock(at)}." + (f" {self._told_again(left)}" if hit else "")

    @_alone
    def later(self, item_id: str) -> str:
        """Not now: the next gap, at least an hour away."""
        plan, x = self._one(item_id)
        x["fixed"] = False
        left = self._again(plan, [x], self.minute() + 60)
        if left:
            return f"There is no room left today, so {yours(x['title'])} goes to tomorrow."
        at = next(y["at"] for y in (self._live() or plan)["items"] if y["id"] == x["id"])
        return f"Okay, {yours(x['title'])} at {at_clock(at)}, then."

    def lighter(self) -> tuple[list[dict], list[dict]]:
        """What would stay and what would go when you are tired."""
        rest = [x for x in (self._live() or {}).get("items", []) if x["state"] == "open"]
        stay = [x for x in rest if x["must"] or x["fixed"] or x.get("auto") == "dsa"]
        stay = stay or rest[:1]
        return stay, [x for x in rest if not any(x is y for y in stay)]

    @_alone
    def easy(self) -> str:
        stay, go = self.lighter()
        plan = self._live()
        if plan is None or not go:
            return "There is nothing that can wait."
        ids = {x["id"] for x in go}
        for x in plan["items"]:
            if x["id"] in ids:
                x["state"] = "moved"
        self._save(plan)
        return f"Then take it easy, sir. {self._names(placing.whole(go))} {'waits' if len(placing.whole(go)) == 1 else 'wait'} until tomorrow. " + (f"Only this stays: {say.small(self.in_a_row(stay))}" if stay else "The rest of the day is yours.")

    def now_what(self) -> str:
        """"What now?", from your plan. "" when there is none."""
        plan = self._live()
        if plan is None:
            return ""
        if plan["chill"] and not any(x["state"] == "open" for x in plan["items"]):
            return "Nothing, sir. It is your chill day."
        x = self.current()
        if x:
            left = x["at"] + x["minutes"] - self.minute()
            return f"By your plan, {yours(x['title'])}" + (f", for {how_long(left)} more. " if left > 0 else ". Its time is over: tell me when it is done, or that you need longer. ") + self._what_next()
        return self._what_next()

    def fits(self, minutes: int) -> str:
        """"I have an hour": the best use of it. Something of today that is not begun, or the list."""
        rest = [x for x in (self._live() or {}).get("items", []) if x["state"] in ("open", "moved") and x["minutes"] <= minutes and not (x["fixed"] and x["at"] > self.minute() + minutes)]
        if rest:
            x = max(rest, key=lambda x: (x["must"], x["kind"] == "focus", x["minutes"]))
            return f"Take {yours(x['title'])}: it needs {how_long(x['minutes'])}, and then it is behind you."
        todo = [t for t in self._todo() if not any(t["title"].lower() == x["title"].lower() for x in (self._live() or {}).get("items", []))]
        if todo:
            return f"From your list: {yours(todo[0]['title'])}. Or rest, sir: nothing in your plan is that short."
        return "Nothing waits that fits. Rest, sir: that is good use of it, too."

    # ---- all day ----

    @_alone
    def step(self, tell) -> None:
        """Says when something begins, once, and ticks off what your Mac saw you finish."""
        plan = self._live() or self._as_always()
        if plan is None:
            return
        self._ticks(plan)
        now = self.minute()
        for x in plan["items"]:
            if x["state"] != "open" or x.get("told") or x["at"] > now:
                continue
            x["told"] = self.clock()
            sent = plan.get("sent", [])
            quiet = self.clock() - plan.get("heard", 0) > 3 * 3600 and len([n for n in sent if n > plan.get("heard", 0)]) >= UNHEARD
            worth = (x["fixed"] or x["must"]) and now - x["at"] <= TELL_WITHIN and len(sent) < NOTES and not quiet and (self.store.get("evening") or {}).get("nudge", True)
            plan["sent"] = [*sent, self.clock()] if worth else sent
            self._save(plan)
            if not worth:  # it stands on your page and in the widget: nobody wants a note for everything
                continue
            before = next((y for y in reversed(plan["items"]) if y["at"] < x["at"] and y["state"] == "open" and y["id"] != x["id"]), None)
            nxt = next((y for y in plan["items"] if y["state"] == "open" and y["at"] > x["at"]), None)
            body = f"Until {at_clock(x['at'] + x['minutes'])}." + (f" Then {self._spoken(nxt)[3:]}." if nxt else " It is the last one for today.") + (f" Is this done: {yours(before['title'])}?" if before else "")
            tell(f"Now: {x['title']}", body, tag=f"{TAG}{x['id']}")

    def _as_always(self) -> dict | None:
        """A day that you did not plan still has your daily things."""
        today = self.today()
        if self.minute() < BEGINS or not self.habits.on(today):
            return None
        plan = self.fresh(today) | {"alone": True}
        plan["items"] = [x for x in plan["items"] if x.get("auto")]  # what else is open waits until you plan again
        return self._save(self._put(plan, plan["items"]) | {"left": []})

    # ---- every day (app/cloud/habits.py) ----

    def _take(self, item: dict, days: list[int]) -> dict:
        h = self.habits.take(item, days, self.plans())
        self.habits.was_asked([item])
        return h

    @_alone
    def every_day(self, items: list[dict], days: list[int]) -> str:
        """From now on these stand in every plan, also in those that are made already."""
        made = [self._take(self._item({**x, "title": habits.plain(x["title"]), "at": x["at"] if x.get("fixed", True) else None}), days) for x in items]
        for h in made:
            self._enter(h)
        return f"Good: {say.and_([habits.noun(h['title']) for h in made])} {self.habits.when(made[0]) if len({self.habits.when(h) for h in made}) == 1 else habits.in_words(days)}, from now on."

    def _enter(self, h: dict) -> None:
        for day in (self.today(), self.today() + timedelta(days=1)):
            plan = self.get(day)
            if plan is None or plan["chill"]:
                continue
            mine = [x for x in plan["items"] if x.get("habit") == h["id"] or not x.get("habit") and (m := self.habits.match(x["title"], day)) and m["id"] == h["id"]]
            for x in mine:
                x |= {"auto": "habit", "habit": h["id"]}
            if mine or day.weekday() not in h["days"]:
                if mine and day.weekday() in h["days"] and h["at"] is not None:
                    for x in mine:
                        if x["state"] == "open" and x["at"] != h["at"] and (day > self.today() or h["at"] > self.minute()):
                            x |= {"at": h["at"], "fixed": True}
                            x.pop("told", None)
                    plan["items"].sort(key=lambda x: x["at"])
                self._save(plan)
                continue
            if day == self.today():
                if h["at"] is None or h["at"] > self.minute():
                    x = self._habit(h) | {"at": h["at"] or 0}
                    self._again(plan, [x], self.minute() + 5)
                    plan["items"] = [y for y in plan["items"] if y["id"] != x["id"] or y["state"] == "open"]  # no room today: from tomorrow on
                    self._save(plan)
            else:
                self._put(plan, placing.whole([*(x for x in plan["items"] if x["state"] == "open"), self._habit(h)]))
                self._save(plan)
                self._list_left(plan)

    @_alone
    def not_daily(self, habit_id: str) -> str:
        h = self.habits.drop(habit_id)
        for day in (self.today(), self.today() + timedelta(days=1)):
            if plan := self.get(day):
                plan["items"] = [x for x in plan["items"] if x.get("habit") != habit_id or x["state"] == "done"]
                self._save(plan)
        return f"Okay, {habits.noun(h['title'])} is not a daily thing any more."

    @_alone
    def change_habit(self, habit_id: str, days: list[int] | None, at: int | None, timed: bool) -> str:
        h = self.habits.one(habit_id)
        new = {**({"days": days} if days else {}), **({"at": at} if timed else {})}
        h = self.habits.change(habit_id, **new)
        for day in (self.today(), self.today() + timedelta(days=1)):
            plan = self.get(day)
            if plan and day.weekday() not in h["days"]:
                plan["items"] = [x for x in plan["items"] if x.get("habit") != habit_id or x["state"] == "done"]
                self._save(plan)
        self._enter(h)
        return f"{habits.noun(h['title'])[:1].upper()}{habits.noun(h['title'])[1:]}: {self.habits.when(h)}."

    def _ticks(self, plan: dict) -> None:
        mac, today = self.store.get("mac") or {}, self.today().isoformat()
        dsa = mac.get("dsa") or {}
        done = {t.lower().rstrip(".") for t in mac.get("finished") or []} if mac.get("finished_day") == today else set()
        done |= {x["title"].lower().rstrip(".") for x in self.store.get("finished", []) if x["day"] == today}
        hit = [x for x in plan["items"] if x["state"] == "open" and (x["title"].lower().rstrip(".") in done or x.get("auto") == "dsa" and dsa.get("done") and dsa.get("day") == today)]
        for x in hit:
            x |= {"state": "done", "done_at": self.clock()}
        if hit:
            self._save(plan)

    def quiet(self) -> bool:
        """Is today a chill day?"""
        return bool((self._live() or {}).get("chill"))

    def acts(self, tag: str) -> list[dict]:
        """The two buttons on the note."""
        plan, item = self._live(), tag.removeprefix(TAG)
        x = next((x for x in (plan or {}).get("items", []) if x["id"] == item and x["state"] == "open"), None)
        return [{"label": "Done", "op": "plan_done", "id": item}, {"label": "Not now", "op": "plan_later", "id": item}] if x else []

    # ---- for the page ----

    def heard(self) -> None:
        """You did something with today's plan, so its notes are wanted."""
        plan = self.get(self.today())
        if plan:
            plan["heard"] = self.clock()
            self._save(plan)

    def shown(self, day: date) -> dict:
        plan = self.get(day)
        rows = [{**{k: x.get(k) for k in ("id", "title", "minutes", "kind", "state", "fixed", "must", "piece", "auto", "habit")}, "at": self.stamp(day, x["at"])} for x in (plan or {}).get("items", []) if x["at"] is not None]
        return {"day": day.isoformat(), "planned": plan is not None, "chill": bool(plan and plan["chill"]), "items": rows, "left": [x["title"] for x in (plan or {}).get("left", [])],
                "events": [{"title": e["title"], "at": self.stamp(day, e["from"]), "until": self.stamp(day, e["until"])} for e in self.events(day)]}

    def week(self, days: int = 7) -> list[dict]:
        """The last days in numbers, the oldest first."""
        out = []
        for back in range(days - 1, -1, -1):
            day = self.today() - timedelta(days=back)
            plan = self.get(day)
            done, all_ = self.count(plan) if plan else (0, 0)
            out.append({"day": day.isoformat(), "planned": plan is not None, "chill": bool(plan and plan["chill"]), "done": done, "all": all_})
        return out

    def state(self) -> dict:
        planned = {x["title"].lower() for p in (self.get(self.today()), self.get(self.today() + timedelta(days=1))) if p for x in p["items"]}
        return {"open": [x["title"] for x in self.carried(self.today() if self.get(self.today()) is None else self.today() + timedelta(days=1))],
                "today": self.shown(self.today()), "tomorrow": self.shown(self.today() + timedelta(days=1)), "week": self.week(), "now": self.clock(), "line": self.line(self.today()), "habits": self.habits.shown(),
                "ask": [habits.noun(x["title"]) for x in self.store.get("plan_offer", [])],
                "todo": [{**t, "planned": t["title"].lower() in planned} for t in self._todo()]}

    def act(self, op: str, p: dict) -> dict:
        """The page's own buttons, and those on a note."""
        asked, item, said, more = str(p.get("day") or "today"), str(p.get("id") or ""), "", {}
        day = next((d for d in (self.today(), self.today() + timedelta(days=1)) if d.isoformat() == asked), None) or self.day_of(asked)
        if op in ("done", "undo", "skip", "later", "more", "late", "easy"):
            self.heard()
        if op in ("done", "undo", "skip", "later"):
            said = getattr(self, op)(item)
        elif op == "edit":
            minutes = p.get("minutes")
            said = self.edit(day, item, str(p.get("title") or ""), _hhmm(p.get("at")), minutes if isinstance(minutes, int) and not isinstance(minutes, bool) else None)
        elif op == "remove":
            said, more = self.remove(day, item), {"undo": day.isoformat()}
        elif op == "restore":
            said = self.restore(day)
        elif op == "other_day":
            said = self.other_day(day, item)
        elif op == "more":
            said = self.more(item)
        elif op == "late":
            minutes = p.get("minutes")
            said = self.late(minutes if isinstance(minutes, int) and 0 <= minutes <= 600 else 0)
        elif op == "easy":
            said = self.easy()
        elif op == "chill":
            said = self.chill(day)
        elif op == "drop":
            self.drop(day)
            said = f"Nothing is planned for {self.named(day)} any more."
        elif op == "suggest":
            said = self.suggest(day) or "Nothing waits on your list. Tell me what you want to do."
        elif op == "tell":
            text = " ".join(str(p.get("text") or "").split())
            if not text:
                raise ValueError("say what you want to get done")
            said, day = self.understand(day, text)
            more = {"day": day.isoformat(), **({"undo": day.isoformat()} if said.endswith(" is out.") and (self.get(day) or {}).get("out") else {})}
        elif op == "habit_add":  # a page from before: its own line for daily things
            text = " ".join(str(p.get("text") or "").split())[:400]
            if not habits.things(text):
                raise ValueError("say what you do every day, like: gym at 6")
            said, _ = self.understand(day, text if habits.days_of(text) else f"every day {text}")
        elif op in ("habit_yes", "habit_no"):
            offers, only = self.store.get("plan_offer", []), p.get("which")
            offers = [x for i, x in enumerate(offers) if not isinstance(only, list) or i in only]
            self.store.put("plan_offer", [])
            said = (self.every_day(offers, habits.ALL) if op == "habit_yes" else "Okay, only this time.") if offers else ""
        elif op == "habit_drop":
            said = self.not_daily(item)
        elif op == "habit_change":
            days = sorted({d for d in p["days"] if isinstance(d, int) and 0 <= d <= 6}) if isinstance(p.get("days"), list) else None
            if days == []:
                raise ValueError("keep one day at least, or take it out")
            said = self.change_habit(item, days, _hhmm(p.get("at")), "at" in p)
        elif op == "todo_add":
            self.watch.add_task(str(p.get("title") or ""))
        elif op == "todo_done":
            self.watch.finish_task(item)
        elif op == "todo_drop":
            self.watch.finish_task(item, did=False)
        elif op == "todo_plan":
            task = next((t for t in self._todo() if t["id"] and t["id"] == item), None)
            if task is None:
                raise ValueError("that is not on your list any more")
            said = self.add(day, self._item({"title": task["title"]}))
        elif op:
            raise ValueError("I do not know that")
        return {**self.state(), "said": said, **more}

    def understand(self, day: date, text: str) -> tuple[str, date]:
        """Whatever you write in the one line of the page: a whole day, one more thing, a change, or something for every day. Back: what to say, and the day it was for."""
        if (words := {w.lower() for w in _NAMES_DAY.findall(text)}) and len({w.replace("tonight", "today") for w in words}) == 1:
            day = self.day_of(words.pop())  # your words count, not what the page showed
        if (m := _PLAN.fullmatch(text)) and _WORDS.search(m["rest"]):
            text = m["rest"].strip(" ,.:;-")
        self.store.put("plan_offer", [])
        if wish := habits.wanted(text):
            return self.every_day([{**x, "fixed": x["at"] is not None} for x in wish[0]], wish[1]), day
        if self.tell(day, text) is None:
            return "I did not get what to plan from that. Say it like: gym at 6, assignment for two hours, call mom.", day
        offers, self.offers = self.offers, []
        if offers:
            self.habits.was_asked(offers)
            self.store.put("plan_offer", offers)
        return self.short, self.told


_ORDER = re.compile(_HEY + r"(?:put|add|set|book|schedule|create|make|move|change|cancel|delete|remove|ask|check|look|start|pause|stop|explain|give|let|read|write|summari[sz]e|translate|fix|build|run|use|mark|note|remember)\b", re.IGNORECASE)
_PAST = re.compile(r"\b(?:went|did|was|were|had|yesterday|used to|if|because)\b", re.IGNORECASE)


def is_day(text: str) -> bool:
    """"Morning jog at 8 and I'm gonna start studying system design": somebody tells their day without saying "plan". Two things at least, and one with a time."""
    if "?" in text or not 6 <= len(text.split()) <= 150 or habits._ELSE.match(text) or _ORDER.match(text) or _PAST.search(text):
        return False
    rows = placing.cut(text)
    known = [x for x in rows if x["kind"] != "light" or re.search(r"\b(?:call|buy|clean|laundry|cook|shop\w*)\b", x["title"], re.IGNORECASE)]
    return len(known) >= 2 and any(x["at"] is not None or x["part"] for x in rows)


def about(text: str, today: bool) -> bool:
    """Is this for the plan? For your Mac, which hands such words to the server. ``today``: there is a plan for today, so "done" and "I am running late" mean something."""
    always = (_PLAN, _CHANGE, _SHOW, _CHILL_DAY, _GOAL, habits.OUT, habits.SHOW)
    return is_day(text) or habits.wanted(text) is not None or any(r.fullmatch(text) for r in (*always, *((_LATE, _EASY, _NEXT, _FREE, _DONE, _LONGER, _NOT_NOW, _TO) if today else ())))


__all__ = ["DayPlan", "TAG", "about", "is_day"]
