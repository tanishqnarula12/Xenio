"""The mail page and XENIO Cloud, for the controller: puts the post office (app/mail/office.py) and the server's set-up
(app/cloud/setup.py) together with this XENIO's notifications, reminders and phone access."""

from __future__ import annotations

import logging
import subprocess
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from app import host
from app.integrations.base import IntegrationError, clip
from app.mail import aloud
from app.mail.office import MORE, Line, Office
from app.mail.room import MailError

log = logging.getLogger("xenio.mail")

CARRIES_ON = 6 * 3600  # seconds after which what you say to the server is another chat
SAMPLE_FILE = "xenio-companies.xlsx"  # in ui/public, made by `python -m app.mail.sheet ui/public/xenio-companies.xlsx`
FROM_A_PHONE = ("send", "change", "rewrite", "stop", "drop", "write", "look", "settings", "seen", "date_in", "date_out", "prep", "prep_add", "prep_again", "prep_felt", "prep_call", "prospect", "prospect_letters", "prospect_delete", "prospect_send", "sheet", "me", "me_read",
                "campaign", *(f"campaign_{op}" for op in ("new", "change", "add", "again", "try", "start", "pause", "end", "delete", "sheet")))


def week_of(pace: dict) -> dict:
    """The Pace page (app/teacher/pace.py) in what the server says of it: {"best": the part of the day in which your answers pass, "week": {...}}."""
    if not pace.get("started"):
        return {}
    parts = {"Morning": "morning", "Afternoon": "afternoon", "Evening": "evening", "Night": "evening"}
    sent: dict[str, list[int]] = {}
    for h in pace.get("hours") or []:
        if part := parts.get(str(h["name"]).split()[0].capitalize()):
            row = sent.setdefault(part, [0, 0])
            row[0], row[1] = row[0] + h["sent"], row[1] + h["passed"]
    enough = {k: (passed / n, n) for k, (n, passed) in sent.items() if n >= 8}
    weeks = pace.get("weeks") or []
    now, before = weeks[-1] if weeks else None, weeks[-2] if len(weeks) > 1 else None
    pattern = next((p["title"] for p in pace.get("patterns") or [] if not p.get("good")), "")
    return {**({"best": max(enough, key=lambda k: enough[k])} if len(enough) > 1 else {}),
            **({"week": {"solved": now["solved"], "days": now["days"], "before": before["solved"] if before else None, "score": pace.get("score"), "change": pace.get("change"), "pattern": pattern}} if now else {})}


class Post:
    def __init__(self, ctl):
        from app.cloud.setup import Setup
        from app.integrations.email import GmailBackend
        from app.integrations.google import GoogleAuth, GoogleClient
        from app.integrations.nabh import client
        from app.ui.controller import ui_dist

        self.ctl, self.folder = ctl, ctl.settings.data_dir
        self.google = GoogleAuth(self.folder)
        self.allowing = False
        self._week: tuple[float, dict] = (0.0, {})
        self.office = Office(self.folder, GmailBackend(GoogleClient(self.google)), client, tell=self.tell, changed=self.changed, line=lambda host: Line(host, self._dial),
                             said=self.said, rang=self.rang, adopt=self.adopt, calendar=lambda: self.ctl.calendar, read_pdf=read_pdf, settle=self.settle, spoken=self.spoken, chats=lambda: self.ctl.history)
        if ctl.remote is not None:
            ctl.remote.apps = self.office.apps
        self.setup = Setup(self.folder, self.office, page=ui_dist(), owner=self.owner, proxy=self.proxy, secrets=self.secrets, changed=self.changed)

        self.lender = self._lend()

    def close(self) -> None:
        if self.lender is not None:
            self.lender.close()
        self.office.close()

    # ---- the private network ----

    def _lend(self):
        """Your phone hears XENIO's voice from the server, which is slow at it: this Mac makes it while it is on (app/cloud/lend.py)."""
        from app.cloud.lend import Lender

        local = getattr(self.ctl.tts, "local", None)
        if local is None:
            return None

        def host() -> str:
            wanted = self.office.link is not None and not self.office.moving and (self.office.store.get("voice_there") or {}).get("helps")
            return self.office.link["host"] if wanted and self.office.link else ""

        lender = Lender(host, self._dial, lambda text, voice: local.say_as(text, voice))
        lender.start()
        return lender

    def _tailnet(self):
        return self.ctl.remote.tailnet if self.ctl.remote is not None else None

    def _dial(self, host: str):
        net = self._tailnet()
        if net is None:
            raise ConnectionError("phone access is off")
        return net.dial(host)

    def owner(self) -> str:
        net = self._tailnet()
        return net.owner if net is not None else ""

    def proxy(self) -> list[str]:
        net = self._tailnet()
        return [net._find("tailscale") or "tailscale", f"--socket={net.socket}", "nc", self.office.link["host"], "22"]

    # ---- what the server is given ----

    def _phones(self) -> dict:
        kept = self.ctl.remote.kept if self.ctl.remote is not None else None
        return {"phones": [d["push"] for d in kept.devices if d.get("push")] if kept else [], "push_key": kept.push_key if kept else ""}

    def secrets(self) -> dict:
        from app.integrations.nabh import client

        model, google = client(), self.google.load()
        if google is None:
            raise MailError("connect Google first: the server reads your mail and calendar with that sign-in")
        return {"config": {**self._phones(), "nabh_key": model._key if model else ""}, "google": google}

    def said(self) -> dict:
        """Twice a minute, for the times your Mac is away. A source that fails is left out, never fatal."""
        out: dict = dict(self._phones())

        def part(name, get) -> None:
            try:
                out[name] = get()
            except Exception:  # noqa: BLE001
                log.debug("Nothing about %s for the server", name, exc_info=True)

        part("tz", _zone)
        part("voice", self.ctl.speaking_voice)  # the server speaks to your phone with the same one
        part("reminders", self._reminders)
        part("dsa", self._dsa)
        part("tasks", lambda: [t.title for t in self.ctl._tasks().list(status="open", limit=5)])
        part("todo", lambda: [{"id": str(t.id), "title": self.ctl.redact(t.title), "due": t.due or ""} for t in self.ctl._tasks().list(status="open", limit=40)])
        part("finished", lambda: [self.ctl.redact(t) for t in self.ctl._tasks().done_on(datetime.now().date())])
        part("finished_week", lambda: sum(len(self.ctl._tasks().done_on(datetime.now().date() - timedelta(days=i))) for i in range(7)))
        part("finished_day", lambda: datetime.now().date().isoformat())
        part("about", lambda: self.ctl.redact("\n".join(self.ctl._memory_files().entries("user")))[:1500])
        part("place", _place)
        part("phone", lambda: f"https://{self.ctl.remote.tailnet.host}/" if self.ctl.remote is not None and self.ctl.remote.tailnet.host else "")
        brief = self.ctl.daily_brief
        part("brief_at", lambda: brief.settings()["time"] if brief.settings()["on"] else "")
        part("brief_done", brief.phoned)
        return out

    def _reminders(self) -> list[dict]:
        from app.reminders import public

        store, out = self.ctl._reminders(), []
        for job in store.jobs():
            r, s = public(job, store.home), job.get("schedule") if isinstance(job.get("schedule"), dict) else {}
            if r["enabled"] and not r["done"] and r["next_run"]:
                out.append({"id": r["id"], "text": r["text"], "next_run": r["next_run"], "once": s.get("kind") == "once",
                            "schedule": s.get("expr") or (f"every {int(s['minutes'])}m" if s.get("minutes") else "")})
        return out

    def _dsa(self) -> dict:
        coach = self.ctl._dsa()
        if not coach.settings().get("started"):
            return {}
        s = coach.streak()
        return {"streak": s["current"], "done": s["done_today"], "goal": s["goal"], "today": s["today"], "day": datetime.now().date().isoformat(), **self._dsa_week(coach)}

    def _dsa_week(self, coach) -> dict:
        """For the plan (when your head is best) and the call on Sundays. Worked out again after a quarter of an hour."""
        at, kept = self._week
        if time.time() - at > 900:
            try:
                kept = week_of(coach.pace())
            except Exception:  # noqa: BLE001 - the streak matters more
                log.debug("No pace for the server", exc_info=True)
            self._week = time.time(), kept
        return kept

    def rang(self, ids: list[str]) -> None:
        """The server rang these while the Mac was away: not again here."""
        store = self.ctl._reminders()
        there = {r["id"] for r in store.list()}
        for reminder_id in ids:
            if reminder_id in there:
                try:
                    self.ctl.remove_reminder(reminder_id)
                except Exception:  # noqa: BLE001
                    log.info("A reminder that rang already could not be put away")

    def adopt(self, text: str, at: float) -> None:
        if at > time.time():
            self.ctl.create_reminder(text, datetime.fromtimestamp(at).strftime("%Y-%m-%dT%H:%M"))

    # ---- what you asked the server for ----

    def settle(self, e: dict) -> None:
        """Something that only this Mac keeps: your list, your memory, reminders that repeat. What is gone already needs nothing more."""
        from app.reminders import When
        from app.ui.controller import UiError

        do = e.get("do")
        if do == "task_add":
            self.ctl.task_create({"title": e["title"], "due": e.get("due") or ""})
        elif do == "remember":
            self.ctl.memory_change({"action": "add", "store": "user", "text": e["text"]})
        elif do == "reminder_add":
            made = self.ctl._reminders().create(e["text"], When(e["schedule"], e["schedule"], False))
            self.ctl.hub.publish("schedule.changed", {"reminder": made["id"]})
        elif do in ("task_done", "reminder_off"):
            try:
                self.ctl.task_update(int(e["task"]), {"action": "complete"}) if do == "task_done" else self.ctl.remove_reminder(e["reminder"])
            except UiError as exc:
                log.info("Nothing to do for %s: %s", do, exc)

    def spoken(self, messages: list[dict]) -> None:
        """What you talked about with the server, in the list of chats: the same one while you carry on, a new one after a few quiet hours or when you start one there.
        A chat that you took up again there ("chat") goes on here too."""
        history = self.ctl.history
        for m in messages:
            kept, at = self.office.store.get("talk_chat") or {}, float(m.get("at") or 0)
            c, taken_up = int(m.get("c") or 0), str(m.get("chat") or "")
            same = at - float(kept.get("at") or 0) < CARRIES_ON and c == int(kept.get("c") or 0) and history.exists(kept.get("id") or "")
            chat = taken_up if history.exists(taken_up) else kept["id"] if same else history.start(self.ctl.redact(str(m.get("text") or "On your phone")))
            text = "\n\n".join(x for x in (str(m.get("text") or ""), "\n".join(f"- {d}" for d in m.get("did") or [])) if x)
            if m.get("kind") == "evening" and history.mark(chat, "evening"):
                history.name(chat, f"Evening call, {datetime.fromtimestamp(at):%a} {datetime.fromtimestamp(at).day} {datetime.fromtimestamp(at):%b}")
            role = "user" if m.get("who") == "you" else "assistant"
            history.add(chat, {"id": f"cloud-{m['n']}", "turn": f"cloud-{m['n']}", "role": role, "text": self.ctl.redact(text), "via": "phone", "ok": True, "actions": [], "sources": [],
                               "at": datetime.fromtimestamp(at).isoformat(timespec="seconds")})
            self.office.store.put("talk_chat", {"id": chat, "at": at, "c": c})
            if role == "assistant":
                self.ctl._name_chat(chat)
        self.ctl.hub.publish("chats.changed", {})

    # ---- telling ----

    def tell(self, title: str, message: str, urgent: bool = False, tag: str = "mail", phones: bool = True, call: bool = False) -> None:
        """On the phone and the Mac. ``phones=False``: the server told them already. ``call``: only the server can ring you."""
        if tag == "brief" and not phones:  # the server gave your phone the day while this Mac slept; here it has its own way of telling you
            self.ctl.daily_brief.mark_phoned()
            return
        if phones and self.ctl.remote is not None:
            self.ctl.remote.notify(self.ctl.redact(title), self.ctl.redact(message), page="mail", urgent=urgent, tag=tag)
        self.ctl.speak_notice(aloud.words(title, clip(message, 300), tag))
        if self.ctl.ui_settings()["desktop_notifications"]:
            from app.desktop.notify import notify

            threading.Thread(target=notify, args=(self.ctl.redact(title), self.ctl.redact(message), ""), daemon=True, name="xenio-notify").start()

    def changed(self) -> None:
        self.ctl.hub.publish("mail.changed", {})

    # ---- what the pages ask ----

    def state(self, phone: bool = False) -> dict:
        out = {**self.office.state(), "allowing": self.allowing}
        if not phone:
            out["server"] = self.setup.state()
        return out

    def mail(self, op: str, p: dict, phone: bool = False) -> dict:
        if op == "allow" and not phone:
            self._allow()
            return self.state()
        if op == "sample" and not phone:
            return {**self.state(), "saved": save_sample(Path.home() / "Downloads")}
        if op == "work":
            return self.office.at_work()
        if op not in FROM_A_PHONE:
            raise MailError("that can only be done on your Mac" if phone else "the mailroom does not know that")
        out = self.office.act(op, p)
        return {**self.state(phone), **{k: out[k] for k in MORE if k in out}}

    def cloud(self, op: str, p: dict) -> dict:
        from app.cloud.setup import SetupError

        try:
            if op == "script":
                return {"script": self.setup.script()}
            if op == "begin":
                self.secrets()
                self.setup.begin(str(p.get("line") or ""))
            elif op == "update":
                self.setup.update()
            elif op == "leave":
                self.office.leave(anyway=p.get("anyway") is True)
            else:
                raise MailError("XENIO does not know that")
        except SetupError as exc:
            raise MailError(str(exc)) from None
        return self.state()

    def _allow(self) -> None:
        """Google's own page asks you whether XENIO may send email and look at your sheets. Nothing is sent by this."""
        from app.integrations.google import SHEETS_SCOPE, saved_client, sign_in

        client = saved_client(self.folder)
        if client is None:
            raise MailError("connect Google first: run `python -m app.main --connect-google` once (it needs your OAuth client file)")
        if self.allowing:
            return
        self.allowing = True

        def go() -> None:
            try:
                sign_in(client, webbrowser.open, say=lambda _line: None, folder=self.folder)
                may = {"send the emails you approve": self.office.room.gmail.can_send(), "read the Google Sheets you give it": self.google.has_scope(SHEETS_SCOPE)}
                yes, no = (" and ".join(k for k, v in may.items() if v is x) for x in (True, False))
                self.ctl.record_system(". ".join(x for x in (yes and f"XENIO may {yes}", no and f"It may not {no}: that box was not ticked on Google's page") if x), "problem" if no else "info")
            except IntegrationError as exc:
                self.ctl.record_system(f"Google did not allow it: {exc}", "problem")
            finally:
                self.allowing = False
                self.changed()

        threading.Thread(target=go, name="xenio-mail-allow", daemon=True).start()


def read_pdf(data: bytes) -> str:
    """A resume's words, read on this Mac."""
    from app.integrations.nabh import client
    from app.teacher.materials import MaterialError, read_pages

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "resume.pdf"
        path.write_bytes(data)
        try:
            return "\n".join(text for _n, text in read_pages(path, client())["pages"])
        except MaterialError as exc:
            raise MailError(str(exc)) from None


def save_sample(folder: Path, show=subprocess.run) -> str:
    """The sample sheet for you to fill in, opened right away (this window cannot download)."""
    from app.ui.controller import ui_dist

    try:
        data = (ui_dist() / SAMPLE_FILE).read_bytes()
        names = [SAMPLE_FILE, *(f"{Path(SAMPLE_FILE).stem} {n}.xlsx" for n in range(2, 100))]
        path = next(folder / n for n in names if not (folder / n).exists())
        path.write_bytes(data)
    except (OSError, StopIteration):
        raise MailError("the sample could not be saved in your Downloads folder") from None
    host.show(path, show) if host.MAC else host.show(path)
    return path.name


def _place() -> dict:
    from app.location import load

    kept = load() or {}
    return {k: kept[k] for k in ("label", "lat", "lon") if kept.get(k) is not None}


def _zone() -> str:
    """Your time zone's name ("Asia/Kolkata"), as the Mac has it."""
    import os

    link = os.path.realpath("/etc/localtime")
    return link.split("/zoneinfo/", 1)[1] if "/zoneinfo/" in link else ""


__all__ = ["Post"]
