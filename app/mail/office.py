"""The post office on your Mac: the mailroom itself while there is no XENIO Cloud, and its counter once there is one.

Only ONE of the two ever reads and sends. Linked to a cloud, this side never touches the mailbox: it says "I am here" twice a minute,
with what the server needs while the Mac is away (reminders, the streak, your phones' notification addresses), and shows what is there."""

from __future__ import annotations

import http.client
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from app import host
from app.cloud.chats import bring
from app.integrations.base import IntegrationError, clip
from app.mail import link as link_to_sheet, say, sheet
from app.mail.digest import digest
from app.mail.room import MailError, Mailroom
from app.mail.store import MailStore

log = logging.getLogger("xenio.mail")

LINK_FILE = "cloud_link.json"
COPY_FILE = "cloud_copy.json"  # what the server holds, fetched a few times a day: a server can end (a student's credit does), your mail should not
COPY_EVERY = 6 * 3600
MORE = ("made", "campaign", "letters", "sheet", "me_read")  # what an answer to one request holds on top of the state
LOOKS = ("campaign", "prospect_letters", "sheet")  # they change nothing
OLDER = "Your server runs an older XENIO: press Update the server in Settings, XENIO Cloud, then try again"
AWAY = "XENIO Cloud cannot be reached right now"
HELLO_FOR, AGAIN_IN = 20.0, 5.0  # seconds that one hello may take, and until the next one after it failed
HELLO_EVERY = 30.0
PLAN_OPEN = 150.0  # seconds after an answer about your plan
STEP = 3.0
FRESH = 600  # a note of the server older than this is not shown on the Mac any more: your phone had it


def known(store: MailStore, room: Mailroom, linked: bool) -> say.Known:
    """What questions are answered from, wherever the post is."""
    if not linked:
        ready, campaigns = {x["prospect"] for x in store.letters(("waiting", "failed"), 200) if x["mail"] and x["prospect"]}, room.outreach.state()
        return say.Known(campaigns, room.outreach.people(), ready, room.now(), digest(room, campaigns) if store.settings()["on"] else {})
    return say.Known(store.get("campaigns_there") or [], list((store.get("people_there") or {}).get("rows", {}).values()), set(store.get("ready_there") or []), room.now(), store.get("digest_there") or {})


def _but_now(plan: dict | None) -> dict:
    """A plan without what belongs to one answer only."""
    return {k: v for k, v in (plan or {}).items() if k not in ("now", "said", "undo", "day")}


def _no_plan(day: date) -> dict:
    return {"day": day.isoformat(), "planned": False, "chill": False, "items": [], "events": []}


class Line:
    """Questions to XENIO Cloud over your private network. ``dial(host)`` gives an open TLS connection's socket."""

    def __init__(self, host: str, dial: Callable[[str], object]):
        self.host, self._dial = host, dial

    def ask(self, method: str, path: str, body: dict | None = None, timeout: float = 25.0) -> dict:
        connection = http.client.HTTPConnection(self.host, timeout=timeout)
        try:
            connection.sock = self._dial(self.host)
            connection.sock.settimeout(timeout)
            data = json.dumps(body).encode() if body is not None else None
            connection.request(method, path, data, {"Origin": f"https://{self.host}", "Content-Type": "application/json", "Connection": "close"})
            answer = connection.getresponse()
            said = json.loads(answer.read() or b"{}")
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise ConnectionError(type(exc).__name__) from None
        finally:
            connection.close()
        if answer.status != 200:
            raise MailError(str(said.get("error") or f"XENIO Cloud answered {answer.status}"))
        return said


class Office:
    def __init__(self, folder: Path, gmail, model, *, tell: Callable[..., None], changed: Callable[[], None], line: Callable[[str], Line],
                 said: Callable[[], dict] = dict, rang: Callable[[list[str]], None] = lambda _ids: None, adopt: Callable[[str, float], None] = lambda _text, _at: None,
                 calendar: Callable[[], object | None] = lambda: None, clock: Callable[[], float] = time.time, read_pdf: Callable[[bytes], str] | None = None,
                 settle: Callable[[dict], None] = lambda _errand: None, spoken: Callable[[list[dict]], None] = lambda _messages: None,
                 chats: Callable[[], object | None] = lambda: None):
        """``said()``: what the server needs from this Mac. ``rang(ids)``: one-time reminders it rang while the Mac was away.
        ``adopt(text, at)``: a reminder that is this Mac's from now on: one the mailroom set for a deadline, or one made on the server.
        ``settle(errand)``: what you asked the server for and only this Mac keeps (app/cloud/watch.py, errand). ``spoken(messages)``: what you talked about with it.
        ``chats()``: your list of chats (app/ui/history.py), to read on your phone."""
        self.folder, self.clock = Path(folder), clock
        self.store = MailStore(self.folder, clock)
        self.room = Mailroom(self.store, gmail, model, tell, clock, calendar, adopt, read_pdf=read_pdf)
        self._tell, self._changed, self._line, self._said, self._rang, self._adopt = tell, changed, line, said, rang, adopt
        self._settle, self._spoken, self._chats = settle, spoken, chats
        self._chats_there: dict = {}
        self._tries: dict[str, int] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._turn = threading.Lock()  # one round of the mailroom at a time; whoever moves the post waits for it to end
        self._told: tuple | None = None
        self._seen: dict | None = None  # the mailroom on the server, as last heard
        self._kept_at = 0.0
        self._old = 0.0  # when that was, while it is from before this start: shown at once, until the server has answered
        self.heard = 0.0  # when the server last answered
        self.mark = ""  # which code it runs
        self._asked = 0.0
        self._named = False
        self._google = ""
        self.moving = False  # while a server is being set up or left, nobody sends
        self.cloud_problem = ""
        self._plan: dict | None = None  # your day, as the server keeps it
        self._plan_open = 0.0  # until then, what you say in the chat may still be about it
        self.link = self._read()
        self._copied = 0.0
        self.room.outreach.idle = lambda: self.moving or self.link is not None

    # ---- the link ----

    def _read(self) -> dict | None:
        try:
            data = json.loads((self.folder / LINK_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) and data.get("host") else None

    def _write(self) -> None:
        if self.link is None:
            (self.folder / LINK_FILE).unlink(missing_ok=True)
        else:
            self._keep(LINK_FILE, self.link)

    def _keep(self, name: str, data: dict) -> None:
        tmp = (self.folder / name).with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(data, f)
        tmp.replace(self.folder / name)

    @contextmanager
    def still(self) -> Iterator[None]:
        """While this is held, nothing is read or sent here."""
        self.moving = True
        try:
            with self._turn:
                yield
        finally:
            self.moving = False

    def join(self, host: str, moved: dict) -> None:
        """The server has the post from now on. ``moved``: what it was given (``MailStore.pack``)."""
        for x in moved.get("letters") or []:
            self.store.forget(x["id"])
        self.store.drop_campaigns()
        self.store.put("people_there", {})
        self.store.put("talk_heard", self.store.get("talk_n", 0))
        with self._lock:
            self.heard = 0.0
            self.link, self._seen, self.cloud_problem = {"host": host, "since": self.clock(), "notes": 0}, None, ""
            self._forget_seen()
            self._write()
        self.hello()

    def unjoin(self, packed: dict) -> None:
        """The move did not work: the post is here as it was."""
        with self._lock:
            self.link = self._seen = None
            self._forget_seen()
            self._write()
        self.store.unpack(packed)

    def leave(self, anyway: bool = False) -> None:
        """Back to this Mac. ``anyway``: the server is gone for good and cannot give back what it holds."""
        if self.link is None:
            return
        with self.still():
            did, heard = self.store.get("errands_did", []), self.store.get("talk_heard", 0)
            own, errands, talk = [], [], []
            try:
                on = bool((self._seen or {}).get("on"))
                self.store.unpack(self._ask("POST", "/api/retire", {}))
                self.store.put("settings", {**self.store.settings(), "on": on})
                own, errands, talk = (self.store.get(name, []) for name in ("own_reminders", "errands", "talk"))
            except MailError:
                if not anyway:
                    raise
                self._from_copy()
            for name in ("own_reminders", "errands", "talk"):
                self.store.put(name, [])
            self.store.put("errands_did", did)
            self.store.put("talk_heard", heard)
            with self._lock:
                self.link = self._seen = None
                self._forget_seen()
                self._write()
        for r in own:
            if not r.get("schedule"):  # those that repeat are errands
                self._adopt(r["text"], r["at"])
        self._take_over(errands, [m for m in talk if m["n"] > heard])
        self._changed()

    def _take_over(self, errands: list[dict], talk: list[dict]) -> None:
        """What you asked the server for while this Mac was away, and what you talked about: done and kept here, each thing once."""
        for e in errands:
            did, name = self.store.get("errands_did", []), str(e.get("id") or "")
            if not name or name in did:
                continue
            try:
                self._settle(e)
            except Exception as exc:  # noqa: BLE001 - a full disk or a busy file: again in half a minute, then it is said
                log.info("An errand of XENIO Cloud did not work: %s", type(exc).__name__)
                self._tries[name] = self._tries.get(name, 0) + 1
                if self._tries[name] < 3:
                    continue
                self._tell("Something from your phone did not work on this Mac", f"{clip(e.get('title') or e.get('text') or 'A change you asked for', 120)}: {clip(exc, 160)}", tag="mail")
            self.store.put("errands_did", [*did, name][-200:])
        if talk:
            self.store.put("talk_heard", max(int(m["n"]) for m in talk))
            try:
                self._spoken(talk)
            except Exception:  # noqa: BLE001 - it is still on the server
                log.exception("What you talked about on the phone could not be kept here")

    def _from_copy(self) -> None:
        """The server is gone. You get back what it had when it was last copied; nothing in it goes out again by itself."""
        try:
            packed = json.loads((self.folder / COPY_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.store.unpack(packed)
        for x in self.store.letters(("holding", "sending")):
            self.store.move(x["id"], ("holding", "sending"), "unsure", "back from a copy of XENIO Cloud", send_at=None, error="It comes from a copy.")
        for c in self.store._all("SELECT id FROM campaigns WHERE state='running'"):
            self.store.change("campaigns", c["id"], state="paused", why="the server stopped. Press Continue and I go on from here")

    def _copy(self) -> None:
        if self.clock() - self._copied < COPY_EVERY:
            return
        self._copied = self.clock()
        try:
            self._keep(COPY_FILE, self._ask("GET", "/api/copy"))
        except (MailError, OSError):
            self._copied = self.clock() - COPY_EVERY + 600

    def _ask(self, method: str, path: str, body: dict | None = None, timeout: float = 25.0) -> dict:
        link = self.link
        if link is None:
            raise MailError("XENIO Cloud is not set up")
        try:
            out = self._line(link["host"]).ask(method, path, body, timeout)
        except ConnectionError as exc:
            self.cloud_problem = AWAY
            log.info("XENIO Cloud: %s", exc)
            raise MailError(self.cloud_problem) from None
        self.cloud_problem, self.heard = "", self.clock()
        return out

    def hello(self) -> None:
        with self._lock:
            self._asked = self.clock()
            link = self.link
            if link is None:
                return
            before = (self._seen or {}).get("version"), self.cloud_problem, bool(self._old)
            letters, made, asks = self.store.letters(("waiting",), 20), self.store._all("SELECT * FROM campaigns LIMIT 5"), self.store.get("asks", [])  # from the chat, on this Mac
            body = {**self._said(), "did": self.store.get("errands_did", []), "talk_after": int(self.store.get("talk_heard", 0)), "campaigns": [self._as_text(c) for c in made], "asks": asks, "notes_after": link.get("notes") or 0, "people_after": (self.store.get("people_there") or {}).get("at", 0), "letters": [{"id": x["id"], "to": x["to_address"], "subject": x["subject"], "body": x["body"]} for x in letters]}
            mine = self.room.gmail.client.auth.load() if hasattr(self.room.gmail, "client") else None
            if mine and self._google and self._google != _print(mine):  # signed in again here: the server needs it too
                body["google"] = mine
            try:
                back = self._ask("POST", "/api/mac", body, HELLO_FOR)
            except MailError as exc:
                self._asked = self.clock() - HELLO_EVERY + AGAIN_IN  # a line that has just come up drops the first ones
                if str(exc) != AWAY:  # it answers, and refuses: said as that, or everybody looks at the internet
                    self.cloud_problem = f"Your server has a problem: {clip(exc, 120)}. Press Update the server: that repairs most of them"
                    if before[1] != self.cloud_problem:
                        log.warning("XENIO Cloud refuses the hello: %s", clip(exc, 160))
                if before[1] != self.cloud_problem:
                    self._changed()
                return
            self._google, self.mark = str(back.get("google") or ""), str(back.get("mark") or "")
            apps = {"apps": [a for a in back.get("apps") or [] if isinstance(a, dict)]}
            if apps != self.store.get("phone_apps"):  # XENIO's own app on your phone hears from this Mac too
                self.store.put("phone_apps", apps)
            if back.get("voice") != self.store.get("voice_there"):
                self.store.put("voice_there", back.get("voice"))
            took = back.get("took") or []
            for x in letters:
                if x["id"] in took:
                    self.store.forget(x["id"])
            self.store.drop_campaigns([c["id"] for c in made if c["id"] in took])
            if asks:
                self.store.put("asks", [a for a in self.store.get("asks", []) if a["id"] not in took])
            self._hear(back.get("mail") or {})
            for part in ("campaigns", "digest"):  # for the chat, which runs apart from this
                if self._seen.get(part) != self.store.get(f"{part}_there"):
                    self.store.put(f"{part}_there", self._seen.get(part))
            self._keep_people(back)
            if isinstance(back.get("plan"), dict) and back["plan"].get("today"):  # a server from before has none
                self._keep_plan(back["plan"])
            you = {k: v for k, v in (self._seen.get("me") or {}).items() if k != "reads_pdf"}
            if you and you != {k: v for k, v in self.room.outreach.me().items() if k != "reads_pdf"}:
                self.store.put("me", you)
            notes, first = [n for n in back.get("notes") or [] if isinstance(n, dict)], not link.get("notes")
            if notes:
                self.link = {**link, "notes": max(int(n.get("n") or 0) for n in notes)}
                self._write()
            if back.get("rang"):
                self._rang([str(i) for i in back["rang"]])
        for r in back.get("own") or []:  # set on the server (from the phone, or for a deadline) while the Mac was away: they live here now
            try:
                self._adopt(str(r["text"]), float(r["at"]))
                self._ask("POST", "/api/remind", {"drop": r["id"]})
            except Exception:  # noqa: BLE001 - it stays on the server, which rings it
                log.info("A reminder stays on the server for now")
        self._take_over([e for e in back.get("errands") or [] if isinstance(e, dict)], [m for m in back.get("talk") or [] if isinstance(m, dict) and isinstance(m.get("n"), int)])
        self._bring_chats(back.get("chats"))
        if not self._named:  # once: a name you take away there stays away
            self._named = True
            try:
                self._name_there()
            except MailError:
                self._named = False
        for n in notes:
            if not first and self.clock() - float(n.get("at") or 0) < FRESH:
                self._tell(clip(n.get("title"), 80), clip(n.get("body"), 400), tag=str(n.get("tag") or ""), phones=False)
        if before != (self._seen.get("version"), self.cloud_problem, False):
            self._changed()
        self._copy()

    def _bring_chats(self, there: object) -> None:
        history = self._chats()
        if history is None:
            return
        try:
            self._chats_there = bring(history, lambda body: self._ask("POST", "/api/chats", body, 60.0), there, self._chats_there, self.clock(),
                                      {"heard": int(self.store.get("talk_heard", 0)), "now": self.store.get("talk_chat") or {}})
        except MailError:
            log.info("The chats go to the server the next time")
        except Exception:  # noqa: BLE001 - never a reason for the mail to stop
            log.warning("The chats could not be brought to the server", exc_info=True)

    def apps(self) -> dict:
        """{"apps": their notification addresses}; empty without a server."""
        return (self.store.get("phone_apps") or {}) if self.link else {}

    def _keep_people(self, back: dict) -> None:
        """Who was written to and who answered, for what you ask here (only what changed since last time comes over)."""
        there, ids = self.store.get("people_there") or {}, {c["id"] for c in self._seen.get("campaigns") or []}
        old = there.get("rows", {})
        rows = {k: p for k, p in {**old, **{p["id"]: p for p in back.get("people") or [] if isinstance(p, dict) and p.get("id")}}.items() if p["campaign"] in ids and not p.get("gone")}
        if rows != old:
            self.store.put("people_there", {"at": back.get("people_at") or 0, "rows": rows})
        ready = sorted({x["prospect"] for x in self._seen.get("waiting") or [] if x.get("prospect") and x.get("from")})
        if ready != self.store.get("ready_there", []):
            self.store.put("ready_there", ready)

    def about(self, text: str) -> str:
        """The answer to a question about your outreach, at once. "" when it is about something else."""
        return say.reply(text, lambda: known(self.store, self.room, self.link is not None))

    # ---- your day (app/cloud/dayplan.py): it is kept on the server, so that it is the same on your phone and here ----

    def plan(self, op: str = "", p: dict | None = None) -> dict:
        """For the page. {"on": False} says why: "none", there is no server; "old", one from before that has no plan yet; "away", it does not answer."""
        if self.link is None:
            return {"on": False, "why": "none"}
        if op:
            try:
                self._keep_plan(self._ask("POST", "/api/plan", {**(p or {}), "op": op}, 40))
            except MailError as exc:
                raise MailError(OLDER) if "do not know that" in str(exc) else exc from None
        elif self._plan is None:  # after that every hello brings it: the page never waits for a weak line
            kept = self.store.get("plan_there") or {}
            if kept.get("host") == self.link["host"] and kept.get("plan"):
                self._plan = {**kept["plan"], "now": self.clock()}
            else:
                try:
                    self._keep_plan(self._ask("GET", "/api/plan", timeout=10.0))
                except MailError as exc:
                    return {"on": False, "why": "away" if str(exc) == AWAY else "old"}
        return {**self._today_s(self._plan or {}), "on": True, "away": bool(self.cloud_problem)}

    def _keep_plan(self, plan: dict) -> None:
        """Also on the disk: XENIO that was just opened on a weak line shows your day as it was, instead of nothing (2026-12-26)."""
        same, self._plan = _but_now(self._plan) == _but_now(plan), plan
        if not same:
            self.store.put("plan_there", {"host": (self.link or {}).get("host"), "plan": _but_now(plan)})

    def _today_s(self, plan: dict) -> dict:
        """What was planned yesterday for tomorrow is today's, also while the server is away."""
        today, there = self.room.now().date(), (plan.get("today") or {}).get("day")
        if not there or there >= today.isoformat():
            return plan
        first = plan.get("tomorrow") or {}
        return {**plan, "today": first if first.get("day") == today.isoformat() else _no_plan(today), "tomorrow": _no_plan(today + timedelta(days=1))}

    def plan_line(self) -> str:
        """One sentence for the morning, or "" when you planned nothing for today."""
        kept = self._plan or {}
        return str(kept.get("line") or "") if (kept.get("today") or {}).get("day") == self.room.now().date().isoformat() else ""

    def about_plan(self, text: str) -> str:
        """"Plan tomorrow: …", "I am running late", "gym every day at 6", said in the chat here. "" when it is about something else."""
        from app.cloud import dayplan

        if self.link is None or self._plan is None:
            return ""
        today = (self._plan.get("today") or {}).get("planned") is True
        if not dayplan.about(text, today) and self.clock() > self._plan_open:
            return ""
        try:
            out = self._ask("POST", "/api/plan", {"op": "say", "text": text}, 40)
        except MailError:
            return "Your server does not answer right now, so your plan is as it was. Say it again in a moment." if dayplan.about(text, today) else ""
        self._plan_open = self.clock() + PLAN_OPEN if out.get("open") else 0.0
        if isinstance(out.get("plan"), dict) and out["plan"].get("today"):
            self._keep_plan(out["plan"])
            self._changed()
        return str(out.get("said") or "")

    def _as_text(self, c: dict) -> dict:
        keep = ("id", "name", "goal", "about", "how", "per_day", "follow", "from_time", "to_time")
        x = self.store.get(f"sheet_{c['id']}")
        follows = {"link": {**{k: x[k] for k in ("gid", "name", "tab", "kinds", "seen")}, "url": link_to_sheet.address(x["doc"], x["gid"])}} if x else {}
        return {**{k: c[k] for k in keep}, **follows, "weekdays": bool(c["weekdays"]), "each_first": bool(c["each_first"]), "alone": bool(c["alone"]),
                "companies": sheet.as_list(self.store._all("SELECT * FROM prospects WHERE campaign=? AND gone=0 ORDER BY n", c["id"]))}

    # ---- what the page asks ----

    def state(self) -> dict:
        link = self.link
        if link is None:
            return {**self.room.state(), "where": "mac", "cloud": None}
        if self._seen is None:
            kept = self.store.get("seen_there") or {}
            if kept.get("mail") and kept.get("host") == link["host"]:  # at once: a page that waits for a weak line shows nothing for a minute (2026-12-24)
                self._seen, self._old = kept["mail"], float(kept.get("at") or 0)
            else:
                self.hello()
        seen = self._seen or {**self.room.state(), "on": True, "waiting": [], "done": [], "mail": [], "campaigns": [], "digest": None}
        if self._old:
            seen = {**seen, "now": self.clock(), "problem": f"This is how it was at {host.when(self.room.at(self._old), '%-I:%M %p')}. I am asking your server for what is new"}
        return {**seen, "can_sheets": link_to_sheet.allowed(getattr(self.room.gmail, "client", None)), "me": {**(seen.get("me") or self.room.outreach.me()), "reads_pdf": True}, "where": "cloud", "problem": self.cloud_problem or seen.get("problem") or "",
                "cloud": {"address": f"https://{link['host']}/", "heard": self.heard or None, "since": link.get("since")}}

    def at_work(self) -> dict:
        """What the mailroom does now. Asked every few seconds while somebody looks at the map, so with the server it is a small question of its own."""
        if self.link is None:
            return self.room.at_work()
        if self._seen is not None and "work" not in self._seen:
            return {"work": None}  # a server from before
        out = self._ask("GET", "/api/mail/work", None, 8.0)
        if self._seen is not None and out.get("version") != self._seen.get("version"):
            self._asked = min(self._asked, self.clock() - HELLO_EVERY + 1)  # something has changed: the whole of it comes in a moment
        return out

    def act(self, op: str, p: dict) -> dict:
        if self.moving:
            raise MailError("the post is moving house: try again in a moment")
        if self.link is None or op == "sheet":
            try:
                out = self.room.outreach.act(op, p) if op == "sheet" else self.room.act(op, p)
            except IntegrationError as exc:
                raise MailError(str(exc)) from None
        elif op == "me_read":  # a PDF can only be read here; what was found out goes to the server
            out = self._read_me(p)
        else:
            out = self._there(op, p)
        if op not in LOOKS:
            self._changed()
        return {**self.state(), **{k: out[k] for k in MORE if k in out}}

    def _hear(self, mail: dict) -> None:
        """What the server says of your mail, also kept for the next start."""
        old, self._seen, self._old = self._seen, mail, 0.0
        if not old or old.get("version") != mail.get("version") or self.clock() - self._kept_at > 600:
            self._kept_at = self.clock()
            self.store.put("seen_there", {"host": (self.link or {}).get("host"), "at": self.clock(), "mail": mail})

    def _forget_seen(self) -> None:
        self._old = self._kept_at = 0.0
        self.store.put("seen_there", None)
        self._plan = None
        self.store.put("plan_there", None)

    def _there(self, op: str, p: dict) -> dict:
        if op == "prospect_send" and self._seen and "send_now" not in self._seen.get("knows", ()):
            self.hello()  # it may have been updated a moment ago
        if op == "prospect_send" and self._seen and "send_now" not in self._seen.get("knows", ()):
            raise MailError(f"nothing was sent. {OLDER}")
        if self._seen and "can_sheets" not in self._seen and (p.get("link") or op == "campaign_sheet"):  # a server from before would take the companies and forget the link
            raise MailError("your server runs an older XENIO, which cannot follow a Google Sheet yet: press Update the server in Settings, XENIO Cloud, then try again")
        out = self._ask("POST", "/api/mail", {**p, "op": op}, 120 if p.get("attach") or p.get("resume") or p.get("sheet") else 40)
        self._hear({k: v for k, v in out.items() if k not in MORE})
        if op == "write" and p.get("send") and any(x["id"] == out.get("made") for x in out.get("waiting") or []):  # a server from before only keeps it
            raise MailError(f"it was kept, not sent: it waits below. {OLDER}")
        return out

    def _read_me(self, p: dict) -> dict:
        self._there("me", {k: p[k] for k in ("links", "resume") if k in p})
        there, mine = self._seen.get("me") or {}, self.room.outreach
        out = mine.act("me_read", {"links": there.get("links") or {}, **{k: p[k] for k in ("resume", "linkedin_pdf") if k in p}})
        if not there.get("about"):
            self._there("me", {"about": out["me_read"]["about"]})
        self._name_there()
        return out

    def _name_there(self) -> None:
        """The name under your letters, when only this Mac knows it (it stood in your resume, which is read here)."""
        name, theirs = self.store.settings()["name"], (self._seen or {}).get("settings")
        if name and theirs and not theirs.get("name"):
            self._there("settings", {"name": name})

    # ---- all day ----

    def step(self) -> None:
        if self.moving:
            return
        if self.link is not None:
            if self.clock() - self._asked >= HELLO_EVERY:
                self.hello()
            return
        with self._turn:
            if self.moving:
                return
            self.room.step()
        now = self.store.version(), self.room.problem  # also after a letter that a tool of the model put here
        if now != self._told:
            self._told = now
            self._changed()

    def start(self) -> None:
        def run() -> None:
            if self.link is None:
                self.room.recover()
            while not self._stop.wait(STEP):
                try:
                    self.step()
                except Exception:  # noqa: BLE001 - the post must never take XENIO down
                    log.exception("The post office had a problem")

        self._thread = threading.Thread(target=run, name="xenio-mail", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(3)


def _print(token: dict) -> str:
    from app.cloud.service import print_of

    return print_of(token)
