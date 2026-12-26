"""The daily brief (2026-12-11): one look at the day - what needs you, the most important first (2026-12-23), the calendar, important mail,
what XENIO sent and what came back, the DSA coach, tasks and reminders - with "the one thing" to do first and a short spoken version.

Every section comes from its real source, gathered side by side so the slowest one sets the pace. A source that is not
connected or fails says so and why; nothing is ever filled in. The words (headline, spoken text, the one thing) are built
from the gathered facts only, with no model, so the brief is instant and cannot claim a meeting or an email that does not
exist. It is made by itself once a morning at the chosen time, and read out loud if asked to.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from pathlib import Path

from app import host
from app.integrations.base import IntegrationError, clip
from app.mail.digest import said
from app.mail.say import and_

SOURCE_TIMEOUT = 12.0  # one slow source is reported as slow; the rest of the brief still arrives
FRESH_FOR = 600.0  # a brief opened again within 10 minutes is the same brief (Refresh makes a new one)
RETRY_AFTER = 20.0  # ...but one with a source that did not answer is tried again soon, not kept for 10 minutes (2026-12-22)
HERE = ("mail", "heads_up", "tasks", "dsa", "reminders")  # known on this Mac: no question to Google
DEFAULTS = {"on": True, "time": "09:00", "speak": True, "name": "", "on_open": True}
DAY_STARTS = 6  # "the first time I open XENIO today" counts from 6 AM: opening it at 1 AM is still last night
LATEST_HOUR = 14  # XENIO started after 2 PM: no "morning" brief is pushed (it still opens on request)
SOON_MIN = 90  # a meeting within this many minutes becomes the one thing


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _clock(iso: str) -> str:
    """'2026-12-11T10:30:00+05:30' -> '10:30' (the user's own wall-clock time, as the calendar gives it)."""
    m = re.search(r"T(\d{2}):(\d{2})", iso or "")
    return f"{m.group(1)}:{m.group(2)}" if m else ""


def _say_clock(hhmm: str) -> str:
    """'14:05' -> '2:05 PM', for speaking and for the headline."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except ValueError:
        return hhmm
    return f"{(h % 12) or 12}{'' if m == 0 else f':{m:02d}'} {'AM' if h < 12 else 'PM'}"


def sender_name(sender: str) -> str:
    """'Priya Shah <priya@x.com>' -> 'Priya Shah'; a bare address -> the part before @."""
    s = (sender or "").strip()
    m = re.match(r'\s*"?([^"<]+?)"?\s*<[^>]+>', s)
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = re.search(r"([^\s<@]+)@", s)
    return m.group(1) if m else s or "someone"


def part_of_day(hour: int) -> str:
    return "morning" if 4 <= hour < 12 else "afternoon" if hour < 17 else "evening" if hour < 22 else "night"


# ---- gathering ---------------------------------------------------------------------------------------------------------

def _run(fetch: Callable[[], dict]) -> dict:
    try:
        return {"available": True, **fetch()}
    except IntegrationError as exc:
        return {"available": False, "reason": clip(str(exc), 200)}
    except Exception as exc:  # noqa: BLE001 - one broken source must not break the brief
        return {"available": False, "reason": f"{type(exc).__name__}: {clip(exc, 160)}"}


def gather(sources: dict[str, Callable[[], dict]], timeout: float = SOURCE_TIMEOUT) -> dict[str, dict]:
    """Every source at once; one that takes longer than `timeout` is reported as not answering."""
    pool = ThreadPoolExecutor(max_workers=max(1, len(sources)), thread_name_prefix="brief")
    futures = {name: pool.submit(_run, fetch) for name, fetch in sources.items()}
    wait(futures.values(), timeout=timeout)
    out = {}
    for name, fut in futures.items():
        out[name] = fut.result() if fut.done() else {"available": False, "reason": f"did not answer within {timeout:.0f} s"}
    pool.shutdown(wait=False, cancel_futures=True)
    return out


# ---- the words ---------------------------------------------------------------------------------------------------------

def _events(sections: dict) -> list[dict]:
    cal = sections.get("schedule") or {}
    return cal.get("events") or [] if cal.get("available") else []


def upcoming(events: list[dict], now: datetime) -> list[dict]:
    """Timed events that have not ended yet, soonest first."""
    left = []
    for e in events:
        if e.get("all_day"):
            continue
        try:
            end = datetime.fromisoformat(e.get("end") or e.get("start"))
        except ValueError:
            continue
        if end.tzinfo is None:
            end = end.replace(tzinfo=now.tzinfo)
        if end > now:
            left.append(e)
    return sorted(left, key=lambda e: e.get("start") or "")


# what one press on an item does or opens, by the mailroom's word for it (app/mail/digest.py)
_PRESS = {"letter": "Read it", "campaign": "Open it", "allow": "Open Mail", "date_in": "Put it in", "seen": "Done", "": "Open Mail"}
FIRST = 4  # up to this rank an item can be the one thing of the day


def needs(sections: dict, now: datetime) -> list[dict]:
    """Everything that needs you, the most important first: a meeting that starts soon, what waits in your mail, an approval, a task that is overdue, a streak that ends tonight."""
    out: list[dict] = []

    def add(rank: float, kind: str, title: str, text: str, told: str, href: str, action: str, **more) -> None:
        out.append({"rank": rank, "kind": kind, "title": title, "text": text, "said": told, "href": href, "action": action, "id": "", "do": "", "thread": "", "letter": "", "link": "", **more})

    if soon := meeting_soon(sections, now):
        add(0, "meeting", soon["title"], soon["why"], f"{soon['title']}: {soon['why'][:1].lower()}{soon['why'][1:]}", soon["href"], soon["action"])
    mail = sections.get("mail") or {}
    for x in (mail.get("needs") or []) if mail.get("available") else []:
        if x["kind"] == "date" and out and out[0]["kind"] == "meeting" and x["title"].split(",")[0] in out[0]["title"]:
            continue  # it is the meeting that starts soon
        opens = x.get("letter") or (x["id"] if x["do"] in ("letter", "campaign") else "")
        where = f"#/mail/{opens}" if opens else "#/mail"
        add(x["rank"], x["kind"], x["title"], x["text"], x["said"], where, _PRESS.get(x["do"], "Open Mail"), id=x["id"], do=x["do"] if x["do"] in ("date_in", "seen") else "", thread=x["thread"], letter=x.get("letter", ""), link=x.get("link", ""))
    if waiting := (sections.get("heads_up") or {}).get("approvals"):
        add(1, "approval", f"{_plural(waiting, 'approval')} waiting for you", "Something is held until you say yes or no.", f"{_plural(waiting, 'approval')} {'waits' if waiting == 1 else 'wait'} for your yes or no.", "#/approvals", "Look")
    tasks = sections.get("tasks") or {}
    late = [t for t in tasks.get("top") or [] if t.get("overdue")] if tasks.get("available") else []
    for t in late[:2]:
        add(4, "task", f"Finish: {t['title']}", f"It was due {t.get('due', 'earlier')}.", f"Overdue: {t['title']}.", "#/tasks", "Open tasks")
    dsa = sections.get("dsa") or {}
    streak = (dsa.get("streak") or {}) if dsa.get("available") and dsa.get("started") else {}
    if streak.get("at_risk") and not streak.get("done_today"):
        problem = dsa.get("today") or {}
        add(4, "streak", f"Keep your {streak['current']}-day streak", f"Solve {problem.get('title') or 'one problem'} before midnight.", f"Your {streak['current']}-day DSA streak ends tonight.",
            f"#/practice/{problem['id']}" if problem.get("id") else "#/practice", "Solve it")
    return sorted(out, key=lambda x: x["rank"])


def one_thing(sections: dict, now: datetime) -> dict:
    """The single most useful next step: the first of what needs you, else today's problem, the weekly plan, a re-solve; otherwise the day is open. Each carries where to go to do it."""
    first = next(iter(needs(sections, now)), None)
    if first and first["rank"] <= FIRST:
        return {"kind": first["kind"], "title": first["title"], "why": first["text"], "href": first["href"], "action": first["action"] if not first["do"] else "Open it"}
    dsa = sections.get("dsa") or {}
    if dsa.get("available") and dsa.get("started"):
        streak = dsa.get("streak") or {}
        problem = dsa.get("today")
        if not streak.get("done_today") and problem and problem.get("status") != "solved":
            return {"kind": "dsa", "title": f"Solve {problem['title']}", "why": f"{problem.get('level', '')} · {problem.get('concept', '')}".strip(" ·"),
                    "href": f"#/practice/{problem['id']}", "action": "Start"}
        left = [i for i in dsa.get("plan") or [] if not i.get("done")]
        if left:
            first = left[0]
            return {"kind": "plan", "title": first["title"], "why": f"{first.get('why') or 'From your weekly plan'} · {_plural(len(left), 'plan item')} left today.",
                    "href": f"#/practice/{first['id']}" if first.get("id") else "#/practice", "action": "Start"}
        if dsa.get("resolves_due"):
            return {"kind": "resolve", "title": f"Re-solve {dsa['resolves'][0]['title']} from memory",
                    "why": f"{_plural(dsa['resolves_due'], 're-solve')} due today.", "href": f"#/practice/{dsa['resolves'][0]['id']}", "action": "Re-solve"}
    return {"kind": "open", "title": "Your day is open", "why": "Nothing urgent. A good time to build something or learn something new.",
            "href": "#/learn", "action": "Learn something"}


def meeting_soon(sections: dict, now: datetime) -> dict | None:
    soon = upcoming(_events(sections), now)
    if soon:
        first = soon[0]
        try:
            starts = datetime.fromisoformat(first["start"])
            starts = starts if starts.tzinfo else starts.replace(tzinfo=now.tzinfo)
            minutes = int((starts - now).total_seconds() // 60)
        except (KeyError, ValueError):
            minutes = 10_000
        if minutes <= SOON_MIN:
            when = "now" if minutes <= 0 else f"in {minutes} min"
            return {"kind": "meeting", "title": f"Get ready for {first['title']}", "why": f"It starts {when}, at {_say_clock(_clock(first['start']))}.",
                    "href": "#/meetings", "action": "Open Meetings"}
    return None


def headline(sections: dict, now: datetime) -> list[str]:
    """A few short lines, each a fact from a source."""
    out = []
    if (plan := sections.get("plan") or {}).get("line"):  # what you planned the evening before (app/cloud/dayplan.py)
        out.append(plan["line"])
    cal = sections.get("schedule") or {}
    if cal.get("available"):
        left = upcoming(_events(sections), now)
        all_day = [e for e in _events(sections) if e.get("all_day")]
        if left:
            first = left[0]
            out.append(f"{_plural(len(left), 'event')} left today, first {first['title']} at {_say_clock(_clock(first['start']))}.")
        elif all_day:
            out.append("No meetings today.")
        else:
            out.append("Your calendar is clear.")
        if all_day:
            out.append(f"All day: {and_([clip(e['title'], 60) for e in all_day[:3]])}.")
    due = [r for r in (sections.get("reminders") or {}).get("items") or [] if str(r.get("at") or "")[:10] == now.strftime("%Y-%m-%d") and str(r["at"])[11:16] >= now.strftime("%H:%M")]
    if due:
        out.append(f"{_plural(len(due), 'reminder')} today, {'the first: ' if len(due) > 1 else ''}{clip(due[0]['text'], 80).rstrip('.')} at {_say_clock(str(due[0]['at'])[11:16])}.")
    mail, room = sections.get("inbox") or {}, sections.get("mail") or {}
    if room.get("available") and room.get("matters"):  # read and weighed by the mailroom, which knows more than Gmail's own mark
        also = room["matters"]
        out.append(("Important mail: " if len(also) == 1 else f"{len(also)} important emails: ") + " ".join(f"{m['sender']}: {clip(m['summary'], 90).rstrip('.')}." for m in also[:2]))
    elif mail.get("available"):
        msgs = [m for m in mail.get("messages") or [] if m.get("unread", True)]
        important = [m for m in msgs if m.get("important", True)]
        total, count = mail.get("unread", len(msgs)), mail.get("important", len(important))
        name = lambda m: m.get("from") or sender_name(m.get("sender", ""))  # noqa: E731
        if important:
            names = list(dict.fromkeys(name(m) for m in important))
            who = names[0] if len(names) == 1 else f"{names[0]} and {_plural(len(names) - 1, 'other')}"
            out.append(f"{_plural(count, 'important email')} from {who}" + (f", and {total - count} more unread." if total > count else "."))
        elif msgs:
            out.append(f"{_plural(total, 'unread email')}, the latest from {name(msgs[0])}.")
        else:
            out.append("No unread email.")
    dsa = sections.get("dsa") or {}
    if dsa.get("available") and dsa.get("started"):
        streak = dsa.get("streak") or {}
        bits = []
        if streak.get("done_today"):
            bits.append("today's goal is done")
        elif streak.get("current"):
            bits.append(f"day {streak['current'] + 1} of your streak is waiting" if not streak.get("at_risk") else f"your {streak['current']}-day streak needs a solve")
        if dsa.get("resolves_due"):
            bits.append(_plural(dsa["resolves_due"], "re-solve") + " due")
        if bits:
            out.append("DSA: " + ", ".join(bits) + ".")
    tasks = sections.get("tasks") or {}
    if tasks.get("available"):
        counts = tasks.get("counts") or {}
        if counts.get("overdue"):
            out.append(f"{_plural(counts['overdue'], 'task')} overdue.")
        elif counts.get("due_today"):
            out.append(f"{_plural(counts['due_today'], 'task')} due today.")
    return out[:6] + ([x for x in (room.get("did"), room.get("next")) if x] if room.get("available") else [])  # your outreach: what went out, what came back, what goes out today


def spoken(name: str, now: datetime, lines: list[str], thing: dict, missing: list[str], wants: list[dict]) -> str:
    """The brief out loud: greeting, what needs you, the facts, the one thing. Short enough to hear in about 20 to 30 seconds."""
    greet = f"Good {part_of_day(now.hour) if part_of_day(now.hour) != 'night' else 'evening'}{', ' + name if name else ''}."
    parts = [greet, host.when(now, "It's %A, %-d %B."), *([said(wants)] if wants else []), *lines]
    if any(x["title"] == thing["title"] for x in wants[:3]):
        pass  # said first already
    elif thing.get("kind") != "open":
        parts.append(f"Your one thing: {thing['title']}.")
    else:
        parts.append("Nothing urgent today.")
    if missing:
        parts.append(f"I couldn't check {' or '.join(missing)}.")
    return " ".join(parts)


def compose(sections: dict, now: datetime, name: str = "") -> dict:
    lines, wants = headline(sections, now), needs(sections, now)
    thing = one_thing(sections, now)
    labels = {"schedule": "your calendar", "inbox": "your email", "dsa": "the DSA coach", "tasks": "your tasks"}
    missing = [labels[k] for k in labels if k in sections and not sections[k].get("available")]
    return {"made": now.isoformat(timespec="seconds"), "day": now.strftime("%Y-%m-%d"), "date": host.when(now, "%A, %-d %B"),
            "part": part_of_day(now.hour), "name": name, "lines": lines, "one_thing": thing, "needs": wants, "spoken": spoken(name, now, lines, thing, missing, wants),
            "sections": sections}


# ---- kept on disk: settings, the last brief, whether today's was delivered -------------------------------------------

class DailyBrief:
    def __init__(self, data_dir: Path, sources: Callable[[], dict[str, Callable[[], dict]]], clock: Callable[[], float] = time.time):
        self.path = Path(data_dir) / "daily_brief.json"
        self._sources, self._clock = sources, clock
        self._last: dict | None = None
        self._last_at = 0.0
        self._fresh_for = FRESH_FOR

    def _state(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(self.path)

    def settings(self) -> dict:
        saved = self._state().get("settings") or {}
        out = dict(DEFAULTS)
        if isinstance(saved.get("on"), bool):
            out["on"] = saved["on"]
        if isinstance(saved.get("speak"), bool):
            out["speak"] = saved["speak"]
        if isinstance(saved.get("on_open"), bool):
            out["on_open"] = saved["on_open"]
        if isinstance(saved.get("time"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", saved["time"]):
            out["time"] = saved["time"]
        if isinstance(saved.get("name"), str):
            out["name"] = saved["name"][:40]
        return out

    def set_settings(self, change: dict) -> dict:
        state = self._state()
        current = self.settings()
        if "on" in change:
            current["on"] = bool(change["on"])
        if "speak" in change:
            current["speak"] = bool(change["speak"])
        if "on_open" in change:
            current["on_open"] = bool(change["on_open"])
        if "time" in change:
            t = str(change["time"])
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise ValueError("the time looks like 08:00")
            current["time"] = t
        if "name" in change:
            current["name"] = re.sub(r"[^\w .'-]", "", str(change["name"] or ""), flags=re.UNICODE).strip()[:40]
        state["settings"] = current
        self._save(state)
        return current

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._clock()).astimezone()

    def brief(self, fresh: bool = False) -> dict:
        if (not fresh and self._last is not None and self._clock() - self._last_at < self._fresh_for and self._last["day"] == self.now().strftime("%Y-%m-%d")
                and self._last["name"] == self.settings()["name"]):
            return {**self._with_meta(self._looked_again(self._last)), "cached": True}
        started = time.monotonic()
        sections = gather(self._sources())
        made = compose(sections, self.now(), self.settings()["name"])
        made["took"] = round(time.monotonic() - started, 2)
        made["cached"] = False
        self._last, self._last_at = made, self._clock()
        self._fresh_for = RETRY_AFTER if any(not s.get("available") for s in sections.values()) else FRESH_FOR
        return self._with_meta(made)

    def _looked_again(self, made: dict) -> dict:
        """The brief of some minutes ago, without what you have done since: what XENIO itself knows is read again (quick, it is all on this Mac), your calendar and Gmail stay as they were."""
        sections = {**made["sections"], **gather({k: v for k, v in self._sources().items() if k in HERE}, 4.0)}
        return {**compose(sections, self.now(), made["name"]), "made": made["made"], "took": made["took"]}

    def attention(self) -> str:
        """"What needs my attention?": the list and nothing else."""
        made = self.brief()
        if made["needs"]:
            return said(made["needs"], 5)
        thing = made["one_thing"]
        return "Nothing needs you right now." + (f" A good next step: {thing['title'][0].lower()}{thing['title'][1:]}." if thing["kind"] != "open" else "")

    def _with_meta(self, made: dict) -> dict:
        state = self._state()
        return {**made, "settings": self.settings(), "seen": state.get("seen") == made["day"]}

    def mark_seen(self) -> None:
        state = self._state()
        state["seen"] = self.now().strftime("%Y-%m-%d")
        self._save(state)

    def due(self) -> bool:
        """Time for today's brief to be delivered: switched on, past the chosen time, before the cut-off, not done today."""
        s = self.settings()
        if not s["on"]:
            return False
        now = self.now()
        h, m = (int(x) for x in s["time"].split(":"))
        if (now.hour, now.minute) < (h, m) or now.hour >= max(LATEST_HOUR, h + 1):
            return False
        return self._state().get("delivered") != now.strftime("%Y-%m-%d")

    def due_on_open(self) -> bool:
        """XENIO was opened: the first time today after 6 AM, and the brief has not been delivered yet today."""
        s = self.settings()
        if not (s["on"] and s["on_open"]):
            return False
        now = self.now()
        return now.hour >= DAY_STARTS and self._state().get("delivered") != now.strftime("%Y-%m-%d")

    def due_on_phone(self) -> bool:
        """The same for your phone, which hears it at the chosen time also when you had opened XENIO on the Mac before that."""
        s, now, state = self.settings(), self.now(), self._state()
        h, m = (int(x) for x in s["time"].split(":"))
        return s["on"] and (h, m) <= (now.hour, now.minute) and now.hour < max(LATEST_HOUR, h + 1) and state.get("phoned") != now.strftime("%Y-%m-%d")

    def mark_phoned(self) -> None:
        state = self._state()
        state["phoned"] = self.now().strftime("%Y-%m-%d")
        self._save(state)

    def phoned(self) -> str:
        return self._state().get("phoned") or ""

    def mark_delivered(self) -> None:
        state = self._state()
        state["delivered"] = self.now().strftime("%Y-%m-%d")
        self._save(state)


# ---- the sources, from XENIO's own integrations -------------------------------------------------------------------------

def dsa_section(coach) -> dict:
    s = coach.settings()
    if not s.get("started"):
        return {"started": False}
    problem = coach.today(create=False)
    res = coach.resolves()
    try:
        plan = coach.plan()["today_items"]
    except Exception:  # noqa: BLE001 - the plan is a bonus; the rest of the DSA section still counts
        plan = []
    xp = coach.xp()
    return {"started": True, "streak": coach.streak(),
            "today": {k: problem.get(k) for k in ("id", "title", "level", "concept", "status")} if problem else None,
            "plan": [{"title": i.get("title", ""), "done": bool(i.get("done")), "type": i.get("type", ""), "why": i.get("why", ""), "id": i.get("id")} for i in plan][:5],
            "resolves_due": len(res["due"]), "resolves": [{"id": r["id"], "title": r["title"], "level": r["level"]} for r in res["due"][:3]],
            "rating": coach.rating(), "level": {"level": xp.get("level"), "title": xp.get("title")}}


def schedule_section(calendar, now: datetime) -> dict:
    data = calendar.events("today", 20, now=now)
    events = [{k: e.get(k) for k in ("id", "title", "start", "end", "all_day", "location", "link") if e.get(k) not in (None, "")} for e in data.get("events") or []]
    return {"events": events}


def inbox_section(email) -> dict:
    """Unread mail, the important first; with everything read, the last few that came in, marked as read: never an empty box while there is mail."""
    data = email.recent()
    every = data.get("messages") or []
    unread = [m for m in every if m.get("unread")]
    return {"account": data.get("account", ""), "unread": len(unread), "important": sum(bool(m.get("important")) for m in unread),
            "messages": [{"id": m.get("id"), "from": sender_name(m.get("sender", "")), "subject": m.get("subject", ""),
                          "snippet": clip(m.get("snippet", ""), 140), "date": m.get("date", ""), "unread": bool(m.get("unread")),
                          "important": bool(m.get("important"))} for m in (unread[:6] or every[:3])]}


def tasks_section(tasks) -> dict:
    open_tasks = tasks.list("open", limit=50)
    rank = {"high": 0, "normal": 1, "low": 2}
    top = sorted((t.to_dict() for t in open_tasks), key=lambda t: (not t.get("overdue"), t.get("due") or "9999", rank.get(t.get("priority", "normal"), 1)))
    return {"counts": tasks.counts(), "top": [{k: t.get(k) for k in ("id", "title", "due", "priority", "overdue", "project") if t.get(k) not in (None, "")} for t in top[:5]]}


def reminders_section(reminders, now: datetime) -> dict:
    today = now.strftime("%Y-%m-%d")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    items = [r for r in reminders.list() if r.get("enabled", True) and str(r.get("next_run") or "")[:10] in (today, tomorrow)]
    items.sort(key=lambda r: str(r.get("next_run")))
    return {"items": [{"text": r["text"], "at": r["next_run"]} for r in items[:6]]}


# ---- asked for in words: "play today's brief", "brief me", "what's my briefing" ----------------------------------------

_BRIEF_WORD = re.compile(r"\b(brief|briefing|breif|breifing|brif|brifing|briefin|debrief me|morning brief)\b", re.IGNORECASE)
_NOT_THE_BRIEF = re.compile(
    r"\b(meeting|call|interview|be brief|keep it brief|in brief|brief(ly)? (summary|answer|reply|explanation|description|overview|history|note) of"
    r"|a brief (summary|answer|reply|explanation|description|overview|history|note|look|intro)|legal brief|design brief|creative brief|project brief"
    r"|spotify|youtube|song|songs|music|soundtrack|album|playlist|movie|film|track|podcast)\b",  # named media: music, not the brief
    re.IGNORECASE)


_WHAT_MATTERS = re.compile(
    r"\b(?:what|which things?|anything|something|everything|things?|stuff)\b(?: all| else| that| which| here| today| now| really| currently| still){0,3} (?:needs?|requires?|wants?|deserves?) (?:my|me|attention)\b|"
    r"\bwhat (?:do you|does xenio) need from me\b|\bdo you need (?:anything|something|me)\b|"
    r"\b(?:what|anything|something|what all)(?:'s| is| are)?(?: still)? (?:pending|waiting|left)(?: today)? for me\b|"
    r"^\W*(?:hey xenio,? |xenio,? |so |and |bro,? |tell me |give me |show me ){0,3}(?:is there |do i have )?(?:anything|something|what(?:'s| is| all is))(?: really| so| that is| that's)? (?:important|urgent)(?: (?:today|now|right now|for me|for today|this morning|bro))*\W*$|"
    r"\bwhat (?:do|should|must) i (?:need to |have to )?(?:do|focus on|take care of|get done) (?:today|this morning)\b", re.IGNORECASE)


def asks_what_matters(text: str) -> bool:
    """"What needs my attention?", "anything important?", "what should I do first?": about the whole day, not one letter or one task."""
    t = " ".join((text or "").split())
    return 0 < len(t) <= 120 and bool(_WHAT_MATTERS.search(t))


def parse_brief_command(text: str) -> dict | None:
    """The daily brief, asked for in any words that name it: "play today's brief", "brief me", "read my briefing",
    "today's breif". Not a meeting's briefing (that one is in Meetings) and not "brief" as an adjective ("a brief
    summary of X", "be brief"). ``fresh``: asked to make it again."""
    t = " ".join((text or "").split())
    if not t or len(t) > 120 or not _BRIEF_WORD.search(t) or _NOT_THE_BRIEF.search(t):
        return None
    return {"fresh": bool(re.search(r"\b(refresh|again|new|update|latest|redo|remake)\b", t, re.IGNORECASE))}
