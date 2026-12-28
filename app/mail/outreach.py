"""Campaigns: you say what you want, who you are and which companies, and XENIO does the rest like an assistant would.

It finds each company's own published address, writes each letter for that company and role from what your profile says (app/mail/me.py), and shows
you the first ones. Nothing goes before you press Start; that is your yes to the whole campaign. Then letters go one at a time in working hours,
a few more each day, and to one person in a company at a time. Who does not answer is followed up; who answers is never followed up again: you
are told, and XENIO answers what it surely can by itself (``why_not_alone``), with ten minutes for you to stop it. Everything else waits in the queue for
your yes. Public holidays are left out (holidays.py), and what companies answer decides how and to whom it writes next (learn.py). "Write again in March" is done in March. A company that says no, or whose address is wrong, is not written to again. Each
evening you get a few lines about the day, and on Sunday about the week.

The limits are in this file and in the mailroom, in code, not in anything a model says: they protect your own address (a mailbox that sends
too much, too fast or to wrong addresses gets blocked) and the people you write to."""

from __future__ import annotations

import base64
import hashlib
import logging
import random
import re
import secrets
import threading
from collections.abc import Callable
from datetime import date, datetime, time as clock_time, timedelta

from app.foundry.webtools import WebError
from app.integrations.base import IntegrationError, clip
from app.mail import digest, freetime, learn, link, lookup, me, reader, rules, say, sheet
from app.mail.holidays import Holidays
from app.mail.meter import OverBudget
from app.mail.rules import MailError
from app.mail.store import CAMPAIGN

log = logging.getLogger("xenio.mail")

A_DAY = 30  # over all campaigns together
WARM_UP, WARMER = 10, 5  # letters on the first day, and how many more on each day after
SAMPLES = 3
GAPS = (4, 6, 8)  # days without an answer before each follow-up
WAIT_AT_END = 10
AGAIN_AFTER = 120 * 86400  # the same address in another campaign
QUIET_AFTER = 10 * 86400  # a conversation without a word for so long is over
NO_DAY = 45  # days, when somebody says "write again later" and not when
BEFORE = 12 * 3600  # seconds that a letter is written before it goes
TRIES = 4
LATER = 1800.0
MAX_CAMPAIGNS = 20
LOOK_AGAIN = 600.0  # seconds between two looks into a Google Sheet that a campaign follows
SETTLES = 300.0  # whoever fills it writes row by row: new ones are taken when nothing has changed for so long
MY_PDF = "me.pdf"  # your resume, kept once for all campaigns
# rupees, measured on 2026-12-23 with real companies: a first letter, a follow-up, and an answer read with its reply written
COSTS = (0.08, 0.025, 0.16)
ANSWERS = 0.2  # how many write back, at most, for the estimate
WROTE_BEFORE = "you have written to this address before, so a first letter may be wrong"
ASK = 2  # in ``anyway``: written to although a colleague was, and only with your yes
NO_NAME = "say what name goes under your letters first: on the campaign's page, or in Mail settings"
UNPROVEN = 2  # so many addresses that their websites do not show came back: the others of that kind are not worth the risk
NO_PROOF = ("none", "away")  # what ``proof`` says when no website shows the address; "site": it does, "you": you gave it yourself, "bad": left out, "": not looked at yet
NO_ONE = "this address does not exist (any more)"
TO_DO = ("new", "found", "ready", "asked", "going")
DEFAULTS = {"goal": "", "about": "", "how": "", "per_day": 15, "follow": 2, "weekdays": 1, "from_time": "09:30", "to_time": "17:30", "each_first": 0, "attach": "", "alone": 1}
_DUE = "state='sent' AND (step<=? OR stance='later')"  # one more letter comes: a follow-up, or the one that they asked for
_KINDS = "kind IN ('" + "','".join(CAMPAIGN) + "')"
_LIST = ("list-unsubscribe", "list-id")  # a newsletter, also when it comes from an address you wrote to
_MACHINE = ("x-autoreply", "x-autorespond", "x-auto-response-suppress")
TOO_FAST = 90  # seconds: nobody reads and answers a letter in less
_NO_SUCH = re.compile(r"not (be )?found|n.t exist|not exist|no such|unknown (user|recipient|address)|invalid (recipient|address|mailbox)|5\.1\.\d", re.IGNORECASE)
_AWAY = re.compile(r"out of (the )?office|automatic reply|auto(matic|mated)?[- ]?(reply|response)|on (annual |sick )?leave|abwesenheit", re.IGNORECASE)
_LEGAL = re.compile(r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|gmbh|plc|co)\b\.?")
_STOCK = re.compile(r"\b(hope|trust) (this|that|you|my|your|the|all|everything|things|it)\b[^.!?\n]{0,40}\bwell\b|\bhope you\b[^.!?\n]{0,30}\b(good|great|nice|lovely) (day|week|weekend|start)\b|\bI am writing to express\b", re.IGNORECASE)
_SINCE = re.compile(r"\bsince (then|i (last )?wrote|my (last|first) (letter|e-?mail|message|note)|we last)\b|\bin the meantime\b|\bmeanwhile\b|\b(i have|i've) (just |recently |also )?been (reading|following|looking|exploring|learning|studying)\b", re.IGNORECASE)
_DELAY = re.compile(r"delay|will retry|still trying|not yet been delivered", re.IGNORECASE)


class Outreach:
    def __init__(self, room, web: Callable[[], object] | None = None, dice: Callable[[], float] = random.random, wait: bool = False, read_pdf: Callable[[bytes], str] | None = None):
        """``web()``: app.foundry.webtools.WebTools. ``wait``: prepare letters in the caller's own time (tests). ``read_pdf``: the words of a PDF, where that is possible (your Mac)."""
        self.room, self.store, self.clock = room, room.store, room.clock
        self._web, self._dice, self._wait = web or _webtools, dice, wait
        self._tools, self._read_pdf = None, read_pdf
        self._working = threading.Lock()
        self._looking = threading.Lock()  # into a sheet: your press and the regular look are one after the other, or a company is added twice
        self._guessed: set[str] = set()
        self._next = 0.0
        self._no_model = 0.0  # no model answered: nothing is written until then
        self.holidays = Holidays(self.store, self.room.now)
        self._learned: tuple[str, int, list[dict], list[dict]] = ("", 0, [], [])
        self.idle: Callable[[], bool] = lambda: False  # true where the post is not (moved to the other side)
        self.open_sheet: Callable[..., dict] = lambda *a: link.read(getattr(room.gmail, "client", None), *a)

    def _tell(self, title: str, message: str, urgent: bool = False, tag: str = "outreach") -> None:
        self.room.tell(title, message, urgent=urgent, tag=tag)

    # ---- small questions ----

    def _campaigns(self, *states: str) -> list[dict]:
        rows = self.store._all("SELECT * FROM campaigns ORDER BY made DESC")
        return [c for c in rows if not states or c["state"] in states]

    def _prospects(self, campaign_id: str, *states: str, limit: int = 1000) -> list[dict]:
        """Those in the list: whom you deleted is still known (``gone``), so that no sheet brings them back."""
        marks = ",".join("?" * len(states))
        return self.store._all(f"SELECT * FROM prospects WHERE campaign=? AND gone=0{f' AND state IN ({marks})' if states else ''} ORDER BY n LIMIT ?", campaign_id, *states, limit)

    def _need(self, campaign_id: object) -> dict:
        found = self.store.one("campaigns", str(campaign_id or ""))
        if found is None:
            raise MailError("that campaign is not there any more")
        return found

    def midnight(self, days_ago: int = 0) -> float:
        now = self.room.now()
        return datetime.combine(now.date() - timedelta(days=days_ago), clock_time(0), now.tzinfo).timestamp()

    def sent_since(self, since: float, campaign_id: str = "") -> list[dict]:
        rows = self.store._all(f"SELECT l.*, p.campaign, p.company FROM letters l JOIN prospects p ON p.id=l.prospect WHERE l.{_KINDS} AND l.state IN ('sent','sending','unsure') "
                               "AND COALESCE(l.sent,l.changed)>=?", since)
        return [r for r in rows if not campaign_id or r["campaign"] == campaign_id]

    def _allowed(self, c: dict) -> int:
        """A mailbox that never sent much starts slowly: 10 on the first day, 5 more on each day it sent."""
        days = self.store._all(f"SELECT COUNT(DISTINCT CAST((sent - ?) / 86400 AS INTEGER)) n FROM letters WHERE {_KINDS} AND state='sent' AND sent<? AND sent>?",
                               self.midnight(60), self.midnight(), self.midnight(60))[0]["n"]
        return min(int(c["per_day"]), WARM_UP + WARMER * days)

    def _is_open(self, c: dict, now: datetime) -> bool:
        return clock_time.fromisoformat(c["from_time"]) <= now.time() < clock_time.fromisoformat(c["to_time"]) and not self._closed(c, now.date())

    def _closed(self, c: dict, day: date) -> bool:
        """A weekend or a public holiday, for a campaign that only writes on working days."""
        return bool(c["weekdays"]) and (day.weekday() >= 5 or bool(self.holidays.name(day)))

    @staticmethod
    def _pause_between(c: dict, letters: int) -> float:
        """Seconds between two letters: spread over the hours of the day, as somebody who writes them would."""
        a, b = clock_time.fromisoformat(c["from_time"]), clock_time.fromisoformat(c["to_time"])
        length = max(1800.0, (b.hour * 60 + b.minute - a.hour * 60 - a.minute) * 60.0)
        return min(1800.0, max(240.0, length / max(1, letters)))

    def _in_line(self, campaign_id: str) -> dict[str, dict]:
        """One person at a time in each company: {who waits: the colleague they wait for}. The next one's turn comes when the first stays quiet, bounces or is skipped."""
        turn: dict[str, dict] = {}
        waits: dict[str, dict] = {}
        rows = self._prospects(campaign_id)
        for states in (("asked", "going", "sent", "answered"), ("ready",), ("found",)):
            for p in rows:
                if p["state"] not in states:
                    continue
                keys = _house(p)
                first = next((turn[k] for k in keys if k in turn), None)
                if first is not None and p["step"] == 0 and not p["anyway"] and p["state"] in ("ready", "found"):
                    waits[p["id"]] = first
                for k in keys:
                    turn.setdefault(k, first or p)
        return waits

    def _never(self) -> list[str]:
        return self.store.get("never", [])

    def check_limit(self) -> None:
        if len(self.sent_since(self.midnight())) >= A_DAY:
            raise MailError(f"{A_DAY} outreach letters went today: the rest can go tomorrow, or Gmail stops trusting your address")

    def attachment(self, letter: dict) -> tuple[str, bytes] | None:
        """The PDF that goes with a letter: a campaign's own, or your resume."""
        if not letter["attach"]:
            return None
        p = self.store.one("prospects", letter["prospect"] or "") if letter["kind"] in ("cold", "try") else None
        own = self.store.file(f"{p['campaign']}.pdf") if p else None
        try:
            return letter["attach"], (own if own and own.is_file() else self.store.file(MY_PDF)).read_bytes()
        except OSError:
            raise MailError(f"{letter['attach']} is not there any more: add it again") from None

    # ---- all day ----

    def step(self) -> None:
        if not self.store.settings()["on"]:
            return
        self.sign_again()
        self._come_back()
        self._week()
        if not self.store._all("SELECT 1 FROM campaigns WHERE state IN ('draft','running') LIMIT 1"):
            return
        try:
            self._watch_sending()
            self._send_next()
            self._finish()
        except IntegrationError as exc:  # Google cannot be reached: the mailroom says so
            log.info("Outreach waits: %s", clip(exc, 120))
            self._next = self.clock() + 120
        self._drafted()
        self._report()
        if self._working.acquire(blocking=False):  # looking up and writing take a while, and the post must not wait for them
            if self._wait:
                self._work()
            else:
                threading.Thread(target=self._work, name="xenio-outreach", daemon=True).start()

    def _work(self) -> None:
        try:
            self.holidays.look()
            for _ in range(500):
                if self.idle() or not self.store.settings()["on"] or not self._one_job():
                    return
        except Exception:  # noqa: BLE001 - looked at again in a few seconds
            log.exception("A campaign had a problem")
        finally:
            self._working.release()

    def _one_job(self) -> bool:
        now = self.clock()
        for c in self._campaigns("running", "draft"):
            if self._follows(c["id"]).get("next", now + 1) <= now:
                self._look_in(c)
                return True
        can_write = now >= self._no_model
        for c in self._campaigns("running", "draft"):
            unsure = next((p for p in self._prospects(c["id"], "ready", "found") if not p["proof"]), None)
            if unsure:
                with self.room.work.on("find", unsure["company"]):
                    self._prove(c, unsure)
                return True
            if c["state"] == "running" and (back := self._came_back(c)):
                with self.room.work.on("find", back[0]["company"]):
                    self._second_try(c, back[0])
                return True
        for c in reversed(self._campaigns("running", "draft")):
            running = c["state"] == "running"
            if can_write:
                due = self.store._all(f"SELECT * FROM prospects WHERE campaign=? AND {_DUE} AND body='' AND next_at<? AND tries<? ORDER BY next_at LIMIT 1", c["id"], c["follow"], now + BEFORE, TRIES)
                if due:
                    with self.room.work.on("find", due[0]["company"]):
                        self._write_next(c, due[0])
                    return True
            ahead, waits = max(SAMPLES, self._allowed(c)) if running else SAMPLES, self._in_line(c["id"])
            written = sum(p["id"] not in waits for p in self._prospects(c["id"], "ready", "asked"))
            found = min((p for p in self._prospects(c["id"], "found") if p["id"] not in waits), key=self._rank(), default=None)
            if can_write and written < ahead and found:
                with self.room.work.on("find", found["company"]):
                    self._write_first(c, found)
                return True
            new = [p for p in self._prospects(c["id"], "new") if (p["next_at"] or 0) <= now]
            if new:
                with self.room.work.on("find", new[0]["company"]):
                    self._look_up(c, new)
                return True
        return False

    # ---- the Google Sheet it follows ----

    def _follows(self, campaign_id: str) -> dict:
        return self.store.get(f"sheet_{campaign_id}") or {}

    def _follow(self, campaign_id: str, given: dict, rows: list[dict]) -> None:
        """This campaign follows a sheet from now on. ``given``: {"url", "kinds": what you said each column holds, "name", "tab"}; ``rows``: who is taken from it already."""
        found = link.find(given.get("url"))
        if not found:
            raise MailError("that is not the link of a Google Sheet")
        kinds = given.get("kinds") if isinstance(given.get("kinds"), dict) else {}
        old = self._follows(campaign_id)
        seen = {*(old.get("seen") or [] if old.get("doc") == found[1] else []), *(str(k) for k in given.get("seen") or []), *map(sheet.key, rows)}
        self.store.put(f"sheet_{campaign_id}", {"doc": found[1], "gid": str(given.get("gid") or found[2]), "name": clip(given.get("name") or "your Google Sheet", 80), "tab": clip(given.get("tab"), 80),
                                                "kinds": {clip(k, 200): v for k, v in kinds.items() if v in sheet.KINDS or v == ""}, "seen": sorted(seen), "read": self.clock(), "next": self.clock() + LOOK_AGAIN,
                                                "settling": "", "problem": "", "locked": False, "told": "", "added": 0, "added_at": None})

    def _look_in(self, c: dict, now: bool = False) -> int:
        """Takes the companies that are new in the sheet. ``now``: you pressed the button, so they are not waited for and a problem is said to you."""
        with self._looking:
            follows = self._follows(c["id"])
            if not follows:
                return 0
            with self.room.work.on("sheet"):
                return self._new_ones(c, follows, now)

    def _new_ones(self, c: dict, follows: dict, now: bool) -> int:
        def keep(**change) -> None:
            if self._follows(c["id"]).get("doc") == follows["doc"]:  # (you may have taken the link away while Google answered)
                self.store.put(f"sheet_{c['id']}", {**follows, **change})

        at = self.clock()
        try:
            got = self.open_sheet(follows["doc"], follows["gid"], True)
            rows = sheet.people([follows["kinds"].get(x["title"] or str(i), x["kind"]) for i, x in enumerate(got["columns"])], got["rows"], link.DEEP)
        except IntegrationError as exc:  # Google is away: that passes
            log.info("A sheet could not be read: %s", clip(exc, 120))
            keep(next=at + LATER / 3, **({"problem": "Google could not be reached since yesterday"} if at - follows["read"] > 86400 else {}))
            if now:
                raise
            return 0
        except MailError as exc:
            why, again = str(exc), follows["problem"] == str(exc)  # said when it is still so the next time: a sheet that is being filled can be empty for a moment
            if again and follows["told"] != why and not now:
                self._tell("I cannot read your sheet any more", f"“{c['name']}” follows it: {why}.", tag="sheet")
            keep(problem=why, locked=isinstance(exc, link.Locked), next=at + LATER, told=why if again or now else follows["told"])
            if now:
                raise
            return 0
        seen, well = set(follows["seen"]), {"read": at, "next": at + LOOK_AGAIN, "problem": "", "locked": False, "told": "", "gid": got["gid"] or follows["gid"], "settling": "", **({"name": got["name"]} if got["name"] != "Google Sheet" else {})}
        new = [x for x in rows if sheet.key(x) not in seen]
        if not new:
            keep(**well)
            return 0
        mark = hashlib.sha256("\n".join("\t".join(x.values()) for x in rows).encode()).hexdigest()[:16]
        if follows["settling"] != mark and not now:
            keep(**{**well, "settling": mark, "next": at + SETTLES, "problem": follows["problem"], "locked": follows["locked"], "told": follows["told"]})
            return 0
        room = sheet.MAX_ROWS - len(self._prospects(c["id"]))
        n = self._add(c["id"], new[:room]) if room > 0 else 0
        full = f"this campaign is full with {sheet.MAX_ROWS} companies: end it and make a new one with the same link" if len(new) > room else ""
        if full and follows["told"] != full:
            self._tell(f"“{c['name']}” is full", f"There are more companies in your sheet than its {sheet.MAX_ROWS}. End it and make a new one with the same link: I never write to the same address twice.", tag="sheet")
        keep(**{**well, "problem": full, "told": full, "seen": sorted(seen | {sheet.key(x) for x in new[:max(0, room)]}), **({"added": n, "added_at": at} if n else {})})
        if n and not now:
            self._tell(f"{n} new {'company' if n == 1 else 'companies'} in your sheet", f"I took {'it' if n == 1 else 'them'} into “{c['name']}”." + (f" {self.outlook(self.store.one('campaigns', c['id']) or c)}"), tag="sheet")
        return n

    def _with_sheet(self, p: dict) -> dict:
        """The link of a Google Sheet among the companies you typed, or said to XENIO: the sheet is read, and followed from then on."""
        found = link.find(p.get("companies"))
        if not found or p.get("sheet"):
            return p
        got = self.open_sheet(found[1], found[2])
        return {**p, "companies": str(p["companies"]).replace(found[0], ""), **_as_given(got, found[0])}

    # ---- finding out where to write ----

    def _look_up(self, c: dict, new: list[dict]) -> None:
        p = new[0]
        unknown = [x for x in new if not x["site"] and x["address"].partition("@")[2] in ("", *lookup.FREE) and x["id"] not in self._guessed][:25]
        if unknown and unknown[0]["id"] == p["id"]:
            self._guessed |= {x["id"] for x in unknown}
            try:
                sites = reader.own_sites(self.room.model(c["id"]), list(dict.fromkeys(x["company"] for x in unknown)))
            except Exception as exc:  # noqa: BLE001 - then the search has to find them
                log.info("No model named the websites: %s", type(exc).__name__)
                sites = {}
            for x in unknown:
                if sites.get(x["company"]):
                    self.store.change("prospects", x["id"], "new", site=sites[x["company"]], sure=0)
            p = self.store.one("prospects", p["id"]) or p
        address = p["address"]
        if address and address not in self._wrong() and (why := self._stop_for(address, p)):
            self.store.change("prospects", p["id"], "new", state="needs", why=why)
            return
        domain = address.partition("@")[2]
        site, sure = (p["site"], bool(p["sure"])) if p["site"] else (domain, True) if domain and domain not in lookup.FREE else ("", False)
        posting = sheet.posting(p["note"])
        if address and not site and not posting and p["company"] in (p["person"], address):  # someone, but no company: there is nothing to look up
            self.store.change("prospects", p["id"], "new", state="found", why="", tries=0, next_at=None, proof="you")
            return
        try:
            self._tools = self._tools or self._web()
            got = lookup.company(self._tools, p["company"], site, sure, bool(p["role"]) or lookup.wants_a_job(c["goal"]), p["id"], need_address=not address, role=p["role"] or c["goal"][:80], posting=posting)
        except lookup.Later as exc:
            if address:  # where to write is known: the letter then says less about them
                got = {"site": site, "address": "", "facts": "", "why": ""}
            elif p["tries"] + 1 < TRIES:
                self.store.change("prospects", p["id"], "new", tries=p["tries"] + 1, next_at=self.clock() + LATER, why="the web did not answer: XENIO tries again")
                return
            else:
                got = {"site": "", "address": "", "facts": "", "why": f"XENIO could not look it up ({clip(exc, 80)})"}
        address = address or got["address"]
        why = got["why"] if not address else "" if p["address"] else self._stop_for(address, p)
        change = {"state": "found" if address and not why else "needs", "address": address, "site": got["site"] or p["site"], "facts": got["facts"], "why": why, "tries": 0, "next_at": None}
        self.store.change("prospects", p["id"], "new", **change, **({"proof": "site"} if address and not p["address"] else {}))
        if p["address"] and not why:
            self._prove(c, {**p, **change}, got.get("pages") or [])

    # ---- is the address right? ----

    def _wrong(self) -> set[str]:
        """Addresses that sent a letter back, in any campaign."""
        return {*self.store.get("wrong", []), *(r["address"] for r in self.store._all("SELECT address FROM prospects WHERE state='bounced' AND why=?", NO_ONE))}

    def _site(self, p: dict) -> str:
        domain = p["address"].partition("@")[2]
        return p["site"] or (domain if domain not in lookup.FREE else "")

    def _their_pages(self, p: dict) -> list[str] | None:
        """What the company's website shows. None when it did not answer."""
        try:
            self._tools = self._tools or self._web()
            return lookup.pages(self._tools, self._site(p), f"{p['id']}-address")
        except WebError:
            return None

    def _prove(self, c: dict, p: dict, pages: list[str] | None = None) -> None:
        """Whether the address from your list can be right. A wrong one is replaced by what the company's website shows, else the company is left out. Nobody can ask
        a mailbox whether it is there, so an address that is only not on the website stays, and is written to last."""
        address, domain = p["address"], p["address"].partition("@")[2]
        if p["anyway"] or (domain in lookup.FREE and address not in self._wrong()):
            self.store.change("prospects", p["id"], p["state"], proof="you")
            return
        if pages is None and self._site(p):
            pages = self._their_pages(p)
        wrong = self._wrong()
        dead = "a letter to it came back before" if address in wrong else f"{domain} does not take email" if getattr(self._tools, "takes_mail", lambda _d: None)(domain) is False else ""
        if not dead and address in lookup.shown(pages or []):
            self.store.change("prospects", p["id"], p["state"], proof="site")
            return
        job = bool(p["role"]) or lookup.wants_a_job(c["goal"])
        other = lookup.instead(pages or [], self._site(p), job, {address, *wrong})
        if other and (dead or lookup.is_shared(address) and (lookup.for_jobs(other) or not job)):
            if not self._stop_for(other, p):
                self.store.change("prospects", p["id"], p["state"], address=other, former=address, proof="site")
                return
        if dead:
            self.store.change("prospects", p["id"], p["state"], state="skipped", proof="bad", why=f"the address {address} is wrong: {dead}", body="", next_at=None)
        else:
            self.store.change("prospects", p["id"], p["state"], proof="none" if pages else "away")

    def _came_back(self, c: dict) -> list[dict]:
        """Whose first letter came back this week, and for whom no other address was looked for yet."""
        return self.store._all("SELECT * FROM prospects WHERE campaign=? AND state='bounced' AND step=1 AND gone=0 AND former='' AND proof!='bad' AND why=? AND changed>? LIMIT 1", c["id"], NO_ONE, self.clock() - 7 * 86400)

    def _second_try(self, c: dict, p: dict) -> None:
        """The first letter came back, so nobody has read it: it goes once more to another address on their website, when there is one."""
        pages = (self._their_pages(p) if self._site(p) else None) or []
        other = lookup.instead(pages, self._site(p), bool(p["role"]) or lookup.wants_a_job(c["goal"]), {p["address"], *self._wrong()})
        if not other or self._stop_for(other, p):
            self.store.change("prospects", p["id"], "bounced", proof="bad")
            return
        letter = self.store.letter(p["letter"] or "") or {}
        self.store.put("wrong", list(dict.fromkeys([*self.store.get("wrong", []), p["address"]]))[-500:])
        self.store.change("prospects", p["id"], "bounced", state="ready" if letter.get("body") else "found", address=other, former=p["address"], proof="site", subject=letter.get("subject") or "", body=letter.get("body") or "",
                          step=0, thread="", letter="", why="", tries=0, sent=None, next_at=None)

    def _stop_for(self, address: str, p: dict) -> str:
        """A reason to ask you before writing there, or ""."""
        campaign_id = p["campaign"]
        if address in self._never():
            return "they asked not to be written to"
        if p["anyway"]:
            return ""
        before = self.store._all("SELECT c.name FROM prospects p JOIN campaigns c ON c.id=p.campaign WHERE p.address=? AND p.campaign!=? AND p.sent>? LIMIT 1", address, campaign_id, self.clock() - AGAIN_AFTER)
        if before:
            return f"you wrote to them for “{before[0]['name']}” not long ago"
        if self.store._all("SELECT 1 FROM prospects WHERE address=? AND campaign=? AND id!=? AND gone=0 AND state NOT IN ('new','needs','skipped') LIMIT 1", address, campaign_id, p["id"]):
            return "another company of this list has the same address"
        try:
            return WROTE_BEFORE if self.room.gmail.ids(f"in:sent to:{address}", 1) else ""
        except IntegrationError:
            return ""  # looked at once more before the letter goes

    # ---- writing ----

    def _about(self, c: dict) -> str:
        """What this campaign's letters may say about you: your profile, and what you added for this one."""
        mine, more = self.me()["about"], c["about"].strip()
        return "\n".join(x for x in (mine, more) if x and not (x is more and more in mine))

    def _problem_with(self, made: dict, c: dict, p: dict, first: bool) -> str:
        """What a model may get wrong and nobody would see before it goes: gaps, made-up links, addresses, numbers or attachments."""
        body = made["body"]
        given = " ".join([c["goal"], c["about"], c["how"], p["note"], p["role"], p["facts"] or "", p["site"] or "", p["company"], *self.me()["links"].values(), self.store.settings()["name"], self.room.gmail.account()]).lower()
        if len(body) < 40 or len(body) > 2500:
            return "it was empty, or far too long"
        if first and (not made["subject"] or re.match(r"\s*(re|fwd?)\s*:", made["subject"], re.IGNORECASE)):
            return "the subject was missing or pretended to be an answer"
        if rules.BLANK.search(body) or rules.BLANK.search(made["subject"]):
            return "it left a gap in square brackets"
        if stock := _STOCK.search(body):
            return f"it holds a phrase that everybody writes ({stock.group(0)})"
        if not first and (since := _SINCE.search(body)):
            return f"it tells what happened since the letter, which nobody told you ({since.group(0)})"
        if made_up := _made_up(re.sub(r"\b(10|15|20|30)[- ]?min", "", body), given):  # "a 15-minute call" is a question, not a fact
            return made_up
        if first and not c["attach"] and re.search(r"\b(attached|attachment|enclosed)\b", body, re.IGNORECASE) and "attach" not in given:
            return "it says that something is attached, and nothing is"
        return ""

    def _write(self, c: dict, p: dict, first: bool, make: Callable[[str], dict]) -> dict | None:
        problem = p["why"] if p["tries"] else ""
        try:
            made = make(problem)
            problem = self._problem_with(made, c, p, first)
        except Exception as exc:  # noqa: BLE001 - the models are away
            log.info("A campaign letter could not be written: %s", type(exc).__name__)
            self._no_model = self.clock() + (3600 if isinstance(exc, OverBudget) else 300)
            return None
        if not problem:
            return made
        tries = p["tries"] + 1
        if tries >= TRIES:
            self.store.change("prospects", p["id"], p["state"], tries=tries, **({"state": "needs", "why": "XENIO could not write this one well: write it yourself, or skip it", **made} if first else {"why": problem}))
        else:
            self.store.change("prospects", p["id"], p["state"], tries=tries, why=problem)
        return None

    def _write_first(self, c: dict, p: dict) -> None:
        c, settings = {**c, "about": self._about(c)}, self.store.settings()
        way = learn.choose(self._letters()[0], self._dice)
        made = self._write(c, p, True, lambda problem: reader.first_letter(self.room.model(c["id"]), c, p, settings, problem, learn.way(way)))
        if made and settings["name"] == self.store.settings()["name"]:  # you may have said meanwhile what your name is
            body = reader.with_links(made["body"], me.signature(self.me()["links"]))
            self.store.change("prospects", p["id"], "found", state="ready", subject=made["subject"], body=body, why="", tries=0, next_at=None, own=0, way=way)

    def _write_next(self, c: dict, p: dict) -> None:
        c, back = {**c, "about": self._about(c)}, p["stance"] == "later"
        letters = self.store._all("SELECT body FROM letters WHERE prospect=? AND state='sent' ORDER BY sent LIMIT 1", p["id"])
        model, settings, before = self.room.model(c["id"]), self.store.settings(), letters[0]["body"] if letters else ""
        made = self._write(c, p, False, (lambda problem: reader.back_letter(model, c, p, settings, before, problem)) if back else
                           lambda problem: reader.next_letter(model, c, p, settings, p["step"], p["step"] >= c["follow"], before, problem))
        if made:
            self.store.change("prospects", p["id"], "sent", body=made["body"], why="", tries=0)
        elif (self.store.one("prospects", p["id"]) or {}).get("tries", 0) >= TRIES:  # better no letter than a bad one
            if back:
                self.store.change("prospects", p["id"], "sent", state="answered", next_at=None, tries=0, why="they asked you to write again now")
                self._tell(f"{p['company']} asked you to write again now", "I could not write that letter well. It is yours.")
            else:
                self.store.change("prospects", p["id"], "sent", step=c["follow"] + 1, next_at=self.clock() + WAIT_AT_END * 86400, tries=0, why="")

    # ---- sending ----

    def _send_next(self) -> None:
        now, today = self.clock(), self.sent_since(self.midnight())
        if now < max(self._next, self.store.get("outreach_next", 0)) or len(today) >= A_DAY:
            return
        turn = {c["id"]: max((x["changed"] for x in today if x["campaign"] == c["id"]), default=0) for c in self._campaigns("running", "draft")}
        for c in sorted(self._campaigns("running", "draft"), key=lambda c: turn[c["id"]]):  # from a draft only the follow-ups of what you sent yourself
            is_open, allowed = self._is_open(c, self.room.now()), self._allowed(c)
            if not is_open or sum(x["campaign"] == c["id"] for x in today) + len(self._prospects(c["id"], "asked")) >= allowed:
                continue
            due = self.store._all(f"SELECT * FROM prospects WHERE campaign=? AND {_DUE} AND body!='' AND next_at<=? ORDER BY next_at LIMIT 5", c["id"], c["follow"], now)
            follow = next((p for p in due if self._still_quiet(p)), None)
            if follow is None and c["state"] == "draft":
                continue
            waits = {} if follow else self._in_line(c["id"])
            p = follow or next((p for p in sorted((p for p in self._prospects(c["id"], "ready") if p["id"] not in waits and p["proof"]), key=self._rank())[:5] if self._still_new(p)), None)
            if p is None:
                continue
            self._send(c, p)
            pause = 30 if c["each_first"] else self._pause_between(c, allowed) * (0.7 + 0.6 * self._dice())
            self._next = now + pause
            self.store.put("outreach_next", self._next)
            return

    def _still_new(self, p: dict) -> bool:
        """Looked at again right before a first letter goes: nobody gets two, whatever happened in between."""
        if not p["anyway"] and self.room.gmail.ids(f"in:sent to:{p['address']}", 1):
            self.store.change("prospects", p["id"], state="needs", why=WROTE_BEFORE)
            return False
        return True

    def _still_quiet(self, p: dict) -> bool:
        """Nobody wrote in this conversation since: neither they nor you. What the mailroom has not read (you filed it away before it looked) it reads now."""
        talk, back = self.room.gmail.talk(p["thread"]), p["stance"] == "later"
        ours = {r["gmail"] for r in self.store._all("SELECT gmail FROM letters WHERE prospect=? AND state='sent'", p["id"])}
        unread = [m["id"] for m in talk if not m["mine"] and not self.store.seen(m["id"])]  # one that is read was an automatic answer, or what they said before
        if unread:
            self.store.put("also", list(dict.fromkeys([*self.store.get("also", []), *unread]))[-50:])
            self.store.change("prospects", p["id"], next_at=self.clock() + 3600)
            return False
        if any(m["mine"] and m["id"] not in ours and (not back or m["at"] > self.clock() - 7 * 86400) for m in talk):
            self.store.change("prospects", p["id"], state="answered", stance="other", answer=learn.YOURSELF, answered=self.clock(), body="", next_at=None)
            return False
        p["message_id"] = talk[-1]["message_id"] if talk else ""
        return True

    def _send_now(self, one: dict, p: dict) -> dict:
        """You pressed Send now: this one letter goes at once, whatever the hour, the day, the pause between letters or the turn of a colleague, and also when the campaign is a draft or paused.
        What stays: nobody gets it twice, nobody who asked not to be written to gets one, and Gmail's limit for a day."""
        c = self._need(one["campaign"])
        if one["state"] == "going" or one["sent"] and not one["body"] and self.clock() - one["sent"] < 600:
            return {"campaign": self.detail(c["id"])}  # pressed twice, or the first answer was lost on a weak line
        if not self.store.settings()["name"]:
            raise MailError(NO_NAME)
        if not self.room.gmail.can_send():
            raise MailError("XENIO may not send email yet: allow it on your Mac, in Mail")
        if one["state"] not in ("ready", "needs", "sent") or not (one["body"] or p.get("body")):
            raise MailError("there is no letter to send yet: XENIO is still writing it" if one["state"] in ("new", "found") else "nothing waits to be sent to them")
        if one["address"] in self._never():
            raise MailError("they asked not to be written to, and that is respected")
        if not one["address"]:
            raise MailError("add an address first")
        self.check_limit()
        knew = one["why"] == WROTE_BEFORE  # you were told, and pressed again
        words = {k: p[k] for k in ("body",) + (() if one["step"] else ("subject",)) if isinstance(p.get(k), str) and p[k] != one[k]}
        if words:
            self._change_one(one, words)
        self.store.change("prospects", one["id"], **({"state": "ready"} if one["state"] == "needs" else {}), **({"anyway": 1} if one["step"] == 0 and (knew or one["state"] == "needs") else {}))
        one = self.store.one("prospects", one["id"]) or one
        if one["step"] == 0 and not self._still_new(one):
            raise MailError(f"{WROTE_BEFORE}. Press Send now again to send it all the same")
        if one["step"] and not self._still_quiet(one):
            raise MailError("somebody wrote in this conversation meanwhile: have a look at it first")
        self._send(c, one, yours=True)
        letter = self.store.letter((self.store.one("prospects", one["id"]) or {}).get("letter") or "") or {}
        if letter.get("state") == "unsure":
            raise MailError("the line broke while it was going out. XENIO looks into your Sent mail and does not send it twice")
        if letter.get("state") != "sent":
            raise MailError(f"it did not go: {letter.get('error') or 'try it again in a moment'}")
        if c["state"] == "done":  # there is something to do again: to watch for their answer, and to follow up
            self.store.change("campaigns", c["id"], state="running")
        self.store.put("outreach_next", max(self.store.get("outreach_next", 0), self.clock() + 240))  # the campaign's own next letter keeps its distance
        return {"campaign": self.detail(c["id"])}

    def _send(self, c: dict, p: dict, yours: bool = False) -> None:
        """``yours``: you pressed Send now, so it asks nothing and says to you what went wrong."""
        first, back = p["step"] == 0, p["stance"] == "later"
        ask = not yours and bool(c["each_first"]) or not yours and (p["anyway"] == ASK and first) or (not yours and back and not c["alone"])
        subject = p["subject"] if first else f"Re: {p['subject']}"
        letter = self.store.add({"kind": "cold" if first else "follow", "origin": "campaign", "to_address": p["address"], "subject": subject, "body": p["body"], "thread": "" if first else p["thread"],
                                 "reply_to": p.get("message_id") or "", "refs": p.get("message_id") or "", "prospect": p["id"], "about": p["company"], "attach": c["attach"] if first else "",
                                 "why": f"“{c['name']}”" + ("" if first else ", as they asked" if back else f", follow-up {p['step']}")}, f"written for “{c['name']}”")
        if not self.store.change("prospects", p["id"], "ready" if first else "sent", state="asked" if ask else "going", letter=letter["id"]):
            self.store.forget(letter["id"])  # skipped by you a moment ago
            return
        if ask:
            if len(self._prospects(c["id"], "asked")) == 1 or not c["each_first"]:
                self._tell("A letter is ready", f"To {p['company']}, for “{c['name']}”. It waits for your yes.")
            return
        try:
            self.room._send(letter["id"], ("waiting",), "sent, with your press on Send now" if yours else f"sent for “{c['name']}”")
        except MailError as exc:
            self.store.forget(letter["id"])
            self.store.change("prospects", p["id"], state="ready" if first else "sent", letter="")
            if yours:
                raise
            self._pause(c, str(exc))
            return
        self.went(letter["id"])

    def went(self, letter_id: str) -> None:
        """What became of a campaign letter: called after it was sent, by XENIO or by your tap."""
        letter = self.store.letter(letter_id)
        p = self.store.one("prospects", letter["prospect"]) if letter and letter["kind"] in CAMPAIGN else None
        if p is None or p["state"] not in ("going", "asked"):
            return
        c = self.store.one("campaigns", p["campaign"]) or {"follow": 0}
        if letter["state"] == "sent":
            step = p["step"] + 1
            days = GAPS[min(step - 1, len(GAPS) - 1)] if step <= c["follow"] else WAIT_AT_END
            self.store.change("prospects", p["id"], state="sent", step=step, thread=letter["thread"], subject=p["subject"] if p["step"] else letter["subject"], sent=letter["sent"],
                              next_at=letter["sent"] + days * 86400 - 3600, body="", tries=0, why="", letter=letter_id, stance="")
        elif letter["state"] == "failed" and p["state"] == "going":
            self.store.move(letter_id, ("failed",), "declined", "not sent for the campaign")
            self.store.change("prospects", p["id"], state="silent" if p["step"] else "needs", why=f"it did not go: {letter['error']}")
        elif letter["state"] == "declined":
            self.store.change("prospects", p["id"], state="answered" if p["stance"] == "later" else "silent" if p["step"] else "skipped", why="you dropped the follow-up" if p["step"] else "you dropped it", body="", next_at=None)

    def _watch_sending(self) -> None:
        """A letter whose line broke: it is looked for in your Sent mail, and tried again only when it is surely not there."""
        for p in self.store._all("SELECT * FROM prospects WHERE state IN ('going','asked')"):
            letter = self.store.letter(p["letter"] or "")
            if letter and p["state"] == "asked" and letter["state"] not in ("sent", "declined"):
                continue  # in the queue, for your yes
            if letter is None or letter["state"] == "waiting":  # XENIO stopped before it was handed over
                if letter:
                    self.store.forget(letter["id"])
                self.store.change("prospects", p["id"], state="ready" if p["step"] == 0 else "sent", letter="")
            elif letter["state"] in ("sent", "failed", "declined"):
                self.went(letter["id"])
            elif letter["state"] == "unsure" and self.clock() - letter["changed"] > 120 and self.clock() - (letter["looked"] or 0) > 120:
                self.store.looked_at(letter["id"])
                if self.room.found_sent(letter):
                    self.went(letter["id"])
                elif self.clock() - letter["changed"] > 900:
                    self.store.forget(letter["id"])
                    self.store.change("prospects", p["id"], state="ready" if p["step"] == 0 else "sent", letter="")

    def _finish(self) -> None:
        now = self.clock()
        for c in self._campaigns("running"):
            for p in self.store._all("SELECT * FROM prospects WHERE campaign=? AND state='sent' AND step>? AND stance!='later' AND next_at<=? LIMIT 5", c["id"], c["follow"], now):
                if self._still_quiet(p):
                    self.store.change("prospects", p["id"], state="silent")
            if not self._prospects(c["id"], *TO_DO, "sent", limit=1) and not self._follows(c["id"]) and not self._goes_on(c["id"]) and not self._came_back(c):
                self.store.change("campaigns", c["id"], state="done", why="")
                n = self._numbers(c["id"])
                self._tell(f"“{c['name']}” is finished", f"I wrote to {n['written']} compan{'y' if n['written'] == 1 else 'ies'} and {n['answered']} answered." + (f" {n['needs']} still need something from you." if n["needs"] else ""))

    def _goes_on(self, campaign_id: str) -> bool:
        """A company that answered is not done with: they wrote just now, an answer waits or has just gone, a talk is coming, you still have something to do, or they want to hear from you later."""
        now = self.clock()
        return bool(self.store._all(
            "SELECT 1 FROM prospects p WHERE p.campaign=? AND p.state='answered' AND (p.answered>? OR p.stance='later' AND p.next_at IS NOT NULL "
            "OR EXISTS (SELECT 1 FROM letters l WHERE l.prospect=p.id AND (l.state IN ('waiting','holding') OR l.state='sent' AND l.kind IN ('reply','nudge') AND l.sent>?)) "
            "OR EXISTS (SELECT 1 FROM mail m WHERE m.prospect=p.id AND m.todo!='' AND m.seen=0 AND m.at>?) "
            "OR EXISTS (SELECT 1 FROM dates d WHERE d.prospect=p.id AND d.state IN ('fixed','ask') AND d.start>?)) LIMIT 1", campaign_id, now - 7200, now - QUIET_AFTER, now - QUIET_AFTER, now))

    def _drafted(self) -> None:
        """Everybody is looked up and the first letters are written: you are told once that it waits for your Start."""
        told = self.store.get("drafts_told", [])
        for c in self._campaigns("draft"):
            n = self._numbers(c["id"])
            if c["id"] in told or n["looking"] or not n["all"] or n["ready"] < min(SAMPLES, n["to_go"]):
                continue
            told = [*told, c["id"]][-50:]
            self.store.put("drafts_told", told)
            missing = self.missing(c["id"])
            if n["to_go"]:
                self._tell(f"“{c['name']}” is ready", f"I can write to {n['reach']}, and the first letters are written. Read them, then press Start."
                           + (f" The rest need you: {missing}." if missing else ""))
            elif missing:
                self._tell(f"“{c['name']}” needs you", f"I cannot write to any of these companies yet: {missing}. You decide on the campaign's page.")

    def missing(self, campaign_id: str) -> str:
        return say.missing(self._prospects(campaign_id, "needs"))

    def _pause(self, c: dict, why: str) -> None:
        self.store.change("campaigns", c["id"], state="paused", why=why)
        self._tell(f"I paused “{c['name']}”", why[:1].upper() + why[1:] + ".", urgent=True)

    # ---- what comes back ----

    def whose(self, mail: dict, address: str) -> dict | None:
        """The company this email comes from, when it is one you wrote to: by the conversation, else by who wrote, else by a colleague's address at the same company."""
        wrote = "step>0 AND state IN ('sent','going','asked','silent','answered','bounced') ORDER BY sent DESC LIMIT 1"
        headers, domain = mail["headers"], address.partition("@")[2]
        rows = self.store._all(f"SELECT * FROM prospects WHERE thread=? AND thread!='' AND {wrote}", mail["thread"])
        if not rows and (failed := rules.address_of(headers.get("x-failed-recipients", ""))):
            rows = self.store._all(f"SELECT * FROM prospects WHERE address=? AND {wrote}", failed)
        if not rows and address and not any(headers.get(h) for h in _LIST):
            rows = self.store._all(f"SELECT * FROM prospects WHERE address=? AND {wrote}", address)
            if not rows and domain not in lookup.FREE and not rules.is_bulk(headers, address):
                rows = self.store._all(f"SELECT * FROM prospects WHERE (site=? OR address LIKE ?) AND sent>? AND {wrote}", domain, f"%@{domain}", self.clock() - 60 * 86400)
        return rows[0] if rows else None

    def bounced(self, p: dict, mail: dict) -> bool:
        """Taken when this is a mail server saying that the letter did not arrive."""
        sender = rules.address_of(mail["sender"])
        if not (re.match(r"(mailer-daemon|postmaster)@", sender) or mail["headers"].get("x-failed-recipients")):
            return False
        if _DELAY.search(mail["subject"]):
            return True  # still trying: nothing to do
        gone = _NO_SUCH.search(mail["body"])
        self.store.change("prospects", p["id"], state="bounced", why=NO_ONE if gone else "their mail server sent the letter back", body="", next_at=None)
        c = self.store.one("campaigns", p["campaign"])
        back = {**self.store.get("came_back", {}), p["letter"]: p["proof"]}  # also when the company gets a second letter, to another address
        self.store.put("came_back", dict(list(back.items())[-300:]))
        recent = self.store._all("SELECT l.id, p.state, p.letter FROM letters l JOIN prospects p ON p.id=l.prospect WHERE p.campaign=? AND l.kind='cold' AND l.state='sent' ORDER BY l.sent DESC LIMIT 20", p["campaign"])
        wrong = sum(r["id"] in back or (r["state"] == "bounced" and r["letter"] == r["id"]) for r in recent)
        if c and p["proof"] == "none":
            self._no_more_guesses(c, back)
        if c and c["state"] == "running" and wrong >= 3 and wrong * 5 >= len(recent):
            self._pause(c, f"{wrong} of the last {len(recent)} letters came back. With more of those, Gmail stops trusting your address. Check the list, then press Continue")
        return True

    def _no_more_guesses(self, c: dict, back: dict[str, str]) -> None:
        """Addresses that no website shows turn out to be wrong: the others of that kind are left out, before Gmail trusts you less."""
        ours = {r["id"] for r in self.store._all("SELECT l.id FROM letters l JOIN prospects p ON p.id=l.prospect WHERE p.campaign=?", c["id"])}
        if sum(proof == "none" for letter, proof in back.items() if letter in ours) < UNPROVEN:
            return
        out = [x for x in self._prospects(c["id"], "found", "ready") if x["proof"] == "none" and not x["own"] and x["step"] == 0]
        for x in out:
            self.store.change("prospects", x["id"], x["state"], state="skipped", proof="bad", why="their website does not show this address, and others like it came back", body="", next_at=None)
        if out:
            self._tell(f"I left out {len(out)} compan{'y' if len(out) == 1 else 'ies'}", f"{UNPROVEN} addresses in “{c['name']}” that no website shows came back, so I do not write to the others of that kind. You can put them back, or delete them.")

    def threads(self) -> set[str]:
        """The conversations in which a company may still answer you."""
        return {r["thread"] for r in self.store._all("SELECT thread FROM prospects WHERE thread!='' AND state IN ('sent','going','asked','silent','answered')")}

    @staticmethod
    def is_machine(mail: dict, p: dict) -> bool:
        """"We got your message", "I am away": sent by a program."""
        h = mail["headers"]
        return bool(any(h.get(k) for k in _MACHINE) or h.get("auto-submitted", "no").lower().split(";")[0].strip() not in ("", "no")
                    or h.get("precedence", "").lower() in ("bulk", "junk", "auto_reply") or _AWAY.search(mail["subject"]) or 0 <= mail["at"] - (p["sent"] or 0) < TOO_FAST)

    def heard(self, p: dict, verdict: dict, machine: bool) -> str:
        """"away" (an automatic answer: they may still write) or "answer". Nobody who answered is followed up."""
        stance = verdict["stance"]
        if machine and stance in ("other", "later", "question"):
            if p["state"] == "sent":  # "I am back on 4 January": the next letter waits until then
                back = _day_of(verdict["due"], self.room.now(), 60)
                self.store.change("prospects", p["id"], next_at=max(p["next_at"] or 0, self.clock() + 4 * 86400, self._opens(p["campaign"], back + timedelta(days=1)) if back else 0), why="they sent an automatic answer")
            return "away"
        if stance == "other" and p["state"] == "answered":
            stance = p["stance"] or "other"
        self.store.change("prospects", p["id"], state="answered", stance=stance, answer=verdict["summary"], answered=self.clock(), body="", next_at=None, why="")
        for other in self._prospects(p["campaign"], "new", "found", "ready", "needs"):  # nobody else there is written to now
            if not other["anyway"] and _house(other) & _house(p):
                self.store.change("prospects", other["id"], other["state"], state="skipped", why=f"{p['person'] or 'somebody'} there answered", body="", next_at=None)
        if stance == "no":
            self.store.put("never", list(dict.fromkeys([*self._never(), p["address"]]))[-2000:])
        return "answer"

    def who(self, p: dict, address: str = "", name: str = "") -> dict:
        """Who somebody is, for your calendar (diary.py). ``address`` and ``name``: a colleague who wrote instead."""
        other = address not in ("", p["address"])
        return {"company": p["company"], "person": name if other else p["person"], "role": p["role"], "address": address or p["address"], "prospect": p["id"], "campaign": p["campaign"]}

    def alone(self, p: dict) -> bool:
        """You let XENIO answer the companies of this campaign by itself."""
        return self.store.settings()["alone"] and bool((self.store.one("campaigns", p["campaign"]) or DEFAULTS)["alone"])

    def why_not_alone(self, p: dict, mail: dict, verdict: dict, body: str, times, verified: bool, to_you: bool) -> str:
        """"" when XENIO may send this answer without your yes, otherwise what it needs you for. Code decides; at the very end another model reads it over, and can only say no."""
        c, text = self.store.one("campaigns", p["campaign"]) or DEFAULTS, mail["body"]
        facts = self.context(p)["about"]
        given = " ".join([facts, c["goal"], mail["subject"], text, p["company"], p["role"], p["facts"] or "", self.store.settings()["name"], self.room.gmail.account(), p["subject"]]).lower()
        so_far = self.store._all("SELECT COUNT(*) n FROM letters WHERE thread=? AND origin='auto' AND state IN ('holding','sending','sent','unsure')", mail["thread"])[0]["n"]
        why = rules.may_go_to_a_company(settings=self.store.settings(), wanted=self.alone(p), theirs=text, body=body, verified=verified, to_you=to_you, in_thread=so_far, todo=verdict["todo"], attached=verdict["attach"], made_up=_made_up(freetime.without_times(body), given),
                                        times=self.room.diary.wrong_time(times, body, text, verdict["kind"] == "meeting" and "http" not in text))
        if why:
            return why
        if "SPAM" in mail["labels"]:
            return "Gmail put their mail into Spam"
        if not _at_home(rules.address_of(mail["sender"]), p):
            return "it came from another address than the one I wrote to"
        try:
            return reader.second_look(self.room.model(c.get("id", "")), rules.name_of(mail["sender"]), text, body, facts, self.store.settings())
        except Exception as exc:  # noqa: BLE001 - then you read it over
            log.info("No second look at an answer: %s", type(exc).__name__)
            return "no second model could read it over just now"

    def _opens(self, campaign_id: str, day: date) -> float:
        """When that day's letters may go, or those of the next working day."""
        c = self.store.one("campaigns", campaign_id) or DEFAULTS
        while self._closed(c, day):
            day += timedelta(days=1)
        return datetime.combine(day, clock_time.fromisoformat(c["from_time"]), self.room.now().tzinfo).timestamp()

    def later(self, p: dict, verdict: dict, words: str) -> str:
        """"Write again in March": that is done in March. ``words``: their email. What to tell you about it."""
        now, c = self.room.now(), self.store.one("campaigns", p["campaign"]) or DEFAULTS
        said, read = _day_of(verdict["due"], now, 400), freetime.day_to_come(words, now.date())
        day = said if said and (read is None or f"{said:%b}".lower() in words.lower()) else read  # "we plan for March, write in February": the model understands that, the code does not
        at = self._opens(p["campaign"], day or now.date() + timedelta(days=NO_DAY))
        self.store.change("prospects", p["id"], next_at=at, tries=0)
        return f"I write to them again {say.day(at, now)}" + ("" if c["alone"] and not c["each_first"] else ", with your yes") + "."

    def _come_back(self) -> None:
        """It is March tomorrow: their next letter is due like a follow-up, also when the campaign was over."""
        for p in self.store._all("SELECT p.id, p.campaign, c.state now FROM prospects p JOIN campaigns c ON c.id=p.campaign WHERE p.state='answered' AND p.stance='later' AND p.next_at<? AND c.state IN ('running','done')", self.clock() + BEFORE):
            if self.store.change("prospects", p["id"], "answered", state="sent", body="", tries=0, why="") and p["now"] == "done":
                self.store.change("campaigns", p["campaign"], state="running")

    def referred(self, p: dict, verdict: dict, verified: bool) -> str:
        """"Please write to my colleague": that letter is written too. It goes by itself when the colleague is at the same company, else it waits for your yes. What to tell you about it, or ""."""
        address, name = verdict.get("write_to") or "", verdict.get("write_to_name") or ""
        if not address or address in (*self._never(), p["address"]) or any(x["address"] == address for x in self._prospects(p["campaign"])):
            return ""
        c = self.store.one("campaigns", p["campaign"]) or DEFAULTS
        alone = verified and self.alone(p) and _at_home(address, p)
        self._insert(p["campaign"], len(self._prospects(p["campaign"])) + 1, {
            "company": p["company"], "person": name, "title": "", "address": address, "role": p["role"], "site": p["site"], "note": f"{p['person'] or 'Somebody'} at {p['company']} answered and said to write to this person."},
            state="found", facts=p["facts"], sure=1, anyway=1 if alone else ASK)
        if c.get("state") == "done":
            self.store.change("campaigns", c["id"], state="running")
        return f"They say to write to {name or address}: I write that letter too" + (", and it goes out with the next ones." if alone and not c["each_first"] else ", and it waits for your yes.")

    def context(self, p: dict) -> dict:
        """What the answer to a campaign letter is written with."""
        c, mine = self.store.one("campaigns", p["campaign"]) or {"goal": "", "about": "", "name": ""}, self.me()
        return {"company": p["company"], "goal": c["goal"], "about": "\n".join([self._about(c), *me.signature(mine["links"])]), "name": c["name"], "role": p["role"], "resume": mine["resume"]}

    # ---- telling you, like an assistant ----

    def _numbers(self, campaign_id: str) -> dict:
        rows, waits = self._prospects(campaign_id), self._in_line(campaign_id)
        talks = self.store._all("SELECT COUNT(DISTINCT d.prospect) n FROM dates d JOIN prospects p ON p.id=d.prospect WHERE p.campaign=? AND d.state='fixed' AND d.what!='Due'", campaign_id)[0]["n"]
        count = lambda *s: sum(r["state"] in s for r in rows)  # noqa: E731
        reach = [r for r in rows if r["state"] not in ("needs", "skipped")]
        firms = _firms(reach)
        return {"reach": f"{firms} compan{'y' if firms == 1 else 'ies'}" if firms == len(reach) else f"{len(reach)} people at {firms} compan{'y' if firms == 1 else 'ies'}", "wait": len(waits), "all": len(rows), "written": sum(r["step"] > 0 for r in rows), "answered": count("answered"), "interested": sum(r["state"] == "answered" and r["stance"] in ("yes", "question") for r in rows),
                "quiet": count("sent", "silent"), "bounced": count("bounced"), "needs": count("needs"), "ready": count("ready"), "asked": count("asked"), "looking": count("new"),
                "to_go": count("new", "found", "ready", "asked", "going") - len(waits), "skipped": count("skipped"), "talks": talks}

    def _estimate(self, c: dict, n: dict) -> float:
        """What is still to come in rupees, by what letters have cost so far."""
        unwritten = n["to_go"] - n["ready"] - n["asked"]
        return round(unwritten * COSTS[0] + (n["to_go"] + n["quiet"]) * (c["follow"] * COSTS[1] + ANSWERS * COSTS[2]), 1)

    def recap(self, since: float, campaign_id: str = "") -> str:
        """What happened since then, in plain sentences. "" when nothing did."""
        mine = lambda rows: [r for r in rows if not campaign_id or r["campaign"] == campaign_id]  # noqa: E731
        sent = mine(self.store._all("SELECT l.kind, l.origin, p.campaign FROM letters l JOIN prospects p ON p.id=l.prospect WHERE l.state='sent' AND l.kind!='try' AND l.sent>=?", since))
        rows = mine(self.store._all("SELECT * FROM prospects WHERE gone=0 AND (answered>=? OR (state='bounced' OR proof='bad' OR former!='') AND changed>=?)", since, since))
        first, follow = sum(x["kind"] == "cold" for x in sent), sum(x["kind"] == "follow" for x in sent)
        alone, answered = sum(x["origin"] == "auto" for x in sent), len(sent) - first - follow
        did = [f"wrote to {first} compan{'y' if first == 1 else 'ies'}" if first else "", f"followed up with {follow}" if follow else "",
               "" if not answered else f"answered {answered} by myself" if alone == answered else f"sent {answered} answer{'s' if answered > 1 else ''}" + (f", {alone} of them by myself" if alone else " with your yes")]
        parts = [f"I {say.and_([x for x in did if x])}."] if any(did) else []
        answers = sorted((r for r in rows if r["state"] == "answered"), key=lambda r: ("yes", "question", "later", "other", "no").index(r["stance"] or "other"))
        said = [f"{r['company']} {say.STANCE[r['stance'] or 'other']}" for r in answers]
        if said:
            parts.append(say.and_(said[:4] + ([f"{len(said) - 4} more answered"] if len(said) > 4 else [])) + ".")
        elif first or follow:
            parts.append("No answers yet.")
        agreed = mine(self.store._all("SELECT d.*, p.campaign FROM dates d JOIN prospects p ON p.id=d.prospect WHERE d.state='fixed' AND d.what!='Due' AND d.made>=? AND d.start>? ORDER BY d.start LIMIT 3", since, self.clock()))
        if agreed:
            parts.append(f"Agreed: {say.and_([f'{say.small(self.room.diary.title(d))} {self.room.diary.when(d)}' for d in agreed])}.")
        if wrong := [r["company"] for r in rows if r["state"] == "bounced"]:
            parts.append(f"{'The address' if len(wrong) == 1 else 'The addresses'} of {say.and_(wrong[:3])} {'is' if len(wrong) == 1 else 'are'} wrong.")
        if out := sum(r["state"] == "skipped" and r["proof"] == "bad" for r in rows):
            parts.append(f"I left out {out} with a wrong address.")
        return " ".join(parts)

    def outlook(self, c: dict, told: str = "") -> str:
        """What comes next in this campaign, in one sentence. ``told``: what stands before it already, so that no interview is named twice."""
        n = self._numbers(c["id"])
        if c["state"] == "draft":
            if n["looking"]:
                return f"I am looking up {n['looking']} of {n['all']}."
            return f"Ready to write to {n['reach']}." + (f" {n['needs']} need{'s' if n['needs'] == 1 else ''} something from you." if n["needs"] else "")
        if c["state"] == "paused":
            return f"Paused: {c['why']}." if c["why"] else "Paused."
        if c["state"] == "done":
            return " ".join(x for x in (f"Finished: {n['written']} written to, {n['answered']} answered.", self._again_later(c["id"])) if x)
        if not self.store.settings()["on"]:
            return "Waits: the mailroom is switched off."
        ready = n["to_go"] - n["asked"]
        follow = self.store._all("SELECT COUNT(*) n FROM prospects WHERE campaign=? AND state='sent' AND step<=?", c["id"], c["follow"])[0]["n"]
        days = self._days_left(c, ready)
        text = f"{ready} letter{'s' if ready != 1 else ''} to go" + (f", about {days} more day{'s' if days != 1 else ''}" if days > 1 else "") if ready else "" if n["asked"] else "Every first letter has gone"
        text = ", ".join(x for x in (text, f"{n['asked']} {'waits' if n['asked'] == 1 else 'wait'} for your yes" if n["asked"] else "") if x)
        text += (f". I follow up with {follow} if they stay quiet" if follow else "") + (f". {n['wait']} more {'is' if n['wait'] == 1 else 'are'} next if a colleague stays quiet" if n["wait"] else "") + "."
        if (follows := self._follows(c["id"])) and not ready:
            text += f" I look into “{follows['name']}” every 10 minutes for new companies."
        talk = next((d for d in self.room.diary.coming(60) if d["state"] == "fixed" and d["what"] != "Due" and (self.store.one("prospects", d["prospect"]) or {}).get("campaign") == c["id"]), None)
        return " ".join(x for x in (text, self._day_off(c, ready), f"{talk['title']} {talk['when']}." if talk and f"{say.small(talk['title'])} {talk['when']}" not in told else "", self._again_later(c["id"])) if x)

    def going(self) -> dict:
        """What still goes out today by itself: {"first": …, "follow": …}."""
        now, first, follow = self.room.now(), 0, 0
        midnight, today = self.midnight(-1), self.sent_since(self.midnight())
        for c in self._campaigns("running"):
            begins, ends = (datetime.combine(now.date(), clock_time.fromisoformat(c[k]), now.tzinfo) for k in ("from_time", "to_time"))
            allowed = self._allowed(c)
            seconds = (ends - max(now, begins)).total_seconds()
            if c["each_first"] or self._closed(c, now.date()) or seconds <= 0:
                continue
            left = min(allowed - sum(x["campaign"] == c["id"] for x in today) - len(self._prospects(c["id"], "asked")), 1 + int(seconds / self._pause_between(c, allowed)))
            due = self.store._all(f"SELECT COUNT(*) n FROM prospects WHERE campaign=? AND {_DUE} AND next_at<?", c["id"], c["follow"], midnight)[0]["n"]
            chased = max(0, min(due, left))
            n = self._numbers(c["id"])
            follow, first = follow + chased, first + max(0, min(n["to_go"] - n["asked"], left - chased))
        over = max(0, len(today) + follow + first - A_DAY)
        return {"first": max(0, first - over), "follow": follow}

    def _day_off(self, c: dict, ready: int) -> str:
        """"No letters tomorrow: it is Christmas." Only when some would have gone."""
        now = self.room.now()
        if not ready and not self.store._all(f"SELECT 1 FROM prospects WHERE campaign=? AND {_DUE} AND next_at<? LIMIT 1", c["id"], c["follow"], self.midnight(-2)):
            return ""
        for away, name in enumerate(("today", "tomorrow")):
            day = now.date() + timedelta(days=away)
            if c["weekdays"] and day.weekday() < 5 and (holiday := self.holidays.name(day)):
                return f"No letters {name}: it is {holiday}. The next ones go {say.day(self._opens(c['id'], day), now)}."
        return ""

    def rests(self) -> str:
        """Why nothing goes today although there would be something: a public holiday."""
        name = self.holidays.name(self.room.now().date())
        waits = [c for c in self._campaigns("running") if c["weekdays"] and self.room.now().weekday() < 5] if name else []
        return next((said for c in waits if (said := self._day_off(c, self._numbers(c["id"])["to_go"]))), "")

    # ---- what works ----

    def _letters(self) -> tuple[list[dict], list[dict]]:
        """The first letters that can be judged by now, and what is clearly better. Counted once more only when something changed, or an hour later."""
        key, hour = self.store.version(), int(self.clock() // 3600)
        if self._learned[:2] != (key, hour):
            rows = self.store._all("SELECT p.*, l.sent went, l.body wrote FROM prospects p JOIN letters l ON l.prospect=p.id AND l.kind='cold' AND l.state='sent' AND l.to_address=p.address WHERE p.step>0")
            letters = learn.judged(({**p, "hour": self.room.at(p["went"]).hour} for p in rows if p["went"]), self.clock())
            self._learned = (key, hour, letters, learn.findings(letters))
        return self._learned[2], self._learned[3]

    def _rank(self) -> Callable[[dict], tuple[bool, int]]:
        """Who is written to first: whose address stands on their website, then what works best."""
        best = learn.first_ones(self._letters()[1])
        return lambda p: (p["proof"] in NO_PROOF, best(p))

    def learned(self) -> dict:
        """What works, for the pages and for "what works best?"."""
        letters, found = self._letters()
        written = bool(letters or self.store._all("SELECT 1 FROM prospects WHERE step>0 LIMIT 1"))
        return {"say": learn.summary(letters, found) if written else "", "letters": len(letters), "found": [{k: x[k] for k in ("what", "best", "good", "of", "rest_good", "rest_of", "text")} for x in found]}

    def _seven(self, since: float, until: float) -> dict:
        sent = self.store._all("SELECT kind FROM letters WHERE state='sent' AND kind IN ('cold','follow') AND sent>=? AND sent<?", since, until)
        back = self.store._all("SELECT stance, step FROM prospects WHERE state='answered' AND answer!=? AND answered>=? AND answered<?", learn.YOURSELF, since, until)
        return {"first": sum(x["kind"] == "cold" for x in sent), "follow": sum(x["kind"] == "follow" for x in sent), "answered": len(back), "good": sum(x["stance"] in ("yes", "question") for x in back),
                "late": sum(x["step"] > 1 for x in back)}

    def week(self) -> str:
        """The last seven days, what works, and what comes next. "" when there was nothing."""
        now, this, before = self.room.now(), self._seven(self.midnight(6), self.clock() + 1), self._seven(self.midnight(13), self.midnight(6))
        if not any((this["first"], this["follow"], this["answered"])):
            return ""
        running = self._campaigns("running")
        to_go = sum(self._numbers(c["id"])["to_go"] for c in running)
        off = [(d, name) for i in range(1, 8) if (d := now.date() + timedelta(days=i)).weekday() < 5 and (name := self.holidays.name(d))] if any(c["weekdays"] for c in running) else []
        ahead = f"{say._many(to_go, 'first letter is', 'first letters are')} still to go." if to_go else ""
        if off and running:
            ahead += f" No letters on {say.and_([f'{d:%A} ({name})' for d, name in off])}."
        return learn.week(this, before, this["late"], self.learned()["say"], ahead.strip())

    def _week(self) -> None:
        """On Sunday, or on Monday when XENIO was off then."""
        now = self.room.now()
        if now.weekday() not in (6, 0) or not 10 <= now.hour < 21:
            return
        sunday = (now.date() - timedelta(days=now.weekday() == 0)).isoformat()
        if self.store.get("week_told") == sunday:
            return
        self.store.put("week_told", sunday)
        if said := self.week():
            self._tell("Your outreach this week", said)

    def _again_later(self, campaign_id: str) -> str:
        """"I write to Acme again on 1 March, as they asked." """
        rows = self.store._all("SELECT company, next_at FROM prospects WHERE campaign=? AND stance='later' AND next_at IS NOT NULL ORDER BY next_at", campaign_id)
        if not rows:
            return ""
        return f"I write to {rows[0]['company']} again {say.day(rows[0]['next_at'], self.room.now())}, as they asked" + (f", and to {len(rows) - 1} more later." if len(rows) > 1 else ".")

    def _days_left(self, c: dict, letters: int) -> int:
        a_day, days = self._allowed(c), 0
        while letters > 0 and days < 99:
            letters -= min(int(c["per_day"]), a_day)
            a_day, days = a_day + WARMER, days + 1
        return days

    def _report(self) -> None:
        """Once a day, when the last campaign of the day has closed."""
        now, running = self.room.now(), self._campaigns("running")
        day = now.date().isoformat()
        if not running or self.store.get("outreach_told") == day or now.strftime("%H:%M") < max(c["to_time"] for c in running):
            return
        self.store.put("outreach_told", day)
        recap, needs, noted = self.recap(self.midnight()), digest.needs(self.room, self.state()), self.store.get("noted", [])
        if not recap and not any(x["rank"] <= digest.SOON for x in needs):
            return
        self.room.told_needs()
        needs = [x for x in needs if x["rank"] <= digest.NOTED or x["said"] not in noted]
        self.store.put("noted", [*noted, *(x["said"] for x in needs if x["rank"] > digest.NOTED)][-40:])
        self._tell("Your outreach today", " ".join(x for x in (recap, digest.said(needs), self.outlook(running[0], recap) if len(running) == 1 else "") if x))

    def state(self) -> list[dict]:
        out, spent = [], self.store.get("spent_on", {})
        for c in self._campaigns()[:40]:
            n = self._numbers(c["id"])
            out.append({**{k: c[k] for k in ("id", "name", "state", "goal", "about", "how", "per_day", "follow", "from_time", "to_time", "attach", "why", "made", "started")},
                        "attach_is": "" if not c["attach"] else "own" if self.store.file(f"{c['id']}.pdf").is_file() else "me", "spent": round(spent.get(c["id"], 0), 2), "estimate": self._estimate(c, n),
                        "weekdays": bool(c["weekdays"]), "each_first": bool(c["each_first"]), "alone": bool(c["alone"]), "sheet": self._shown(c["id"]), "numbers": n, "outlook": self.outlook(c),
                        "today": self.recap(self.midnight(), c["id"]) if c["state"] in ("running", "paused") else ""})
        return out

    def _shown(self, campaign_id: str) -> dict | None:
        x = self._follows(campaign_id)
        return {**{k: x[k] for k in ("name", "tab", "read", "problem", "locked", "added", "added_at")}, "url": link.address(x["doc"], x["gid"])} if x else None

    def people(self, since: float = 0) -> list[dict]:
        """Everybody of every campaign, for what you ask about them (say.py). ``since``: only who changed after it."""
        went: dict[str, list[float]] = {}
        for x in self.store._all(f"SELECT prospect, sent FROM letters WHERE {_KINDS} AND state='sent' ORDER BY sent"):
            went.setdefault(x["prospect"], []).append(x["sent"])
        replies, dates = {}, self.room.diary.with_each()
        for x in self.store._all("SELECT prospect, state, origin, sent, send_at FROM letters WHERE prospect!='' AND kind IN ('reply','nudge') AND state IN ('sent','holding') ORDER BY changed"):
            replies[x["prospect"]] = {"at": x["sent"] or x["send_at"], "alone": x["origin"] == "auto", "went": x["state"] == "sent"}
        shown = ("id", "campaign", "campaign_name", "campaign_state", "follow", "company", "person", "role", "address", "state", "step", "stance", "answer", "why", "sent", "answered", "next_at", "changed", "gone")
        rows = self.store._all("SELECT p.*, c.name campaign_name, c.state campaign_state, c.follow follow FROM prospects p JOIN campaigns c ON c.id=p.campaign WHERE (p.gone=0 OR ?>0) AND (p.changed>? OR c.changed>? "
                               "OR EXISTS (SELECT 1 FROM letters l WHERE l.prospect=p.id AND l.changed>?) OR EXISTS (SELECT 1 FROM dates d WHERE d.prospect=p.id AND d.changed>?)) ORDER BY c.made DESC, p.n", since, since, since, since, since)
        talk = ("what", "start", "minutes", "whole", "state", "kept")
        return [{**{k: p[k] for k in shown}, "sent_at": went.get(p["id"], []), "reply": replies.get(p["id"]), "date": {k: dates[p["id"]][k] for k in talk} if p["id"] in dates else None} for p in rows]

    def detail(self, campaign_id: str) -> dict:
        self._need(campaign_id)
        next_at, waits, dates = max(self._next, self.store.get("outreach_next", 0)), self._in_line(campaign_id), self.room.diary.with_each()
        shown = ("id", "company", "person", "title", "role", "address", "site", "note", "state", "step", "next_at", "subject", "why", "stance", "answer", "sent", "answered", "thread", "former", "proof")
        return {"id": campaign_id, "next_at": next_at if next_at > self.clock() else None,
                "people": [{**{k: p[k] for k in shown}, "date": dates.get(p["id"]), "waits_for": (waits[p["id"]]["person"] or waits[p["id"]]["address"] or "a colleague") if p["id"] in waits else "", "body": p["body"] if p["state"] in ("ready", "needs") or p["state"] == "sent" and p["body"] else ""} for p in self._prospects(campaign_id)]}

    # ---- your profile: once for all campaigns ----

    def me(self) -> dict:
        kept = self.store.get("me", {})
        return {"about": kept.get("about", ""), "links": {k: (kept.get("links") or {}).get(k, "") for k in me.PLACES}, "resume": kept.get("resume", ""), "read": kept.get("read"), "reads_pdf": self._read_pdf is not None}

    def _save_me(self, p: dict) -> None:
        now = self.me()
        kept = {k: now[k] for k in ("about", "links", "resume", "read")}
        if "about" in p:
            kept["about"] = str(p["about"] or "").strip()[:me.MAX_ABOUT]
        if "links" in p:
            kept["links"] = me.clean_links(p["links"])
        if "resume" in p:
            uses = [c for c in self._campaigns() if c["attach"] and not self.store.file(f"{c['id']}.pdf").is_file()]
            if p["resume"]:
                kept["resume"], data = me.pdf_of(p["resume"])
                self.store.keep_file(MY_PDF, data)
            else:
                kept["resume"] = ""
                self.store.drop_file(MY_PDF)
            for c in uses:
                self.store.change("campaigns", c["id"], attach=kept["resume"])
        self.store.put("me", kept)
        if (kept["about"], kept["links"]) != (now["about"], now["links"]):
            for c in self._campaigns("draft", "running", "paused"):
                self._again(c["id"])

    def _read_me(self, p: dict) -> dict:
        """Your resume, GitHub and site read into facts. They are kept at once when you had none, else only shown, for you to keep."""
        pdfs = [me.pdf_of(x) for x in (p.get("resume"), p.get("linkedin_pdf")) if x]
        self._save_me({k: p[k] for k in ("links", "resume") if k in p})
        now = self.me()
        if now["resume"] and not p.get("resume"):
            try:
                pdfs.insert(0, (now["resume"], self.store.file(MY_PDF).read_bytes()))
            except OSError:
                pass
        name = self.store.settings()["name"]
        sources, said = me.read_pdfs(pdfs, self._read_pdf)
        links = {**now["links"], **{k: v for k, v in me.links_in(pdfs, "\n".join(sources.values()), name).items() if not now["links"][k]}}
        if links != now["links"]:  # they stood in your resume
            self._save_me({"links": links})
        if not pdfs and not links["github"] and not links["site"]:
            raise MailError("add your resume, your GitHub or your site first")
        self._tools = self._tools or self._web()
        getattr(self._tools, "spent", {}).pop("me", None)
        more, also = me.read_links(self._tools, links)
        sources, said = {**sources, **more}, [*said, *also]
        if not sources:
            raise MailError("; ".join(f"{x['what']}: {x['say']}" for x in said) or "there was nothing to read")
        try:
            got = me.facts(self.room.model(), name, sources)
        except OverBudget:
            raise MailError("this month's limit for your mail is reached: raise it in Mail settings") from None
        except Exception as exc:  # noqa: BLE001
            log.info("The profile could not be written: %s", type(exc).__name__)
            raise MailError("no model answered just now: try again in a moment, or write the facts yourself") from None
        if not got["about"]:
            raise MailError("nothing in there could be used: write a few facts about you yourself")
        self.store.put("me", {**self.store.get("me", {}), "read": self.clock()})
        if got["name"] and not name:
            self.store.put("settings", {**self.store.settings(), "name": got["name"]})
            self.sign_again()
        if not now["about"]:
            self._save_me({"about": got["about"]})
        return {"me_read": {"about": got["about"], "sources": said}}

    def _again(self, campaign_id: str) -> None:
        """What was written before says the old things: written once more, but never over your own words."""
        for x in self._prospects(campaign_id, "ready"):
            if not x["own"]:
                self.store.change("prospects", x["id"], "ready", state="found", subject="", body="", tries=0, why="", next_at=None)

    def sign_again(self) -> None:
        """Letters that wait with another name under them, or with none, are written once more with yours."""
        name = self.store.settings()["name"]
        if not name or self.store.get("signed_as", "") == name:
            return
        self.store.put("signed_as", name)
        for c in self._campaigns("draft", "running", "paused"):
            self._again(c["id"])
            self.store._do("UPDATE prospects SET body='' WHERE campaign=? AND state='sent' AND body!='' AND own=0", c["id"])

    # ---- what you do ----

    def act(self, op: str, p: dict) -> dict:
        """Answers {"campaign": detail}, {"sheet": ...}, {"me_read": ...} or {}. Raises MailError in words fit to show."""
        if op == "sheet":  # nothing is kept: the page shows what each column holds, and sends it back with the campaign
            if "url" not in p:
                return {"sheet": read_sheet(p)}
            found = link.find(p["url"])
            if not found:
                raise MailError("that is not the link of a Google Sheet: it begins with docs.google.com/spreadsheets")
            got = self.open_sheet(found[1], found[2])
            return {"sheet": {**got, "rows": got["rows"][:sheet.MAX_ROWS], "left_out": max(0, len(got["rows"]) - sheet.MAX_ROWS), "url": link.address(found[1], got["gid"] or found[2])}}
        if op == "me":
            self._save_me(p)
            return {}
        if op == "me_read":
            return self._read_me(p)
        if op == "campaign_new":
            c = self._make(p)
            return {"campaign": self.detail(c["id"])}
        if op == "prospect_delete":
            return self._delete(p)
        if op in ("prospect", "prospect_letters", "prospect_send"):
            one = self.store.one("prospects", str(p.get("id") or ""))
            if one is None:
                raise MailError("that company is not in the list any more")
            if op == "prospect_letters":
                return {"letters": self.store._all("SELECT id,kind,state,subject,body,origin,sent FROM letters WHERE prospect=? ORDER BY made", one["id"])}
            if op == "prospect_send":
                return self._send_now(one, p)
            self._change_one(one, p)
            return {"campaign": self.detail(one["campaign"])}
        c = self._need(p.get("id"))
        if op == "campaign_change":
            self._change(c, p)
        elif op == "campaign_add":
            p = self._with_sheet(p)
            given = _given(p)
            if p.get("link"):
                self._follow(c["id"], p["link"], given)
            if not self._add(c["id"], given, by_you=True) and not p.get("link"):
                raise MailError("XENIO found no new company in that")
            if c["state"] == "done":
                self.store.change("campaigns", c["id"], state="running")
            self.store.put("drafts_told", [i for i in self.store.get("drafts_told", []) if i != c["id"]])
        elif op == "campaign_sheet":  # look into it now, or stop following it
            if p.get("off") is True:
                self.store.put(f"sheet_{c['id']}", None)
            else:
                self._look_in(c, now=True)
        elif op == "campaign_again":  # the samples once more, with what you asked for
            self.store.change("campaigns", c["id"], how=str(p.get("how") if p.get("how") is not None else c["how"]).strip()[:800])
            self._again(c["id"])
        elif op == "campaign_try":
            self._try(c)
        elif op == "campaign_start":
            self._start(c)
        elif op == "campaign_pause":
            self.store.change("campaigns", c["id"], state="paused", why="")
        elif op == "campaign_end":
            for x in self._prospects(c["id"], *TO_DO, "needs"):
                self.store.change("prospects", x["id"], state="skipped", why="you ended the campaign", body="")
            for x in self._prospects(c["id"], "answered"):
                self.store.change("prospects", x["id"], next_at=None)  # also those who said "later"
            self.store.change("campaigns", c["id"], state="done", why="")
            self.store.put(f"sheet_{c['id']}", None)
        elif op == "campaign_delete":
            if self._numbers(c["id"])["written"]:
                raise MailError("letters went out for this one: end it instead, so their answers still find it")
            self.store.drop_campaigns([c["id"]])
            return {}
        elif op != "campaign":
            raise MailError("the mailroom does not know that")
        return {"campaign": self.detail(c["id"])}

    def _delete(self, p: dict) -> dict:
        """Companies whose letter came back, or who are not written to, out of the list. ``back``: you pressed Undo."""
        c, ids = self._need(p.get("id")), p.get("ids")
        rows = [x for i in (ids if isinstance(ids, list) else [])[:sheet.MAX_ROWS] if (x := self.store.one("prospects", str(i))) and x["campaign"] == c["id"]]
        rows = [x for x in rows if x["state"] in ("bounced", "skipped")]
        if not rows:
            raise MailError("only companies that were skipped, or whose letter came back, can be deleted")
        for x in rows:
            self.store.change("prospects", x["id"], x["state"], gone=int(p.get("back") is not True))
        return {"campaign": self.detail(c["id"])}

    def _clean(self, p: dict, now: dict) -> dict:
        out = {}
        for key, limit in (("name", 80), ("goal", 1500), ("about", 4000), ("how", 800)):
            if key in p:
                out[key] = " ".join(str(p[key] or "").split())[:limit] if key == "name" else str(p[key] or "").strip()[:limit]
        try:
            if "per_day" in p:
                out["per_day"] = max(1, min(A_DAY, int(p["per_day"])))
            if "follow" in p:
                out["follow"] = max(0, min(len(GAPS), int(p["follow"])))
        except (TypeError, ValueError):
            raise MailError("that is not a number") from None
        for key in ("weekdays", "each_first", "alone"):
            if key in p:
                out[key] = int(p[key] is True)
        for key in ("from_time", "to_time"):
            if key in p:
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(p[key])):
                    raise MailError("a time looks like 09:30")
                out[key] = p[key]
        both = {**now, **out}
        if both["from_time"] >= both["to_time"]:
            raise MailError("the day has to start before it ends")
        return out

    def _make(self, p: dict) -> dict:
        if len(self._campaigns("draft", "running", "paused")) >= MAX_CAMPAIGNS:
            raise MailError("that is a lot of campaigns: end one first")
        row, mine = {**DEFAULTS, **self._clean(p, DEFAULTS)}, self.me()
        if not mine["about"] and not row["about"] and (before := self._campaigns()):  # you have not become someone else since the last one
            row["about"] = before[0]["about"]
        if not row["goal"]:
            raise MailError("say what you want from these companies")
        p = self._with_sheet(p)
        given = _given(p)
        if not given:
            raise MailError("add the companies: names, websites or addresses, one on each line, or a sheet")
        if not mine["about"] and not row["about"] and not self.idle():  # (made here for the other side, which knows you)
            raise MailError("say who you are first: add your resume, or a few lines about you")
        now = self.clock()
        row = {"id": "K" + secrets.token_hex(5), "state": "draft", "why": "", "made": now, "started": None, "changed": now, **row, "name": row.get("name") or clip(row["goal"], 40)}
        self.store.insert("campaigns", row)
        self._attach(row, p if p.get("attach") or "resume" in p else {"resume": lookup.wants_a_job(row["goal"])})
        self._add(row["id"], given)
        if p.get("link"):
            self._follow(row["id"], p["link"], given)
        return row

    def _attach(self, c: dict, p: dict) -> None:
        """The PDF that goes with each first letter: ``attach`` is one of this campaign's own, ``resume`` says whether it is the one of your profile."""
        if p.get("attach"):
            name, data = me.pdf_of(p["attach"])
            self.store.keep_file(f"{c['id']}.pdf", data)
            self.store.change("campaigns", c["id"], attach=name)
        elif "attach" in p or "resume" in p:
            self.store.drop_file(f"{c['id']}.pdf")
            self.store.change("campaigns", c["id"], attach=self.me()["resume"] if p.get("resume") else "")

    def _change(self, c: dict, p: dict) -> None:
        change = self._clean(p, c)
        if "goal" in change and not change["goal"]:
            change.pop("goal")
        change = {k: v for k, v in change.items() if v != c[k]}
        if change:
            self.store.change("campaigns", c["id"], **change)
        self._attach(c, p)
        attached = (self.store.one("campaigns", c["id"]) or c)["attach"]
        if {"goal", "about", "how"} & set(change) or bool(attached) != bool(c["attach"]):
            self._again(c["id"])

    def _insert(self, campaign_id: str, n: int, x: dict, **more) -> None:
        self.store.insert("prospects", {"id": "P" + secrets.token_hex(6), "campaign": campaign_id, "n": n, **{k: x[k] for k in sheet.KINDS}, "sure": int(bool(x["site"])), "state": "new", "step": 0, "next_at": None,
                                        "subject": "", "body": "", "facts": "", "thread": "", "letter": "", "why": "", "stance": "", "answer": "", "tries": 0, "sent": None, "answered": None, "changed": self.clock(),
                                        "anyway": 0, "own": 0, **more})

    def _add(self, campaign_id: str, given: list[dict], by_you: bool = False) -> int:
        """How many are new. Whom you deleted stays out, unless you add them again yourself (``by_you``) and their address did work."""
        have = self.store._all("SELECT * FROM prospects WHERE campaign=? ORDER BY n", campaign_id)
        if by_you:
            again = {(x["address"] or x["company"].lower()) for x in given}
            for x in [x for x in have if x["gone"] and x["state"] == "skipped" and (x["address"] or x["company"].lower()) in again]:
                self.store._do("DELETE FROM prospects WHERE id=?", x["id"])
                have.remove(x)
        addresses = {p["address"] for p in have if p["address"]}
        named = {k for p in have for k in (p["site"], p["company"].lower()) if k}
        n = top = max((p["n"] for p in have), default=0)
        for x in given[:max(0, sheet.MAX_ROWS - sum(not p["gone"] for p in have))]:
            if x["address"] in addresses if x["address"] else {x["site"], x["company"].lower()} & named:
                continue
            n += 1
            addresses.add(x["address"])
            named |= {k for k in (x["site"], x["company"].lower()) if k}
            self._insert(campaign_id, n, x)
        return n - top

    def _start(self, c: dict) -> None:
        settings = self.store.settings()
        if not settings["on"]:
            raise MailError("start the mailroom first: without it nobody would see the answers")
        if not settings["name"]:
            raise MailError(NO_NAME)
        if not self.room.gmail.can_send():
            raise MailError("XENIO may not send email yet: allow it on your Mac, in Mail")
        if c["state"] == "draft" and not self._prospects(c["id"], "ready", limit=1):
            raise MailError("the first letters are not written yet: one moment")
        self.store.change("campaigns", c["id"], state="running", why="", started=c["started"] or self.clock())

    def _try(self, c: dict) -> None:
        """The first letter as the company would get it, with its PDF, but to your own address: a look at the real thing before Start."""
        if not self.store.settings()["name"]:
            raise MailError(NO_NAME)
        ready = self._prospects(c["id"], "ready", limit=1)
        if not ready:
            raise MailError("the first letters are not written yet: one moment")
        letter = self.store.add({"kind": "try", "origin": "you", "to_address": self.room.gmail.account(), "subject": ready[0]["subject"], "body": ready[0]["body"], "prospect": ready[0]["id"], "attach": c["attach"],
                                 "why": f"to see how “{c['name']}” looks"}, "written to yourself")
        try:
            sent, why = self.room._send(letter["id"], ("waiting",), "sent to yourself"), ""
        except MailError as exc:
            sent, why = False, str(exc)
        if not sent:
            why = why or (self.store.letter(letter["id"]) or {}).get("error") or "it did not go"
            self.store.forget(letter["id"])
            raise MailError(why)

    def _change_one(self, one: dict, p: dict) -> None:
        if p.get("skip"):
            if one["state"] in ("going",):
                raise MailError("it is on its way right now")
            if one["state"] == "asked" and one["letter"]:
                self.store.move(one["letter"], ("waiting",), "declined", "dropped by you")
            if one["state"] == "answered" and one["next_at"]:  # "write again in March": you would rather not
                self.store.change("prospects", one["id"], next_at=None, why="you asked me not to write again")
                return
            if one["state"] in ("answered", "bounced"):
                raise MailError("nothing more goes to them anyway")
            self.store.change("prospects", one["id"], state="silent" if one["step"] else "skipped", why="you asked me not to follow up" if one["step"] else "you skipped it", body="", next_at=None)
            return
        if one["state"] not in ("new", "needs", "found", "ready", "skipped", "bounced") and not (one["state"] == "sent" and "body" in p):
            raise MailError("a letter is out to them already")
        change: dict = {}
        if "address" in p:
            address = rules.address_of(str(p["address"] or ""))
            if not address:
                raise MailError("that is not an email address")
            if address in self._never():
                raise MailError("they asked not to be written to, and that is respected")
            change |= {"address": address, "proof": "you", "former": "", "why": "", "tries": 0, "step": 0, "thread": "", "state": "ready" if one["body"] and one["state"] == "ready" else "found"}
        if "company" in p and str(p["company"]).strip():
            change["company"] = clip(p["company"], 120)
        for key in ("person", "title", "role", "note"):
            if key in p:
                change[key] = clip(p[key], sheet.LIMITS[key])
        if one["state"] == "ready" and not one["own"] and any(change.get(k, one[k]) != one[k] for k in ("company", "person", "title", "role", "note")):
            change |= {"state": "found", "subject": "", "body": ""}
        if one["state"] == "sent":
            change = {"body": reader.clean_letter(p["body"]), "own": 1}
        elif "body" in p or "subject" in p:
            body, subject = reader.clean_letter(p.get("body", one["body"])), clip(p.get("subject", one["subject"]), 120)
            if not body or not subject:
                raise MailError("a letter needs a subject and some words")
            if not (change.get("address") or one["address"]):
                raise MailError("add an address first")
            change |= {"body": body, "subject": subject, "state": "ready", "why": "", "tries": 0, "own": 1}
        if p.get("anyway") is True and one["address"]:  # you know them, and want it to go all the same
            if one["address"] in self._never():
                raise MailError("they asked not to be written to, and that is respected")
            change |= {"state": "ready" if one["body"] and one["state"] == "ready" else "found", "why": "", "tries": 0, "anyway": 1, "proof": "you"}
        if one["state"] == "skipped" and not change and p.get("back") is True:
            change = {"state": "found" if one["address"] else "new", "why": "", "tries": 0, "anyway": int(bool(one["address"]) and "there answered" in one["why"]), "proof": "you" if one["address"] else ""}
        if change:
            self.store.change("prospects", one["id"], **change, **({} if one["state"] == "sent" else {"next_at": None}))
            c = self.store.one("campaigns", one["campaign"])
            if c and c["state"] == "done" and change.get("state") in TO_DO:  # there is something to do again
                self.store.change("campaigns", c["id"], state="running")


def _day_of(due: str, now: datetime, ahead: int) -> date | None:
    """The day in a model's answer ("2027-03-01"), when it is one to come and not too far."""
    try:
        day = date.fromisoformat(str(due or "")[:10])
    except ValueError:
        return None
    return day if now.date() < day <= now.date() + timedelta(days=ahead) else None


def _house(p: dict) -> set[str]:
    """What tells that two people work at the same place: the domain of their address, the website, the company's name."""
    domain = p["address"].partition("@")[2]
    name = re.sub(r"[^\w]|_", "", _LEGAL.sub("", p["company"].lower()))
    return {k for k in (domain if domain not in lookup.FREE else "", p["site"], name) if k}


def _made_up(body: str, given: str) -> str:
    """A link or a number in it that nobody gave (``given``, in small letters), or ""."""
    links = re.findall(r"https?://([^\s/)>\]]+)", body.lower()) + re.findall(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|org|net|io|ai|dev|co|me|app|tech|xyz|ly|gl|gg|edu|page|site))\b", body.lower())
    for link in links:
        if link.removeprefix("www.") not in given:
            return f"it holds a link you did not give ({link})"
    for number in re.findall(r"\d[\d.,]*\d|\d{2,}", body):
        if number.strip(".,") not in given:
            return f"it holds a number you did not give ({number})"
    return ""


def _at_home(address: str, p: dict) -> bool:
    """This address belongs to the company you wrote to: the same one, or another at the same domain."""
    domain, theirs = address.partition("@")[2], p["address"].partition("@")[2]
    return address == p["address"] or any(home and home not in lookup.FREE and (domain == home or domain.endswith(f".{home}")) for home in (theirs, p["site"]))


def _firms(rows: list[dict]) -> int:
    """How many companies these people are at."""
    groups: list[set[str]] = []
    for keys in map(_house, rows):
        same = [g for g in groups if g & keys]
        groups = [g for g in groups if g not in same] + [keys.union(*same)]
    return len(groups)


def read_sheet(p: dict) -> dict:
    try:
        data = base64.b64decode(str(p["data"]), validate=True)
    except (KeyError, ValueError):
        raise MailError("that file could not be read") from None
    return sheet.read(str(p.get("name") or "sheet"), data)


def _as_given(got: dict, url: str) -> dict:
    """A sheet that was read, as the page would send it back with a campaign."""
    return {"sheet": {"kinds": [c["kind"] for c in got["columns"]], "rows": got["rows"]}, "link": {"url": url, "gid": got["gid"], "name": got["name"], "tab": got["tab"], "kinds": {}}}


def _given(p: dict) -> list[dict]:
    """Who to write to: from a sheet (its rows, and what you said each column holds) and from what you typed."""
    out, table = [], p.get("sheet")
    if isinstance(table, dict):
        kinds, rows = table.get("kinds"), table.get("rows")
        if not isinstance(kinds, list) or not isinstance(rows, list):
            raise MailError("that sheet could not be read: add it again")
        kinds = [k if k in sheet.KINDS else "" for k in kinds[:sheet.MAX_COLUMNS]]
        if not {"company", "address", "site"} & set(kinds):
            raise MailError("say which column holds the companies")
        out = sheet.people(kinds, [[str(cell or "") for cell in row[:sheet.MAX_COLUMNS]] for row in rows[:sheet.MAX_ROWS] if isinstance(row, list)])
    return out + sheet.parse_list(str(p.get("companies") or ""))


def _webtools():
    from app.foundry.webtools import WebTools

    return WebTools()
