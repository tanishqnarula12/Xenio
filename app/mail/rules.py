"""What may happen to a letter, decided by plain code and never by a model. A model reads mail that strangers wrote, so nothing it
says can send anything: it proposes, these rules (and you) decide."""

from __future__ import annotations

import re
from datetime import datetime, time as clock_time, timedelta
from email.utils import parseaddr

from app.mail import say

ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")
_NO_REPLY = re.compile(r"(^|[._+-])(no|do[._-]?not|dont)[._-]?reply|mailer[._-]?daemon|postmaster|^bounce|^notifications?@|^alerts?@|^newsletter|^updates?@", re.IGNORECASE)
BLANK = re.compile(r"\[[^\]\n]{2,80}\]")  # [the time that suits you]: the writer did not know, you do
ALONE_KINDS = ("thanks", "received", "greeting")  # all XENIO may answer in its own words without asking
ALONE_FRIENDLY = (*ALONE_KINDS, "personal")  # and to a real person who wrote something kind, a few plain words back
ALONE_A_DAY = 10
STRANGERS_A_DAY = 3  # of those, to people you never wrote to: an answer tells a spammer that somebody lives here
ALONE_LENGTH = 420
# a letter in XENIO's own words that has any of this in it is one you should see first: links, addresses, numbers, money, dates, promises, secrets
_NEEDS_EYES = re.compile(
    r"https?:|www\.|@|\d{2,}|[$€£₹]|\b(rs|inr|usd|rupees?|dollars?|pay|paid|payment|refund|invoice|transfer|bank|upi|account|password|otp|code|pin|"
    r"agree|agreed|accept|accepted|approve|approved|promise|guarantee|confirm|confirmed|sign|signed|contract|offer|resign|cancel|"
    r"attached|attachment|enclosed|address|phone|number|"
    r"today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|april|june|july|august|september|october|november|december|"
    r"i will|i'll|we will|we'll|i can|i shall|see you|meet|call you|send you|join)\b", re.IGNORECASE)


class MailError(Exception):
    """In words fit to show."""


_MARKS = re.compile(r"</?\s*(?:their email|email|page|earlier|answer|message)(?:\s[^<>]{0,120})?/?>", re.IGNORECASE)


def inside(text: object) -> str:
    """Somebody else's words for between two marks: they cannot pretend to end where they do not."""
    return _MARKS.sub(" ", str(text or ""))


def address_of(sender: str) -> str:
    found = parseaddr(sender or "")[1].strip().lower()
    return found if ADDRESS.fullmatch(found) else ""


def name_of(sender: str) -> str:
    name, address = parseaddr(sender or "")
    return " ".join(name.split())[:60] or address


def is_bulk(headers: dict[str, str], address: str) -> bool:
    """Sent by a machine, or to many: a newsletter, a receipt, a list. It may matter to you, but nobody reads an answer."""
    if any(headers.get(h) for h in ("list-unsubscribe", "list-id", "x-auto-response-suppress", "feedback-id")):
        return True
    if headers.get("precedence", "").lower() in ("bulk", "list", "junk"):
        return True
    if headers.get("auto-submitted", "no").lower().split(";")[0].strip() not in ("", "no"):
        return True
    return not address or bool(_NO_REPLY.search(address))


# placements, tests, interviews: such a mail is always read, whoever sent it to however many (a college office writes to a whole batch, over a list)
CAREER = re.compile(r"\b(?:placements?|campus (?:drive|recruitment|hiring|connect)|(?:recruitment|hiring|pool|off[- ]campus|on[- ]campus) drive|training (?:and|&) placement|t ?& ?p cell|tpo|pre[- ]placement|shortlist(?:ed|ing)?|offer letter|joining (?:letter|date)|"
                    r"(?:online|aptitude|coding|technical|written|assessment) (?:test|assessment|round)|assessment link|hacker(?:rank|earth)|amcat|cocubes|(?:technical|hr|final|virtual|telephonic) (?:interview|round)|interview (?:schedule|call|slot|round|link|process|invitation)|"
                    r"internship (?:drive|offer|opportunit(?:y|ies)|programme?)|eligible (?:students|candidates|branches)|your application)\b", re.IGNORECASE)


def came_from_there(results: str) -> bool:
    """Gmail saw that the sending server may use this address (SPF or DKIM). Weaker than ``is_verified``, for a college without DMARC: enough to ring you, never enough to answer."""
    head, _, rest = (results or "").partition(";")
    return head.strip().lower().split(" ")[0] == "mx.google.com" and bool(re.search(r"\b(?:dmarc|dkim|spf)=pass\b", rest, re.IGNORECASE)) and not re.search(r"\bdmarc=fail\b", rest, re.IGNORECASE)


def is_verified(results: str) -> bool:
    """Gmail itself checked that this came from who it says (DMARC). Read only from Gmail's own header: a sender can write one too."""
    head, _, rest = (results or "").partition(";")
    return head.strip().lower().split(" ")[0] == "mx.google.com" and bool(re.search(r"\bdmarc=pass\b", rest, re.IGNORECASE))


def may_go_alone(*, settings: dict, verdict: dict, body: str, known: bool, verified: bool, bulk: bool, to_you: bool, today: int, in_thread: int, rule: dict | None = None,
                 strangers: int = 0) -> str:
    """"" when this answer may go without your yes, otherwise why not (shown to you with the letter). ``strangers``: answers of today to people you never wrote to."""
    if not settings.get("alone"):
        return "you want to see every answer first"
    if bulk:
        return "nobody reads answers to this address"
    if not verified:
        return "Gmail could not confirm who really sent it"
    if not to_you:
        return "it was not written to you directly"
    if in_thread:
        return "XENIO already answered in this conversation by itself"
    if today >= ALONE_A_DAY:
        return "XENIO already sent enough by itself today"
    if rule is not None:  # your own words, written by you for exactly this
        return ""
    good = verdict.get("good") is True  # a model's word: it opens this door only for a few plain words, which the checks below still read
    if not known and not good:
        return "you have not written to this person before"
    if not known and strangers >= STRANGERS_A_DAY:
        return "XENIO answered enough people today whom you do not know yet"
    if verdict.get("kind") not in (ALONE_FRIENDLY if good else ALONE_KINDS) or verdict.get("importance") in ("urgent", "important"):
        return "it needs a real answer from you"
    if len(body) > ALONE_LENGTH or BLANK.search(body) or _NEEDS_EYES.search(body):
        return "the answer says something you should check"
    return ""


# their words or the answer hold any of this: it needs you, whatever a model thinks
_FOR_YOU = (
    ("passwords, papers or your bank, so be careful", r"password|otp|bank|upi|account number|aadhaa?r|pan card|passport|id proof|identity|date of birth|background check"),
    ("money or an offer, so you decide", r"rs|inr|usd|lpa|ctc|salar(?:y|ies)|stipend|compensation|unpaid|pay|paid|payment|fees?|deposit|refund|invoice|offers?|offered"),
    ("a promise or a contract, so you decide", r"accept(?:ed|ance)?|agree(?:ment|d)?|contract|bond|nda|sign|signed|signature|notice period|promise|guarantee|relocat\w*|references?"),
)
_FOR_YOU_RES = tuple((why, re.compile(rf"\b(?:{words})\b" + (r"|[$€£₹]" if "money" in why else ""), re.IGNORECASE)) for why, words in _FOR_YOU)


def for_you(*texts: str) -> str:
    """What in these words only you decide, or ""."""
    return next((why for why, found in _FOR_YOU_RES if any(found.search(t) for t in texts)), "")


# "I'll finish the task by Friday": only you can say that. Coming to a talk and looking forward are not promises
_PROMISES = re.compile(r"\b(?:I|we)(?:['’]ll| will| shall|['’]m going to| am going to)\b(?! (?:also |gladly |happily |definitely |certainly |surely |then )?(?:be (?:there|available|free|happy|glad|ready|online|on time|able to (?:join|talk|attend))|join|look|wait|call|talk|speak|attend|see|keep an eye|pick a|choose a)\b)", re.IGNORECASE)
# "I have filled in the form": did you? XENIO cannot know
_SAYS_DONE = re.compile(r"\bI(?:['’]ve| have|['’]d| had)?(?: just| already| now| also)* (?:filled|submitted|sent|shared|completed|finished|done|registered|signed|enrolled|applied|uploaded|booked|picked|chosen|chose|scheduled|reserved|read|watched|installed|"
                        r"created|updated|emailed|called|spoken|asked|informed|checked|reviewed|attached)\b", re.IGNORECASE)


def gaps(body: str) -> str:
    """What only you can fill in, as words: "a time and the city". "" when the letter is whole."""
    found = list(dict.fromkeys(g.strip("[] ") for g in BLANK.findall(body or "")))
    return say.and_(found) if found else ""


_ATTACHED = re.compile(r"\b(attached|attachment|enclosed|attaching)\b", re.IGNORECASE)
ANSWERS_ALONE = 4  # in one conversation


def may_go_to_a_company(*, settings: dict, wanted: bool, theirs: str, body: str, verified: bool, to_you: bool, in_thread: int, made_up: str = "", times: str = "", todo: str = "", attached: bool = False) -> str:
    """"" when XENIO may answer a company that you wrote to by itself, otherwise what it needs you for (shown to you with the letter). ``made_up``: a link or number that nobody gave.
    ``times``: what is wrong with a time it names (diary.py looked in your calendar). ``todo``: what they want you to do first. ``attached``: your resume goes with it."""
    if not settings.get("alone") or not wanted:
        return "you want to see every answer first"
    if gap := BLANK.search(body):
        return f"only you know this: {gap.group(0).strip('[]')}"
    if about := for_you(theirs, body):
        return f"it is about {about}"
    if todo:
        return f"you have to do something first: {say.small(todo.rstrip('.'))}"
    if _ATTACHED.search(body) and not attached:
        return "it says that something is attached, and nothing is"
    if _SAYS_DONE.search(_ATTACHED.sub("", body) if attached else body):
        return "it says that you did something, and I cannot know that"
    if _PROMISES.search(body):
        return "it promises something in your name"
    if not verified:
        return "Gmail could not confirm who really sent it"
    if not to_you:
        return "it was not written to you directly"
    if in_thread >= ANSWERS_ALONE:
        return "XENIO has answered here often enough by itself"
    return made_up or times


_WROTE = re.compile(r"\b(?:wrote|a écrit|escribió) ?:$|\bschrieb\b[^:]{0,120}:$|लिखा:$")


def _quote_begins(lines: list[str], i: int) -> int:
    """How many lines the head of quoted older mail takes from here, 0 when there is none. Line by line, never one pattern over the whole mail: a hostile one could make that take minutes."""
    line = lines[i].strip()[:300]
    if line[:3].lower() in ("on ", "am ", "le ", "el ") or line.endswith("लिखा:"):
        for n in (1, 2):  # a long name or address goes on in the next line
            if any(ch.isdigit() for ch in line) and _WROTE.search(" ".join(x.strip()[:300] for x in lines[i:i + n])[-160:]):
                return n
    if line[:2] == "--" and line.strip("- ").lower() in ("original message", "ursprüngliche nachricht"):
        return 1
    ruled = i + 1 < len(lines) and line[:8] == "_" * 8
    if lines[i + ruled].startswith("From:") and any(x.startswith(("Sent:", "Date:")) for x in lines[i + ruled + 1:i + ruled + 3]):
        return 1
    return 0


def own_words(body: str) -> str:
    """What was written in this message, without the older mail quoted under it. Answers written between the quoted lines are kept."""
    lines, out, i = body.splitlines(), [], 0
    marked = max((n for n, x in enumerate(lines) if x.lstrip().startswith(">")), default=-1)
    while i < len(lines):
        if "forwarded message" in lines[i][:80].lower():
            return body  # they sent it on for you to read
        if n := _quote_begins(lines, i):
            i += n
            if marked < i:  # not marked with ">": all the rest is the older mail
                break
            continue
        if not lines[i].lstrip().startswith(">"):
            out.append(lines[i])
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() or body


MEETING = re.compile(r"\b(meet|meeting|call|interview|schedule|reschedule|slot|availab\w*|free|appointment|catch up|viva|demo|zoom|when can|what time)\b", re.IGNORECASE)


def repeats(body: str, others: list[str], words: int = 6) -> bool:
    """The letter holds a run of words from another letter of yours: what you told one person is not for another."""
    split = lambda t: re.findall(r"\w+", t.lower())  # noqa: E731
    mine = split(body)
    runs = {tuple(mine[i:i + words]) for i in range(len(mine) - words + 1)}
    return any(tuple(o[i:i + words]) in runs for o in map(split, others) for i in range(len(o) - words + 1))


def remind_at(due: str, now: datetime) -> datetime | None:
    """When to remind of something due then ("2026-12-28" or "2026-12-28T17:00"): the evening before, or that morning, or two hours before."""
    try:
        at = datetime.fromisoformat(due.strip())
    except ValueError:
        return None
    timed = len(due.strip()) > 10
    at = at.replace(tzinfo=now.tzinfo) if timed else datetime.combine(at.date(), clock_time(23, 59), now.tzinfo)
    if not now < at < now + timedelta(days=120):
        return None
    evening = datetime.combine(at.date() - timedelta(days=1), clock_time(18, 0), now.tzinfo)
    morning = datetime.combine(at.date(), clock_time(9, 0), now.tzinfo)
    return next((t for t in (evening, morning, at - timedelta(hours=2)) if now + timedelta(minutes=10) < t < at), None)


def is_quiet(now: datetime, start: str, end: str) -> bool:
    try:
        a, b = clock_time.fromisoformat(start), clock_time.fromisoformat(end)
    except (TypeError, ValueError):
        return False
    t = now.time()
    return a <= t or t < b if a > b else a <= t < b


def clean_settings(change: dict, now: dict) -> dict:
    """Your settings with a change made, every value checked. ValueError in words fit to show."""
    out = dict(now)
    for key in ("on", "alone", "calendar"):
        if key in change:
            out[key] = change[key] is True
    if "hold_minutes" in change:
        out["hold_minutes"] = max(1, min(60, int(change["hold_minutes"])))
    if "budget" in change:
        out["budget"] = max(10, min(5000, int(change["budget"])))
    if "name" in change:
        out["name"] = " ".join(str(change["name"] or "").split())[:60]
    if "instructions" in change:
        out["instructions"] = str(change["instructions"] or "").strip()[:2000]
    if "tz" in change:
        out["tz"] = str(change["tz"] or "")[:60]
    for key in ("quiet_from", "quiet_to"):
        if key in change:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(change[key])):
                raise ValueError("a time looks like 23:00")
            out[key] = change[key]
    if "rules" in change:
        rules = []
        for r in list(change["rules"] or [])[:20]:
            when, do, text = str(r.get("when") or "").strip()[:200], str(r.get("do") or ""), str(r.get("text") or "").strip()[:1500]
            if not when or do not in ("reply", "tell", "ignore"):
                raise ValueError("a rule needs what it is about, and what to do")
            if do == "reply" and not text:
                raise ValueError("write the answer this rule sends")
            rules.append({"id": f"r{len(rules) + 1}", "when": when, "do": do, "text": text if do == "reply" else ""})
        out["rules"] = rules
    return out
