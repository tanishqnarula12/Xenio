"""The mailroom itself. It looks at new mail about once a minute, tells you what matters, writes the answers that are wanted, and keeps
every letter in a queue: yours to send, change or drop. It works like someone who knows your desk: it reads the conversation so far, looks
at your free time when someone wants to meet, writes the way your own letters do, takes a letter back when you answered yourself or a newer
email came, stops writing to people whose answers you keep dropping, reminds you of a deadline, and follows up a question nobody answered. Two kinds may go by themselves, and only if you left that on: a short thank-you
or "got it" to someone you know, and an answer you wrote yourself for exactly that sort of email. Even those wait a few minutes first,
with a notification and a Stop button (app/mail/rules.py decides, never the model)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from datetime import datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import make_msgid
from zoneinfo import ZoneInfo

from app import host
from app.integrations.base import IntegrationError, clip
from app.mail import digest, link, reader, rules, say
from app.mail.diary import Diary
from app.mail.prep import Prep
from app.mail.freetime import DAY, days_named, hours_named, times_named, times_offered
from app.mail.meter import Meter, OverBudget
from app.mail.outreach import Outreach
from app.mail.rules import MailError
from app.mail.store import CAMPAIGN, OPEN, MailStore
from app.mail.work import Work

log = logging.getLogger("xenio.mail")

LOOK_EVERY = 60.0
NEW_MAIL = "in:inbox newer_than:{days}d -from:me"
ELSEWHERE = "in:anywhere -in:inbox -in:trash newer_than:7d -from:me"
KNOWS = ["send_now"]  # what the side that keeps the mail can do: a Mac that is newer than the server says so, instead of a strange error
GOOD_A_DAY = 6  # ordinary mails that XENIO tells you of because you would be glad to hear it; more stand on the page
AT_ONCE = 8  # new messages worked through in one look
TRIES = 3  # looks at a message no model could read, before it is taken as it is
CHECK_EVERY = 300  # seconds between looks at whether you answered a waiting email yourself
WAITS_FOR = 5 * 3600  # an answer to somebody interested waits so long for your yes before you hear of it again
FOLLOW_AFTER, FOLLOW_UNTIL = 3 * 86400, 14 * 86400  # a question of yours without an answer
REMIND_A_DAY = 5
HOLD_LEAST = 10  # minutes in which you can stop an answer to a company
OWN_SUBJECT = ("new", "cold")  # letters that start a conversation
SEND_LIMIT = 40  # letters a day, whoever approved them: a mistake cannot become a flood
CALLS_A_DAY = 4  # about ordinary mail; an urgent one rings besides
FOR_NOBODY = {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL"}  # Gmail's own sorting: no model is paid to read these. (Not CATEGORY_FORUMS: a college writes to its students over a list, and until 2026-12-24 that was thrown out unread)


class Mailroom:
    def __init__(self, store: MailStore, gmail, model: Callable[[], object], tell: Callable[..., None] | None = None, clock: Callable[[], float] = time.time,
                 calendar: Callable[[], object | None] = lambda: None, remind: Callable[[str, float], None] | None = None, web: Callable[[], object] | None = None, read_pdf: Callable[[bytes], str] | None = None):
        """``gmail``: app.integrations.email.GmailBackend. ``model``: gives the client that reads and writes. ``tell(title, message, urgent, tag)``.
        ``calendar()``: app.integrations.calendar.CalendarIntegration, when there is one. ``remind(text, at)``: sets a reminder for you.
        ``web()``: how a campaign looks companies up (app.foundry.webtools.WebTools). ``read_pdf``: the words of a PDF, on your Mac only."""
        self._remind = remind
        self._followed = self._elsewhere_at = 0.0
        self._late = False  # working through what came while XENIO was off
        self.store, self.gmail, self._model, self._tell, self.clock = store, gmail, model, tell or (lambda *_a, **_k: None), clock
        self.work = Work(clock)  # what it does now, for the map on the page
        self.problem = ""
        self.looked = 0.0
        self._tidied = 0.0
        self._missed: dict[str, int] = {}
        self._looking = threading.Lock()
        self.diary = Diary(self, calendar)
        self.outreach = Outreach(self, web, read_pdf=read_pdf)
        self.prep = Prep(self, calendar, web)

    def model(self, campaign: str = "") -> Meter:
        """The one that reads and writes, with what it costs written down."""
        made = self._model()
        if made is None:
            raise RuntimeError("no model is set up")
        return Meter(made, self, campaign)

    # ---- time and telling ----

    def now(self) -> datetime:
        return self.at(self.clock())

    def at(self, stamp: float) -> datetime:
        """That moment on your own clock."""
        zone = self.store.settings()["tz"]
        try:
            return datetime.fromtimestamp(stamp, ZoneInfo(zone)) if zone else datetime.fromtimestamp(stamp).astimezone()
        except (KeyError, ValueError, OSError):
            return datetime.fromtimestamp(stamp).astimezone()

    def tell(self, title: str, message: str, urgent: bool = False, tag: str = "mail", call: bool = False) -> None:
        """``call``: worth ringing you for, though it can wait for the morning."""
        s = self.store.settings()
        if not urgent and (self._late or rules.is_quiet(self.now(), s["quiet_from"], s["quiet_to"])):
            self.store.put("overnight", self.store.get("overnight", 0) + 1)
            if call:
                self.store.put("good_news", [*self.store.get("good_news", []), {"title": title, "message": message, "tag": tag}][-20:])
            return
        self._tell(title, message, urgent=urgent, tag=tag, **({"call": True} if call else {}))

    def _good_morning(self) -> None:
        """What came in quietly at night, or while XENIO was off, in one note. When a company is interested, that note is a call about it."""
        s, held = self.store.settings(), self.store.get("overnight", 0)
        if held and not self._late and not rules.is_quiet(self.now(), s["quiet_from"], s["quiet_to"]):
            self.store.put("overnight", 0)
            waiting = len(self.store.letters(("waiting",)))
            if news := self.store.get("good_news", []):
                self.store.put("good_news", [])
                first, too, rest = news[0], list(dict.fromkeys(x["title"].removesuffix(" answered") for x in news[1:])), held - len(news)
                more = [f"{say.and_(too)} answered too." if too else "", f"{rest} more thing{'s' if rest > 1 else ''} came in while you were away." if rest > 0 else ""]
                self._tell(first["title"], " ".join([clip(first["message"], 240) if any(more) else first["message"], *(x for x in more if x)]), urgent=False, tag=first["tag"], call=True)
                return
            self._tell("Your mail while you were away", f"{held} thing{'s' if held > 1 else ''} worth a look" + (f", {waiting} waiting for your yes" if waiting else ""), urgent=False, tag="mail")

    # ---- looking for new mail ----

    def look(self, force: bool = False) -> int:
        """New mail, read and dealt with. How many. Never two looks at once."""
        if not self.store.settings()["on"] or (not force and self.clock() - self.looked < LOOK_EVERY) or not self._looking.acquire(blocking=False):
            return 0
        try:
            self.looked, before = self.clock(), self.store.get("looked", 0)
            days = min(14, max(2, int((self.looked - before) / 86400) + 2)) if before else 2  # XENIO was off for a while: nothing of that time is missed
            with self.work.on("gmail"):
                ids = self.gmail.ids(NEW_MAIL.format(days=days), 25 if days == 2 else 100)
            if not self.store.get("started"):  # what was there before the mailroom opened is not answered or announced
                for mail_id in ids:
                    self.store.add_mail({"id": mail_id, "did": "before"})
                self.store.put("started", self.clock())
                self.problem = ""
                return 0
            fresh = [i for i in dict.fromkeys([*self._elsewhere(), *reversed(ids)]) if not self.store.seen(i)]
            self._late = len(fresh) > AT_ONCE or self._late and bool(fresh)
            done = sum(self._deal_with(i) for i in fresh[:AT_ONCE])
            if len(fresh) <= AT_ONCE:
                self._late = False
                if self.looked - before > 3600:  # (not each minute: every note in here makes the pages look again)
                    self.store.put("looked", self.looked)
            self._take_back()
            self._follow_up()
            self.problem = ""
            self._good_morning()
            if self.clock() - self._tidied > 86400:
                self._tidied = self.clock()
                self.store.tidy()
            return done
        except IntegrationError as exc:
            self._trouble(str(exc))
            return 0
        finally:
            self._looking.release()

    def _elsewhere(self) -> list[str]:
        """Answers from companies you wrote to that are not in your inbox: Gmail took them for spam, or they were filed away before XENIO looked. Of all other mail outside the inbox nothing is read."""
        also = self.store.get("also", [])
        if also:
            self.store.put("also", [])
        if self.clock() - self._elsewhere_at < CHECK_EVERY or not (threads := self.outreach.threads()):
            return also
        self._elsewhere_at = self.clock()
        return [*also, *(i for i, thread in reversed(self.gmail.refs(ELSEWHERE)) if thread in threads)]

    def _trouble(self, why: str) -> None:
        new = not self.problem
        self.problem = clip(why, 240)
        log.warning("The mailroom cannot reach the mailbox: %s", self.problem)
        if new and self.signed_out() and self.clock() - self.store.get("told_trouble", 0) > 86400:
            self.store.put("told_trouble", self.clock())
            self._tell("XENIO cannot read your mail", "Google wants you to sign in again: XENIO on your Mac, Mail.", urgent=True, tag="mail-trouble")

    def signed_out(self) -> bool:
        """Google wants you to sign in again: nothing goes on without that. (A weak line is not that: it passes.)"""
        return "sign-in" in self.problem and "HTTP 5" not in self.problem

    def _deal_with(self, mail_id: str) -> int:
        with self.work.on("read"):
            return self._read_one(mail_id)

    def _read_one(self, mail_id: str) -> int:
        mail, settings = self.gmail.whole(mail_id), self.store.settings()
        self.work.about(rules.name_of(mail["sender"]))
        headers, address = mail["headers"], rules.address_of(mail["sender"])
        me = self.gmail.account().lower()
        if address == me:
            self.store.add_mail({"id": mail_id, "did": "before"})
            return 0
        prospect = self.outreach.whose(mail, address)  # a company that a campaign wrote to
        if prospect and self.outreach.bounced(prospect, mail):
            self.store.add_mail({"id": mail_id, "thread": mail["thread"], "sender": prospect["company"], "address": prospect["address"], "subject": clip(mail["subject"], 200), "at": mail["at"],
                                 "importance": "low", "summary": f"A letter to {prospect['address']} came back", "did": "bounced", "prospect": prospect["id"]})
            return 1
        bulk = self.outreach.is_machine(mail, prospect) if prospect else rules.is_bulk(headers, address)
        talk = [m for m in self.gmail.talk(mail["thread"], bodies=True) if m["id"] != mail_id] if mail["thread"] and not bulk and self._in_a_talk(headers) else []
        answered = any(m["mine"] and m["at"] > mail["at"] for m in talk)  # you were faster
        if talk or prospect:  # the older mail under it is known already
            mail, talk = {**mail, "body": rules.own_words(mail["body"])}, [{**m, "body": rules.own_words(m["body"])} for m in talk]
        style, words = self.store.examples(), f"{mail['subject']} {mail['body'][:3000]}"
        career = bool(rules.CAREER.search(words))
        times = self.diary.times(mail["thread"]) if not bulk and (prospect or rules.MEETING.search(words)) else None
        try:
            if bulk and not prospect and not career and not mail.get("important") and FOR_NOBODY & set(mail.get("labels") or ()) and not any(r["do"] == "tell" for r in settings["rules"]):
                verdict = {**reader.summary_without_model(mail), "importance": "low"}
            else:
                verdict = reader.understand(self.model(prospect["campaign"] if prospect else ""), mail, settings, today=self.now().strftime("%A %Y-%m-%d %H:%M"),
                                            before=[m for m in talk if m["at"] <= mail["at"]], style=[] if bulk else style, bulk=bulk and not prospect and not career,
                                            free=self.diary.free(times, words),
                                            wrote=self.outreach.context(prospect) if prospect else None)
        except Exception as exc:  # noqa: BLE001 - the models are away: try again at the next look, then do without
            self._missed[mail_id] = self._missed.get(mail_id, 0) + 1
            if self._missed[mail_id] < TRIES and not isinstance(exc, OverBudget):
                log.info("An email waits: no model answered (%s)", type(exc).__name__)
                return 0
            verdict = {**reader.summary_without_model(mail), "placement": career and not FOR_NOBODY & set(mail.get("labels") or ())}
        self._missed.pop(mail_id, None)
        advert = bool(FOR_NOBODY & set(mail.get("labels") or ()))
        if verdict["importance"] == "low" or advert:  # junk stays quiet, however glad or urgent it sounds
            verdict = {**verdict, "good": False, "call": False, "placement": verdict["placement"] and verdict["importance"] != "low"}
        if verdict["placement"] and verdict["importance"] != "urgent":  # a job or an internship of yours: you always hear of it
            verdict["importance"] = "important"
        rule = {r["id"]: r for r in settings["rules"]}
        mine = [rule[r] for r in verdict["rules"]]
        ignore, always = any(r["do"] == "ignore" for r in mine), any(r["do"] == "tell" for r in mine)
        own_words = next((r for r in mine if r["do"] == "reply"), None)
        row = {"id": mail_id, "thread": mail["thread"], "sender": rules.name_of(mail["sender"]), "address": address, "subject": clip(mail["subject"], 200),
               "at": mail["at"], **{k: verdict[k] for k in ("importance", "summary", "deadline", "todo", "due", "good")}, "did": "kept"}
        for old in self.store.in_thread(mail["thread"]):
            self._withdraw(old, "a newer email came in this conversation")
        letter = None
        if prospect:
            return self._answered_a_campaign(prospect, mail, row, verdict, own_words, bulk, answered, style, times)
        if ignore:
            row["did"] = "ignored"
        elif answered:
            row["did"] = "yourself"
        elif not own_words and verdict["needs_reply"] and self.store.not_wanted(address):
            row["did"] = "not_wanted"
        elif not bulk and address and (own_words or (verdict["needs_reply"] and verdict["reply"])):
            letter = self._answer(mail, row, verdict, own_words, bulk, style, times=times)
            row["did"] = "answering" if letter["state"] == "holding" else "asks"
        if not ignore and not answered:
            row["remind"] = self._deadline(row, verdict, rules.is_verified(headers.get("authentication-results", "")))
        self.store.add_mail(row)
        settled = "" if ignore else self._agreed(mail, row, bulk)
        self._announce(row, letter, always, ignore, settled, verdict["call"] and not ignore and not answered and self._may_ring(headers), rules.came_from_there(headers.get("authentication-results", "")))
        return 1

    def _agreed(self, mail: dict, row: dict, bulk: bool) -> str:
        """A time named by somebody who is in no campaign: settled with a person you know, it goes into your calendar; from anybody else, when it matters, you are asked first."""
        if not times_named(f"{mail['subject']}. {mail['body'][:5000]}", self.at(mail["at"])) or not rules.is_verified(mail["headers"].get("authentication-results", "")):
            return ""
        known = not bulk and self._knows(row["address"])
        if not known and row["importance"] not in ("urgent", "important"):
            return ""
        with self.work.on("dates", row["sender"] or row["address"]):
            return self.diary.settle(mail["thread"], {**self._somebody(row), "ask": not known})

    @staticmethod
    def _somebody(row: dict) -> dict:
        return {"company": row["sender"] or row["address"], "person": "", "role": "", "address": row["address"], "prospect": "", "campaign": ""}

    def _answered_a_campaign(self, prospect: dict, mail: dict, row: dict, verdict: dict, own_words: dict | None, machine: bool, answered: bool, style: list[str], times) -> int:
        """A company you wrote to wrote back, and you always hear of it. XENIO answers by itself what it surely can, puts what is settled in your calendar, and asks you for the rest."""
        stance, company, who = verdict["stance"], prospect["company"], self.outreach.who(prospect, row["address"], row["sender"])
        verified = rules.is_verified(mail["headers"].get("authentication-results", ""))
        row["prospect"] = prospect["id"]
        if self.outreach.heard(prospect, verdict, machine) == "away":
            self.store.add_mail({**row, "importance": "low", "did": "auto", "todo": ""})
            return 1
        letter, more = None, []
        row["importance"] = "normal" if stance == "no" else "urgent" if row["importance"] == "urgent" else "important"
        if answered:
            row["did"] = "yourself"
        elif stance == "no":
            row["did"], more = "said_no", ["I will not write to them again."]
        elif own_words or (verdict["reply"] and (verdict["needs_reply"] or stance in ("yes", "question"))):
            letter = self._answer(mail, row, verdict, own_words, False, style, prospect, times)
            row["did"] = "answering" if letter["state"] == "holding" else "asks"
            more.append(f"I answer {self._soon(letter['send_at'])} unless you stop it: “{clip(' '.join(letter['body'].split()), 160)}”" if letter["state"] == "holding" else "My answer is ready for when you have done that." if verdict["todo"]
                        else f"My answer waits for your yes: {say.full(letter['why'])}")
        if settled := self.diary.settle(mail["thread"], who):
            more.append(settled)
        if stance == "later":
            more.append(self.outreach.later(prospect, verdict, mail["body"]))
        elif not settled and not times_named(mail["body"], self.at(mail["at"])):  # (a time to talk goes into your calendar once it is settled, and that reminds you)
            row["remind"] = self._deadline(row, verdict, verified)
            more.append("XENIO will remind you." if row["remind"] else "")
        if verdict["todo"]:
            more.insert(0, f"For you: {say.full(verdict['todo'])}")
        more.append(self.outreach.referred(prospect, verdict, verified))
        if "SPAM" in mail["labels"]:
            more.append("Gmail had put it into Spam: move it to your inbox.")
        self.store.add_mail(row)
        self.tell(f"{company} answered", " ".join([say.full(row["summary"]), *(x.strip() for x in more if x)]), tag=letter["id"] if letter else f"mail-{row['id']}",
                  call=stance in ("yes", "question") and not answered and not machine)
        return 1

    def _soon(self, at: float) -> str:
        minutes = round((at - self.clock()) / 60)
        return f"in {max(1, minutes)} min" if minutes < 90 else f"{say.day(at, self.now())} at {host.when(self.at(at), '%-I:%M %p')}"

    def remind(self, text: str, at: float) -> bool:
        if self._remind is None:
            return False
        try:
            self._remind(clip(text, 200), at)
        except Exception:  # noqa: BLE001 - what it is about is told all the same
            log.warning("A reminder could not be set", exc_info=True)
            return False
        return True

    @staticmethod
    def _in_a_talk(headers: dict) -> bool:
        return bool(headers.get("in-reply-to") or headers.get("references"))

    def _deadline(self, row: dict, verdict: dict, verified: bool) -> float | None:
        """Something important is due: you are reminded in time. Only from a sender Gmail confirmed, once for each thing, a few a day."""
        if self._remind is None or not verified or verdict["importance"] not in ("urgent", "important") or not verdict["due"]:
            return None
        at = rules.remind_at(verdict["due"], self.now())
        kept = [k for k in self.store.get("deadlines", []) if k["made"] > self.clock() - 30 * 86400]
        key = f"{row['thread'] or row['id']} {verdict['due'][:10]}"
        if at is None or any(k["key"] == key for k in kept) or sum(k["made"] > self.clock() - 86400 for k in kept) >= REMIND_A_DAY:
            return None
        if not self.remind(f"{row['sender']}: {row['summary']}", at.timestamp()):
            return None
        self.store.put("deadlines", [*kept, {"key": key, "made": self.clock()}])
        return at.timestamp()

    # ---- looking after the queue ----

    def _withdraw(self, letter: dict, why: str) -> None:
        if self.store.move(letter["id"], ("waiting", "holding", "failed"), "declined", f"taken back: {why}", error="withdrawn"):
            self._did(letter, "yourself" if "yourself" in why else "kept")

    def _answered(self, letter: dict) -> bool:
        """You wrote in this conversation after the email came, in Gmail itself."""
        came = self.store._all("SELECT at FROM mail WHERE id=?", letter["mail"])
        self.store.looked_at(letter["id"])
        return bool(came) and any(m["mine"] and m["at"] > came[0]["at"] for m in self.gmail.talk(letter["thread"]))

    def _take_back(self) -> None:
        now = self.clock()
        due = [x for x in self.store.letters(("waiting", "holding", "failed")) if x["kind"] == "reply" and x["thread"] and x["mail"] and now - max(x["looked"] or 0, x["made"]) > CHECK_EVERY]
        for letter in sorted(due, key=lambda x: x["looked"] or 0)[:5]:
            if self._answered(letter):
                self._withdraw(letter, "you answered it yourself in Gmail")
                self._time_settled(letter)

    def _follow_up(self) -> None:
        """Three days without an answer to a question of yours: a friendly reminder is written, for your yes."""
        now = self.clock()
        if now - self._followed < 3600:
            return
        self._followed = now
        for letter in self.store.unanswered(now - FOLLOW_UNTIL, now - FOLLOW_AFTER):
            talk = self.gmail.talk(letter["thread"])
            if not talk or not talk[-1]["mine"] or self.store._all("SELECT 1 FROM dates WHERE thread=? AND state='fixed' AND start>?", letter["thread"], now):
                continue  # they answered, or it is settled
            days = int((now - letter["sent"]) / 86400)
            try:
                made = reader.write(self.model(), f"A short, friendly follow-up to my email below, which has had no answer for {days} days. Do not repeat it all.\n\n{letter['body'][:1500]}",
                                    self.store.settings())
            except Exception as exc:  # noqa: BLE001
                log.info("A follow-up could not be written: %s", type(exc).__name__)
                return
            subject = letter["subject"] if letter["subject"].lower().startswith("re:") else f"Re: {letter['subject']}"
            body, p = made["body"], self.store.one("prospects", letter["prospect"] or "")
            alone = p is not None and self.outreach.alone(p) and self.gmail.can_send() and not (rules.BLANK.search(body) or rules.for_you(body) or days_named(body, self.now().date()) or hours_named(body))
            made = self.store.add({"kind": "nudge", "to_address": letter["to_address"], "subject": subject, "body": body, "thread": letter["thread"], "reply_to": talk[-1]["message_id"], "prospect": letter["prospect"],
                                   "refs": talk[-1]["message_id"], "why": f"no answer for {days} days", **({"state": "holding", "origin": "auto", "send_at": self._goes_at(body)} if alone else {})}, "written by XENIO: no answer yet")
            self.tell(f"No answer from {p['company'] if p else letter['to_address']}", f"I write a friendly reminder {self._soon(made['send_at'])} unless you stop it." if alone else "A follow-up is ready for your yes.", tag=made["id"])

    def told_needs(self) -> None:
        """The morning brief or the evening report has just said what waits for you."""
        self.store.put("told_needs", self.clock())

    def _still_waiting(self) -> None:
        """Somebody interested, or something urgent, has waited for your yes for hours: you hear of it once more, all of them in one note."""
        now, told = self.clock(), self.store.get("told_again", [])
        if not self.store.settings()["on"] or not DAY[0] < self.now().hour < DAY[1] or now - self.store.get("told_needs", 0) < WAITS_FOR:
            return
        late = []
        for x in self.store.letters(("waiting",), 100):
            mail, p = self.store.one("mail", x["mail"] or ""), self.store.one("prospects", x["prospect"] or "")
            if mail and not mail["todo"] and x["id"] not in told and now - x["made"] > WAITS_FOR and (p["stance"] in ("yes", "question") if p else mail["importance"] == "urgent"):
                late.append((x["id"], p["company"] if p else mail["sender"]))
        if late:
            self.store.put("told_again", [*told, *(i for i, _ in late)][-200:])
            self.told_needs()
            names = say.and_(list(dict.fromkeys(name for _, name in late))[:4])
            self.tell(f"{names} still wait{'s' if len(late) == 1 else ''} for your yes", "The answer is written: read it and tap Send." if len(late) == 1 else "The answers are written: read them and tap Send.", tag="mail-waits", call=len(late) > 1)

    def _answer(self, mail: dict, row: dict, verdict: dict, own_words: dict | None, bulk: bool, style: list[str], prospect: dict | None = None, times=None) -> dict:
        with self.work.on("write", row["sender"] or row["address"]):
            return self._answer_it(mail, row, verdict, own_words, bulk, style, prospect, times)

    def _answer_it(self, mail: dict, row: dict, verdict: dict, own_words: dict | None, bulk: bool, style: list[str], prospect: dict | None, times) -> dict:
        settings, headers, now = self.store.settings(), mail["headers"], self.clock()
        to = rules.address_of(headers.get("reply-to", "")) or row["address"]
        body = own_words["text"] if own_words else verdict["reply"]
        verified, to_you = rules.is_verified(headers.get("authentication-results", "")), self.gmail.account().lower() in headers.get("to", "").lower()
        auto = prospect is not None and own_words is None  # (words that you wrote yourself for this go by your rule, as everywhere)
        if auto:
            why_not = self.outreach.why_not_alone(prospect, mail, verdict, body, times, verified, to_you)
        else:
            why_not = rules.may_go_alone(settings=settings, verdict=verdict, body=body, known=self._knows(row["address"]), verified=verified, bulk=bulk, to_you=to_you,
                                         today=self.store.alone_since(now - 86400), in_thread=self.store.alone_since(0, thread=mail["thread"]), rule=own_words,
                                         strangers=len(self._strangers()))
            if not own_words and (named := times_offered(body, self.now())) and (any(named) or not why_not):  # it says when you can: is that so?
                why_not = self.diary.wrong_time(times or self.diary.times(mail["thread"]), body) or why_not
        if not why_not and to != row["address"]:
            why_not = "the answer would go to a different address than the one that wrote"
        if not why_not and not own_words and not auto and rules.repeats(body, style):
            why_not = "it repeats words from another letter of yours"
        if not why_not and not own_words and not auto:  # "college is going well": a second model looks for what nobody told XENIO about you
            try:
                why_not = reader.second_look(self.model(), row["sender"], mail["body"], body, "", settings)
            except Exception:  # noqa: BLE001 - nobody could look it over, so you do
                why_not = "nobody could read it over just now"
        if not why_not and not self.gmail.can_send():
            why_not = "XENIO may not send email yet"
        subject = mail["subject"] if mail["subject"].lower().startswith("re:") else f"Re: {mail['subject']}"
        refs = " ".join(x for x in (headers.get("references", ""), headers.get("message-id", "")) if x)
        if not why_not and not own_words and not auto and not self._knows(row["address"]):
            self.store.put("strangers", [*self._strangers(), now])
        return self.store.add({
            "kind": "reply", "state": "waiting" if why_not else "holding", "to_address": to, "subject": clip(subject, 240), "body": body, "thread": mail["thread"],
            "reply_to": clip(headers.get("message-id"), 300), "refs": clip(refs, 1800), "mail": mail["id"], "origin": "xenio" if why_not else "auto" if auto else "alone",
            "why": why_not or (f"your rule: {own_words['when']}" if own_words else "XENIO knows the answer" if auto else "a few kind words back"),
            "send_at": None if why_not else self._goes_at(body) if auto else now + settings["hold_minutes"] * 60, "about": verdict["summary"], "prospect": prospect["id"] if prospect else "",
            "attach": self.outreach.me()["resume"] if verdict["attach"] and not own_words else ""}, "written by XENIO" if why_not else "written by XENIO, to go by itself")

    def _goes_at(self, body: str) -> float:
        """An answer to a company goes ten minutes from now, so that you can stop it, and in the day: at night it waits for the morning, unless it is about a time early in that morning."""
        at = self.at(self.clock() + max(HOLD_LEAST, self.store.settings()["hold_minutes"]) * 60)
        if DAY[0] <= at.hour < DAY[1]:
            return at.timestamp()
        morning = (at + timedelta(days=at.hour >= DAY[1])).replace(hour=DAY[0], minute=30, second=0, microsecond=0)
        soon = any(t and t < morning + timedelta(hours=3) for t in times_offered(body, self.now()))
        return (at if soon else morning).timestamp()

    def _strangers(self) -> list[float]:
        """When XENIO answered somebody by itself today whom you never wrote to."""
        return [at for at in self.store.get("strangers", []) if at > self.clock() - 86400]

    def _glad(self, row: dict) -> bool:
        """An ordinary mail that you would be glad to hear of; a few a day, so that it stays something nice."""
        if not row.get("good"):
            return False
        told = [at for at in self.store.get("told_good", []) if at > self.clock() - 86400]
        if len(told) >= GOOD_A_DAY:
            return False
        self.store.put("told_good", [*told, self.clock()])
        return True

    def _knows(self, address: str) -> bool:
        """You have written to them yourself before (letters XENIO sent alone do not make a friend)."""
        known = self.store.get("known", {})
        if address not in known:
            if not self.gmail.ids(f"in:sent to:{address}", 3):
                return False  # asked again next time: you may have written meanwhile
            known[address] = True
            self.store.put("known", known)
        return True

    def _may_ring(self, headers: dict) -> bool:
        """Worth a call, says the model; but a mail whose sender is in doubt does not ring your phone, and it rings only a few times a day."""
        rang = [at for at in self.store.get("mail_rang", []) if at > self.clock() - 86400]
        if len(rang) >= CALLS_A_DAY or not rules.came_from_there(headers.get("authentication-results", "")):
            return False
        self.store.put("mail_rang", [*rang, self.clock()])  # ("rang" belongs to the reminders, app/cloud/watch.py)
        return True

    def _announce(self, row: dict, letter: dict | None, always: bool, ignore: bool, settled: str = "", call: bool = False, sure: bool = True) -> None:
        """``sure``: Gmail saw that it comes from where it says. "Your account is blocked!" from anybody else does not ring your phone or wake you."""
        if ignore:
            return
        who, urgent = row["sender"] or row["address"], row["importance"] == "urgent" and sure
        told = always or letter is not None or urgent or row["importance"] in ("urgent", "important") or bool(settled) or call or self._glad(row)
        with self.work.on("tell", who) if told else nullcontext():
            self._say_it(row, letter, who, urgent, told, settled, call)

    def _say_it(self, row: dict, letter: dict | None, who: str, urgent: bool, told: bool, settled: str, call: bool) -> None:
        if letter is not None and letter["state"] == "holding":
            self.tell(f"Answering {who} {self._soon(letter['send_at'])}", " ".join(x for x in (clip(letter["body"], 200), settled) if x), urgent=urgent, tag=letter["id"], call=call)
        elif letter is not None:
            self.tell(f"{who}: your yes?", " ".join(x for x in (row["summary"], settled, "An answer is ready.") if x), urgent=urgent, tag=letter["id"], call=call)
        elif told:
            due = "" if settled else (f"Due: {row['deadline']}." if row["deadline"] else "") + (" XENIO will remind you." if row.get("remind") else "")
            self.tell(who, " ".join(x for x in (row["summary"], settled, due.strip()) if x), urgent=urgent, tag=f"mail-{row['id']}", call=call)

    # ---- sending ----

    def send_due(self) -> int:
        """The ones that go by themselves, once their minutes are over and you did not stop them."""
        now, sent = self.clock(), 0
        for letter in self.store.letters(("holding",)):
            if (letter["send_at"] or 0) > now:
                continue
            if not self.store.settings()["alone"]:
                self.store.move(letter["id"], ("holding",), "waiting", "waits for you: answering alone was switched off", why="you want to see every answer first")
            elif now - letter["send_at"] > 6 * 3600:  # XENIO was off for hours: too late to go without asking
                self.store.move(letter["id"], ("holding",), "waiting", "waits for you: XENIO was away when it should have gone", why="it is late now")
            elif letter["thread"] and self._answered(letter):
                self._withdraw(letter, "you answered it yourself in Gmail")
            elif letter["origin"] == "auto" and (why := self.diary.wrong_time(self.diary.times(letter["thread"]), letter["body"])):  # your calendar has changed since it was written
                self.store.move(letter["id"], ("holding",), "waiting", f"waits for you: {why}", why=why, origin="xenio", send_at=None)
                self.tell("An answer waits for you", f"To {letter['to_address']}: {why}.", tag=letter["id"])
            else:
                sent += self._send(letter["id"], ("holding",), "sent by itself")
        return sent

    def _send(self, letter_id: str, before: tuple[str, ...], what: str) -> bool:
        letter = self.store.letter(letter_id)
        if letter is None:
            raise MailError("that letter is not there any more")
        raw = self._raw(letter)
        if letter["kind"] in CAMPAIGN:
            self.outreach.check_limit()
        elif self._sent_today() >= SEND_LIMIT:
            raise MailError(f"{SEND_LIMIT} letters went today: XENIO stops there, to be safe")
        if not self.gmail.can_send():
            raise MailError("XENIO may not send email yet: allow it on your Mac, in Mail")
        if not self.store.move(letter_id, before, "sending", "sending"):
            return False  # someone else had it first
        try:
            with self.work.on("sent", letter["about"] if letter["kind"] in CAMPAIGN else letter["to_address"], "alone" if letter["origin"] in ("alone", "auto") else "yes"):
                gmail_id, thread = self.gmail.send(raw, letter["thread"])
        except IntegrationError as exc:
            unsure = "Could not reach Google" in str(exc) or "unreadable" in str(exc)
            why = clip(exc, 200)
            self.store.move(letter_id, ("sending",), "unsure" if unsure else "failed", f"not sent: {why}" if not unsure else f"may not have gone: {why}", error=why)
            if letter["origin"] in ("alone", "auto"):
                self.tell("An answer did not go", f"To {letter['to_address']}: {why}", tag=letter_id)
            return False
        self.store.move(letter_id, ("sending",), "sent", what, sent=self.clock(), gmail=gmail_id, thread=thread, error="")
        if letter["kind"] == "reply" and letter["mail"]:
            self._did(letter, "answered")
            if letter["origin"] not in ("alone", "auto"):  # an answer that waited until you had done something: you have
                self.store._do("UPDATE mail SET seen=1 WHERE id=? AND todo!='' AND due<=?", letter["mail"], self.now().date().isoformat())
        self._time_settled(letter)
        return True

    def _time_settled(self, letter: dict) -> None:
        """You said yes to a time, maybe: your calendar is put right within seconds."""
        if letter["kind"] != "reply":
            return
        mail, p = self.store.one("mail", letter["mail"] or ""), self.store.one("prospects", letter["prospect"] or "")
        if p:
            self.diary.look_again(letter["thread"], self.outreach.who(p, letter["to_address"], mail["sender"] if mail else ""))
        elif mail:
            self.diary.look_again(letter["thread"], self._somebody(mail))

    def _raw(self, letter: dict) -> bytes:
        if not rules.ADDRESS.fullmatch(letter["to_address"] or ""):
            raise MailError("that is not an email address")
        if not letter["body"].strip():
            raise MailError("the letter is empty")
        if blank := rules.BLANK.search(letter["body"]):
            raise MailError(f"fill in {blank.group(0)} first")
        me = self.gmail.account()
        m = EmailMessage()
        m["From"] = Address(self.store.settings()["name"], addr_spec=me) if rules.ADDRESS.fullmatch(me) else me
        m["To"] = letter["to_address"]
        m["Subject"] = " ".join(letter["subject"].split()) or "(no subject)"
        m["Message-ID"] = make_msgid(domain=me.partition("@")[2] or "xenio.local")
        if letter["reply_to"]:
            m["In-Reply-To"] = " ".join(letter["reply_to"].split())
            m["References"] = " ".join((letter["refs"] or letter["reply_to"]).split())
        if letter["origin"] == "alone":
            m["Auto-Submitted"] = "auto-replied"  # another machine will not answer back, for ever
        m.set_content(letter["body"].rstrip() + "\n")
        if attached := self.outreach.attachment(letter):
            m.add_attachment(attached[1], maintype="application", subtype="pdf", filename=attached[0])
        return m.as_bytes()

    def _sent_today(self) -> int:
        since = self.clock() - 86400
        return sum(1 for x in self.store.letters(("sent", "sending", "unsure"), 200) if x["changed"] > since and x["kind"] not in CAMPAIGN)

    def recover(self) -> None:
        """XENIO stopped while a letter was going out: did it go? Never sent twice."""
        for letter in self.store.letters(("sending",)):
            try:
                gone = self.found_sent(letter)
            except IntegrationError:
                gone = False
            if not gone:
                self.store.move(letter["id"], ("sending",), "unsure", "may not have gone: XENIO stopped while sending it", error="XENIO stopped while it was going out. Look in your Sent mail.")

    def found_sent(self, letter: dict) -> bool:
        """It is in your Sent mail after all, and noted as sent."""
        subject = "".join(c if c.isalnum() else " " for c in letter["subject"])
        found = self.gmail.ids(f"in:sent to:{letter['to_address']} subject:({' '.join(subject.split()[:8])}) after:{int(letter['changed']) - 60}", 3)
        return bool(found) and self.store.move(letter["id"], (letter["state"],), "sent", "sent (found in your Sent mail)", sent=letter["changed"], error="", gmail=found[0],
                                               thread=letter["thread"] or self.gmail.whole(found[0])["thread"])

    # ---- what you do ----

    def at_work(self) -> dict:
        """A few words for a page that asks every few seconds while somebody looks at the map."""
        return {"work": self.work.state(), "version": self.store.version(), "now": self.clock(), "looked": self.looked or None}

    def act(self, op: str, p: dict) -> dict:
        lid = str(p.get("id") or "")
        if op == "send":
            if isinstance(p.get("body"), str) or isinstance(p.get("subject"), str):
                self._change(lid, p)
            letter = self._open(lid)
            if not (letter["state"] == "unsure" and self.found_sent(letter)) and not self._send(lid, OPEN, "sent, with your yes"):
                after = self.store.letter(lid) or {}
                raise MailError(after.get("error") or "it was sent already")
            self.outreach.went(lid)
        elif op == "change":
            self._change(lid, p)
        elif op == "rewrite":
            letter = self._open(lid)
            made = self._write(str(p.get("how") or ""), letter)
            self.store.move(lid, OPEN, "waiting", f"changed by XENIO: {clip(p.get('how'), 120)}", body=made["body"], origin="xenio", send_at=None,
                            **({} if letter["kind"] not in OWN_SUBJECT else {"subject": made["subject"] or letter["subject"]}))
        elif op == "stop":
            if not self.store.move(lid, ("holding",), "waiting", "stopped by you", send_at=None, origin="xenio", why="you stopped it"):
                raise MailError("too late: it has gone already")
        elif op == "drop":
            letter = self._open(lid)
            self.store.move(lid, OPEN, "declined", "dropped by you")
            self._did(letter, "kept")
            self.outreach.went(lid)
        elif op == "write":
            made = self._write_or_send(p)  # before the page is told how things are
            return {**self.state(), "made": made}
        elif op == "look":
            threading.Thread(target=self.look, args=(True,), name="xenio-mail-look", daemon=True).start()
        elif op == "settings":
            try:
                self.store.put("settings", rules.clean_settings(p, self.store.settings()))
            except (ValueError, TypeError, AttributeError) as exc:
                raise MailError(str(exc) or "that setting is not right") from None
            if p.get("on") is True:
                self.looked = 0.0
            self.outreach.sign_again()
        elif op == "seen":  # done with it: what only you could do is done
            self.store._do("UPDATE mail SET seen=1 WHERE id=?", lid)
        elif op in ("date_in", "date_out"):
            self.diary.act(op, p)
        elif op.startswith("prep"):
            made = self.prep.act(op, p)
            return {**self.state(), **made}
        elif op.startswith(("campaign", "prospect", "sheet", "me")):
            made = self.outreach.act(op, p)
            return {**self.state(), **made}
        else:
            raise MailError("the mailroom does not know that")
        return self.state()

    def _write_or_send(self, p: dict) -> str:
        """"send": your own words, out with this one press. ``mail``: the email it answers. ``key``: this very letter, so that a second press on a weak line never sends it twice."""
        key, sends, body = clip(p.get("key"), 40), p.get("send") is True, reader.clean_letter(p.get("body"))
        if sends and not body:
            raise MailError("the letter is empty")
        if sends and (blank := rules.BLANK.search(body)):
            raise MailError(f"fill in {blank.group(0)} first")
        made = self.store.get("written", {})
        letter = self.store.letter(made.get(key, "")) if key else None
        if letter is None:
            letter = self.answer_to(str(p["mail"]), body, "you wrote it") if p.get("mail") and body else self.compose(p)
            if key:
                self.store.put("written", dict([*made.items(), (key, letter["id"])][-30:]))
        elif sends and letter["state"] in OPEN:  # it did not go the first time, and you may have changed it since
            self._change(letter["id"], {k: p[k] for k in ("subject", "body", "attach") if k in p})
            if not p.get("mail") and self._to(p) != letter["to_address"]:
                self.store.move(letter["id"], ("waiting", "failed"), "waiting", "to somebody else", to_address=self._to(p))
        if sends and letter["state"] not in ("sent", "sending"):
            self.act("send", {"id": letter["id"]})
        return letter["id"]

    def answer_to(self, mail_id: str, body: str, why: str = "you asked for it") -> dict:
        """An answer in the conversation of that email. It waits for your Send."""
        mail = self.gmail.whole(mail_id)
        headers = mail["headers"]
        to = rules.address_of(headers.get("reply-to", "")) or rules.address_of(mail["sender"])
        if to == self.gmail.account().lower():  # the last one in it was your own: it goes to whom that went
            to = rules.address_of(headers.get("to", ""))
        if old := next((x for x in self.store.in_thread(mail["thread"]) if x["kind"] == "reply"), None):  # the one that XENIO wrote by itself: your words take its place
            self.act("change", {"id": old["id"], "body": body})
            return old
        subject = mail["subject"] if mail["subject"].lower().startswith("re:") else f"Re: {mail['subject']}"
        refs = " ".join(x for x in (headers.get("references", ""), headers.get("message-id", "")) if x)
        p = self.store.one("mail", mail_id)
        return self.store.add({"kind": "reply", "to_address": to, "subject": clip(subject, 240), "body": body, "thread": mail["thread"], "reply_to": clip(headers.get("message-id"), 300), "refs": clip(refs, 1800),
                               "mail": mail_id if p else "", "prospect": (p or {}).get("prospect") or "", "about": (p or {}).get("summary") or clip(mail["subject"], 160), "origin": "you", "why": why}, "written by you" if why == "you wrote it" else "written because you asked")

    @staticmethod
    def _to(p: dict) -> str:
        address = rules.address_of(str(p.get("to") or "").strip())
        if not address:
            raise MailError("who is it for? Give an email address")
        return address

    def compose(self, p: dict) -> dict:
        """A new letter, for your yes: from what you ask ("request"), or with its words given."""
        address = self._to(p)
        subject, body = clip(p.get("subject"), 200), reader.clean_letter(p.get("body"))
        mine = bool(body)
        if not mine:
            made = self._write(str(p.get("request") or ""), None)
            subject, body = subject or made["subject"], made["body"]
        return self.store.add({"kind": "new", "to_address": address, "subject": subject or "(no subject)", "body": body, "origin": "you", "why": "you wrote it" if mine else "you asked for it",
                               "attach": self.outreach.me()["resume"] if p.get("attach") is True else ""}, "written by you" if mine else "written because you asked")

    def _write(self, request: str, before: dict | None) -> dict:
        if not request.strip():
            raise MailError("say what it should say")
        try:
            with self.work.on("write", str((before or {}).get("to_address") or "")):
                return reader.write(self.model(), request, self.store.settings(), before)
        except OverBudget:
            raise MailError("this month's limit for your mail is reached: raise it in Mail settings, or write it yourself") from None
        except Exception as exc:  # noqa: BLE001
            log.info("A letter could not be written: %s", type(exc).__name__)
            raise MailError("no model answered just now: try again in a moment, or write it yourself") from None

    def _open(self, letter_id: str) -> dict:
        letter = self.store.letter(letter_id)
        if letter is None or letter["state"] not in OPEN:
            raise MailError("it was sent already" if letter and letter["state"] in ("sent", "sending") else "that letter is not waiting any more")
        return letter

    def _change(self, letter_id: str, p: dict) -> None:
        letter = self._open(letter_id)
        if isinstance(p.get("attach"), bool) and letter["kind"] != "cold":  # your resume with it, or not
            self.store.move(letter_id, OPEN, "waiting", "your resume goes with it" if p["attach"] else "without your resume", attach=self.outreach.me()["resume"] if p["attach"] else "", send_at=None)
        body = reader.clean_letter(p["body"]) if isinstance(p.get("body"), str) else letter["body"]
        subject = clip(p["subject"], 240) if isinstance(p.get("subject"), str) and letter["kind"] in OWN_SUBJECT else letter["subject"]
        if (body, subject) != (letter["body"], letter["subject"]):
            self.store.move(letter_id, OPEN, "waiting", "changed by you", body=body, subject=subject, send_at=None, origin="you")

    def _did(self, letter: dict, did: str) -> None:
        if letter.get("mail"):
            self.store._do("UPDATE mail SET did=? WHERE id=?", did, letter["mail"])

    # ---- what the page shows ----

    def state(self) -> dict:
        def shown(x: dict) -> dict:
            mail = self.store._all("SELECT sender,summary,importance,at FROM mail WHERE id=?", x["mail"]) if x["mail"] else []
            return {k: x[k] for k in ("id", "kind", "state", "to_address", "subject", "body", "origin", "why", "send_at", "made", "changed", "sent", "error", "attach")} | {
                "from": mail[0] if mail else None, "company": x["about"] if x["kind"] in CAMPAIGN else "", "prospect": x["prospect"] or "", "thread": x["thread"] or "", "steps": self.store.steps(x["id"])}

        settings, campaigns = self.store.settings(), self.outreach.state()
        return {"version": self.store.version(), "knows": KNOWS, "on": settings["on"], "account": self.gmail.account() if self.gmail.ready() else "", "can_read": self.gmail.ready(),
                "can_send": self.gmail.can_send(), "can_sheets": link.allowed(getattr(self.gmail, "client", None)), "problem": self.problem, "looked": self.looked or None, "now": self.clock(), "settings": settings, "work": self.work.state(),
                "waiting": sorted((shown(x) for x in reversed(self.store.letters(OPEN))), key=lambda x: {"urgent": 0, "important": 1}.get((x["from"] or {}).get("importance"), 2)), "done": [shown(x) for x in self.store.done()],
                "mail": self.store.mail(), "campaigns": campaigns, "digest": digest.digest(self, campaigns), "me": self.outreach.me(), "preps": self.prep.state(),
                "spent": round(self.store.get("spent", {}).get(self.now().strftime("%Y-%m"), 0), 2)}

    # ---- all day ----

    def _keep_diary(self) -> None:
        if self.store.settings()["on"]:
            try:
                self.diary.step()
            except IntegrationError as exc:
                log.info("The calendar waits: %s", clip(exc, 120))

    def step(self) -> None:
        """Called every few seconds by whoever runs it. Never raises: one bad letter must not stop the post."""
        for part in (self.send_due, self.look, self._keep_diary, self.outreach.step, self.prep.step, self._still_waiting):
            try:
                part()
            except MailError as exc:
                self.problem = str(exc)
            except Exception:  # noqa: BLE001
                log.exception("The mailroom had a problem")
