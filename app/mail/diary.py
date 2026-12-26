"""What you and a company agreed on, in your own Google Calendar. When a time is settled by mail, the interview is there with who, the link and what it is about; it moves when they move it and
is marked when they call it off. A model reads the conversation, but only a day and an hour that really stand in it are believed (freetime.py). After an interview a thank-you is written for you."""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from app import host
from app.integrations.base import IntegrationError, clip
from app.mail import freetime, reader, rules, say
from app.mail.meter import OverBudget
from app.mail.rules import MailError

log = logging.getLogger("xenio.mail")

MINUTES = {"Interview": 45, "Call": 30, "Meeting": 30, "Online test": 60, "Visit": 60, "Due": 30}  # when nobody says how long
TOLD_BEFORE = (1440, 60)  # minutes: Google itself reminds you, on every device, the day before and an hour before
TALK = 6  # messages at the end of a conversation that are read for it
HELD_FOR = 4 * 86400  # a time that you offered to one is not offered to another for so long
TRIES, AGAIN = 6, 600.0
THANK_FOR = ("Interview", "Call", "Meeting", "Visit")


class Diary:
    def __init__(self, room, calendar: Callable[[], object | None]):
        """``calendar()``: app.integrations.calendar.CalendarIntegration, or None while there is none."""
        self.room, self.store, self.clock, self._calendar = room, room.store, room.clock, calendar
        self._looked = 0.0

    # ---- when you are free ----

    def times(self, thread: str = "") -> freetime.Times | None:
        """Your calendar for one answer. None when it cannot be read: the letter then leaves the time open."""
        calendar = self._calendar()
        own = {r["event"] for r in self.store._all("SELECT event FROM dates WHERE thread=? AND thread!='' AND event!=''", thread)}
        try:
            return freetime.Times(calendar, self.room.now(), self._held(thread), own) if calendar is not None else None
        except Exception as exc:  # noqa: BLE001
            log.info("The calendar could not be read for an answer: %s", type(exc).__name__)
            return None

    def free(self, times: freetime.Times | None, words: str) -> str:
        """Your free times in words, for the model that writes the answer."""
        try:
            return times.text(words) if times else ""
        except Exception as exc:  # noqa: BLE001 - a day far away could not be looked up
            log.info("The calendar could not be read for an answer: %s", type(exc).__name__)
            return ""

    def wrong_time(self, times: freetime.Times | None, body: str, theirs: str = "", asked: bool = False) -> str:
        """What is wrong with the times in an answer, "" when you are free at each of them. ``theirs``: the email that it answers. ``asked``: they want to meet, so it has to name a time."""
        now = self.room.now()
        named, they, they_set = freetime.times_offered(body, now), freetime.times_named(theirs, now), freetime.times_set(theirs, now)
        if not named and not they:
            return "it does not name a time that suits you" if asked else ""
        if times is None:
            return "your calendar could not be read"
        try:
            if they_set and not any(times.fits(t) for t in they_set):  # it is set, and you have something else then: which of the two is yours to say. (To "are you free then?" XENIO offers other times itself)
                return f"you are not free at the time that they set ({host.when(they_set[0], '%A at %-I:%M %p')})"
            if None in named:
                return "it names an hour, but not clearly the day"
            if not named:
                return "" if all(times.fits(t) for t in they) else "it does not name a time that suits you"
            return "" if all(times.fits(t) for t in named) else "it names a time when you are not free"
        except Exception:  # noqa: BLE001
            return "your calendar could not be read"

    def look_again(self, thread: str, who: dict) -> None:
        """Something was written in this conversation: is a time settled now? Looked at within seconds, apart from what you wait for."""
        if thread:
            self.store.put("to_settle", {**self.store.get("to_settle", {}), thread: {"who": who, "tries": 0, "at": self.clock()}})

    def _held(self, thread: str) -> list[freetime.Span]:
        now = self.room.now()
        rows = self.store._all("SELECT body, COALESCE(sent, made) at FROM letters WHERE prospect!='' AND kind='reply' AND thread!=? AND (state IN ('waiting','holding') OR state='sent' AND sent>?)", thread, self.clock() - HELD_FOR)
        named = {t for r in rows for t in freetime.times_named(r["body"], self.room.at(r["at"]))}
        return [(t, t + freetime.SHORTEST) for t in sorted(named) if t > now]

    # ---- what is settled ----

    def settle(self, thread: str, who: dict, tries: int = 0) -> str:
        """Reads the end of a conversation for times that are settled, and puts your calendar right. What to tell you, or "". ``who``: company, person, role, address, prospect, campaign; with
        "ask" it only goes into your calendar when you say so.
        When the model or Google does not answer just now, it is looked at again some minutes later (``step``)."""
        try:
            return self._settle(thread, who) if thread else ""
        except OverBudget:
            return ""
        except Exception as exc:  # noqa: BLE001
            log.info("A conversation could not be looked at for a time: %s", type(exc).__name__)
            if tries + 1 < TRIES:
                self.store.put("to_settle", {**self.store.get("to_settle", {}), thread: {"who": who, "tries": tries + 1, "at": self.clock() + AGAIN / 2 * (tries + 1)}})
            return ""

    def _settle(self, thread: str, who: dict) -> str:
        talk = [{**m, "body": rules.own_words(m["body"]), "then": self.room.at(m["at"])} for m in self.room.gmail.talk(thread, bodies=True)[-TALK:]]
        rows = self._ahead(thread)
        if not rows and not any(freetime.days_named(m["body"], m["then"].date()) for m in talk):
            return ""  # nobody names a day: nothing to ask a model for
        named = sorted({t for m in talk for t in freetime.times_named(m["body"], m["then"]) if t > self.room.now()})
        found = reader.dates(self.room.model(who.get("campaign", "")), talk, who["company"], self.store.settings(), self.room.now().tzname() or "", [f"{t:%Y-%m-%dT%H:%M} ({t:%A})" for t in named],
                             [f"{r['what']}, {self.room.at(r['start']):%Y-%m-%dT%H:%M}" for r in rows])
        said, settled = [], []
        for d in found:
            if d["state"] == "fixed" and (when := self._believed(d, talk)):
                settled.append((d, *when))
        starts = {at.timestamp() for _, at, _, _ in settled}
        yours = {r["start"] for r in self.store._all("SELECT start FROM dates WHERE thread=? AND state='dropped'", thread)}  # you took these out: they stay out
        for d, at, whole, sure in settled:
            if at.timestamp() in yours:
                continue
            if same := next((r for r in rows if r["start"] == at.timestamp()), None):
                if d["place"] and not same["place"]:
                    self._place(same, d["place"])
                if same["state"] == "ask" and sure and self.store.settings()["calendar"]:
                    said.append(self._write(self._change(same, state="fixed", why="")))
                continue
            old = next((r for r in rows if r["start"] not in starts and (r["what"] == "Due") == (d["what"] == "Due")), None)
            if old:
                rows.remove(old)
                said.append(self._move(old, at, d))
            else:
                said.append(self._keep(thread, who, d, at, whole, sure))
        for d in found:
            if d["state"] == "off":
                gone = next((r for r in rows if d["start"] and self._reads(d["start"]) == r["start"]), rows[0] if len(rows) == 1 and not settled else None)
                if gone and gone["start"] not in starts:
                    rows.remove(gone)
                    said.append(self._call_off(gone))
        return " ".join(x for x in said if x)

    def _ahead(self, thread: str) -> list[dict]:
        return self.store._all("SELECT * FROM dates WHERE thread=? AND state IN ('fixed','ask') AND start+86400*whole>? ORDER BY start", thread, self.clock())

    def _reads(self, start: str) -> float | None:
        try:
            at = datetime.fromisoformat(start)
        except ValueError:
            return None
        return (at if at.tzinfo else at.replace(tzinfo=self.room.now().tzinfo)).timestamp()

    def _believed(self, d: dict, talk: list[dict]) -> tuple[datetime, bool, bool] | None:
        """(when, whether it is a whole day, whether it surely stands there), or None for nonsense and what is over."""
        stamp = self._reads(d["start"])
        if stamp is None:
            return None
        at, now, days, hours, sure = self.room.at(stamp), self.room.now(), set(), set(), False
        whole = d["what"] == "Due" and (len(d["start"]) == 10 or (at.hour, at.minute) in ((0, 0), (23, 59)))
        for m in talk:
            sure = sure or not whole and at in freetime.times_named(m["body"], m["then"])
            days |= set(freetime.days_named(m["body"], m["then"].date()))
            hours |= freetime.hours_named(m["body"])
        if whole:
            at = at.replace(hour=0, minute=0)
        if not now < at + timedelta(days=whole) < now + timedelta(days=400):
            return None
        return at, whole, sure or at.date() in days and (whole or (at.hour, at.minute) in hours)

    # ---- in your calendar ----

    def _keep(self, thread: str, who: dict, d: dict, at: datetime, whole: bool, sure: bool) -> str:
        ask = not sure or bool(who.get("ask")) or not self.store.settings()["calendar"]
        row = {"id": secrets.token_hex(12), "thread": thread, "prospect": who.get("prospect", ""), "who": who["company"], "person": who.get("person", ""), "role": who.get("role", ""), "address": who.get("address", ""),
               "what": d["what"], "about": d["about"], "start": at.timestamp(), "minutes": max(10, min(600, d["minutes"] or MINUTES[d["what"]])), "whole": int(whole), "place": d["place"], "state": "ask" if ask else "fixed",
               "event": "", "link": "", "own": 1, "why": "" if sure else "I am not sure that I read this right", "tries": 0, "thanked": 0, "made": self.clock(), "changed": self.clock()}
        if ask and (theirs := self._theirs(row)):  # their invitation has put it there already: nothing to ask
            row |= {"state": "fixed", "event": theirs.get("id") or "", "link": theirs.get("link") or "", "own": 0, "why": ""}
            self.store.insert("dates", row)
            return ""
        self.store.insert("dates", row)
        return f"{self.title(row)}, {self.when(row)}: shall I put it in your calendar?" if ask else self._write(row)

    def _theirs(self, row: dict) -> dict | None:
        """The same thing from their own invitation, which Google puts into your calendar by itself."""
        try:
            there = self._calendar().events(f"{self.room.at(row['start']):%Y-%m-%d}", 50, self.room.now())["events"] if not row["whole"] else []
        except Exception:  # noqa: BLE001 - it cannot be read just now
            return None
        return next((e for e in there if self._reads(str(e.get("start") or "")) == row["start"] and self._is_theirs(e, row)), None)

    def title(self, row: dict) -> str:
        if row["what"] == "Due":
            return f"Due for {row['who']}" + (f": {row['about']}" if row["about"] else "")
        return f"{row['what']} with {row['who']}"

    def when(self, row: dict) -> str:
        return say.when(row["start"], bool(row["whole"]), self.room.now())

    def _event(self, row: dict) -> dict:
        at = self.room.at(row["start"])
        if row["whole"]:
            return {"start": f"{at:%Y-%m-%d}", "end": f"{at + timedelta(days=1):%Y-%m-%d}"}
        end = at + timedelta(minutes=row["minutes"])
        return {"start": (at - timedelta(minutes=row["minutes"])).isoformat(), "end": at.isoformat()} if row["what"] == "Due" else {"start": at.isoformat(), "end": end.isoformat()}

    def _write(self, row: dict) -> str:
        """Into the calendar of the Google account that your mail is in. "" when that has to wait: it is tried again."""
        calendar = self._calendar()
        try:
            if calendar is None:
                raise IntegrationError("Google Calendar is not connected")
            at, span = self.room.at(row["start"]), self._event(row)
            there = calendar.events(f"{at:%Y-%m-%d}", 50, self.room.now())["events"]
            theirs = next((e for e in there if not row["whole"] and self._reads(str(e.get("start") or "")) == row["start"] and self._is_theirs(e, row)), None)
            if theirs:  # they sent an invitation too, and Google has put it there
                self._change(row, event=theirs.get("id") or "", link=theirs.get("link") or "", own=0, why="")
                return f"{self.title(row)} is in your calendar: {self.when(row)}."
            begin, end = (self._reads(span[k]) for k in ("start", "end"))
            clash = not row["whole"] and row["what"] != "Due" and any(not e.get("free") and not e.get("all_day") and (self._reads(str(e.get("start") or "")) or 0) < end and (self._reads(str(e.get("end") or e.get("start") or "")) or 0) > begin
                                                                      for e in there if e.get("id") != row["id"])
            made = calendar.create_event(self.title(row) + (f" ({row['role']})" if row["role"] and row["what"] != "Due" else ""), span["start"], span["end"], row["place"], self._notes(row), key=row["id"],
                                         remind=TOLD_BEFORE if not row["whole"] else (), free=row["what"] == "Due")
        except Exception as exc:  # noqa: BLE001 - Google is away, or does not let XENIO in
            self._change(row, tries=row["tries"] + 1, why=clip(exc, 200))
            log.info("Not in the calendar yet: %s", type(exc).__name__)
            return ""
        self._change(row, event=made["id"] or row["id"], link=made["link"], why="you have something else at that time" if clash else "")
        return f"{self.title(row)} is in your calendar: {self.when(row)}." + (" You have something else at that time." if clash else "")

    @staticmethod
    def _is_theirs(event: dict, row: dict) -> bool:
        domain = row["address"].partition("@")[2]
        text = " ".join(str(event.get(k) or "") for k in ("title", "organizer", "description")).lower()
        return row["who"].lower() in text or bool(domain) and f"@{domain}" in text

    def _notes(self, row: dict) -> str:
        with_whom = " ".join(x for x in (row["person"], f"<{row['address']}>" if row["address"] else "") if x)
        return "\n".join(x for x in (f"With: {with_whom}" if with_whom else "", f"Role: {row['role']}" if row["role"] else "", f"About: {row['about']}" if row["about"] and row["what"] != "Due" else "",
                                     f"Your conversation: https://mail.google.com/mail/u/0/#all/{row['thread']}", "Put here by XENIO, from your mail.") if x)

    def _place(self, row: dict, place: str) -> None:
        self._change(row, place=place)
        try:
            if row["event"] and row["own"]:
                self._calendar().change_event(row["event"], location=place)
        except Exception as exc:  # noqa: BLE001 - it stands in the mail too
            log.info("The place could not be added: %s", type(exc).__name__)

    def _move(self, row: dict, at: datetime, d: dict) -> str:
        before = self.when(row)
        row = self._change(row, start=at.timestamp(), place=d["place"] or row["place"], minutes=max(10, min(600, d["minutes"] or row["minutes"])), tries=0)
        if row["state"] == "ask":
            return ""
        if not row["event"]:
            return self._write(row)
        try:
            if row["own"]:
                self._calendar().change_event(row["event"], **self._event(row), location=row["place"])
        except Exception as exc:  # noqa: BLE001 - say it: the old time is still in there
            log.info("An event could not be moved: %s", type(exc).__name__)
            self._change(row, why=f"it is still at the old time in your calendar ({before})")
            return f"{self.title(row)} moved to {self.when(row)}, but I could not change your calendar: please move it."
        return f"{self.title(row)} moved: now {self.when(row)}" + (", in your calendar too." if row["own"] else ".")

    def _call_off(self, row: dict) -> str:
        self._change(row, state="off")
        if row["state"] == "ask" or not row["event"]:
            return ""
        try:
            if row["own"]:  # marked, not taken out: only you remove things
                self._calendar().change_event(row["event"], title=f"Called off: {self.title(row)}", free=True)
        except Exception as exc:  # noqa: BLE001
            log.info("An event could not be marked: %s", type(exc).__name__)
            return f"They called off: {self.title(row)}, {self.when(row)}. It is still in your calendar."
        return f"They called off: {self.title(row)}, {self.when(row)}." + (" I marked it in your calendar." if row["own"] else "")

    def _change(self, row: dict, **change) -> dict:
        self.store.change("dates", row["id"], **change)
        row.update(change)
        return row

    # ---- all day ----

    def step(self) -> None:
        now = self.clock()
        for thread, x in list(self.store.get("to_settle", {}).items()):
            if x["at"] <= now:
                self.store.put("to_settle", {k: v for k, v in self.store.get("to_settle", {}).items() if k != thread})  # back on the list when it fails again
                if said := self.settle(thread, x["who"], x["tries"]):
                    self.room.tell(x["who"]["company"], said, tag=f"date-{thread}")
        if now - self._looked < 60:
            return
        self._looked = now
        for row in self.store._all("SELECT * FROM dates WHERE state='fixed' AND event='' AND tries<? AND start>? AND changed<? LIMIT 3", TRIES, now, now - AGAIN):
            if said := self._write(row):
                self.room.tell(row["who"], said, tag=f"date-{row['id']}")
        self._afterwards()

    def _afterwards(self) -> None:
        """An hour after an interview: a thank-you, for you to finish. XENIO was not there, so it leaves a gap for what you talked about."""
        now = self.clock()
        if not 9 <= self.room.now().hour < 21:
            return
        for row in self.store._all(f"SELECT * FROM dates WHERE state='fixed' AND thanked=0 AND prospect!='' AND what IN {THANK_FOR} AND start+minutes*60<? AND start>? LIMIT 1", now - 3600, now - 20 * 3600):
            talk = self.room.gmail.talk(row["thread"])
            p = self.store.one("prospects", row["prospect"]) or {"subject": "", "campaign": ""}
            try:
                made = reader.thanks(self.room.model(p["campaign"]), row, self.store.settings())
            except Exception as exc:  # noqa: BLE001 - tried again in a minute
                log.info("A thank-you could not be written: %s", type(exc).__name__)
                return
            self._change(row, thanked=1)
            letter = self.store.add({"kind": "reply", "to_address": row["address"], "subject": f"Re: {p['subject']}" if p["subject"] else f"Thank you for the {row['what'].lower()}", "body": made, "thread": row["thread"],
                                     "reply_to": talk[-1]["message_id"] if talk else "", "refs": talk[-1]["message_id"] if talk else "", "why": f"after your {row['what'].lower()}", "prospect": row["prospect"],
                                     "about": f"a thank-you after your {row['what'].lower()} with {row['who']}"}, "written by XENIO: a thank-you")
            self.room.tell(f"How was the {row['what'].lower()} with {row['who']}?", "A thank-you is ready. Add what you talked about, then send it.", tag=letter["id"], call=True)

    # ---- what the pages show, and what you do ----

    def _shown(self, row: dict) -> dict:
        shown = ("id", "prospect", "who", "person", "role", "what", "about", "start", "minutes", "place", "state", "link", "why", "thread")
        return {**{k: row[k] for k in shown}, "whole": bool(row["whole"]), "title": self.title(row), "when": self.when(row), "kept": bool(row["event"]), "over": self._over(row)}

    def _over(self, row: dict) -> bool:
        return row["start"] + (86400 if row["whole"] else row["minutes"] * 60) < self.clock()

    def coming(self, days: int = 30) -> list[dict]:
        rows = self.store._all("SELECT * FROM dates WHERE state IN ('fixed','ask') AND start>? AND start<? ORDER BY start LIMIT 60", self.clock() - 86400, self.clock() + days * 86400)
        return [self._shown(r) for r in rows if not self._over(r)]

    def with_each(self) -> dict[str, dict]:
        """For each company that a campaign wrote to: the next time that is agreed, else the last one that is over."""
        out: dict[str, dict] = {}
        for row in self.store._all("SELECT * FROM dates WHERE state IN ('fixed','ask') AND prospect!='' ORDER BY start DESC"):
            if not self._over(row) or row["prospect"] not in out and row["state"] == "fixed":  # the soonest that is still to come wins
                out[row["prospect"]] = self._shown(row)
        return out

    def act(self, op: str, p: dict) -> None:
        """date_in: yes, put it in my calendar. date_out: that is not right, take it out (your own press, so it is really taken out)."""
        row = self.store.one("dates", str(p.get("id") or ""))
        if row is None or row["state"] not in ("fixed", "ask"):
            raise MailError("that is not there any more")
        if op == "date_in":
            self._change(row, state="fixed", tries=0)
            if not row["event"] and not self._write(row):
                raise MailError(f"it could not be put in your calendar: {row['why']}")
        elif op == "date_out":
            if row["event"] and row["own"]:
                try:
                    self._calendar().remove_event(row["event"])
                except Exception as exc:  # noqa: BLE001
                    raise MailError(f"your calendar did not take it out: {clip(exc, 160)}") from None
            self._change(row, state="dropped")
        else:
            raise MailError("the mailroom does not know that")
