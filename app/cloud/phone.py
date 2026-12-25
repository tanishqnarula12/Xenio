"""XENIO's own app on your phone (native/phone): where its notifications go, when it may ring you like a call, and what its widgets show.

The app gives the server an address at Google's push service, as a browser does, and each note is sealed for that one phone (app/ui/push.py).
A call is a note that says so: the phone rings, and when you pick up, XENIO tells you what it is about and listens. It is kept for what cannot
wait: a reminder or something in your calendar that is about to begin, mail that is urgent, and a company that you wrote to and that is interested
(about mail never in your quiet hours)."""

from __future__ import annotations

import re
from datetime import datetime

from app.cloud.messages import Messages
from app.integrations.base import clip
from app.mail import aloud, rules
from app.ui import push

MAX_APPS = 5
BETWEEN_CALLS = 5 * 60.0  # two about mail
MISSED_AFTER = 3600.0  # a call that is picked up later than this is about something old: the page says it then, nothing more
ASKED_FOR = "ring-"  # the tag of a reminder that you wanted as a call
AHEAD = "ring-soon-"  # minutes before one of your reminders: only a call, never a note on your Mac
INTERVIEW = "interview-"
PRACTICE, OFFER = "practice-", "offer-"  # a practice interview, and "shall we practise?" (app/cloud/practice.py)
HEARD = "heard-"  # another app's notification that matters (app/cloud/messages.py)
EVENING = "evening"  # once a day, at your time (app/cloud/evening.py)
PLAN = "plan-"  # something in your plan begins (app/cloud/dayplan.py)
ROUND = "roundup"  # one call about everything (app/cloud/agenda.py)
_ABOUT_MAIL = re.compile(r"L\w+|mail-(?!trouble)\w+")
_MY_ANSWER = re.compile(r"\s*(?:I answer [^“]{0,60}unless you stop it: “[^”…]*(?:[”…]|$)|My answer (?:waits for your yes|is ready)[^.]*(?:\.|$)|An answer is ready\.)")  # said in better words on the phone
_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def spoken_soon(room, letter: dict) -> str:
    """When a letter goes by itself, for the ear: "in 10 minutes"."""
    return re.sub(r"\b(\d+) min$", lambda m: f"{m[1]} minute{'' if m[1] == '1' else 's'}", room._soon(letter["send_at"] or 0))


def bare(body: object) -> str:
    """A note's words without those about XENIO's own answer."""
    return " ".join(_MY_ANSWER.sub(" ", str(body or "")).split())


class Phones:
    def __init__(self, config: dict, write, store, room, watch, clock):
        """``config``: the server's own (cloud.json), changed in place and kept with ``write()``."""
        self.config, self._write, self.store, self.room, self.watch, self.clock = config, write, store, room, watch, clock
        self.heard: Messages | None = None

    def apps(self) -> list[dict]:
        return [a for a in self.config.get("apps") or [] if isinstance(a, dict)]

    def state(self) -> dict:
        key = self.config.get("push_key") or ""
        return {"key": push.public_key(key) if key else "", "apps": [{"id": a["id"], "name": a.get("name") or ""} for a in self.apps()],
                "name": aloud.first(self.store.settings().get("name"))}

    def change(self, body: dict) -> dict:
        """From the app: its address, or that it wants no more notes."""
        app_id = str(body.get("id") or "")
        if not _ID.fullmatch(app_id):
            raise ValueError("that is not XENIO's app")
        rest = [a for a in self.apps() if a.get("id") != app_id]
        if body.get("off") is True:
            self.config["apps"] = rest
        elif isinstance(body.get("subscription"), dict):
            try:
                made = {**push.clean_subscription(body["subscription"]), "id": app_id, "name": clip(body.get("name"), 60), **({"late": True} if body.get("late") is True else {})}  # "late": it shows a call that comes too late as a missed one
            except push.PushError as exc:
                raise ValueError(str(exc)) from None
            self.config["apps"] = [*[a for a in rest if a.get("endpoint") != made["endpoint"]], made][-MAX_APPS:]
        self._write()
        return self.state()

    def gone(self, phone: dict) -> None:
        for part in ("apps", "phones"):
            self.config[part] = [p for p in self.config.get(part) or [] if p != phone]
        self._write()

    def to(self) -> list[tuple[dict, bool]]:
        """Everyone who gets a note, and whether that one is the app. A browser is only told while there is no app: nothing comes twice."""
        apps = [(a, True) for a in self.apps()]
        return apps or [(p, False) for p in self.config.get("phones") or []]

    # ---- calls ----

    def rings(self, urgent: bool, tag: str, call: bool = False) -> bool:
        """Is this worth a call? What you asked to be called for always is. ``call``: not urgent, but you want to hear it at once."""
        if not self.apps():
            return False
        if tag == ROUND or tag.startswith((ASKED_FOR, INTERVIEW, PRACTICE, OFFER)) or urgent and tag in ("calendar", EVENING):
            return True
        s, now = self.store.settings(), self.clock()
        if rules.is_quiet(self.room.now(), s["quiet_from"], s["quiet_to"]):
            return False
        if not (urgent or call) or not (_ABOUT_MAIL.fullmatch(tag) or tag.startswith(HEARD)) or now - self.store.get("called", 0) < BETWEEN_CALLS:
            return False
        self.store.put("called", now)
        return True

    def words(self, note: dict) -> tuple[str, str]:
        """What XENIO says when you pick up, and the letter that it is about, or ""."""
        title, body, tag = str(note.get("title") or ""), str(note.get("body") or ""), str(note.get("tag") or "")
        hello = f"Hi {aloud.YOU}, it's XENIO."
        letter = self.store.letter(tag) if tag else None
        mail = self.store.one("mail", (letter["mail"] or "") if letter else tag.removeprefix("mail-") if tag.startswith("mail-") else "")
        them = self.store.one("prospects", (mail or {}).get("prospect") or "")
        if letter and not mail and rules.gaps(letter["body"]) and (after := re.fullmatch(r"after your (.+)", letter["why"] or "")):
            firm = self.store.one("prospects", letter["prospect"] or "")
            return f"{hello} How did the {after[1]}{' with ' + firm['company'] if firm else ''} go? Tell me what you talked about, and I put it into your thank-you.", letter["id"]
        if letter or them:
            who, about = title.removesuffix(": your yes?").removesuffix(" answered"), bare(body)
            start = f"{hello} {f'Good news: {who} is interested' if them and them['stance'] == 'yes' else f'{who} answered' if them else f'{who} wrote to you'}. {about}".rstrip()
            state = letter["state"] if letter else ""
            if letter and state in ("waiting", "holding"):
                mine = " ".join(str(letter["body"]).split())
                if gap := rules.gaps(letter["body"]):
                    return f"{start} My answer is written, and I only need one thing from you: {gap}. What should I write?", letter["id"]
                if state == "holding":
                    return f"{start} I answer them {spoken_soon(self.room, letter)}" + (f": “{mine}” " if len(mine) <= 320 else ". The answer is on your screen. ") + "Is that all right?", letter["id"]
                return f"{start} " + (f"I would answer: “{mine}” " if len(mine) <= 320 else "My answer is on your screen. ") + "Shall I send it?", letter["id"]
            return start + (" I have answered them already." if state == "sent" else ""), ""
        if tag.startswith(AHEAD):
            return f"{hello} {title}: {body}", ""
        if tag.startswith(HEARD) and (c := self.heard and self.heard.one(tag.removeprefix(HEARD))):
            return f"{hello} {body} " + (f"I would answer: “{c['reply']}” Shall I send it?" if c["reply"] else "Tell me what to answer, and I send it." if c["asks"] and c["can"] else ""), ""
        if tag.startswith(ASKED_FOR):
            return f"{hello} You asked me to call: {body}", ""
        title = aloud.said(title)
        return f"{hello} {title}{'' if title.endswith(('.', '?', '!')) else '.'} {body}", ""

    # ---- your yes, without opening anything ----

    def acts(self, tag: str) -> dict:
        """What you can do about a note right on it: {"draft": the letter that waits, "acts": [{"label", "op", "id"}]}. ``op``: one of the mailroom's own; "ask" means that you say how."""
        if tag.startswith(PLAN) and self.watch.plan is not None:
            return {"acts": acts} if (acts := self.watch.plan.acts(tag)) else {}
        letters = self.store.letters(("waiting", "holding"), 200)
        letter = next((x for x in letters if x["id"] == tag), None)
        if tag == "mail-waits":
            late = [x for x in letters if x["state"] == "waiting" and x["mail"]]
            letter = late[0] if len(late) == 1 else None
        if letter:
            whole = letter["body"].strip()
            most = 700 if len(whole.encode()) < 1400 else 420
            draft = whole if len(whole) <= most else whole[:most - 1].rstrip() + "…"  # its lines stay as they are written
            change = {"label": "Change it", "op": "rewrite", "id": letter["id"], "ask": "What should be different?"}
            return {"draft": draft, "acts": [{"label": "Send it", "op": "send", "id": letter["id"]} if letter["state"] == "waiting" else {"label": "Stop it", "op": "stop", "id": letter["id"]}, change]}
        if tag.startswith(HEARD) and (c := self.heard and self.heard.one(tag.removeprefix(HEARD))) and c["asks"] and c["can"]:
            say_it = {"label": "Say something else" if c["reply"] else "Answer", "op": "heard", "id": c["id"], "ask": f"To {clip(c['who'], 40)}"}
            return {"draft": c["reply"], "acts": [{"label": "Send it", "op": "heard", "id": c["id"], "text": c["reply"]}, say_it]} if c["reply"] else {"acts": [say_it]}
        thread = tag.removeprefix("date-") if tag.startswith("date-") else ""
        if tag.startswith("mail-") and (mail := self.store.one("mail", tag.removeprefix("mail-"))):
            thread = mail["thread"]
        asked = self.store._all("SELECT id FROM dates WHERE state='ask' AND (thread=? OR id=?) ORDER BY start LIMIT 1", thread, thread) if thread else []
        return {"acts": [{"label": "Put it in", "op": "date_in", "id": asked[0]["id"]}, {"label": "Leave it out", "op": "date_out", "id": asked[0]["id"]}]} if asked else {}

    # ---- widgets ----

    def glance(self, mac: bool) -> dict:
        """The day in a few words, small enough to be fetched all the time."""
        now, mail = self.clock(), self.room.state()
        needs = (mail.get("digest") or {}).get("needs") or []
        coming = []
        for e in self.watch.day():
            try:
                at = datetime.fromisoformat(str(e.get("start"))).timestamp()
            except ValueError:
                continue
            if not e.get("all_day") and at > now:
                coming.append({"title": clip(e.get("title"), 80), "at": at, "what": "event"})
        coming += [{"title": clip(r["text"], 80), "at": r["at"], "what": "reminder"} for r in self.watch.reminders() if now < r["at"] < now + 36 * 3600]
        if self.watch.plan is not None and (plan := self.watch.plan.get(self.watch.now().date())):
            coming += [{"title": clip(x["title"], 80), "at": at, "what": "plan"} for x in plan["items"] if x["state"] == "open" and (at := self.watch.plan.stamp(self.watch.now().date(), x["at"])) > now]
        dsa, letters = (self.store.get("mac") or {}).get("dsa") or {}, [c["numbers"] for c in self.room.outreach.state() if c["state"] in ("running", "paused")]
        count = lambda k: sum(n[k] for n in letters)  # noqa: E731
        more = {"out": {"all": count("all") - count("skipped") - count("needs"), "sent": count("written"), "answered": count("answered")}} if letters else {}
        if dsa.get("streak") is not None:
            more["streak"] = {"n": int(dsa["streak"]), "done": bool(dsa.get("done")) and dsa.get("day") == self.watch.now().date().isoformat()}
        return {**more, "n": len(needs), "needs": [{"title": clip(x.get("title"), 90), "detail": clip(x.get("text"), 140)} for x in needs[:3]], "next": sorted(coming, key=lambda x: x["at"])[:3],
                "letters": sum(x.get("state") == "waiting" for x in mail.get("waiting") or []), "mac": mac, "at": now, "line": (self.watch.brief(mail["digest"])["lines"] or [""])[0]}
