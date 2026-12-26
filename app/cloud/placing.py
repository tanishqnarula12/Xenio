"""Where things go in a day. Plain rules, no model: what has a time keeps it, what needs a fresh head comes in your best hours, sport towards the evening, breaks between, lunch and dinner
stay free, and what does not fit is said and never squeezed in. Times are minutes since midnight."""

from __future__ import annotations

import re

START, END = 9 * 60, 21 * 60  # until you say when you begin and stop
LATEST = 23 * 60 + 30
MEALS = ((13 * 60, 13 * 60 + 45), (20 * 60, 20 * 60 + 40))
PARTS = {"morning": (5 * 60, 12 * 60), "afternoon": (12 * 60, 17 * 60), "evening": (17 * 60, 22 * 60 + 30), "night": (20 * 60, LATEST)}
BEST = {"focus": ("morning", "afternoon", "evening"), "move": ("evening", "morning"), "people": ("afternoon", "evening"), "light": ("afternoon", "evening")}  # which part suits what
KINDS = tuple(BEST)
IN_ONE_PART = 150  # of what needs a fresh head, before the next part of the day gets the rest
LONGEST_GO, FULL = 100, 6 * 60  # one go at something hard, and how much of that a day holds
STEP = 5


def split(items: list[dict], go: int = 90) -> list[dict]:
    """Something hard that takes longer than one go becomes two or more, with a break between."""
    out = []
    for x in items:
        n = 1 if x["kind"] != "focus" or x["at"] is not None and x["fixed"] or x["minutes"] <= (LONGEST_GO if go == 90 else go) else -(-x["minutes"] // go)
        out += [x] if n == 1 else [{**x, "id": x["id"] if i == 0 else f"{x['id']}-{i + 1}", "whole": x["id"], "piece": [i + 1, n], "minutes": _round(x["minutes"] / n)} for i in range(n)]
    return out


def whole(items: list[dict]) -> list[dict]:
    """The other way round: as you said it."""
    out: dict[str, dict] = {}
    for x in items:
        key = x.get("whole") or x["id"]
        if key in out:
            out[key]["minutes"] += x["minutes"]
        else:
            out[key] = {k: v for k, v in x.items() if k not in ("whole", "piece")} | {"id": key}
    return list(out.values())


def _round(minutes: float, step: int = STEP) -> int:
    return int(-(-minutes // step) * step)


def _free(taken: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    out, at = [], start
    for a, b in sorted(taken):
        if a > at:
            out.append((at, min(a, end)))
        at = max(at, b)
        if at >= end:
            break
    if at < end:
        out.append((at, end))
    return [(a, b) for a, b in out if b > a]


def rest_after(x: dict, at: int) -> int:
    return 30 if x["kind"] == "move" and at < 12 * 60 else 15 if x["minutes"] > 45 else 10  # after sport in the morning you wash and have breakfast


def place(items: list[dict], busy: list[tuple[int, int]], start: int = START, end: int = END, best: str = "morning") -> tuple[list[dict], list[dict]]:
    """(what has its time now, in order; what does not fit). ``busy``: your calendar. An item: {"id", "minutes", "at", "fixed", "part", "kind", "must"}."""
    placed, left = [dict(x) for x in items if x["fixed"] and x["at"] is not None], []
    taken = [(a - 10, b + 10) for a, b in busy] + [(x["at"] - 10, x["at"] + x["minutes"] + rest_after(x, x["at"])) for x in placed]
    meals = [m for m in MEALS if start < m[0]]
    hard, in_part = 0, dict.fromkeys(PARTS, 0)
    order = {"focus": 0, "people": 1, "light": 2, "move": 1}
    loose = [x for x in items if not (x["fixed"] and x["at"] is not None)]
    ends = lambda key: max((p["at"] + p["minutes"] for p in placed if key and key in (p["id"], p.get("whole"))), default=None)  # noqa: E731
    for x in _in_turn(loose, key=lambda x: (not x["must"], order[x["kind"]], x.get("auto") == "dsa", -x["minutes"] * (x.get("piece") or [0, 1])[1] if x["kind"] == "focus" else 0, x.get("whole") or "", (x.get("piece") or [0])[0])):  # Python keeps your own order where these are the same
        if x["kind"] == "focus" and hard + x["minutes"] > FULL and not x["must"]:
            left.append({**x, "at": None})
            continue
        ways = [x["part"]] if x["part"] in PARTS else [*dict.fromkeys([best, *BEST["focus"]] if x["kind"] == "focus" else BEST[x["kind"]])]
        until = max(end, PARTS[x["part"]][1]) if x["part"] in ("evening", "night") else end
        from_ = min(start, PARTS[x["part"]][0] + 60) if x["part"] == "morning" and start == START else start
        after = max((p["at"] + p["minutes"] for p in placed if p.get("whole") and p.get("whole") == x.get("whole")), default=0)  # the second half comes after the first one
        at, right_after = None, start if x.get("after") == "start" else ends(x.get("after"))  # "then", "after that": it follows what you named before it, as soon as there is room
        light = [w for w in ways if x["kind"] != "focus" or x["part"] or x["must"] or x.get("whole") or in_part[w] + x["minutes"] <= IN_ONE_PART]  # three hard things in a row leave nobody a head for the third
        for low, high in [*([(right_after, 24 * 60)] if right_after is not None and x["part"] not in PARTS else ()), *(PARTS[w] for w in [*light, *(w for w in ways if w not in light)]), (0, 24 * 60)]:
            for a, b in _free(taken + meals, max(from_, low, after), until):
                a = _round(a, 15 if x["minutes"] >= 45 else STEP)
                if a < high and a + x["minutes"] <= b:
                    at = a
                    break
            if at is not None:
                break
        if at is None:
            left.append({**x, "at": None})
            continue
        if x["kind"] == "focus":
            hard += x["minutes"]
            in_part["morning" if at < 12 * 60 else "afternoon" if at < 17 * 60 else "evening"] += x["minutes"]
        placed.append({**x, "at": at})
        taken.append((at, at + x["minutes"] + rest_after(x, at)))
    return sorted(placed, key=lambda x: x["at"]), left


def _in_turn(items: list[dict], key) -> list[dict]:
    """Sorted, but what comes after something else is looked at after it."""
    out: list[dict] = []
    waiting = sorted(items, key=key)
    while waiting:
        ids = {i for x in waiting for i in (x["id"], x.get("whole")) if i}
        x = next((x for x in waiting if x.get("after") not in ids - {x["id"], x.get("whole")}), waiting[0])  # two that wait for each other: the first one
        waiting.remove(x)
        out.append(x)
    return out


def arrange(items: list[dict], *day) -> tuple[list[dict], list[dict]]:
    """``place`` for things as you said them: in shorter goes when the day has no room for long ones."""
    tries = []
    for go in (90, 60, 45):
        tries.append(place(split(items, go), *day))
        if not tries[-1][1]:
            break
    return min(tries, key=lambda t: len({x.get("whole") or x["id"] for x in t[1]}))


def clash(item: dict, busy: list[tuple[int, int, str]]) -> str:
    """What in your calendar runs into something for which you named the time."""
    return next((title for a, b, title in busy if item["fixed"] and item["at"] is not None and item["at"] < b and item["at"] + item["minutes"] > a), "")


# ---- in words ----

def clock(at: int) -> str:
    """"9 AM", "5:30 PM"."""
    h, m = divmod(int(at) % 1440, 60)
    return f"{h % 12 or 12}{f':{m:02d}' if m else ''} {'AM' if h < 12 else 'PM'}"


def long(minutes: int) -> str:
    """"half an hour", "an hour and a half", "2 hours"."""
    h, m = divmod(int(minutes), 60)
    if not h:
        return "half an hour" if m == 30 else f"{m} minutes"
    hours = "an hour" if h == 1 else f"{h} hours"
    return hours if not m else f"{hours} and a half" if m == 30 else f"{hours} and {m} minutes"


# ---- when no model answers: your words, cut where you would take a breath ----

_CUT = re.compile(r"\s*(?:,|;|\.(?:\s|$)|\b(?:and then|then|and also|also|after that|plus|and|phir|aur)\b)\s*", re.IGNORECASE)
_FOR = re.compile(r"\b(?:for |about |around )*(?P<n>\d+(?:\.\d)?|an|a|one|two|three|four|half an)[ -]?(?P<unit>hours?|hrs?|h|minutes?|mins?|min)\b(?P<half> and a half)?", re.IGNORECASE)
_AT = re.compile(r"\b(?:at|by|from) (?P<h>\d{1,2})(?:[:.](?P<m>[0-5]\d))?\s*(?P<half>[ap]\.?m\b\.?)?|\b(?P<h2>\d{1,2})(?:[:.](?P<m2>[0-5]\d))?\s*(?P<half2>[ap]\.?m\b\.?)", re.IGNORECASE)
_PART = re.compile(r"\b(?:in the |at |this |tomorrow )?(?P<part>morning|afternoon|evening|night)\b", re.IGNORECASE)
_LEAD = re.compile(r"^(?:(?:so|well|okay|ok|um+|uh+|yes|yeah|please|tomorrow|today|first|i (?:want|need|have|would like|plan|wanna|gotta|am going|will)|i['’]?(?:ll|ve got|m going)|we|to|do|go for|maybe|some|my day|the|have a|get)\b\s*)+", re.IGNORECASE)
_HARD = re.compile(r"\b(?:study|assignment|project|code|coding|dsa|leetcode|gfg|write|report|exam|revise|revision|prepare|prep|read|lab|resume|lecture|practi[cs]e|chapter|build|finish|learn)\w*\b", re.IGNORECASE)
_SPORT = re.compile(r"\b(?:gym|run|running|walk(?:ing)?|workout|yoga|swim\w*|football|cricket|badminton|cycling|exercise|jog\w*|stretch\w*)\b", re.IGNORECASE)
_MEET = re.compile(r"\b(?:meet|visit|dinner|lunch|party|date with|friends?|family)\b", re.IGNORECASE)
_N = {"an": 1.0, "a": 1.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "half an": 0.5}


def hour(h: int, m: int, half: str) -> int:
    """"At 5" is the afternoon, "at 9" the morning."""
    half = (half or "").lower()
    if half.startswith("p") or not half and 1 <= h <= 6:
        h = h % 12 + 12
    elif half.startswith("a"):
        h = h % 12
    return h * 60 + m


def kind(title: str) -> str:
    return "move" if _SPORT.search(title) else "focus" if _HARD.search(title) else "people" if _MEET.search(title) else "light"


def cut(text: str) -> list[dict]:
    out = []
    for piece in _CUT.split(text):
        minutes, at, part = 0, None, ""
        if m := _FOR.search(piece):
            word = m["n"].lower()
            n = _N[word] if word in _N else float(word)
            minutes = int((n + (0.5 if m["half"] else 0)) * (60 if m["unit"][0].lower() == "h" else 1))
            piece = piece[:m.start()] + piece[m.end():]
        if m := _AT.search(piece):
            h, mm, half = (m["h"], m["m"], m["half"]) if m["h"] else (m["h2"], m["m2"], m["half2"])
            at = hour(int(h), int(mm or 0), half) if int(h) <= 23 else None
            piece = piece[:m.start()] + piece[m.end():]
        if m := _PART.search(piece):
            part, piece = m["part"].lower(), piece[:m.start()] + piece[m.end():]
        title = _LEAD.sub("", " ".join(piece.split()).strip(" .!?-")).strip()
        title = re.sub(r"\s+(?:tomorrow|today|for|at|in|on)$", "", title, flags=re.IGNORECASE)
        if len(re.findall(r"\w", title)) < 3:
            continue
        k = kind(title)
        out.append({"id": "", "title": title[:1].upper() + title[1:], "minutes": minutes or {"focus": 60, "move": 60, "people": 60, "light": 20}[k], "at": at, "part": part, "kind": k, "must": False})
    return out[:15]
