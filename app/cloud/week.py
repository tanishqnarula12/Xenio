"""The Sunday review: the evening call on a Sunday tells you the week in about two minutes instead of the day, says what is coming, and asks for the one thing that you want from the next week. A week later
it asks what became of it. Plain code over what the server knows and what your Mac sent: no model, and only what really stands in the record."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from app.cloud.dayplan import DAYS, DayPlan, yours
from app.integrations.base import IntegrationError, clip
from app.mail import say

SUNDAY = 6
GOALS = 12
_LEAD = re.compile(r"^(?:\W*(?:(?:um+|uh+|well|so|okay|ok|yes|yeah|xenio|bro|i think|maybe|my goal (?:is|would be)|(?:the )?goal is|i (?:want|need|would like)(?: to)?|i wanna|i(?:['’]?ll| will)|let(?:['’]?s| me| us)|it(?:['’]?s| is)|to|that i|next week|this week|just)\b))+\W*", re.IGNORECASE)
_SAME = re.compile(r"\W*(?:(?:the|keep|yes|take|it|that)\W+)*(?:same|again|that one)(?:\W+(?:one|again|goal|thing|bro|xenio|please|as before))*\W*", re.IGNORECASE)
_ASKS = re.compile(r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|so|can you|could you|bro|(?:give|tell) me|do|show me)\W+)*(?:(?:my |the |a )?(?:week(?:ly)?|sunday)(?:['’]?s)? (?:review|recap|wrap[- ]?up|summary|report)|how (?:was|did|is) (?:my |the |this )?week(?: go(?:ing)?)?|(?:sum up|review|wrap up) (?:my |the |this )?week"
                   r"|what (?:did|have) i (?:do|done|get done|achieved?) (?:this|in the last|last) week)(?:\W+(?:please|bro|xenio|sir|so far))*\W*", re.IGNORECASE)


def _n(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


class Week:
    def __init__(self, store, room, watch, calendar, plan: DayPlan, clock):
        self.store, self.room, self.watch, self.calendar, self.plan, self.clock = store, room, watch, calendar, plan, clock

    def due(self) -> bool:
        """Is this the evening for it?"""
        return self.room.now().weekday() == SUNDAY and (self.store.get("evening") or {}).get("week", True)

    @staticmethod
    def asked(text: str) -> bool:
        return bool(_ASKS.fullmatch(text))

    # ---- the goal ----

    def _monday(self) -> str:
        """The week that a goal is for: the coming one, from Sunday on."""
        now = self.room.now().date()
        return (now + timedelta(days=1) if now.weekday() == SUNDAY else now - timedelta(days=now.weekday())).isoformat()

    def goals(self) -> list[dict]:
        kept = self.store.get("goals", [])
        return kept if isinstance(kept, list) else []

    def goal(self) -> dict | None:
        """This week's."""
        return next((g for g in reversed(self.goals()) if g["week"] == self._monday()), None)

    def before(self) -> dict | None:
        """The one from the week that ends."""
        monday = self._monday()
        return next((g for g in reversed(self.goals()) if g["week"] < monday), None)

    def set_goal(self, text: str) -> str:
        old = self.before()
        if old and _SAME.fullmatch(text):
            text = old["text"]
        goal = clip(" ".join(_LEAD.sub("", text).split()).rstrip(" .!?,"), 140) or clip(text, 140)
        goal = goal[:1].upper() + goal[1:]
        self.store.put("goals", [*(g for g in self.goals() if g["week"] != self._monday()), {"text": goal, "week": self._monday(), "made": self.clock(), "done": None}][-GOALS:])
        return goal

    def tick(self, done: bool) -> None:
        """You press it on the page."""
        if goal := self.goal() or self.before():
            self.store.put("goals", [{**g, "done": done} if g["week"] == goal["week"] else g for g in self.goals()])

    def questions(self) -> list[dict]:
        """For the end of the Sunday call: one."""
        return [{"do": "goal", "id": self._monday(), "title": "Your goal"}] if self.due() and self.goal() is None else []

    def question(self) -> tuple[str, dict]:
        old = self.before()
        lead = f"Last week you wanted this: {yours(old['text'])}. " if old and not old["done"] else ""
        return f"{lead}What is the one thing for next week, sir?", {"id": f"G{int(self.clock())}", "text": "The one thing for next week?", "yes": "Later", "no": "No goal", "goal": True, "title": "Your goal"}

    # ---- the week ----

    def _dsa(self) -> str:
        dsa = (self.store.get("mac") or {}).get("dsa") or {}
        week = dsa.get("week") if isinstance(dsa.get("week"), dict) else {}
        said = []
        if week.get("solved"):
            before = week.get("before")
            more = "" if before is None else f", {abs(week['solved'] - before)} {'more' if week['solved'] > before else 'fewer'} than the week before" if week["solved"] != before else ", the same as the week before"
            said.append(f"You solved {_n(week['solved'], 'DSA problem')} on {_n(week.get('days') or 1, 'day')}{more}.")
        elif week:
            said.append("No DSA problem this week.")
        if dsa.get("streak"):
            said.append(f"Your streak stands at {_n(int(dsa['streak']), 'day')}.")
        if week.get("score") is not None:
            change = week.get("change") or 0
            said.append(f"Your discipline is {week['score']} of 100" + (f", {'up' if change > 0 else 'down'} {abs(change)}." if change else "."))
        if week.get("pattern"):
            said.append(f"One pattern: {say.full(week['pattern'])}")
        return " ".join(said)

    def _plans(self) -> str:
        rows = [d for d in self.plan.week() if d["planned"] and d["all"]]
        if not rows:
            return ""
        done, all_ = sum(d["done"] for d in rows), sum(d["all"] for d in rows)
        said = f"You planned {_n(len(rows), 'day')} and did {done} of {_n(all_, 'thing')}."
        best = max(rows, key=lambda d: (d["done"] / d["all"], d["done"]))
        if len(rows) >= 3 and best["done"] >= 2 and sum(d["done"] / d["all"] == best["done"] / best["all"] and d["done"] == best["done"] for d in rows) == 1:
            said += f" {DAYS[datetime.fromisoformat(best['day']).weekday()].capitalize()} was your best day."
        slips: dict[str, int] = {}
        for d in rows:
            plan = self.plan.plans().get(d["day"]) or {"items": []}
            for title in {x["title"].lower() for x in plan["items"] if x["state"] in ("open", "moved")}:
                slips[title] = slips.get(title, 0) + 1
        worst = max(slips, key=lambda t: slips[t], default="")
        if worst and slips[worst] >= 3:
            said += f" What slipped the most is {yours(worst)}, {slips[worst]} times: make it smaller, or put it first."
        return said

    def _mail(self) -> list[str]:
        if not self.store.settings()["on"]:
            return []
        since, out = self.room.outreach.midnight(6), []
        if recap := self.room.outreach.recap(since):
            out.append(recap)
        n = self.store._all("SELECT COUNT(*) n, SUM(importance IN ('urgent','important')) big FROM mail WHERE did NOT IN ('before','bounced') AND at>=?", since)[0]
        if n["n"] >= 10:
            out.append(f"I went through {n['n']} mails for you, {n['big'] or 'none'} of them important.")
        had = self.store._all("SELECT what, who FROM dates WHERE state='fixed' AND whole=0 AND what!='Due' AND start>=? AND start<? ORDER BY start LIMIT 4", since, self.clock())
        if had:
            out.append(f"You had {say.and_([say.small(x['what']) + ' with ' + x['who'] for x in had])}.")
        return out

    def _practised(self) -> str:
        since = self.room.outreach.midnight(6)
        rounds = [r for x in self.store.get("preps", {}).values() for r in x.get("rounds") or [] if r["at"] >= since]
        return f"You practised {_n(len(rounds), 'interview')}, the best one with {max(r['score'] for r in rounds)} of 10." if rounds else ""

    def ahead(self) -> list[str]:
        """The seven days from tomorrow on."""
        now, out = self.room.now(), []
        try:
            events = [e for e in self.calendar.events("next 7 days", 40, now).get("events") or [] if not e.get("all_day")]
        except IntegrationError:
            events = []
        rows = []
        for e in events:
            try:
                at = datetime.fromisoformat(str(e.get("start"))).timestamp()
            except ValueError:
                continue
            if datetime.fromtimestamp(at, now.tzinfo).date() > now.date():
                rows.append((at, clip(e.get("title"), 60)))
        rows.sort()
        if rows:
            names = [f"{title.rstrip('.')} {'' if (when := say.when(at, False, now)).startswith('tomorrow') else 'on '}{when}" for at, title in rows[:3]]
            out.append(f"Next week has {_n(len(rows), 'thing')} in your calendar{': ' if len(rows) <= 3 else ', first '}{say.and_(names)}.")
        else:
            out.append("Nothing in your calendar has a time next week.")
        until = (now.date() + timedelta(days=7)).isoformat()
        if due := [t["title"].rstrip(".") for t in self.watch.tasks() if t["due"] and t["due"][:10] <= until]:
            out.append(f"Due by then: {say.and_(due[:4])}.")
        return out

    def lines(self) -> list[str]:
        """The week in sentences."""
        mac = self.store.get("mac") or {}
        n = int(mac.get("finished_week") or 0) if mac.get("finished_day") else 0
        done = [self._dsa(), self._plans(), f"You ticked off {_n(n, 'thing')} on your list." if n else "", *self._mail(), self._practised()]
        done = [x for x in done if x]
        goal = self.goal() if not self.due() else None
        return [*(done or ["I have nothing on the record for this week yet."]), *([f"Your goal is: {yours(goal['text'])}."] if goal else []), *self.ahead()]


__all__ = ["Week"]
