"""What the server watches over while your Mac is away. The Mac says "I am here" about twice a minute; as long as it does, it does all of
this itself and the server stays quiet, so nothing is ever said twice."""

from __future__ import annotations

import functools
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from app.cloud.phone import AHEAD, ASKED_FOR, INTERVIEW
from app.integrations.base import IntegrationError, clip
from app.mail import aloud
from app.mail.digest import said
from app.mail.rules import is_quiet
from app.mail.say import and_
from app.reminders import Parsed, clean_text, parse_when

log = logging.getLogger("xenio.cloud")

AWAY_AFTER = 150.0  # seconds without a word from the Mac
BRIEF_AT = "09:00"  # until your Mac has said when
SOON = 12  # minutes before something in the calendar
CALLS_BEFORE = 5 * 60  # seconds before a reminder that your phone rings
JUST_SET = 15 * 60  # one set for so soon rings when it is due: "in ten minutes" is meant that way
LATE = 6 * 3600  # a reminder older than this is not worth ringing for any more
MAX_REMINDERS = 100
MAX_ERRANDS = 100
MAX_TASKS = 40
PILE, PILES_IN, BETWEEN_ROUNDS = 3, 15 * 60, 3600  # so many notes in so many seconds are one call instead, at most once an hour


def _field(text: str, low: int, high: int) -> set[int]:
    out: set[int] = set()
    for part in text.split(","):
        part, _, step = part.partition("/")
        a, _, b = part.partition("-")
        first, last = (low, high) if a == "*" else (int(a), int(b) if b else (high if step else int(a)))
        out |= set(range(first, last + 1, int(step or 1)))
    if not out or min(out) < low or max(out) > high:
        raise ValueError(text)
    return out


def next_run(schedule: str, after: datetime) -> datetime | None:
    """The next time of a five-part cron schedule ("0 8 * * 1-5"), or None when it is not one."""
    try:
        minute, hour, day, month, weekday = schedule.split()
        minutes, hours, days, months = _field(minute, 0, 59), _field(hour, 0, 23), _field(day, 1, 31), _field(month, 1, 12)
        weekdays = {d % 7 for d in _field(weekday, 0, 7)}
    except (ValueError, AttributeError):
        return None
    either = day != "*" and weekday != "*"  # cron's own rule: with both given, one of them is enough
    at = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(370):
        right_day = at.day in days, (at.weekday() + 1) % 7 in weekdays
        if at.month in months and (any(right_day) if either else all(right_day)):
            for h in sorted(x for x in hours if x >= at.hour):
                for m in sorted(minutes):
                    if h > at.hour or m >= at.minute:
                        return at.replace(hour=h, minute=m)
        at = (at + timedelta(days=1)).replace(hour=0, minute=0)
    return None


def _stamp(value: object) -> float | None:
    try:
        at = datetime.fromisoformat(str(value))
        return at.timestamp() if at.tzinfo else None
    except (TypeError, ValueError):
        return None


def _place(said: object) -> dict:
    """Where you are, about: {"label", "lat", "lon"}, for the weather."""
    if not isinstance(said, dict):
        return {}
    lat, lon = (round(float(x), 1) if isinstance(x, int | float) else None for x in (said.get("lat"), said.get("lon")))
    return {"label": clip(said.get("label"), 80), **({"lat": lat, "lon": lon} if lat is not None and lon is not None else {})}


def _often(schedule: str) -> bool:
    """Does it come back within six hours?"""
    if every := re.fullmatch(r"every (\d{1,6})(m|h)", schedule or ""):
        return int(every[1]) * (60 if every[2] == "h" else 1) < 360
    parts = (schedule or "").split()
    try:
        hours, minutes = (sorted(_field(parts[1], 0, 23)), _field(parts[0], 0, 59)) if len(parts) == 5 else ([], set())
    except ValueError:
        return False
    return len(minutes) > 1 or any(b - a < 6 for a, b in zip(hours, hours[1:]))


def _alone(do):
    """One at a time: the page, your words and your Mac all change the same lists."""
    @functools.wraps(do)
    def run(self, *args, **more):
        with self._lock:
            return do(self, *args, **more)

    return run


class Watch:
    def __init__(self, store, room, calendar, tell: Callable[..., None], clock: Callable[[], float] = time.time):
        """``store``: the mailroom's (small things are kept there). ``tell(title, message, urgent, tag)``."""
        self._lock = threading.RLock()
        self.store, self.room, self.calendar, self.tell, self.clock = store, room, calendar, tell, clock
        self._calendar_at = 0.0
        self.calendar_problem = ""
        self.plan = None  # your day (app/cloud/dayplan.py)
        self.rings: Callable[[], bool] = lambda: False  # is there a phone that can ring?
        self.ring_round: Callable[..., bool] = lambda back=False: False  # one call about everything (service.py)

    def now(self) -> datetime:
        return self.room.now()

    # ---- the Mac ----

    def _rang(self) -> dict:
        """Which of the Mac's reminders rang here. For an hour on 2026-12-24 the mailroom wrote its own list under this name, and nothing of the Mac was heard any more: that is not taken for one."""
        kept = self.store.get("rang", {})
        return kept if isinstance(kept, dict) else {}

    def mac_is_here(self) -> bool:
        return self.clock() - self.store.get("mac_seen", 0) < AWAY_AFTER

    @_alone
    def hello(self, said: dict) -> dict:
        """The Mac's word, with what the server needs while it is away. Back: what was done meanwhile."""
        self.store.put("mac_seen", self.clock())
        kept = {"reminders": [{k: clip(r.get(k), 300) for k in ("id", "text", "next_run", "schedule")} | {"once": bool(r.get("once"))}
                              for r in list(said.get("reminders") or [])[:MAX_REMINDERS] if isinstance(r, dict)],
                "dsa": {k: (said.get("dsa") or {}).get(k) for k in ("streak", "done", "goal", "day", "today", "best", "week")}, "tasks": [clip(t, 160) for t in list(said.get("tasks") or [])[:20]],
                "brief_at": clip(said.get("brief_at", BRIEF_AT), 5), "brief_done": clip(said.get("brief_done"), 10), "tz": clip(said.get("tz"), 60),
                "todo": [{"id": clip(t.get("id"), 12), "title": clip(t.get("title"), 200), "due": clip(t.get("due"), 20)} for t in list(said.get("todo") or [])[:MAX_TASKS] if isinstance(t, dict)],
                "finished": [clip(t, 160) for t in list(said.get("finished") or [])[:20]], "finished_day": clip(said.get("finished_day"), 10), "finished_week": said["finished_week"] if isinstance(said.get("finished_week"), int) else 0,
                "about": str(said.get("about") or "")[:1500], "place": _place(said.get("place")), "phone": clip(said.get("phone"), 200)}
        before = self.store.get("mac") or {}
        if kept != before:
            self.store.put("mac", kept)
        if kept["brief_done"] != before.get("brief_done", ""):  # your Mac has just told you the day
            self.room.told_needs()
        settings = self.store.settings()
        if kept["tz"] and settings["tz"] != kept["tz"]:
            self.store.put("settings", {**settings, "tz": kept["tz"]})
        did, there = {str(i) for i in list(said.get("did") or [])[:300]}, {r["id"] for r in kept["reminders"]}
        waiting = self.store.get("errands", [])
        errands, over = [e for e in waiting if e["id"] not in did], {e["reminder"] for e in waiting if e["id"] in did and e["do"] == "reminder_add"}
        self.store.put("errands", errands)
        if over:  # they repeat on your Mac from now on, and come back from there with its own list
            self.store.put("own_reminders", [r for r in self.store.get("own_reminders", []) if r["id"] not in over])
        soon = {r["id"] for r in self.store.get("own_reminders", []) if r["at"] <= self.clock() + 120}  # these ring here first
        self.store.put("off", [i for i in self.store.get("off", []) if i in there])
        rang = self._rang()
        return {"rang": [i for i, r in rang.items() if r.get("once")], "errands": [e for e in errands if e.get("reminder") not in soon],
                "own": [r for r in self.store.get("own_reminders", []) if not r.get("schedule") and not r.get("call") and r["id"] not in soon]}

    # ---- what only your Mac can keep ----

    @_alone
    def errand(self, do: str, **what) -> dict:
        """For your Mac, when it is back: its task list, its memory and its own reminders (app/ui/post.py, settle). It says which ones it has done, and only then they are gone here."""
        waiting = self.store.get("errands", [])
        if len(waiting) >= MAX_ERRANDS:
            raise ValueError("a lot is waiting for your Mac already: open XENIO there first")
        made = {"id": "E" + secrets.token_hex(4), "do": do, **what}
        self.store.put("errands", [*waiting, made])
        return made

    def tasks(self) -> list[dict]:
        """Your list as it will be once your Mac has heard: what it had, and what changed here."""
        mac, errands = self.store.get("mac") or {}, self.store.get("errands", [])
        done = {e["task"] for e in errands if e["do"] == "task_done"}
        there = mac.get("todo") or [{"id": "", "title": t, "due": ""} for t in mac.get("tasks") or []]
        return [t for t in there if not t["id"] or t["id"] not in done] + [{"id": e["id"], "title": e["title"], "due": e["due"]} for e in errands if e["do"] == "task_add"]

    def add_task(self, title: str, due: str = "") -> dict:
        title = clip(title, 200)
        if not title:
            raise ValueError("a task needs a title")
        return self.errand("task_add", title=title, due=due)

    @_alone
    def finish_task(self, task_id: str, did: bool = True) -> dict:
        task = next((t for t in self.tasks() if t["id"] and t["id"] == task_id), None)
        if task is None:
            raise ValueError("that is not on your list any more")
        if task_id.startswith("E"):  # made here, and your Mac has not heard of it yet
            self.store.put("errands", [e for e in self.store.get("errands", []) if e["id"] != task_id])
        else:
            self.errand("task_done", task=task_id)
        if not did:  # taken off the list, not done
            return task
        today = self.now().date().isoformat()
        self.store.put("finished", [*(x for x in self.store.get("finished", []) if x["day"] == today), {"title": task["title"], "day": today}])
        return task

    # ---- reminders ----

    def reminders(self) -> list[dict]:
        """Yours from the Mac, and those made here (on your phone, with the Mac off); soonest first."""
        out = []
        rang, off = self._rang(), self.store.get("off", [])
        for r in (self.store.get("mac") or {}).get("reminders") or []:
            if r["id"] in off:
                continue
            last, at = (rang.get(r["id"]) or {}).get("at", 0), _stamp(r["next_run"])
            if at is not None and at <= last:
                at = None if r["once"] else self._again(r["schedule"], at, last)
            if at is not None:
                out.append({"id": r["id"], "text": r["text"], "at": at, "home": "mac", "once": r["once"]})
        out += [{**r, "home": "cloud", "once": not r.get("schedule")} for r in self.store.get("own_reminders", [])]
        return sorted(out, key=lambda r: r["at"])

    def _again(self, schedule: str, first: float, last: float) -> float | None:
        """The time after ``last`` that it is due again ("every 120m" counts on from its first time)."""
        if every := re.fullmatch(r"every (\d{1,6})(m|h)", schedule or ""):
            step = max(5, int(every.group(1)) * (60 if every.group(2) == "h" else 1)) * 60
            return first + step * (int((last - first) // step) + 1)
        again = next_run(schedule, datetime.fromtimestamp(last, self.now().tzinfo))
        return again.timestamp() if again else None

    def add_reminder(self, text: str, when: str, call: bool = False) -> dict:
        """``call``: XENIO rings you like a call (its app on the phone), and says it when you pick up."""
        try:
            at, text = parse_when(when, self.now().replace(tzinfo=None)), clip(clean_text(text), 200)
        except IntegrationError as exc:
            raise ValueError(str(exc)) from None
        if at is None:
            raise ValueError("when? Like: at 5 pm, in 20 minutes, tomorrow at 9 am, every day at 8 am")
        return self.remind(Parsed(text, at), call)

    def remind(self, wish: Parsed, call: bool = False) -> dict:
        """{"id", "text", "when": "tomorrow at 9:00 AM", ...}"""
        text, at = wish.text, wish.when
        if not at.once:  # this server rings it from now on; your Mac takes it over when it is back
            first = self._again(at.schedule, self.clock(), self.clock())
            if first is None:
                raise ValueError("I can repeat a reminder every day, on a weekday, or every so many hours")
            return {**self.keep(text, first, at.schedule, call), "when": at.display}
        stamp = datetime.fromisoformat(at.schedule)
        stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=self.now().tzinfo)
        return {**self.keep(text, stamp.timestamp(), call=call), "when": at.display}

    @_alone
    def keep(self, text: str, at: float, schedule: str = "", call: bool = False) -> dict:
        mine = self.store.get("own_reminders", [])
        if len(mine) >= MAX_REMINDERS:
            raise ValueError("that is a lot of reminders: remove some first")
        made = {"id": "C" + secrets.token_hex(4), "text": text, "at": at, **({"schedule": schedule} if schedule else {}), **({"call": True} if call else {})}
        self.store.put("own_reminders", [*mine, made])
        if schedule and not call:  # a call stays here: your Mac cannot make one
            self.errand("reminder_add", text=text, schedule=schedule, reminder=made["id"])
        return made

    @_alone
    def drop_reminder(self, reminder_id: str) -> None:
        """Yours from the Mac too: it is quiet here at once, and gone there when the Mac is back."""
        mine = self.store.get("own_reminders", [])
        self.store.put("own_reminders", [r for r in mine if r["id"] != reminder_id])
        if any(r["id"] == reminder_id for r in mine):
            self.store.put("errands", [e for e in self.store.get("errands", []) if e.get("reminder") != reminder_id])
        elif any(r["id"] == reminder_id for r in (self.store.get("mac") or {}).get("reminders") or []) and reminder_id not in self.store.get("off", []):
            self.store.put("off", [*self.store.get("off", []), reminder_id])
            self.errand("reminder_off", reminder=reminder_id)

    def _ring(self) -> None:
        now, away = self.clock(), not self.mac_is_here()
        for r in self.reminders():
            if r["at"] > now or (r["home"] == "mac" and (not away or r["at"] < self.store.get("mac_seen", 0))):  # the Mac was here then: it rang
                continue
            if now - r["at"] < LATE:
                self.tell("Reminder", r["text"], urgent=True, tag=f"{ASKED_FOR if r.get('call') else 'rem-'}{r['id']}")
            if r["home"] == "cloud" and r["once"]:
                self.drop_reminder(r["id"])
            elif r["home"] == "cloud":
                again = self._again(r["schedule"], r["at"], now)
                with self._lock:
                    self.store.put("own_reminders", [{**x, "at": again} if x["id"] == r["id"] else x for x in self.store.get("own_reminders", [])])
            else:
                rang = self._rang()
                rang[r["id"]] = {"at": now, "once": r["once"]}
                self.store.put("rang", dict(list(rang.items())[-200:]))

    def _ahead(self) -> None:
        """Rings you before each of your reminders, with your Mac on or off. Not for those that come back all day long ("every hour: drink")."""
        now, met = self.clock(), self.store.get("met", {})
        all_ = [r for r in self.reminders() if not r.get("call") and not _often(r.get("schedule") or self._mac_schedule(r))]
        new = {r["id"]: met.get(r["id"], now) for r in all_}
        if new != met:
            self.store.put("met", new)
        for r in all_:
            before = CALLS_BEFORE if r["at"] - new[r["id"]] >= JUST_SET else 30
            if r["at"] - before <= now < r["at"] and not self._once(f"ahead:{r['id']}-{int(r['at'])}"):
                left = round((r["at"] - now) / 60)
                self.tell(f"In {left} minute{'' if left == 1 else 's'}" if before > 60 else "Your reminder", r["text"], urgent=True, tag=f"{AHEAD}{r['id']}")

    def _mac_schedule(self, r: dict) -> str:
        return next((m["schedule"] for m in (self.store.get("mac") or {}).get("reminders") or [] if m["id"] == r["id"] and not m["once"]), "")

    # ---- one call about everything (app/cloud/agenda.py) ----

    @_alone
    def call_back(self, at: float, about: list[int] | None = None) -> None:
        """``about``: notes of calls that you did not take."""
        kept = self.store.get("callback") or {}
        self.store.put("callback", {"at": at, "about": list(dict.fromkeys([*(kept.get("about") or []), *(about or [])]))[-20:]})

    def _callback(self) -> None:
        kept = self.store.get("callback")
        if kept and self.clock() >= kept["at"]:
            self.store.put("callback", None)
            if self.clock() - kept["at"] < LATE:
                self.store.put("round_about", kept["about"])
                self.ring_round(back=True)

    def _pile(self) -> None:
        """Much came at once, and some of it needs you: one call about all of it, not at night."""
        now, since = self.clock(), max(self.store.get("rounded", 0), self.clock() - PILES_IN)
        came = [n for n in self.store.get("notes", []) if n["at"] > since and re.fullmatch(r"L\w+|mail-(?!trouble)\w+|outreach|date-.+", n["tag"])]
        if len({n["tag"] + n["title"] for n in came}) < PILE or now - came[-1]["at"] < 20 or now - self.store.get("round_rang", 0) < BETWEEN_ROUNDS:
            return
        s = self.store.settings()
        if is_quiet(self.now(), s["quiet_from"], s["quiet_to"]) or self.room.state()["digest"]["n"] < 2:
            return
        self.ring_round()

    # ---- the calendar, the morning, the streak ----

    def look_again(self) -> None:
        """The calendar was changed here."""
        self._calendar_at = 0.0

    def day(self) -> list[dict]:
        if self.clock() - self._calendar_at > 300:
            self._calendar_at = self.clock()
            try:
                got = self.calendar.events("today", 20, self.now())
                self.store.put("today", {"day": self.now().date().isoformat(), "events": got.get("events") or []})
                self.calendar_problem = ""
            except IntegrationError as exc:
                self.calendar_problem = clip(exc, 200)
            except Exception:  # noqa: BLE001
                log.exception("The calendar could not be read")
        kept = self.store.get("today", {})
        return kept.get("events") or [] if kept.get("day") == self.now().date().isoformat() else []

    def _soon(self) -> None:
        now = self.clock()
        for e in self.day():
            at = None if e.get("all_day") else _stamp(e.get("start"))
            key = f"{e.get('id') or e.get('title')}-{e.get('start')}"
            if at is not None and 0 < at - now <= SOON * 60 and not self._once(f"soon:{key}"):
                self.tell(f"{clip(e.get('title'), 80)} in {max(1, round((at - now) / 60))} min", clip(e.get("location"), 120) or "On your calendar", urgent=True, tag="calendar")

    def _interviews(self) -> None:
        """What was agreed with a company, minutes before it begins: worth a call, with your Mac on or off."""
        now = self.clock()
        for row in self.store._all("SELECT id, what, who, start, place, link FROM dates WHERE state='fixed' AND whole=0 AND what!='Due' AND start>? AND start<=?", now, now + SOON * 60):
            if not self._once(f"call:{row['id']}-{row['start']}"):
                self._once(f"soon:{row['id']}-{self.room.at(row['start']).isoformat()}")  # said once
                self.tell(f"{row['what']} with {row['who']} in {max(1, round((row['start'] - now) / 60))} min", clip(row["place"], 120) or "It is in your calendar", urgent=True, tag=f"{INTERVIEW}{row['id']}")

    def _once(self, key: str) -> bool:
        """True when this was done before; from now on it was."""
        did = self.store.get("did", [])
        if key in did:
            return True
        self.store.put("did", [*did[-300:], key])
        return False

    def brief(self, digest: dict) -> dict:
        """The day in a few plain lines, from what the server knows. No model. ``digest``: what the mailroom has for it (app/mail/digest.py); what needs you is said first."""
        mac, day = self.store.get("mac") or {}, self.day()
        events, whole = [e for e in day if not e.get("all_day")], [clip(e.get("title"), 60) for e in day if e.get("all_day")]
        today = self.now().date()
        due = [r for r in self.reminders() if datetime.fromtimestamp(r["at"], self.now().tzinfo).date() == today]
        lines = []
        if events:
            first = _stamp(events[0].get("start"))
            clock = datetime.fromtimestamp(first, self.now().tzinfo).strftime("%H:%M") if first else ""
            lines.append(f"{len(events)} thing{'s' if len(events) > 1 else ''} on your calendar, first {clip(events[0].get('title'), 60)} at {clock}.")
        if whole:
            lines.append(f"All day: {and_(whole[:3])}.")
        if mail := digest["matters"]:
            lines.append(f"{len(mail)} important email{'s' if len(mail) > 1 else ''}: {and_(list(dict.fromkeys(m['sender'] for m in mail))[:3])}.")
        lines += [x for x in (digest["did"], digest["next"]) if x]
        if due:
            lines.append(f"{len(due)} reminder{'s' if len(due) > 1 else ''} today, next: {due[0]['text'].rstrip('.')}.")
        planned = self.plan.line(today) if self.plan is not None else ""
        if planned:
            lines.insert(0, planned)
        else:
            lines += [f"To do: {t}." for t in list(dict.fromkeys(t["title"] for t in self.tasks()))[:2]]  # the same thing twice on the list is said once
        dsa = mac.get("dsa") or {}
        if dsa.get("streak") and not self._dsa_done(dsa):
            lines.append(f"Day {int(dsa['streak']) + 1} of your DSA streak is still open.")
        return {"lines": lines or ["Nothing is waiting for you."] if not digest["needs"] else lines, "events": events, "say": " ".join(x for x in (said(digest["needs"]), *lines) if x) or "Nothing is waiting for you."}

    def _dsa_done(self, dsa: dict) -> bool:
        return bool(dsa.get("done")) and dsa.get("day") == self.now().date().isoformat()

    streak_from: Callable[[], str] = staticmethod(lambda: "20:30")  # later when the evening call says it first

    def _daily(self) -> None:
        now, mac = self.now(), self.store.get("mac") or {}
        day, clock = now.date().isoformat(), now.strftime("%H:%M")
        at = mac.get("brief_at", BRIEF_AT)  # "" when you switched it off
        if at and mac.get("brief_done") != day and at <= clock < f"{min(23, int(at[:2]) + 3):02d}:{at[3:]}" and not self._once(f"brief:{day}"):
            digest = self.room.state()["digest"]
            self.room.told_needs()
            name, say = aloud.first(self.store.settings()["name"]), self.brief(digest)["say"]
            hello = f"Good morning{', ' + name if name else ''}"
            self.tell(hello + (f": {digest['n']} thing{'s need' if digest['n'] > 1 else ' needs'} you" if digest["n"] else ""), aloud.short(say, 380), urgent=False, tag="brief",
                      say=f"{hello}. It's {now:%A}, {now.day} {now:%B}. {say}")
        dsa = mac.get("dsa") or {}
        if self.streak_from() <= clock < "23:30" and dsa.get("streak") and not self._dsa_done(dsa) and not self._once(f"streak:{day}"):
            self.tell(f"Your {dsa['streak']}-day streak ends tonight", "One problem keeps it. A re-solve counts too.", urgent=True, tag="streak")

    def step(self) -> None:
        parts = [*([self._ahead, self._callback, self._pile] if self.rings() else []), self._ring, self._interviews, self._soon, *([] if self.mac_is_here() else [self._daily])]  # your calendar is watched from here with the Mac on, too: one place, said once
        for part in parts:
            try:
                part()
            except Exception:  # noqa: BLE001 - one bad entry must not stop the rest
                log.exception("The watch had a problem")
