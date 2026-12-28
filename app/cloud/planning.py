"""Talking about your plan: the evening's question and your answer to it, and what you say about the day while it goes on (app/cloud/dayplan.py). Part of Talk (app/cloud/talk.py)."""

from __future__ import annotations

import logging
import re
from datetime import date

from app.cloud import dayplan as words
from app.cloud import goodbye, habits, ticked
from app.cloud.dayplan import DayPlan, minutes_of
from app.cloud.week import Week
from app.foundry.messages import neutral
from app.mail import reader
from app.mail.rules import inside

log = logging.getLogger("xenio.cloud")

_THINGS = re.compile(r"\w{3,}")
FRESH = 300  # seconds
_DIFFERENT = re.compile(r"\b(?:no|not|without|add|also|and|move|change|make|put|take|remove|drop|instead|earlier|later|longer|shorter|swap|first|forgot|forget|at \d|nahi|bhi)\b", re.IGNORECASE)


class Planning:
    plan: DayPlan
    _made: tuple[float, date] = (0.0, date.min)
    _ticked: tuple[float, list[dict]] = (0.0, [])
    _mac_asked: tuple[float, dict] | None = None
    week: Week

    # ---- the evening's questions ----

    def _plan_items(self, evening: bool) -> list[dict]:
        """What a round asks at its end: last week's goal, the next one, and tomorrow."""
        day = self.plan.next_day()
        goals = self.week.questions() if evening else []
        return [*goals, *([{"do": "plan", "id": day.isoformat(), "title": "Your plan"}] if evening and self.plan.asks() else [])]

    # ---- "did you do it?" (app/cloud/ticked.py) ----

    def _asks_went(self, item: dict, step: str = "all") -> tuple[str, dict]:
        rows = self.plan.unsure()
        names, one = ", ".join(words.yours(x["title"]) for x in rows), len(rows) == 1
        ask = {"id": f"{item['id']}{int(self.room.clock())}", "text": f"Done today? {names[:1].upper()}{names[1:]}", "yes": "Done" if one else "All done", "no": "Not today" if one else "None of it", "went": item["id"], "step": step, "title": "Your day",
               "things": [{"id": x["id"], "title": x["title"], "habit": bool(x.get("habit"))} for x in rows]}
        return self.plan.did_you(rows), ask

    def _says_went(self, text: str) -> bool:
        """"All done", "nothing": to "did you do them all?" that is an answer, and not the end of the call."""
        asked = self._asked() or {}
        return bool(asked.get("went")) and (ticked.some(text) and not goodbye.leaves(text) or ticked.read(text, [x["title"] for x in asked["things"]]) is not None)

    def _answers_went(self, turn, asked: dict, text: str) -> str:
        """What you did of it. "": you want something else."""
        things = asked["things"]
        if ticked.ENOUGH.fullmatch(text):
            self.evening.set(ticks=False)
            self._close(asked)
            return self._did(turn, "No more questions about what you got done", "Okay, I do not ask that any more. You can switch it on again under This app.")
        if ticked.other(text):
            return ""
        if ticked.nothing(text):
            return "Okay."
        if asked["step"] == "all" and len(things) > 1 and ticked.some(text):
            return self._which(turn, asked, "Which ones did you do?")
        got = ticked.read(text, [x["title"] for x in things]) or (ticked.Answer(not_=set(range(len(things)))) if ticked.some(text) else None)
        if got is None or not got.sure:
            try:
                name = (self.store.settings()["name"] or "The user").split()[0]
                said = reader._ask(self.room.model(), [{"role": "system", "content": ticked.ASK.format(name=name, things="\n".join(f"{i}. {neutral(x['title'])}" for i, x in enumerate(things, 1)))}, {"role": "user", "content": f"<said>\n{inside(text[:600])}\n</said>"}], 200)
            except Exception as exc:  # noqa: BLE001 - nothing is ticked on a guess
                log.info("An answer about the day could not be read: %s", type(exc).__name__)
                if asked["step"] == "which":
                    self._close(asked)
                    return "I could not follow that, so I leave it open. You can tick it in the app."
                return self._which(turn, asked, "I did not get that. Which ones did you do?" if len(things) > 1 else "I did not get that. Did you do it, yes or no?")
            later, got = got.later if got else set(), ticked.checked(said, len(things))
            if got is None:
                return ""
            got.done, got.not_, got.later = got.done - later, got.not_ - later, later
        self._close(asked)
        return self._went_so(turn, things, got)

    def _which(self, turn, asked: dict, text: str) -> str:
        self.store.put("talk", [{**m, "ask": None} if (m.get("ask") or {}).get("id") == asked["id"] else m for m in self.store.get("talk", [])])
        turn.ask = {**asked, "id": f"{asked['id']}w", "step": "which"}
        return text

    def _settle_went(self, turn, asked: dict, yes: bool) -> str:
        """A press on the card."""
        every = set(range(len(asked["things"])))
        return self._went_so(turn, asked["things"], ticked.Answer(done=every) if yes else ticked.Answer(not_=every))

    def _went_so(self, turn, things: list[dict], got: ticked.Answer) -> str:
        of = lambda which: [x for i, x in enumerate(things) if i in which]  # noqa: E731
        said_of = lambda rows: words.say.and_([words.yours(x["title"]) for x in rows])  # noqa: E731
        done, not_, later = of(got.done), of(got.not_), of(got.later)
        self.plan.mark([x["id"] for x in done], [x["id"] for x in not_])
        self._ticked = (self.room.clock(), things)
        told = turn.call and any(i["do"] == "plan" for i in (self._round or {}).get("left", []))  # the next question says what it takes along
        out, open_ = [], [x for x in things if x not in done and x not in not_ and x not in later]
        if done:
            turn.did.append(f"Done: {', '.join(x['title'] for x in done)}")
            out.append(f"Well done, sir. {'Both' if len(done) == 2 else f'All {len(done)}'} are ticked." if len(done) == len(things) > 1 else f"{'Good, t' if len(things) == 1 else 'T'}icked: {said_of(done)}.")
        if not_:
            turn.did.append(f"Not today: {', '.join(x['title'] for x in not_)}")
            go = [x for x in not_ if not x["habit"]]
            out.append(f"No problem, {said_of(go)} {'goes' if len(go) == 1 else 'go'} to tomorrow." if go and not told else "Okay, no problem." if not done else "")
        if later:
            one = len(later) == 1
            out.append(f"{words.capital(said_of(later))} {'stays' if one else 'stay'} open: tell me when {'it is' if one else 'they are'} done.")
        if open_ and not told:
            out.append(f"I leave {said_of(open_)} open.")
        return " ".join(x for x in out if x)

    def _ticks_again(self, turn, text: str) -> str:
        """"Wait, I did the gym too", some minutes after you answered."""
        at, things = self._ticked
        if not things or self.room.clock() - at > FRESH or (got := ticked.corrects(text, [x["title"] for x in things])) is None:
            return ""
        return self._went_so(turn, [x for i, x in enumerate(things) if i in got.named()], ticked.Answer(*({n for n, i in enumerate(sorted(got.named())) if i in side} for side in (got.done, got.not_, got.later))))

    def _answers_plan(self, turn, asked: dict, text: str) -> str:
        """Your own words after XENIO asked for the day, or after it read the plan to you. "": it was something else."""
        if asked.get("goal"):
            return self._answers_goal(turn, asked, text)
        if asked.get("habit"):
            return self._answers_habit(turn, asked, text)
        day = date.fromisoformat(asked["plan"])
        if asked["step"] == "easy":
            return ""
        if words._DECIDE.fullmatch(text):
            return self._settle(turn, asked, True) if asked["step"] == "tell" else ""
        said = self.plan.tell(day, text)
        if said is None:
            return ""
        self._close(asked)
        return self._after_plan(turn, day, said)

    def _says_chill(self, text: str) -> bool:
        """"Nothing", to "what is the plan for tomorrow?": a chill day, and not the end of the call."""
        return bool((self._asked() or {}).get("plan")) and bool(words._CHILLS.fullmatch(text))

    def _close(self, asked: dict) -> None:
        """This question is answered: its card goes."""
        self.store.put("talk", [{**m, "ask": None} if (m.get("ask") or {}).get("id") == asked["id"] else m for m in self.store.get("talk", [])])
        self._was_asked(asked, True)

    def _after_plan(self, turn, day: date, said: str) -> str:
        """It is kept as you said it: no second question. For some minutes after, whatever you say about it changes it."""
        plan = self.plan.get(day)
        turn.did.append(f"{self.plan.named(day).capitalize()}: {'a chill day' if plan and plan['chill'] and not plan['items'] else 'planned'}")
        self._made = (self.room.clock(), day)
        self._wake_again()
        offers, self.plan.offers = self.plan.offers, []
        if not offers:
            return said
        self.plan.habits.was_asked(offers)  # once, whatever you say to it
        if (r := self._round) and turn.call:
            r["left"].insert(0, {"do": "habit", "id": f"habit{int(self.room.clock())}", "offers": offers})
            return said
        text, turn.ask = habits.Habits.question(offers)
        return f"{said} {text}"

    def _answers_habit(self, turn, asked: dict, text: str) -> str:
        """"Yes, but not on Sunday", "only on weekdays"."""
        days = habits.days_of(text, loose=True)
        if days is None or text.rstrip().endswith("?") or len(text.split()) > 14:
            return ""
        self._close(asked)
        return self._daily_now(turn, asked["habit"], days)

    def _settle_habit(self, turn, asked: dict, yes: bool) -> str:
        return self._daily_now(turn, asked["habit"], habits.ALL) if yes else "Okay, only this time."

    def _daily_now(self, turn, items: list[dict], days: list[int]) -> str:
        said = self.plan.every_day(items, days)
        self._wake_again()
        return self._did(turn, "Your daily things", said)

    def _about_habits(self, turn, text: str) -> str:
        """"Gym every day at 6", "take the gym out of my routine", "what is my routine?"."""
        plan = self.plan
        if words._PLAN.fullmatch(text):
            return ""
        if m := habits.OUT.fullmatch(text):
            h = plan.habits.match(m["a"] or m["b"] or m["c"])
            return self._did(turn, "Not every day any more", plan.not_daily(h["id"])) if h else "That is not one of your daily things."
        if habits.SHOW.fullmatch(text):
            return plan.habits.in_a_row()
        if wish := habits.wanted(text):
            try:
                return self._daily_now(turn, [{**x, "fixed": x["at"] is not None} for x in wish[0]], wish[1])
            except ValueError as exc:
                return f"That did not work: {exc}."
        return ""

    def _changes_it(self, turn, text: str) -> str:
        """"No, the gym at seven", right after you heard the plan."""
        at, day = self._made
        if self.room.clock() - at > FRESH or not _DIFFERENT.search(text) or text.rstrip().endswith("?") or self.plan.get(day) is None:
            return ""
        said = self.plan.tell(day, text)
        return self._after_plan(turn, day, said) if said else ""

    def _wake_again(self) -> None:
        """The day begins with your plan now, so "shall I wake you?" is asked anew."""
        if r := self._round:
            if (r["now"] or {}).get("do") == "wake":
                r["now"] = None
            r["left"] = [i for i in r["left"] if i["do"] != "wake"] + ([wake] if r["evening"] and (wake := self.evening.wake()) else [])

    def _settle_plan(self, turn, asked: dict, yes: bool) -> str:
        """Your yes or no, or a press on the card."""
        day, step = date.fromisoformat(asked["plan"]), asked["step"]
        if step == "easy":
            return self._did(turn, "The rest of today is lighter", self.plan.easy()) if yes else "Okay, it stays as it is."
        if not yes:
            return self._after_plan(turn, day, self.plan.chill(day))
        if said := self.plan.suggest(day):
            return self._after_plan(turn, day, said)
        return "Nothing waits on your list, so I leave the day free. Tell me when something comes up."

    @staticmethod
    def _did(turn, did: str, said: str) -> str:
        turn.did.append(did)
        return said

    # ---- goals, on Sundays (app/cloud/week.py) ----

    def _answers_goal(self, turn, asked: dict, text: str) -> str:
        if len(_THINGS.findall(text)) < 1 or text.rstrip().endswith("?"):
            return ""
        goal = self.week.set_goal(text)
        self._close(asked)
        return self._did(turn, f"Your goal for the week: {goal}", f"Good: {words.yours(goal)}.")

    @staticmethod
    def _settle_goal(yes: bool) -> str:
        return "Then tell me when you know it: my goal this week is, and so on." if yes else "Okay, no goal."

    # ---- in between ----

    def _about_plan(self, turn, text: str) -> str:
        """"Plan tomorrow", "what's my plan?", "I am running late", "done with the gym"; else "". Only the making of a plan asks a model."""
        plan = self.plan
        if said := self._about_habits(turn, text):
            return said
        if m := words._CHILL_DAY.fullmatch(text):
            day = plan.day_of(m["d"] or m["d2"])
            return self._after_plan(turn, day, plan.chill(day))
        if m := words._PLAN.fullmatch(text):
            lead = words._FILLER.match(m["rest"])
            day, rest = plan.day_of(m["d1"] or m["d2"] or m["d3"] or (lead["d"] if lead else None)), m["rest"][lead.end() if lead else 0:].strip()
            return self._tell_plan(turn, day, rest) if _THINGS.search(rest) else self._ask_plan(turn, day)
        if words.is_day(text):
            day = plan.day_of(named[1] if len(named := words._NAMES_DAY.split(text)) == 3 else None)
            said = plan.tell(day, text)
            if said is not None:
                return self._after_plan(turn, plan.told, said)
        if words._CHANGE.fullmatch(text):
            day = plan.day_of("tomorrow" if re.search(r"\btomorrow", text, re.IGNORECASE) else "today" if re.search(r"\btoday", text, re.IGNORECASE) or plan.get(plan.today()) and not plan.get(plan.next_day()) else None)
            rest = re.sub(r"^\W*(?:change|update|edit) .{0,20}?plan\b(?: for (?:today|tomorrow))?", "", text, flags=re.IGNORECASE).strip(" ,.:;-")
            return self._tell_plan(turn, day, rest) if rest else self._ask_plan(turn, day)
        if m := words._SHOW.fullmatch(text):
            day = plan.day_of(m["d"] or ("tomorrow" if re.search(r"\btomorrow", text, re.IGNORECASE) else "today" if re.search(r"\btoday", text, re.IGNORECASE) or plan.get(plan.today()) and self.room.now().hour < 20 else None))
            there = plan.get(day)
            if there is None:
                return self._ask_plan(turn, day)
            if there["chill"] and not there["items"]:
                return f"{plan.named(day).capitalize()} is your chill day: nothing is planned."
            open_ = [x for x in there["items"] if x["state"] == "open"]
            done, all_ = plan.count(there)
            return (f"{done} of {all_} done. " if done else "") + (plan.in_a_row(open_) if open_ else "Nothing is open any more.")
        if m := words._GOAL.fullmatch(text):
            return self._did(turn, f"Your goal for the week: {(goal := self.week.set_goal(m['goal']))}", f"Good: {words.yours(goal)}.")
        if self.week.asked(text):
            return " ".join(self.week.lines())
        if plan.get(plan.today()) is None:
            return ""
        return self._during(turn, text)

    def _during(self, turn, text: str) -> str:
        """About today, while it goes on."""
        plan = self.plan
        said = self._today(turn, text)
        if said:
            plan.heard()
        return said

    def _today(self, turn, text: str) -> str:
        plan = self.plan
        if m := words._LATE.fullmatch(text):
            if plan.quiet() and not plan.upcoming():
                return ""
            return self._did(turn, "The rest of today is put again", plan.late(minutes_of(m)))
        if words._EASY.fullmatch(text):
            stay, go = plan.lighter()
            if not go:
                return ""
            gone = [words.yours(x["title"]) for x in words.placing.whole(go)]
            turn.ask = plan._ask(plan.today(), "easy", "Make the rest of today lighter?", "Yes, lighter", "Keep it")
            keep = f" and keep only {words.say.and_([words.yours(x['title']) for x in words.placing.whole(stay)][:3])}" if stay else ""
            return f"Then let us make today lighter: I would move {words.say.and_(gone[:4])} to tomorrow{keep}. Shall I?"
        if words._NEXT.fullmatch(text):
            return plan.now_what()
        if m := words._FREE.fullmatch(text):
            return plan.fits(minutes_of(m))
        if m := words._DONE.fullmatch(text):
            what = (m["what"] or m["what2"] or m["what3"] or "").strip()
            x = plan.find(what) if len(what) > 2 else plan.current()
            if x is not None:
                return self._did(turn, f"Done: {x['title']}", plan.done(x["id"]))
        if (m := words._LONGER.fullmatch(text)) and re.search(r"more|longer|another|need|give|not|want|take", text, re.IGNORECASE):
            if (x := plan.current()) is not None:
                return self._did(turn, f"More time for {x['title']}", plan.more(x["id"], minutes_of(m) or 15))
        if (m := words._TO.fullmatch(text)) and int(m["h"]) < 24 and (x := plan.find(m["what"])) is not None:
            at = words.placing.hour(int(m["h"]), int(m["m"] or 0), m["half"] or "")
            return self._did(turn, f"{x['title']}: {words.at_clock(at)}", plan.move(x["id"], at))
        if m := words._NOT_NOW.fullmatch(text):
            x = plan.find(m["what"] or m["what2"] or "") if m["what"] or m["what2"] else plan.current()
            if x is not None:
                away = m["day"] or m["day2"]
                return self._did(turn, f"{x['title']}: {'tomorrow' if away else 'later'}", plan.skip(x["id"]) if away else plan.later(x["id"]))
        return ""

    def on_the_mac(self, turn, text: str, yes: bool | None) -> dict:
        """What you say about the plan in the chat of your Mac. ``yes``: it was a plain yes or no. "open": what you say next may still be about it."""
        at, asked = self._mac_asked or (0.0, {})
        self._mac_asked, said = None, ""
        if asked and self.room.clock() - at < FRESH:
            settle = self._settle_habit if asked.get("habit") else self._settle_plan
            said = settle(turn, asked, yes) if yes is not None else self._answers_plan(turn, asked, text)
        said = said or self._about_plan(turn, text) or self._changes_it(turn, text)
        if turn.ask:
            self._mac_asked = self.room.clock(), turn.ask
        return {"said": said, "open": bool(said) and (bool(turn.ask) or self.room.clock() - self._made[0] < FRESH)}

    def _ask_plan(self, turn, day: date) -> str:
        text, turn.ask = self.plan.question(day)
        if self.plan.get(day):
            items = [x for x in (self.plan.get(day) or {}).get("items", []) if x["state"] == "open"]
            turn.ask = self.plan._ask(day, "tell", "What should be different?", "You decide", "Chill day")
            return (f"{self.plan.in_a_row(items)} " if items else "") + "What should be different?"
        return text

    def _tell_plan(self, turn, day: date, rest: str) -> str:
        said = self.plan.tell(day, rest)
        return self._ask_plan(turn, day) if said is None else self._after_plan(turn, self.plan.told, said)

