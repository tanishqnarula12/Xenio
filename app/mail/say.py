"""What you ask about your outreach, answered at once from what XENIO knows and without a model: "who replied?", "what did Postman say?",
"how many mails did you send today?", "when is my interview?". The chat's tool says the same sentences.

``people``: Outreach.people(). ``campaigns``: Outreach.state(). ``waiting``: ids of the people whose answer is ready for your yes."""

from __future__ import annotations

import re
from datetime import datetime
from typing import NamedTuple

from app import host

STANCE = {"yes": "is interested", "no": "said no", "later": "said to write again later", "question": "has a question", "other": "answered"}
_ORDER = ("yes", "question", "later", "other", "no")
_ABOUT = re.compile(r"\b(outreach|cold[ -]?(e-?)?mails?|cold letters?|(mail|email|my) campaigns?|(hr|company|companies) mails?)\b", re.IGNORECASE)
_ASKS = re.compile(r"\b(how|who|what|when|which|any|did|has|have|status|update|updates|news|going|progress|report|tell me|next)\b", re.IGNORECASE)
_DOES = re.compile(r"^\W*(please |can you |could you |hey xenio,? )*(start|create|make|set up|pause|stop|write|send|new|add|change|draft|delete|open|plan|build|resume|continue|run)\b", re.IGNORECASE)
_BACK = re.compile(r"\b(who|anyone|anybody|someone|somebody|which compan(y|ies)|any compan(y|ies)|any (hr|recruiters?)|companies|hrs?)\b.{0,24}\b(repl(y|ied|ies)|answer(ed|s)?|respond(ed)?|wr(ote|itten) back|got back)\b|"
                   r"\bany (new )?(repl(y|ies)|answers?|responses?)\b", re.IGNORECASE)
_ELSEWHERE = re.compile(r"\b(whatsapp|instagram|insta|telegram|discord|slack|linkedin|twitter|comment|comments|story|sms|text message|chat|call|calls|github|issue|quiz|question \d|youtube|post)\b", re.IGNORECASE)
_ONE = re.compile(r"\b((?:when |what )?(?:did|have|has) (?:you|we|i|xenio) (?:write|written|mail|mailed|email|emailed|say|said|send|sent)(?: to)?|what did|did|has|have|what does|what has|"
                  r"any (?:news|word|reply|answer|response|update) from|what about|heard (?:back )?from|status of)\s+(.{2,60}?)"
                  r"(?:\s+(?:say|said|repl\w*|answer\w*|respond\w*|write|wrote|written|get back|got back|want|wants|ask|asked|already|yet|back)\b.*)?[?.! ]*$", re.IGNORECASE)
_YOU = r"(?:did|have|has) (?:you|we|i|xenio)"
_SENT = re.compile(r"\bhow (?:many|much)\b.{0,40}\b(?:e-?mails?|mails?|letters?|follow[- ]?ups?)\b.{0,40}\b(?:sent|send|gone|went|go|goes|written|write|wrote)\b|"
                   rf"\bhow many\b.{{0,20}}\b(?:compan(?:y|ies)|hrs?|recruiters?|people)\b.{{0,12}}\b{_YOU}\b.{{0,12}}\b(?:written|write|wrote|mail(?:ed)?|e-?mail(?:ed)?|contact(?:ed)?|reach(?:ed)?|sent|send)\b|"
                   rf"^\W*(?:so |and |hey xenio,? |xenio,? )*(?:how (?:many|much)|what)\b.{{0,12}}\b{_YOU} (?:sent|send|mailed|emailed)\b", re.IGNORECASE)
_TALK = re.compile(r"\b(?:when|what time|which day|what day)\b.{0,12}\b(?:is|are|s)\b.{0,12}\b(?:my|the|our|next)\b.{0,20}\binterviews?\b|\b(?:do|did) (?:i|we) (?:have|get)\b.{0,24}\binterviews?\b|"
                   r"\b(?:have i got|is there|are there)\b.{0,20}\binterviews?\b|\b(?:any|my|next|upcoming)\b.{0,12}\binterviews?\b", re.IGNORECASE)
_NO_TALK = re.compile(r"\b(mock|practi[cs]e|dsa|coding|prepar\w*|prep|questions?|tips|answers?|start|speed|drill|simulat\w*|replay|report|result|score)\b", re.IGNORECASE)
_NEEDS = re.compile(r"\b(?:outreach|campaigns?|cold|mails?|e-?mails?|inbox)\b.{0,30}\b(?:needs? (?:me|my|from me)|waiting for me|wait for me|important|urgent)\b|"
                    r"\b(?:important|urgent|needs? (?:me|my \w+)|waiting for me)\b.{0,30}\b(?:outreach|campaigns?|mails?|e-?mails?|inbox)\b", re.IGNORECASE)
_WORKS = re.compile(r"\bwhat (?:works|is working|worked)\b|\bwh(?:ich|at) (?:kind of |sort of |type of )?(?:cold )?(?:e-?mails?|mails?|letters?|subjects?|roles?|openings?)\b.{0,30}\b(?:work|works|worked|repl\w+|answer\w*|respon\w+|best|better)\b|"
                    r"\bwh(?:o|ich (?:companies|people|hrs?))\b.{0,12}\b(?:answers?|repl(?:y|ies)|responds?) (?:the )?most\b|\bwhat (?:did|have) you learn(?:ed|t)?\b", re.IGNORECASE)
_WEEK = re.compile(r"\b(?:this|the|last|past|my) week(?:ly|'s)?\b|\bweekly\b", re.IGNORECASE)
_THIS_ONE = re.compile(r"\b(?:this|that|the|a|an) (?:e-?mail|mail|message|letter)\b", re.IGNORECASE)
_TO_SOMEBODY = re.compile(r"^.*\b(?:e-?mail|mail|letter|follow[- ]?up|message|reply|answer|one)\b.{0,10}\bto ", re.IGNORECASE)  # "the follow-up to Acme"


class Known(NamedTuple):
    campaigns: list[dict]
    people: list[dict]
    waiting: set[str]
    now: datetime
    digest: dict  # digest.digest(), {} when the mailroom is off


def _many(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def and_(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def day(at: float, now: datetime) -> str:
    then = datetime.fromtimestamp(at, now.tzinfo)
    away = (then.date() - now.date()).days
    if away in (-1, 0, 1):
        return ("yesterday", "today", "tomorrow")[away + 1]
    return f"on {then:%A}" if -7 < away < 7 else f"on {then.day} {then:%B}"


def when(at: float, whole: bool, now: datetime) -> str:
    """"tomorrow at 11 AM", "Friday at 2:30 PM", "Monday, 4 January at 11 AM"."""
    then, on = datetime.fromtimestamp(at, now.tzinfo), day(at, now).removeprefix("on ")
    return (f"{then:%A}, {on}" if on[0].isdigit() else on) + ("" if whole else f" at {host.when(then, '%-I:%M %p')}".replace(":00", ""))


def missing(people: list[dict]) -> str:
    """Why people wait for you, counted: "2 without an address I could find, 1 you wrote to before"."""
    counted: dict[str, int] = {}
    for p in people:
        if p["state"] == "needs":
            why = ("without an address I could find" if not p["address"] else "you wrote to before" if p["why"].startswith(("you have written to this address before", "you wrote to them"))
                   else "that asked not to be written to" if p["why"].startswith("they asked") else "with the same address as another one" if "same address" in p["why"]
                   else "with only a general address" if p["why"].startswith("only") else "with a letter to look at")
            counted[why] = counted.get(why, 0) + 1
    return ", ".join(f"{n} {why}" for why, n in sorted(counted.items(), key=lambda x: -x[1]))


def full(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text if not text or text[-1] in ".!?" else text + "."


def small(text: str) -> str:
    """For the middle of a sentence: "Send them …" becomes "send them …". "CV" and "GST" stay as they are."""
    return text[:1].lower() + text[1:] if text[1:2].islower() else text


def _name(p: dict) -> str:
    return f"{p['person']} at {p['company']}" if p["person"] and p["person"] != p["company"] else p["company"]


def answers(people: list[dict], waiting: set[str], now: datetime) -> str:
    """Who wrote back and what they want."""
    back = sorted((p for p in people if p["state"] == "answered"), key=lambda p: -(p["answered"] or 0))
    wrote = sum(p["step"] > 0 for p in people)
    if not back:
        last = max((p["sent"] or 0 for p in people), default=0)
        return f"Nobody has answered yet. I wrote to {_many(wrote, 'company', 'companies')}, the last one {day(last, now)}." if wrote else "Nobody could answer yet: no letter has gone out."
    said = [f"{p['company']}, {day(p['answered'], now).removeprefix('on ')}: {full(p['answer'] or STANCE[p['stance'] or 'other'])}" for p in back[:5]]
    ready = [p["company"] for p in back if p["id"] in waiting]
    return (f"{_many(len(back), 'company', 'companies')} answered. " + " ".join(said) + (f" And {len(back) - 5} more, on the Mail page." if len(back) > 5 else "")
            + (f" My repl{'y' if len(ready) == 1 else 'ies'} to {and_(ready[:4])} {'is' if len(ready) == 1 else 'are'} ready for your yes." if ready else ""))


def overview(campaigns: list[dict], people: list[dict], waiting: set[str]) -> str:
    """How it stands, all campaigns that are not over (else the last one)."""
    live = [c for c in campaigns if c["state"] != "done"] or campaigns[:1]
    if not live:
        return "There is no outreach yet. Add your sheet on the Mail page, under Outreach, and I write the first letters."
    out = []
    for c in live[:3]:
        mine, n = [p for p in people if p["campaign"] == c["id"]], c["numbers"]
        back = sorted((p for p in mine if p["state"] == "answered"), key=lambda p: _ORDER.index(p["stance"] or "other"))
        parts = [f"{c['name']}:"]
        if n["written"]:
            parts.append(f"I wrote to {n['written']} of {n['all']}, and " + ("nobody has answered yet." if not back else f"{len(back)} answered: {and_([f'''{p['company']} {STANCE[p['stance'] or 'other']}''' for p in back[:4]] + ([f'{len(back) - 4} more'] if len(back) > 4 else []))}."))
        ready = sum(p["id"] in waiting for p in mine)
        if ready:
            parts.append(f"{_many(ready, 'reply is', 'replies are')} ready for your yes.")
        parts.append(c["outlook"])
        if c["state"] != "draft" and (need := missing(mine)):
            parts.append(f"Waiting for you: {need}.")
        out.append(" ".join(parts))
    return " ".join(out)


def about(p: dict, waiting: set[str], now: datetime) -> str:
    """Everything about one of them, in the order it happened."""
    who, role, sent = _name(p), f" about the {p['role']} role" if p["role"] else "", p["sent_at"]
    if not sent:
        return {
            "new": f"I am still looking up where to write to {who}.",
            "found": f"I have not written to {who} yet. The letter comes next.",
            "ready": f"The letter to {who} is written and " + ("waits for you to press Start." if p["campaign_state"] == "draft" else "goes out in its turn."),
            "asked": f"The letter to {who} is written and waits for your yes, on the Mail page.",
            "going": f"The letter to {who} is going out right now.",
            "needs": f"I have not written to {who} yet: {full(p['why'])}",
            "skipped": f"I am not writing to {who}: {full(p['why'])}",
        }.get(p["state"], f"I have not written to {who}.")
    text = f"I wrote to {who} {day(sent[0], now)}{role}"
    if len(sent) > 1:
        text += f" and followed up {day(sent[1], now)}" if len(sent) == 2 else f" and followed up {'twice' if len(sent) == 3 else f'{len(sent) - 1} times'}, the last time {day(sent[-1], now)}"
    text += "."
    if p["state"] == "answered":
        text += f" They answered {day(p['answered'], now)}: {full(p['answer'])}"
        reply = p.get("reply") or {}
        if p["id"] in waiting:
            text += " My reply is ready for your yes, on the Mail page."
        elif reply and not reply["went"]:
            text += f" I answer {when(reply['at'], False, now)} unless you stop it."
        elif reply and reply["at"] > p["answered"]:
            text += f" I answered {day(reply['at'], now)}" + (" by myself." if reply["alone"] else ", with your yes.")
        if p["stance"] == "no":
            text += " I will not write to them again."
        elif p["stance"] == "later" and p["next_at"]:
            text += f" I write to them again {day(p['next_at'], now)}, as they asked."
    elif p["state"] == "bounced":
        text += f" The letter came back: {full(p['why'])}"
    elif p["state"] == "silent":
        text += " They have not answered, and I do not write again."
    else:
        text += " No answer yet." + (f" I follow up {day(p['next_at'], now)} if they stay quiet." if p["next_at"] and p["campaign_state"] == "running" and len(sent) <= p["follow"] else "")
    return text + (f" {_talk(p['date'], now)}" if p.get("date") else "")


def _talk(d: dict, now: datetime) -> str:
    """"The interview is on Monday at 11 AM, in your calendar." """
    if d["what"] == "Due":
        what, was = "It is due", "It was due"
    else:
        what, was = f"The {d['what'].lower()} is", f"The {d['what'].lower()} was"
    over = d["start"] + (86400 if d["whole"] else d["minutes"] * 60) < now.timestamp()
    if over:
        return f"{was} {day(d['start'], now)}."
    words = when(d["start"], d["whole"], now)
    return f"{what} {words if words[:3] in ('tod', 'tom') else f'on {words}'}" + (", in your calendar." if d["state"] == "fixed" and d["kept"] else ": shall I put it in your calendar?" if d["state"] == "ask" else ".")


def talks(digest: dict, now: datetime) -> str:
    """"When is my interview?": what is agreed, the next first."""
    coming = [d for d in digest.get("coming") or [] if d["what"] != "Due"]
    if not coming:
        return "No interview is agreed yet. As soon as a company names a time that suits you, it is in your calendar."
    said = [f"{d['title']} {when(d['start'], d['whole'], now)}" + (f", for the {d['role']} role" if d["role"] else "") for d in coming[:4]]
    return f"{said[0]}." + (f" Then {and_([x[0].lower() + x[1:] for x in said[1:]])}." if said[1:] else "") + (f" And {len(coming) - 4} more." if len(coming) > 4 else "")


def sent(text: str, digest: dict, campaigns: list[dict]) -> str:
    """"How many mails did you send today?", or yesterday, or in all."""
    written = sum(c["numbers"]["written"] for c in campaigns)
    if re.search(r"\b(total|in all|altogether|so far|overall|till now|until now|ever)\b", text, re.IGNORECASE) or not digest:
        return f"In all I have written to {_many(written, 'company', 'companies')}, and {sum(c['numbers']['answered'] for c in campaigns)} answered."
    which = "yesterday" if re.search(r"\byesterday\b", text, re.IGNORECASE) else "today"
    n = digest[which]
    kinds = [_many(n["first"], "first letter") if n["first"] else "", _many(n["follow"], "follow-up") if n["follow"] else "",
             _many(n["alone"] + n["yours"], "answer") + (f" ({n['alone']} by myself)" if n["alone"] and n["yours"] else " by myself" if n["alone"] else "") if n["alone"] + n["yours"] else ""]
    out = f"{which.capitalize()} I sent {_many(n['sent'], 'letter')}: {and_([k for k in kinds if k])}." if n["sent"] else f"No letter {'has gone out today' if which == 'today' else 'went out yesterday'}."
    if n["answered"]:
        out += f" {_many(n['answered'], 'company', 'companies')} answered" + (f", {n['interested']} of them with interest." if n["interested"] else ".")
    return " ".join(x for x in (out, digest["next"] if which == "today" else "", f"In all I have written to {_many(written, 'company', 'companies')}." if written > n["first"] else "") if x)


def find(name: str, people: list[dict]) -> list[dict]:
    """The people at a company (or of a name) as you call it."""
    flat = lambda t: re.sub(r"[\W_]+", " ", t.lower()).strip()  # noqa: E731
    wanted = re.sub(r"^(the|my|to|from) | (company|people|guys|team|hr)$", "", flat(name))
    if len(wanted) < 2:
        return []
    exact = [p for p in people if wanted in (flat(p["company"]), flat(p["person"]))]
    found = exact or [p for p in people if re.search(rf"\b{re.escape(wanted)}\b", f"{flat(p['company'])} | {flat(p['person'])}")]
    return found or (find(_TO_SOMEBODY.sub("", name), people) if _TO_SOMEBODY.match(name) else [])


def company(name: str, people: list[dict], waiting: set[str], now: datetime) -> str:
    found = sorted(find(name, people), key=lambda p: (-(p["answered"] or 0), -(p["sent"] or 0)))
    return " ".join(about(p, waiting, now) for p in found[:3])


def reply(text: str, get) -> str:
    """The answer to a question about your outreach, or "" when it is about something else. ``get()``: Known, only asked for when it may be."""
    text = " ".join(str(text or "").split())
    one, elsewhere = _ONE.search(text), bool(_ELSEWHERE.search(text))
    general = bool(_ABOUT.search(text) and _ASKS.search(text))
    back = bool(_BACK.search(text)) and not elsewhere
    count = bool(_SENT.search(text)) and not elsewhere
    talk = bool(_TALK.search(text)) and not _NO_TALK.search(text)
    need = bool(_NEEDS.search(text)) and not elsewhere and not _THIS_ONE.search(text)
    works = bool(_WORKS.search(text)) and not elsewhere and (general or bool(re.search(r"\b(mails?|e-?mails?|letters?|subjects?|roles?|openings?|compan(?:y|ies)|hrs?|people|outreach|campaigns?)\b", text, re.IGNORECASE)))
    week = bool(_WEEK.search(text)) and (general or back or count) and not elsewhere
    if len(text) > 160 or _DOES.match(text) or not (one or general or back or count or talk or need or works):
        return ""
    k = get()
    if need and k.digest:
        return k.digest["say"]
    if not k.campaigns:
        return talks(k.digest, k.now) if talk and k.digest.get("coming") else overview([], [], set()) if general else ""
    if works and k.digest.get("works"):
        return k.digest["works"]
    if week and k.digest.get("week"):
        return k.digest["week"]
    if one and not elsewhere and (said := company(one[2], k.people, k.waiting, k.now)):
        return said
    if count and any(p["step"] for p in k.people):
        return sent(text, k.digest, k.campaigns)
    if talk:
        return talks(k.digest, k.now)
    if back and any(p["step"] for p in k.people) or general and re.search(r"\b(repl\w+|answer\w*|respond\w*)\b", text, re.IGNORECASE):
        return answers(k.people, k.waiting, k.now)
    return overview(k.campaigns, k.people, k.waiting) if general else ""
