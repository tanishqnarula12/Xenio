"""The evening call: once a day, at the time you chose, XENIO tells you what got done, what is first tomorrow and what still waits for your word, and offers to wake
you. Plain code over what the server knows already: no model, so it costs nothing and never says what did not happen. Settling what waits is the same round as in
every other call (app/cloud/agenda.py)."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta

from app.cloud.watch import _often, _stamp
from app.integrations.base import IntegrationError, clip
from app.mail import aloud, say
from app.mail.digest import counted

log = logging.getLogger("xenio.cloud")

AT = "21:30"  # until you say when
EARLIEST, LATEST = "17:00", "23:30"
WAITS = 90 * 60  # it waits for the end of what you are in, so long; then it is a note, not a call
JUST_TALKED = 180
WAKE_FROM, WAKE_UNTIL, BEFORE = 5, 12, 60  # hours in which a day may begin for you to be woken, and minutes before it
_AFTER = re.compile(r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|so|can you|could you|bro|let(?:['’]?s| us)|(?:give|tell) me|do)\W+)*(?:(?:my |the |a |an )?(?:evening |day(?:['’]s)? |daily )?(?:wrap[- ]?up|round[- ]?up)(?: (?:of )?(?:my |the )?(?:day|today|evening))?|wrap (?:up )?(?:my |the )?(?:day|today)(?: up)?"
                    r"|sum(?:mari[sz]e|marise|mary| up)(?: of)?(?: my| the)? (?:day|today)|how (?:was|did) (?:my |the )?(?:day|today)(?: go)?|what (?:did|have) (?:i|we)(?: all)? (?:get done|gotten done|got done|do|done|finish(?:ed)?|achieve[d]?) today|what (?:got|was) done today|what happened today)"
                    r"(?:\W+(?:please|bro|xenio|sir|now|today))*\W*", re.IGNORECASE)
_NIGHT = re.compile(r"\W*(?:(?:okay|ok|alright|thanks|thank you|bye|hey|xenio|bro|and|i(?:['’]?m| am) (?:going|off) to (?:bed|sleep)(?: now)?)\W+)*(?:good ?night|shubh ratri|i(?:['’]?m| am) (?:going|off) to (?:bed|sleep))(?:\W+(?:now|xenio|bro|sir|then|bye))*\W*", re.IGNORECASE)
_CLOCK = re.compile(r"\W*(?:(?:yes|yeah|no|nope|ok(?:ay)?|sure|please|but|make it|wake me|call me|better|rather|do it|haan?|nahi+n?|up|in the morning|tomorrow)\W+)*(?:at |by |around )?(?P<h>\d{1,2})(?:[:. ](?P<m>[0-5]\d))?\s*(?P<half>[ap]\.?m\.?)?(?: ?o['’]?clock)?"
                    r"(?:\W+(?:please|instead|bro|xenio|sir|in the morning|then|baje))*\W*", re.IGNORECASE)
_THIS = re.compile(r"\b(?:(?:evening|nightly|night|wrap[- ]?up) calls?|(?:call|ring|phone)(?:ing|s)? me (?:up )?(?:\w+ ){0,2}?(?:(?:in|for) the (?:evenings|(?:evening )?wrap[- ]?up)|every (?:evening|night)|(?:in the evening|at night) (?:again|any ?more|every day)))\b")
_NO_MORE = re.compile(r"\b(?:stop|no more|no|don['’]?t|do not|never|without|off|cancel|disable|end|remove|not)\b")
_AGAIN = re.compile(r"\b(?:on|again|back|enable|start|resume|want|do|have|bring)\b")
_ASKS = re.compile(r"\W*(?:(?:hey|xenio|ok(?:ay)?|and|so)\W+)*(?:when|what|why|how|is|are|did|does|do you|will|who)\b")
_EVERY = re.compile(r"\b(?:at|to|by|for|around)\s+(?:(?P<part>quarter|half) (?P<side>to|past) )?(?P<h>\d{1,2})(?::(?P<m>[0-5]\d))?\b(?! ?(?:minutes?|hours?|days?|things?|am\b|a\.m))")
_WORDS = {w: str(n) for n, w in enumerate("three four five six seven eight nine ten eleven".split(), 3)} | {"fifteen": "15", "thirty": "30"}
_TOMORROW = re.compile(r"^Tomorrow: (-?\d+) to (-?\d+)°C, ([^,\n]+?)(?:, chance of rain (\d+)%)?\.$", re.MULTILINE)


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _digits(text: str) -> str:
    """"Seven thirty" and "half past seven" as people type them."""
    text = re.sub(r"\b[a-z]+\b", lambda w: _WORDS.get(w[0], w[0]), text.lower())
    return re.sub(r"\b(\d{1,2})[ .](15|30|45)\b", r"\1:\2", text)


def order(text: str) -> tuple[bool | None, str] | None:
    """What you want of the evening call: ("on", "at"). A model is not asked: it said "they are off" without doing it. None: you want something else, or the time is not clear."""
    text = _digits(text)
    if not _THIS.search(text) or _ASKS.match(text):
        return None
    m = _EVERY.search(text)
    if m:
        half = 30 if m["part"] == "half" else 15 if m["part"] else int(m["m"] or 0)
        at = (int(m["h"]) % 12 + 12 if int(m["h"]) < 12 else int(m["h"])) * 60 + (-half if m["side"] == "to" else half)
        return True, f"{at // 60:02d}:{at % 60:02d}"
    if re.search(r"\d", text):
        return None
    return (False, "") if _NO_MORE.search(text) else (True, "") if _AGAIN.search(text) else None


def wakes_at(asked: dict, text: str, zone) -> float | None:
    """"No, at seven thirty" to "shall I wake you at eight?": that time, on that morning."""
    m = _CLOCK.fullmatch(re.sub(r"\bhalf past (\d+)", r"\1:30", _digits(text)))
    if not m or not 3 <= int(m["h"]) < WAKE_UNTIL or (m["half"] or "a").startswith("p"):
        return None
    return datetime.fromtimestamp(asked["at"], zone).replace(hour=int(m["h"]), minute=int(m["m"] or 0)).timestamp()


class Evening:
    def __init__(self, store, room, watch, calendar, clock: Callable[[], float]):
        self.store, self.room, self.watch, self.calendar, self.clock = store, room, watch, calendar, clock
        self.heard = None  # the other notifications on your phone
        self.weather: Callable[..., str] = lambda place, here: ""
        self.ring: Callable[[bool], None] = lambda call: None  # tells you (service.py)
        self._read_at, self._events = 0.0, None
        self.plan = self.week = None  # your day and your week (app/cloud/dayplan.py, week.py)

    # ---- when ----

    def settings(self) -> dict:
        kept = self.store.get("evening") or {}
        return {"on": kept.get("on", True), "at": kept.get("at", AT), "plan": kept.get("plan", True), "week": kept.get("week", True), "nudge": kept.get("nudge", True), "ticks": kept.get("ticks", True)}

    def set(self, on: object = None, at: object = None, plan: object = None, week: object = None, nudge: object = None, ticks: object = None) -> dict:
        """``ticks``: it asks which of today's things you did. ``plan``: it asks for tomorrow. ``week``: on Sundays it tells the week. ``nudge``: a quiet note when something begins that you gave a time."""
        now = self.settings() | {k: v for k, v in (("plan", plan), ("week", week), ("nudge", nudge), ("ticks", ticks)) if isinstance(v, bool)}
        if plan is True:
            self.store.put("plan_asked", [])
        if ticks is True:
            self.store.put("ticks_asked", [])
        if at:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(at).strip())
            clock = f"{int(m[1]):02d}:{m[2]}" if m else ""
            if not clock or not EARLIEST <= clock <= LATEST or m[2] > "59":
                raise ValueError("the evening call can come between 5 PM and 11:30 PM")
            now["at"] = clock
        if isinstance(on, bool):
            now["on"] = on
        self.store.put("evening", now)
        return now

    def when(self) -> str:
        """"10 PM"."""
        hour, minute = map(int, self.settings()["at"].split(":"))
        return self._time(self.room.now().replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp())

    def on(self) -> bool:
        return (self.settings()["on"] or self._sunday()) and self.watch.rings()

    def _sunday(self) -> bool:
        """The week in review comes on Sundays, also when you want no call on other days."""
        return self.week is not None and self.week.due()

    def streak_from(self) -> str:
        """When a note about your open streak comes: an hour after this call, which says it, too."""
        at = self.settings()["at"]
        return f"{int(at[:2]) + 1:02d}{at[2:]}" if self.on() and at <= "22:00" else "20:30"

    def told(self) -> None:
        """You have heard it: not again tonight, and nothing else repeats it."""
        now = self.clock()
        self.store.put("evening_told", self.room.now().date().isoformat())
        self.store.put("news_n", self.store.get("note_n", 0))
        self.store.put("rounded", now)
        self.store.put("round_rang", now)
        self.room.told_needs()
        if self.plan is not None and self.plan.asks():
            self.plan.asked()
        if self.plan is not None and self.plan.asks_back():
            self.plan.asked_back()

    def step(self) -> None:
        now, s = self.room.now(), self.settings()
        if not self.on() or self.store.get("evening_told") == now.date().isoformat():
            return
        hour, minute = map(int, s["at"].split(":"))
        late = (now - now.replace(hour=hour, minute=minute, second=0, microsecond=0)).total_seconds()
        if not 0 <= late < WAITS + 600:
            return
        talked = next(iter(self.store.get("talk", [])[-1:]), {}).get("at", 0)
        if self.clock() - max(talked, self.store.get("rounded", 0), self.store.get("called", 0)) < JUST_TALKED and late < WAITS:
            return  # you two talk right now, or a call just rang
        busy = self._busy()
        if busy and late < WAITS:
            return
        self._sky()
        if not self.worth():
            self.store.put("evening_told", now.date().isoformat())  # a call about nothing is none
            return
        self.ring(not busy)
        self.told()

    def _busy(self) -> bool:
        """Something in your calendar goes on right now."""
        now = self.clock()
        return any((_stamp(e.get("start")) or now + 1) <= now < (_stamp(e.get("end")) or 0) for e in self.watch.day() if not e.get("all_day"))

    # ---- what there is to tell ----

    def done(self, asks: bool = False) -> list[tuple[str, bool]]:
        """What got done today, in sentences; and whether that may stand on a screen that is locked."""
        since, today, mac = self.room.outreach.midnight(0), self.room.now().date().isoformat(), self.store.get("mac") or {}
        dsa, out = mac.get("dsa") or {}, []
        fresh = dsa.get("day") == today
        if fresh and dsa.get("today"):
            out.append((f"You solved {_count(int(dsa['today']), 'DSA problem')}" + (f", day {int(dsa['streak'])} of your streak." if dsa.get("done") and dsa.get("streak") else "."), True))
        planned = self.plan.get(self.room.now().date()) if self.plan is not None else None
        if planned and (went := self.plan.how_it_went(asks)):
            out.append((went, True))
        there = {x["title"].lower() for x in planned["items"]} if planned else set()
        if names := [n for n in self.finished() if n.lower() not in there]:
            out.append((f"You finished {say.and_([say.small(n) for n in names[:3]])}." if len(names) <= 3 else f"You finished {len(names)} things on your list.", True))
        for x in self.store._all("SELECT what, who FROM dates WHERE state='fixed' AND whole=0 AND what!='Due' AND start>=? AND start<? ORDER BY start LIMIT 2", since, self.clock()):
            out.append((f"You had your {say.small(x['what'])} with {x['who']}.", True))
        for x in self.store.get("preps", {}).values():
            if rounds := [r for r in x.get("rounds") or [] if r["at"] >= since]:
                out.append((f"You practised for {x['who']} and got {rounds[-1]['score']} of 10.", True))
        if self.store.settings()["on"]:
            if recap := self.room.outreach.recap(since):
                out.append((recap, True))
            if (n := counted(self.room, 0))["read"] >= 5:
                out.append((f"I went through {n['read']} mails for you" + (f", {n['important']} of them important." if n["important"] else ", none of them important."), True))
        if self.heard is not None and (money := self.heard.in_money()):
            out.append((money, False))
        if dsa.get("streak") and not (fresh and dsa.get("done")):
            out.append((f"Your DSA for today is still open: one problem keeps your {int(dsa['streak'])} days.", True))
        return out

    def finished(self) -> list[str]:
        """What you ticked off today, on your Mac and here."""
        today, mac = self.room.now().date().isoformat(), self.store.get("mac") or {}
        rows = [*(mac.get("finished") or [] if mac.get("finished_day") == today else []), *(x["title"] for x in self.store.get("finished", []) if x["day"] == today)]
        return list({t.lower(): t.rstrip(".") for t in rows if t}.values())

    def _tomorrow(self) -> list[dict] | None:
        """Tomorrow's calendar. None: it cannot be read."""
        if self.clock() - self._read_at > 300:
            self._read_at = self.clock()
            try:
                self._events = self.calendar.events("tomorrow", 20, self.room.now()).get("events") or []
            except IntegrationError as exc:
                log.info("Tomorrow's calendar could not be read: %s", exc)
                self._events = None
        return self._events

    def _planned(self) -> dict | None:
        """Tomorrow, when you two have planned it already."""
        return self.plan.get(self.room.now().date() + timedelta(days=1)) if self.plan is not None else None

    def _comes(self) -> list[dict]:
        """What has a time tomorrow, the first one first: {"at", "title", "own": one of your reminders}."""
        day, zone = self.room.now().date() + timedelta(days=1), self.room.now().tzinfo
        on = lambda at: datetime.fromtimestamp(at, zone).date() == day  # noqa: E731
        rows = [{"at": at, "title": clip(e.get("title"), 70), "own": False} for e in self._tomorrow() or [] if not e.get("all_day") and (at := _stamp(e.get("start"))) and on(at)]
        rows += [{"at": d["start"], "title": d["title"], "own": False} for d in self.room.diary.coming(3) if d["state"] == "fixed" and not d["whole"] and on(d["start"]) and not any(abs(d["start"] - x["at"]) < 60 for x in rows)]
        rows += [{"at": r["at"], "title": clip(r["text"], 70), "own": True} for r in self.watch.reminders() if on(r["at"]) and not _often(r.get("schedule") or self.watch._mac_schedule(r))]
        return sorted(rows, key=lambda x: x["at"])

    def ahead(self) -> list[str]:
        """What is first tomorrow."""
        now, all_ = self.room.now(), self._comes()
        day, there = now.date() + timedelta(days=1), self._tomorrow()
        dates, own = [x for x in all_ if not x["own"]], [x for x in all_ if x["own"]]
        whole = [clip(e.get("title"), 60) for e in there or [] if e.get("all_day")]
        feast, out = self.room.outreach.holidays.name(day), []
        time_ = lambda x: say.when(x["at"], False, now).rpartition(" at ")[2]  # noqa: E731
        if feast and not any(feast.lower() in w.lower() for w in whole):
            whole.insert(0, feast)
        if dates:
            more = len(dates) - 1
            out.append(f"Tomorrow begins with {dates[0]['title'].rstrip('.')} at {time_(dates[0])}" + (f", and {'one more thing is' if more == 1 else f'{more} more things are'} in your calendar." if more else "."))
        elif there is not None:
            out.append("Nothing in your calendar has a time tomorrow." if any(w != feast for w in whole) else "Your calendar is free tomorrow.")
        if whole:
            out.append(f"It is {whole[0].rstrip('.')}." if whole == [feast] else f"All day: {say.and_(whole[:3])}.")
        if own:
            out.append(f"I remind you at {time_(own[0])}: {say.small(own[0]['title']).rstrip('.')}" + (f", and of {_count(len(own) - 1, 'more thing')}." if len(own) > 1 else "."))
        if due := [t["title"].rstrip(".") for t in self.watch.tasks() if t["due"][:10] == day.isoformat()]:
            out.append(f"Due tomorrow: {say.and_(due[:3])}.")
        if plan := self._planned():
            items = [x for x in plan["items"] if x["state"] == "open"]
            out.append(f"It is planned, {self.plan.words(items[0])} first." if items else "It is your chill day.")
        sky = self.store.get("evening_sky") or {}
        return [*out, *([sky["say"]] if sky.get("day") == now.date().isoformat() and sky.get("say") else [])]

    def _sky(self) -> None:
        """Only weather that you would want to know the evening before."""
        text = ""
        try:
            if m := _TOMORROW.search(self.weather("", (self.store.get("mac") or {}).get("place") or {})):
                low, high, rain = int(m[1]), int(m[2]), int(m[4] or 0)
                text = f"Rain is likely, {rain} percent: take an umbrella." if rain >= 50 else f"It gets hot, up to {high} degrees." if high >= 39 else f"It gets cold, down to {low} degrees." if low <= 6 else ""
        except Exception:  # noqa: BLE001 - an evening without the weather is one, too
            log.info("No weather for the evening")
        self.store.put("evening_sky", {"day": self.room.now().date().isoformat(), "say": text})

    def worth(self) -> bool:
        """Is there anything to call you for?"""
        return bool(self.done() or self._comes() or self.waits() or self._sunday() or self.plan is not None and (self.plan.asks() or self.plan.asks_back()))

    def waits(self) -> int:
        return self.room.state()["digest"]["n"] + (len(self.heard.open()) if self.heard is not None else 0)

    # ---- the morning after ----

    def wake(self) -> dict | None:
        """The item that offers to wake you, when tomorrow begins early and nothing of yours rings before it."""
        all_, now = self._comes(), self.room.now()
        first = next((x for x in all_ if not x["own"]), None)
        if (plan := self._planned()) and not plan["chill"] and (mine := next((x for x in plan["items"] if x["state"] == "open"), None)):
            at = self.plan.stamp(now.date() + timedelta(days=1), mine["at"])
            first = min([x for x in (first, {"at": at, "title": f"Your plan begins with {self.plan.words(mine)}, which", "own": False}) if x], key=lambda x: x["at"])
        if first is None or not WAKE_FROM <= datetime.fromtimestamp(first["at"], now.tzinfo).hour < WAKE_UNTIL:
            return None
        at = first["at"] - BEFORE * 60
        at -= at % 300
        if at <= self.clock() or any(x["own"] and first["at"] - 4 * 3600 <= x["at"] < first["at"] for x in all_):
            return None
        return {"do": "wake", "id": f"W{int(at)}", "at": at, "for": f"{first['title'].rstrip('.')} is {say.when(first['at'], False, now).replace('tomorrow ', '')}", "title": "Wake you"}

    def asks(self, item: dict) -> tuple[str, dict]:
        text = f"Shall I wake you with a call at {self._time(item['at'])}?"
        return text, {"id": item["id"], "text": text, "yes": "Wake me", "wake": item["id"], "at": item["at"], "for": item["for"], "title": "Wake you"}

    def _time(self, at: float) -> str:
        return say.when(at, False, self.room.now()).rpartition(" at ")[2]

    def wakes(self, asked: dict) -> str:
        """Your yes: "tomorrow at 8 AM"."""
        self.watch.keep(f"Time to get up. {asked['for']}.", asked["at"], call=True)
        return say.when(asked["at"], False, self.room.now())

    # ---- in words ----

    def hello(self) -> str:
        return f"Good evening {aloud.YOU}, it's XENIO." if self.room.now().hour >= 17 else f"Hi {aloud.YOU}, it's XENIO."

    def lines(self, private: bool = True, asks: bool = False) -> list[str]:
        if self._sunday():
            still = [text for text, _ in self.done() if text.startswith("Your DSA for today")]
            return ["Here is your week.", *self.week.lines(), *still, *self.ahead()]
        return [*(text for text, open_ in self.done(asks) if open_ or private), *self.ahead()]

    def note(self) -> tuple[str, str]:
        """What stands on the screen, also when you missed the call."""
        n = self.waits()
        return "Your week" if self._sunday() else "Your evening", aloud.short(" ".join([*([f"{_count(n, 'thing waits', 'things wait')} for you."] if n else []), *self.lines(private=False)]), 380)


def wants(text: str) -> str:
    """"day": "how was my day?"; "night": "good night"; else ""."""
    return "day" if _AFTER.fullmatch(text) else "night" if _NIGHT.fullmatch(text) else ""
