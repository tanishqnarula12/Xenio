"""What matters in your mail right now: what needs you, the most important first, what went out, what came back and what is coming. Plain code over what the mailroom knows already, so it costs nothing and never
says what did not happen. The morning brief, the pages and "what needs my attention?" all use this one list: they cannot tell you different things."""

from __future__ import annotations

from datetime import date, datetime

from app.integrations.base import clip
from app.mail import say
from app.mail.store import CAMPAIGN

SOON = 3  # up to this rank it should not wait until tomorrow
NOTED = 5  # up to this rank it is said every evening; the rest once, then it only stands on your pages
LISTED = 12
TOLD = 3  # so many are said out loud
TODO_FOR = 14 * 86400
URGENT_FOR = 36 * 3600
DUE_WITHIN = 3  # days
_NUMBER = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten")


def digest(room, campaigns: list[dict]) -> dict:
    """``campaigns``: Outreach.state(). In "needs" the ``do`` of an item is what one press does about it; "letter" and "campaign" open it."""
    if not room.store.settings()["on"]:
        return {"needs": [], "n": 0, "say": "", "did": "", "next": "", "matters": [], "coming": [], "today": counted(room, 0), "yesterday": counted(room, 1), "works": "", "week": ""}
    found, now, next_ = needs(room, campaigns), room.now(), _next(**room.outreach.going()) or room.outreach.rests()
    recap, also = room.outreach.recap(room.outreach.midnight(1 if now.hour < 12 else 0)), matters(room, {x["mail"] for x in found})
    did = f"{'Since yesterday' if now.hour < 12 else 'Today'}: {recap}" if recap else ""
    important = "Also important: " + " ".join(f"{m['sender']}: {say.full(clip(m['summary'], 120))}" for m in also[:2]) if also else ""
    return {"needs": found[:LISTED], "n": len(found), "did": did, "next": next_, "matters": also, "coming": room.diary.coming(), "today": counted(room, 0), "yesterday": counted(room, 1), "works": room.outreach.learned()["say"], "week": room.outreach.week(),
            "say": " ".join(x for x in (said(found) or "Nothing in your mail needs you.", important, did, next_) if x)}


def said(found: list[dict], told: int = TOLD) -> str:
    """The first few out loud: "Two things need you. Acme is interested, and my answer waits for your yes. …" """
    if not found:
        return ""
    n, more = len(found), len(found) - told
    count = _NUMBER[n] if n < len(_NUMBER) else str(n)
    return " ".join([f"{count} thing{'s need' if n > 1 else ' needs'} you.", *(x["said"] for x in found[:told]), *([f"And {more} more."] if more > 0 else [])])


def _next(first: int, follow: int) -> str:
    n = first + follow
    if not n:
        return ""
    kinds = f": {first} first {'one' if first == 1 else 'ones'} and {follow} follow-up{'s' if follow > 1 else ''}" if first and follow else ""
    return f"{n} {'follow-up' if not first else 'letter'}{'s go' if n > 1 else ' goes'} out today{kinds}."


def counted(room, days_ago: int) -> dict:
    """One day in numbers: what was sent (first letters, follow-ups, answers XENIO gave by itself and with your yes), who answered, and what came in."""
    since, until = room.outreach.midnight(days_ago), room.outreach.midnight(days_ago - 1)
    sent = room.store._all("SELECT kind, origin FROM letters WHERE state='sent' AND kind!='try' AND sent>=? AND sent<?", since, until)
    back = room.store._all("SELECT stance FROM prospects WHERE state='answered' AND answered>=? AND answered<?", since, until)
    mail = room.store._all("SELECT importance FROM mail WHERE did NOT IN ('before','bounced') AND at>=? AND at<?", since, until)
    first, follow, alone = sum(x["kind"] == "cold" for x in sent), sum(x["kind"] == "follow" for x in sent), sum(x["origin"] in ("auto", "alone") for x in sent)
    return {"sent": len(sent), "first": first, "follow": follow, "alone": alone, "yours": len(sent) - first - follow - alone, "answered": len(back),
            "interested": sum(x["stance"] in ("yes", "question") for x in back), "read": len(mail), "important": sum(x["importance"] in ("urgent", "important") for x in mail)}


def matters(room, listed: set[str]) -> list[dict]:
    """Other important mail since yesterday, the most urgent first, then the ordinary ones that are good to hear: nothing to do about it. ``listed``: what is on the list above already."""
    rows = room.store._all("SELECT id, thread, sender, summary, importance, deadline, at FROM mail WHERE (importance IN ('urgent','important') OR good=1) AND seen=0 AND prospect='' AND did NOT IN ('before','ignored','yourself','answered') AND at>=? "
                           "ORDER BY CASE importance WHEN 'urgent' THEN 0 WHEN 'important' THEN 1 ELSE 2 END, at DESC LIMIT 20", room.outreach.midnight(1))
    return [m for m in rows if m["id"] not in listed][:6]


def needs(room, campaigns: list[dict]) -> list[dict]:
    """What waits for you, the most important first."""
    store, now, today, out = room.store, room.clock(), room.now().date(), []

    def add(rank: int, kind: str, title: str, text: str, told: str, **more) -> None:
        out.append({"rank": rank, "kind": kind, "title": clip(title, 140), "text": say.full(_big(clip(text, 300))), "said": say.full(_big(told)), "id": "", "do": "", "letter": "", "mail": "", "thread": "", "link": "", "at": 0.0, **more})

    letters = sorted(store.letters(("waiting", "failed", "unsure"), 200), key=lambda x: x["made"])
    live = [c for c in campaigns if c["state"] in ("draft", "running")]
    if room.signed_out():
        add(0, "google", "Google wants you to sign in again", "Until then I cannot read or answer your mail. It is one page, on your Mac", "Google wants you to sign in again: until then I cannot read your mail", do="allow")
    elif room.gmail is not None and not room.gmail.can_send() and (letters or live):
        add(1, "allow", "Let XENIO send email", "Nothing can go out before that. It is one Google page, on your Mac", "I may not send email yet: allow it on your Mac, under Mail", do="allow")
    for c in campaigns:
        n, name, here = c["numbers"], f"“{c['name']}”", {"id": c["id"], "do": "campaign"}
        if c["state"] in ("draft", "running") and c["sheet"] and (wrong := c["sheet"]["problem"]):
            title = f"{name} is full" if wrong.startswith("this campaign is full") else f"I cannot read the sheet of {name}"
            add(4, "sheet", title, wrong, f"{title}: {wrong}", **{**here, **({"do": "allow"} if c["sheet"]["locked"] else {})})
        if c["state"] == "paused" and c["why"]:
            add(1, "paused", f"{name} is paused", c["why"], f"I paused {name}: {c['why'].split('. ')[0]}", **here)
        elif c["state"] == "draft" and n["to_go"] and not n["looking"] and n["ready"] >= min(3, n["to_go"]):
            add(5, "start", f"{name} is ready to start", c["outlook"], f"{name} waits for you to press Start", **here)
            continue
        if c["state"] in ("draft", "running") and n["needs"] and not n["looking"]:
            why, firms = room.outreach.missing(c["id"]), "company" if n["needs"] == 1 else "companies"
            one = f"{n['needs']} {firms} {why.split(' ', 1)[1]}" if "," not in why else ""  # "2 companies without an address I could find"
            add(7, "missing", one or f"{n['needs']} {firms} need you", f"In {name}" if one else f"In {name}: {why}", f"{name} has " + (one or f"{n['needs']} {firms} that need you: {why}"), **here)
    asked: dict[str, list[dict]] = {}
    todo = store._all("SELECT * FROM mail WHERE todo!='' AND seen=0 AND did NOT IN ('before','ignored','auto') AND (at>? OR due>=?) ORDER BY at", now - TODO_FOR, today.isoformat())
    held, done = {x["mail"]: x for x in letters if x["mail"]}, {m["id"] for m in todo}
    for m in todo:
        days, p = _days(m["due"], today), store.one("prospects", m["prospect"] or "")
        if days is not None and days < 0 and now - m["at"] > 2 * 86400:
            continue  # it was due, and you know
        who, what, by = p["company"] if p else m["sender"], m["todo"].strip().rstrip("."), "" if days is None else f", due {_in(days, m['due'])}"
        add(2 if days is not None and days <= 1 else 3, "todo", what, f"For {who}{by}" + (". My answer is ready for when you have done that" if m["id"] in held else ""), f"for {who}: {say.small(what)}{by}",
            id=m["id"], do="seen", mail=m["id"], letter=held.get(m["id"], {}).get("id", ""), thread=m["thread"], at=m["at"])
    for x in letters:
        p, m = store.one("prospects", x["prospect"] or ""), store.one("mail", x["mail"] or "")
        who, here = p["company"] if p else m["sender"] if m else x["to_address"], {"id": x["id"], "do": "letter", "mail": x["mail"], "thread": x["thread"], "at": m["at"] if m else x["made"]}
        if x["state"] != "waiting":
            if x["kind"] not in CAMPAIGN:
                add(3, "failed", f"The letter to {who} {'did not go' if x['state'] == 'failed' else 'may not have gone'}", x["error"], f"my letter to {who} {'did not go' if x['state'] == 'failed' else 'may not have gone'}", **here)
        elif x["kind"] in CAMPAIGN:
            asked.setdefault((p or {}).get("campaign", ""), []).append(x)
        elif m and m["id"] in done:
            continue  # what you do first is on the list, and the answer with it
        elif p and m:
            is_ = say.STANCE.get(p["stance"] or "other", say.STANCE["other"])
            add({"yes": 2, "question": 3}.get(p["stance"], 4), "letter", f"{who} {is_}", f"{say.full(m['summary'])} My answer waits for your yes: {x['why']}", f"{who} {is_}, and my answer waits for your yes", **here)
        elif m:
            busy = "not free" in x["why"]  # (diary.py) the one reason that you should know before you open it
            add({"urgent": 2, "important": 3}.get(m["importance"], 5), "letter", who, f"{say.full(m['summary'])} An answer is ready for your yes" + (f", but {x['why']}" if busy else ""), f"an answer to {who} waits for your yes" + (f", but {x['why']}" if busy else ""), **here)
        elif x["kind"] == "reply":  # after an interview
            add(3, "letter", f"Thank {who}", f"It is written {x['why']}. Add what you talked about, then send it", f"a thank-you to {who} is ready: add what you talked about", **here)
        elif x["kind"] == "nudge":
            add(5, "letter", f"No answer from {who}", "A friendly reminder is ready for your yes", f"a reminder to {who} waits for your yes", **here)
        else:
            add(4, "letter", f"Your letter to {who}", f"“{x['subject']}” is written and waits for your yes", f"your letter to {who} waits for your yes", **here)
    for campaign, waiting in asked.items():
        c = next((c for c in campaigns if c["id"] == campaign), {"name": "your campaign"})
        n, many = len(waiting), "letters wait" if len(waiting) > 1 else "letter waits"
        add(5, "asked", f"{n} {many} for your yes", f"For “{c['name']}”. The first is to {waiting[0]['about']}", f"{n} {many} for your yes, for “{c['name']}”", id=waiting[0]["id"], do="letter")
    for d in room.diary.coming(45):
        title, here = f"{d['title']}, {d['when']}", {"id": d["id"], "thread": d["thread"], "at": d["start"], "link": d["link"]}
        done.add(d["thread"])
        if d["state"] == "ask":
            add(4, "ask", title, d["why"] or "Shall I put it in your calendar?", f"shall I put this in your calendar: {d['title']}, {d['when']}", **here, do="date_in")
        elif d["why"]:
            add(1, "clash", title, d["why"], f"{title}: {d['why']}", **here)
        elif (room.at(d["start"]).date() - today).days <= 1:
            add(2, "date", title, d["about"] if d["what"] != "Due" and d["about"] else d["place"] or "It is in your calendar", f"{title}", **here)
    for m in store._all("SELECT * FROM mail WHERE importance IN ('urgent','important') AND seen=0 AND todo='' AND did='kept' AND (due!='' OR importance='urgent') ORDER BY at"):
        days = _days(m["due"], today)
        if m["thread"] in done or m["prospect"]:
            continue
        if days is not None and 0 <= days <= DUE_WITHIN:
            add(3 if days <= 1 else 5, "due", f"Due {_in(days, m['due'])}: {m['sender']}", m["summary"], f"due {_in(days, m['due'])}, from {m['sender']}: {m['summary']}", id=m["id"], do="seen", mail=m["id"], thread=m["thread"], at=m["at"])
        elif m["importance"] == "urgent" and m["at"] > now - URGENT_FOR:
            add(3, "mail", m["sender"], m["summary"], f"{m['sender']} wrote something urgent: {m['summary']}", id=m["id"], do="seen", mail=m["id"], thread=m["thread"], at=m["at"])
    return sorted(out, key=lambda x: (x["rank"], x["at"]))


def _big(text: str) -> str:
    return text[:1].upper() + text[1:]


def _days(due: str, today: date) -> int | None:
    try:
        return (datetime.fromisoformat(due).date() - today).days
    except (TypeError, ValueError):
        return None


def _in(days: int, due: str) -> str:
    at = datetime.fromisoformat(due)
    return "today" if days == 0 else "tomorrow" if days == 1 else "yesterday" if days == -1 else f"on {at:%A}" if 0 < days < 7 else f"on {at.day} {at:%B}"

