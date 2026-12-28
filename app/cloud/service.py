"""XENIO Cloud's process: ``python -m app.cloud.service <folder>``. A page and a few questions on 127.0.0.1 only; Tailscale on the same server
hands it requests from your own devices and says whose they are. There is no public address, and nobody but you is answered.

The folder holds cloud.json (your Tailscale name, the model key, your phones' notification keys), google_token.json and mail.db, all
readable by the service's own user only. Nothing secret is ever in an answer or in the log."""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from app.cloud.agenda import LATER
from app.cloud.chats import Chats
from app.cloud.messages import TAG as HEARD, Messages
from app.cloud.phone import AHEAD, ASKED_FOR, EVENING, INTERVIEW, OFFER, PLAN, PRACTICE, ROUND, Phones
from app.cloud.practice import practise
from app.cloud.talk import Talk
from app.cloud.voice import VOICE, Voice
from app.cloud.watch import Watch
from app.integrations.base import IntegrationError
from app.integrations.calendar import CalendarIntegration
from app.integrations.email import GmailBackend
from app.integrations.google import GoogleAuth, GoogleClient
from app.integrations.nabh import Nabh, NabhError
from app.mail import aloud
from app.mail.meter import OverBudget
from app.mail.say import and_
from app.mail.room import MailError, Mailroom
from app.mail.store import MailStore
from app.ui import push
from app.voice.kokoro import VOICES

log = logging.getLogger("xenio.cloud")

PORT = 8770
VERSION = 1
MAX_BODY = 4_000_000
MAX_SOUND = 10_500_000  # five minutes, even as the plainest kind of file
SOUNDS = ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav")
APP = Path(__file__).resolve().parents[2] / "page" / "xenio.apk"  # XENIO's Android app, when your Mac has built it (native/phone)
HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin",
           "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
           "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
PUSH_KEEP = 40
_CAN_WAIT = re.compile(r"mail|outreach|sheet")  # small news. Important mail and letters that go by themselves have names of their own
MOVING = "moving.json"  # the mailroom as it was on the Mac, brought once when the server is set up


def print_of(token: dict | None) -> str:
    """Which Google sign-in this is, without saying anything of it."""
    return hashlib.sha256(str((token or {}).get("refresh_token") or "").encode()).hexdigest()[:16]


class Refused(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Cloud:
    def __init__(self, folder: Path, *, gmail=None, calendar=None, model=None, post=None, clock=time.time):
        self.folder = Path(folder)
        self.clock = clock
        self._post = post
        self._lock = threading.RLock()
        self._turn = threading.Lock()  # one round of the mailroom at a time: nothing is on its way while the Mac takes the post back
        self.config = self._read()
        self.google = GoogleAuth(self.folder)
        client = GoogleClient(self.google)
        self.store = MailStore(self.folder, clock)
        self._move_in()
        calendar = calendar or CalendarIntegration(client)
        self.room = Mailroom(self.store, gmail or GmailBackend(client), model or (lambda: Nabh(self.config.get("nabh_key") or "")), self.tell, clock,
                             lambda: calendar, lambda text, at: self.watch.keep(text, at))
        self.watch = Watch(self.store, self.room, calendar, self.tell, clock)
        self.chats = Chats(self.folder)
        self.talk = Talk(self.room, self.watch, calendar, chats=self.chats)
        self.phones = Phones(self.config, self._write, self.store, self.room, self.watch, clock)
        self.watch.rings = lambda: bool(self.phones.apps())
        self.watch.ring_round = self.talk.ring_round = self.ring_round
        self.room.prep.ring = self.ring_practice
        self.messages = self.talk.heard = self.phones.heard = Messages(self.store, self.room, self.watch, self.tell, clock)
        self.messages.to_phone = self._order
        self.evening = self.talk.evening
        self.evening.heard, self.evening.ring, self.watch.streak_from = self.messages, self._ring_evening, self.evening.streak_from
        self.voice = Voice(self.folder, lambda: str(self.config.get("voice") or VOICE), hosted=self._by_nabh, may=lambda: bool(self.config.get("nabh_key")))
        self.stop = threading.Event()
        self._zone = ""
        self.started = clock()
        try:
            self.mark = (Path(__file__).resolve().parents[2] / "mark").read_text(encoding="utf-8").strip()
        except OSError:
            self.mark = ""

    def _read(self) -> dict:
        try:
            data = json.loads((self.folder / "cloud.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return data if isinstance(data, dict) else {}

    def _move_in(self) -> None:
        moving = self.folder / MOVING
        try:
            packed = json.loads(moving.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.store.unpack(packed)
        self.store.put("parked", True)  # until the Mac says that it has let go of the post: never two at it
        moving.unlink()

    def _write(self) -> None:
        tmp = self.folder / "cloud.json.tmp"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self.config, f)
        tmp.replace(self.folder / "cloud.json")

    # ---- notifications: to your phones, and to the Mac when it asks next ----

    def tell(self, title: str, message: str, urgent: bool = False, tag: str = "", say: str = "", call: bool = False) -> None:
        """``say``: what is read to you, when that is more than what stands on the screen. ``call``: good news that is worth a call."""
        page = "reminders" if tag.startswith(("rem-", ASKED_FOR)) else "interviews" if tag.startswith((PRACTICE, OFFER, "prep-")) else "today" if tag.startswith(INTERVIEW) else "messages" if tag.startswith(HEARD) else {"brief": "today", "calendar": "today", ROUND: "today", EVENING: "today", "streak": "practice"}.get(tag, "mail") if not tag.startswith(PLAN) else "plan"
        note = {"title": push.clip(title, 80), "body": push.clip(message, 400), "page": page, "tag": tag, "url": self.config.get("address") or "",
                **({"quiet": True} if tag.startswith(PLAN) else {}), "say": aloud.short(say) if say else aloud.words(title, message, tag)}
        with self._lock:
            n = self.store.get("note_n", 0) + 1
            note |= {"n": n, "at": int(self.clock()), "call": self.phones.rings(urgent, tag, call)}
            if len(json.dumps({**note, **(acts := self.phones.acts(tag))}, ensure_ascii=False).encode()) < 3700:  # more does not fit into a push
                note |= acts
            hold = not (urgent or note["call"]) and bool(_CAN_WAIT.fullmatch(tag)) and self.talk.plan.quiet()  # your chill day: it is told in the evening
            self.store.put("note_n", n)
            self.store.put("notes", [*self.store.get("notes", []), {"n": n, "at": self.clock(), "tag": tag, "title": note["title"], "body": note["body"]}][-PUSH_KEEP:])
            phones, key = self.phones.to(), self.config.get("push_key") or ""
        if hold:
            return
        if key and any(app for _, app in phones) and self.voice.on:  # its sound is made first, so that the phone speaks the moment it shows the note
            parts = aloud.pieces(self._first_words(note) if note["call"] else note["say"])
            threading.Thread(target=self._voiced, args=(parts, 12 if urgent or note["call"] or page == "reminders" else 60, note, phones, key, urgent), name="xenio-note").start()
        else:
            self._push(note, phones, key, urgent)

    def _order(self, phone_id: str, order: dict) -> bool:
        """Something for the app to do, not to show: an answer that you said yes to."""
        phone, key = next((a for a in self.phones.apps() if a["id"] == phone_id), None), self.config.get("push_key") or ""
        if phone is None or not key:
            return False

        def go() -> None:
            try:
                push.send(phone, order, key, 90, True, **({"post": self._post} if self._post else {}))
            except push.PushError as exc:  # the phone also asks by itself, whenever something new comes
                log.warning("An answer did not reach the phone: %s", exc)
        threading.Thread(target=go, name="xenio-order").start()
        return True

    def ring_practice(self, prep_id: str) -> bool:
        """You want to practise for an interview now."""
        x = self.room.prep.one(prep_id)
        if x is None or not self.phones.apps():
            return False
        self.tell("Interview practice", f"For {x['who']}", urgent=True, tag=f"{PRACTICE}{prep_id}")
        return True

    def _first_words(self, note: dict) -> str:
        if note["tag"].startswith(PRACTICE) and (x := self.room.prep.one(note["tag"].removeprefix(PRACTICE))) and x["sheet"]:
            return self.talk.opening(x)
        about = [*self._notes(self.store.get("round_about", [])), *([note] if note["tag"] == EVENING else [])]
        return self.talk.preview(about) if note["tag"] in (ROUND, EVENING, "mail-waits") else self.phones.words(note)[0]

    def _ring_evening(self, call: bool) -> None:
        title, body = self.evening.note()
        self.tell(title, body, urgent=call, tag=EVENING, say=body)

    def _notes(self, ns: object) -> list[dict]:
        wanted = {n for n in ns[-20:] if isinstance(n, int)} if isinstance(ns, list) else set()
        return [x for x in self.store.get("notes", []) if x["n"] in wanted]

    def ring_round(self, back: bool = False) -> bool:
        """One call about everything. ``back``: you wanted it later."""
        if not self.phones.apps():
            return False
        now = self.clock()
        self.store.put("round_rang", now)
        self.store.put("rounded", now)
        needs = self.room.state()["digest"]["needs"]
        names = [re.sub(r"\s*<[^<>]+>", "", x["title"]) for x in needs[:3]] + ([f"{len(needs) - 3} more"] if len(needs) > 3 else [])
        title = "I call you back" if back else f"{len(needs)} thing{'' if len(needs) == 1 else 's'} for you" if needs else "You wanted me to call"
        self.tell(title, and_(names) if names else "As you asked.", urgent=True, tag=ROUND)
        return True

    def _picked_up(self, body: dict) -> dict:
        """You took a call, or call back: {"n"}: that note. {"all", "about": notes of calls that you missed}: everything."""
        self.voice.wake()
        note = next((x for x in self.store.get("notes", []) if x["n"] == body.get("n")), None)
        whole = body.get("all") is True or note is not None and note["tag"] in (ROUND, EVENING, "mail-waits")
        if not whole and note is None:
            return {"messages": []}  # then the app says what stands in the note, never your last chat
        about = self._notes([*self.store.get("round_about", []), *(body.get("about") or []), *([note["n"]] if note and note["tag"] == EVENING else [])]) if whole else []
        tag = "" if whole or note is None else note["tag"]
        if tag.startswith(PRACTICE):
            said = self.talk.practise(tag.removeprefix(PRACTICE))
        elif tag.startswith(OFFER):
            x = self.room.prep.one(tag.removeprefix(OFFER))
            said = self.talk.call(*self.phones.words(note), ask=practise(x) if x and self.room.prep.shown(x)["can_practise"] else None)
        elif tag.startswith(HEARD):
            said = self.talk.call(*self.phones.words(note), ask=self.talk.answer_to(self.messages.one(tag.removeprefix(HEARD))))
        else:
            said = self.talk.catch_up(about) if whole or note is None else self.talk.call(*self.phones.words(note))
        self.store.put("rounded", self.clock())
        self.store.put("picked", [*self.store.get("picked", []), *(x["n"] for x in ([note] if note else []) + about)][-60:])
        if whole:
            self.store.put("round_about", [])
            self.store.put("callback", None)  # you two talk now
            return self._aloud_soon(said)
        return said

    def _voiced(self, parts: list[str], wait: float, *note) -> None:
        try:
            self.voice.ahead(parts, wait)
        finally:  # with its sound or without it, a note always goes
            self._push(*note)

    def _push(self, note: dict, phones: list, key: str, urgent: bool) -> None:
        for phone, app in phones if key else []:
            try:
                # the app shows, and says, every note at once: Android keeps a "normal" one back while the phone lies still
                push.send(phone, note, key, 900 if note["call"] and not phone.get("late") else 12 * 3600, urgent or app, **({"post": self._post} if self._post else {}))
            except push.PushGone:
                with self._lock:
                    self.phones.gone(phone)
            except push.PushError as exc:
                log.warning("A notification did not go: %s", exc)

    # ---- what can be asked ----

    def state(self) -> dict:
        mail = self.room.state()
        return {"mail": mail, "reminders": self.watch.reminders(), "today": self.watch.brief(mail["digest"]), "mac": self.watch.mac_is_here(),
                "phones": len(self.config.get("phones") or []), "notes": self.store.get("notes", [])[-15:], "version": VERSION, "since": self.started,
                "calendar_problem": self.watch.calendar_problem, "talk_n": self.talk.last(), "app": APP.is_file(), "heard": {"on": bool(self.store.get("heard_on", 0)), "n": len(self.messages.open())}, "phone": (self.store.get("mac") or {}).get("phone") or "", "evening": self.evening.settings()}

    def ask(self, method: str, path: str, body: dict) -> dict:
        try:
            if (method, path) == ("GET", "/api/state"):
                return self.state()
            if (method, path) == ("GET", "/api/glance"):
                return self.phones.glance(self.watch.mac_is_here())
            if (method, path) == ("GET", "/api/phone"):
                return self.phones.state()
            if (method, path) == ("POST", "/api/phone"):
                with self._lock:
                    return self.phones.change(body)
            if path == "/api/heard":  # the other notifications on your phone (app/cloud/messages.py)
                if method == "GET":
                    return self.messages.state()
                return self.messages.act(str(body["op"]), body) if body.get("op") else self.messages.take(str(body.get("id") or "")[:64], body)
            if (method, path) == ("POST", "/api/talk/call"):  # you picked up
                return self._picked_up(body)
            if (method, path) == ("POST", "/api/talk/later"):  # "not now" on a call that rings
                n, minutes = body.get("n"), body.get("minutes")
                self.watch.call_back(self.clock() + 60 * (minutes if isinstance(minutes, int) and 1 <= minutes <= 720 else LATER), [n] if isinstance(n, int) else [])
                return {}
            if (method, path) == ("POST", "/api/voice"):  # the app will say these in a moment
                parts = [str(p) for p in list(body.get("ahead") or [])[:12]]
                if parts and self.voice.live:
                    self.voice.ahead(parts, 0)
                return {}
            if (method, path) == ("POST", "/api/voice/lend"):  # your Mac makes the voice for this small server
                return self.voice.lend(list(body.get("done") or [])[:4])
            if (method, path) == ("GET", "/api/mail/work"):
                return self.room.at_work()
            if (method, path) == ("GET", "/api/mail"):
                return self.room.state()
            if (method, path) == ("POST", "/api/mail"):
                return self.room.act(str(body.get("op") or ""), body)
            if (method, path) == ("POST", "/api/remind"):
                if body.get("drop"):
                    self.watch.drop_reminder(str(body["drop"]))
                else:
                    self.watch.add_reminder(str(body.get("text") or ""), str(body.get("when") or ""))
                return self.state()
            if (method, path) == ("POST", "/api/evening"):  # when XENIO calls you about the day, or never
                return self.evening.set(body.get("on"), body.get("at"), body.get("plan"), body.get("week"), body.get("nudge"), body.get("ticks"))
            if path == "/api/plan":  # your day (app/cloud/dayplan.py)
                if body.get("op") in ("goal", "goal_done"):
                    self.talk.week.tick(body.get("yes") is True) if body["op"] == "goal_done" else self.talk.week.set_goal(str(body.get("text") or "").strip() or "Rest")
                    body = {}
                if body.get("op") == "say":
                    return self.talk.from_the_mac(str(body.get("text") or "")[:1000]) | {"plan": self._plan_for_the_mac()}
                return self.talk.plan.act(str(body.get("op") or ""), body) | {"goal": self.talk.week.goal()}
            if (method, path) == ("GET", "/api/talk"):
                return self.talk.state()
            if (method, path) == ("POST", "/api/talk/quiet"):  # on the phone, and you say nothing
                return self._aloud_soon(self.talk.quiet())
            if (method, path) == ("POST", "/api/talk/stop"):
                return self.talk.stop()
            if (method, path) == ("POST", "/api/talk/answer"):
                said = self.talk.answer(str(body.get("id") or ""), body.get("yes") is True, body.get("call") is True)
                return self._aloud_soon(said) if body.get("call") is True else said
            if (method, path) == ("POST", "/api/talk/clear"):
                return self.talk.clear()
            if (method, path) == ("POST", "/api/chats"):
                return self._chats(str(body.get("op") or "list"), body)
            if (method, path) == ("POST", "/api/mac"):
                return self._mac(body)
            if (method, path) == ("GET", "/api/copy"):
                return self.store.pack()
            if (method, path) == ("POST", "/api/retire"):  # the Mac takes the post back: this server sends and answers nothing from here on
                with self._turn:
                    self.store.put("settings", {**self.store.settings(), "on": False})
                    self.store.put("talk", self.talk.whole())  # also what the Mac has not heard of yet
                    self.messages.act("off", {})  # what other people wrote to you stays nowhere
                    packed = self.store.pack()
                    self.chats.wipe()  # they are on your Mac
                    for letter in self.store.letters(("holding",)):
                        self.store.move(letter["id"], ("holding",), "declined", "moved back to your Mac")
                return packed
        except MailError as exc:
            raise Refused(str(exc), 409) from None
        except ValueError as exc:
            raise Refused(str(exc), 422) from None
        except IntegrationError as exc:
            raise Refused(str(exc), 502) from None
        raise Refused("not found", 404)

    def _chats(self, op: str, body: dict) -> dict:
        """Your chats. ``have`` and ``sync``: from the Mac, which keeps them. The rest: for you, on your phone."""
        if op == "have":
            return {"have": self.chats.have()}
        if op == "sync":
            self.chats.take(list(body.get("put") or []), list(body.get("drop") or []))
            if isinstance(body.get("heard"), int):
                self.talk.heard_there(body["heard"], body.get("now"))
            return {"chats": self.chats.digest()}
        if op == "read":
            return self.talk.old(str(body.get("id") or ""))
        if op == "carry":
            return self.talk.carry(str(body.get("id") or ""))
        return {"chats": self.talk.chats_list(str(body.get("q") or ""))}

    def _by_nabh(self, text: str, voice: str, seconds: float) -> bytes | None:
        try:
            return self.room.model().say(text, voice, seconds)
        except OverBudget as exc:
            raise PermissionError(str(exc)) from None
        except NabhError as exc:
            if exc.kind in ("config", "auth", "quota"):
                raise PermissionError(str(exc)) from None
            return None

    def speak(self, body: dict) -> tuple[bytes, str]:
        """The sound of one piece of text in XENIO's own voice. ``live``: you are talking to each other."""
        if body.get("live") is True and not self.voice.live:
            raise Refused("too slow for a talk", 503)
        made = self.voice.get(str(body.get("text") or ""), 18 if body.get("live") is True else 40)
        if made is None:
            raise Refused("the phone's own voice reads this", 422)
        return made

    def _aloud_soon(self, said: dict) -> dict:
        """An answer that you will hear: its sound is begun before the phone has read the words."""
        last = next(iter(said["messages"][-1:]), None)
        if last and last["who"] == "xenio" and self.voice.on:
            self.voice.ahead(aloud.pieces(last["text"]), 0)
        return said

    def _mac(self, body: dict) -> dict:
        """Twice a minute from your Mac: it is here, what to watch over, and the phones to tell. Back: the letters and notes since it last asked."""
        back = self.watch.hello(body)
        if self.store.get("parked"):
            self.store.put("parked", False)
        with self._lock:
            before = json.dumps(self.config, sort_keys=True)
            if isinstance(body.get("phones"), list):
                self.config["phones"] = [p for p in body["phones"] if isinstance(p, dict) and push.service_ok(str(p.get("endpoint") or ""))][:10]
            if body.get("push_key"):
                self.config["push_key"] = str(body["push_key"])
            if body.get("voice") in VOICES:
                self.config["voice"] = body["voice"]
            if json.dumps(self.config, sort_keys=True) != before:
                self._write()
            google = body.get("google")
            if isinstance(google, dict) and google.get("refresh_token") and print_of(google) != print_of(self.google.load()):
                self.google.save(google)  # you signed in again on the Mac (to allow sending, say)
        took = self.store.get("took", [])
        # written on the Mac when you asked XENIO to: letters that wait for your yes, a campaign's draft, "pause that one"
        made = [(x, lambda x: self.room.compose(x)) for x in list(body.get("letters") or [])[:20]]
        made += [(x, lambda x: self.room.outreach.act("campaign_new", x)) for x in list(body.get("campaigns") or [])[:5]]
        made += [(x, lambda x: self.room.outreach.act("campaign_pause", {"id": x.get("campaign")})) for x in list(body.get("asks") or [])[:20]]
        for x, do in made:
            if not isinstance(x, dict) or not x.get("id") or x["id"] in took:  # the Mac did not hear the last answer and asks again: one letter, not two
                continue
            try:
                do(x)
            except MailError as exc:
                self.tell("Something you asked for did not work", str(exc), tag="mail")
            took = [*took, x["id"]][-300:]
            self.store.put("took", took)
        since, now = int(body.get("notes_after") or 0), self.clock()
        return {**back, "notes": [n for n in self.store.get("notes", []) if n["n"] > since and not n["tag"].startswith((AHEAD, ROUND, EVENING, PRACTICE, HEARD))], "mail": self.room.state(), "version": VERSION, "took": took, "mark": self.mark, "plan": self._plan_for_the_mac(), "voice": self.voice.state(), "chats": self.chats.digest(), "apps": self.phones.apps(),
                "people": self.room.outreach.people(float(body.get("people_after") or 0)), "people_at": now - 1,
                "google": print_of(self.google.load()), **({"talk": self.talk.since(int(body["talk_after"]))} if isinstance(body.get("talk_after"), int) else {})}

    def _plan_for_the_mac(self) -> dict:
        try:
            return self.talk.plan.state() | {"goal": self.talk.week.goal()}
        except Exception:  # noqa: BLE001 - the rest of the answer matters more
            log.warning("Your plan could not be sent to the Mac", exc_info=True)
            return {}

    # ---- all day ----

    def step(self) -> None:
        zone = self.store.settings()["tz"]
        if zone and zone != self._zone:  # "today" is your today, not the server's
            self._zone = zone
            if hasattr(time, "tzset"):  # Windows has none; there the server is only ever tested
                os.environ["TZ"] = zone
                time.tzset()
        if self.store.get("parked"):
            return
        with self._turn:
            self.room.step()
        self.watch.step()
        self.talk.left_practice()
        self.messages.step()
        self.evening.step()
        self.talk.plan.step(self.tell)

    def run(self) -> None:
        self.room.recover()
        while not self.stop.wait(5):
            self.step()


def _read_json(sent: bytes) -> dict:
    try:
        said = json.loads(sent or b"{}")
    except ValueError:
        raise Refused("not valid JSON", 400) from None
    return said if isinstance(said, dict) else {}


def make_server(cloud: Cloud, dist: Path, port: int = PORT) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "XENIO", ""
        timeout = 60

        def log_message(self, *args):  # addresses and names stay out of the log
            pass

        def _answer(self, status: int, body: bytes, kind: str, cache: str = "no-store", more: dict | None = None) -> None:
            self.send_response(status)
            for name, value in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": cache, **(more or {})}.items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._answer(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _talk(self, sent: bytes, kind: str) -> None:
            """Your words, or the sound of them, and then a line of JSON for each thing that happens until the answer is there. No length and no waiting: Tailscale passes each
            line on at once. When the line breaks, the answer is written all the same: the phone asks again with the same key, or looks at /api/talk."""
            asked = dict(parse_qsl(urlsplit(self.path).query)) if kind in SOUNDS else _read_json(sent)
            given: dict = {"sound": sent, "kind": kind, "spoken": True, "call": asked.get("call") == "1"} if kind in SOUNDS else {"text": asked.get("text"), "spoken": asked.get("spoken") is True}
            try:
                turn = cloud.talk.say(**given, key=str(asked.get("key") or "")[:40])
            except ValueError as exc:
                raise Refused(str(exc), 422) from None
            aloud_ = turn.call or (given["spoken"] is True and cloud.voice.live)
            if aloud_:
                cloud.voice.wake()
            self.close_connection = True
            self.send_response(200)
            for name, value in {**HEADERS, "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store", "Connection": "close"}.items():
                self.send_header(name, value)
            self.end_headers()
            for line in cloud.talk.follow(turn):
                if line.get("over") and aloud_ and "unheard" not in line:
                    cloud._aloud_soon(line)
                self.wfile.write(json.dumps(line, ensure_ascii=False).encode() + b"\n")

        def _you(self) -> None:
            """Only you, over your own private network. Tailscale writes these headers itself and drops any that a caller sent."""
            owner, host = str(cloud.config.get("owner") or "").lower(), str(cloud.config.get("host") or "").lower()
            if self.headers.get("Tailscale-Funnel-Request"):
                raise Refused("this server does not answer the public internet", 403)
            if not owner or (self.headers.get("Tailscale-User-Login") or "").lower() != owner:
                raise Refused("this XENIO Cloud belongs to someone else", 403)
            if (self.headers.get("Host") or "").lower().split(":")[0] != host:
                raise Refused("wrong address", 421)
            if self.command == "POST" and self.headers.get("Origin") != f"https://{host}":
                raise Refused("requests that change something must come from XENIO's own page", 403)

        def _go(self) -> None:
            try:
                path = unquote(urlsplit(self.path).path)
                if path == "/alive":  # for the server itself, while it is set up: says nothing about you
                    return self._json(200, {"ok": True, "version": VERSION})
                self._you()
                if not path.startswith("/api/"):
                    return self._file(path)
                length, kind = int(self.headers.get("Content-Length") or 0), (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if length > (MAX_SOUND if kind in SOUNDS else MAX_BODY):
                    self.close_connection = True
                    raise Refused("too large", 413)
                sent = self.rfile.read(length) if length else b""
                if (self.command, path) == ("POST", "/api/talk"):
                    return self._talk(sent, kind)
                body = _read_json(sent)
                if (self.command, path) == ("POST", "/api/voice") and "ahead" not in body:
                    return self._answer(200, *cloud.speak(body), more={"X-Voice": str(VOICES.index(cloud.voice.name()))})  # so that the phone's own voice is the same one
                self._json(200, cloud.ask(self.command, path, body))
            except Refused as exc:
                if self.command == "POST" and exc.status in (403, 421):
                    self.close_connection = True
                self._json(exc.status, {"error": str(exc)})
            except TimeoutError:  # the phone was gone before all of it was here
                self.close_connection = True
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:  # noqa: BLE001 - never a stack trace to the page
                log.exception("A question could not be answered")
                self._json(500, {"error": "XENIO Cloud hit an internal error"})

        do_GET = do_HEAD = do_POST = _go

        def _file(self, path: str) -> None:
            if self.command == "POST":
                raise Refused("method not allowed", 405)
            root = dist.resolve()
            target = (root / ("cloud.html" if path in ("/", "/index.html") else path.lstrip("/"))).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                raise Refused("not found", 404)
            kind = {".apk": "application/vnd.android.package-archive"}.get(target.suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._answer(200, target.read_bytes(), kind, "public, max-age=31536000, immutable" if "/assets/" in path else "no-cache")

    class Server(ThreadingHTTPServer):
        daemon_threads = True

    return Server(("127.0.0.1", port), Handler)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "/var/lib/xenio-cloud")
    os.umask(0o077)
    cloud = Cloud(folder)
    server = make_server(cloud, Path(__file__).resolve().parents[2] / "page")
    threading.Thread(target=cloud.run, name="xenio-cloud-watch", daemon=True).start()
    log.info("XENIO Cloud is running")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
