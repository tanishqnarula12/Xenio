"""When you are free, for answers to people who want to meet: days and hours, never what takes the rest. Which days and times an email names is worked out here, in code, and looked up in
your calendar: a small model reads a calendar wrong too often (it said yes to a noon that was taken)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DAY, DAYS = (8, 21), 14  # the hours, and how many days ahead, in which somebody may be told that you are free
SHORTEST = timedelta(minutes=30)
PAGE = 50  # events read at once
LONGEST = 12_000  # letters of an email that are looked at
Span = tuple[datetime, datetime]

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_M, _W = "|".join(_MONTHS), r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_A_DAY = re.compile(rf"""
    (?:\b{_W},?\ (?:the\ )?)? (?:\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:\ of)?[ -](?P<m>{_M})[a-z]*\b | \b(?P<m2>{_M})[a-z]*\.?\ (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b) (?:[, -]{{1,2}}(?P<y>20\d\d)\b)?
    | \b(?P<iso>20\d\d-\d\d-\d\d)\b | \b(?P<n1>\d{{1,2}})[/.-](?P<n2>\d{{1,2}})[/.-](?P<y2>20\d\d)\b
    | \b(?<!next\ )(?P<w>{_W}|mon|tues?|thu(?:rs?)?|fri)\b | \b(?P<near>today|tonight|tomorrow)\b""", re.IGNORECASE | re.VERBOSE)
_AN_HOUR = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))? ?([ap])\.?m\b|\b(\d{1,2}):(\d{2})\b|(?:\bat (\d{1,2})\b(?![:.]?\d)|\b(\d{1,2}) ?o.?clock\b)|\b(noon|midday)\b", re.IGNORECASE)
_ZONES = {"IST": "Asia/Kolkata", "UTC": "UTC", "GMT": "UTC", "BST": "Europe/London", "CET": "Europe/Berlin", "CEST": "Europe/Berlin", "SGT": "Asia/Singapore", "GST": "Asia/Dubai", "JST": "Asia/Tokyo",
          "AEST": "Australia/Sydney", "AEDT": "Australia/Sydney", **dict.fromkeys(("EST", "EDT", "ET"), "America/New_York"), **dict.fromkeys(("CST", "CDT", "CT"), "America/Chicago"),
          **dict.fromkeys(("MST", "MDT", "MT"), "America/Denver"), **dict.fromkeys(("PST", "PDT", "PT"), "America/Los_Angeles")}
_ZONE = re.compile(rf"\s{{0,3}}\(?({'|'.join(sorted(_ZONES, key=len, reverse=True))})\b")

_UNTIL = re.compile(rf"(?: ?\(?(?:{'|'.join(_ZONES)})\)?)? ?(?:[-–—]|to|till|until) ?")


def _day(m: re.Match, today: date) -> date | None:
    if m["near"]:
        return today + timedelta(days=m["near"].lower() == "tomorrow")
    if m["w"]:
        return today + timedelta(days=(_WEEK.index(m["w"][:3].lower()) - today.weekday()) % 7 or 7)
    try:
        if m["iso"]:
            day = date.fromisoformat(m["iso"])
        elif m["y2"]:
            a, b = int(m["n1"]), int(m["n2"])
            if a < 13 and b < 13 and a != b:
                return None  # 04/01: the 4th of January here, the 1st of April in America
            day = date(int(m["y2"]), min(a, b) if a != b else a, max(a, b))
        else:
            year, month, number = int(m["y"] or today.year), _MONTHS.index((m["m"] or m["m2"]).lower()) + 1, int(m["d"] or m["d2"])
            day = date(year, month, number)
            if day < today and not m["y"]:
                day = date(year + 1, month, number)
    except ValueError:  # 31 April
        return None
    return day if day >= today else None


def _hour(m: re.Match) -> tuple[int, int] | None:
    hour, minute = int(m[1] or m[4] or m[6] or m[7] or 12), int(m[2] or m[5] or 0)
    if m[3]:
        hour = hour % 12 + 12 * (m[3].lower() == "p")
    elif hour < 8 and not (m[4] or "").startswith("0"):  # "at 3" is in the afternoon
        hour += 12
    return (hour, minute) if hour < 24 and minute < 60 else None


_BETWEEN = re.compile(r"\bbetween (\d{1,2}(?:[:.]\d{2})? ?(?:[ap]\.?m\b\.?)?) and (?=\d)", re.IGNORECASE)
_HALF_SAID = re.compile(r"\b(\d{1,2})((?:[:.]\d{2})?) ?(?:[-–—]|to|till|until) ?(?=(\d{1,2})(?:[:.]\d{2})? ?([ap])\.?m\b)", re.IGNORECASE)


def _half(m: re.Match) -> str:
    """"2-3 pm" begins at 2 pm, "11-1 pm" at 11 am."""
    first, same = int(m[1]), int(m[1]) % 12 < int(m[3]) % 12
    return f"{m[1]}{m[2]}{'pm' if (m[4].lower() == 'p') == same else 'am'}-" if 0 < first < 13 else m[0]


def _plain(text: str) -> str:
    """Without the dots that do not end a sentence ("10 a.m.", "Jan. 4"), and from-until in one form ("2pm-3 PM")."""
    text = _BETWEEN.sub(r"\1-", re.sub(r"(\d ?(?:am|pm|AM|PM)?(?: [A-Z]{2,4})?) {1,3}[-–—] {1,3}(?=\d)", r"\1-", text[:LONGEST]))
    return re.sub(rf"\b({_M}|sept)\. ", r"\1 ", re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", _HALF_SAID.sub(_half, text), flags=re.IGNORECASE), flags=re.IGNORECASE)


def days_named(text: str, today: date) -> list[date]:
    """The days an email names, "4 January", "Friday" or "tomorrow", as the next such day."""
    return list(dict.fromkeys(day for m in _A_DAY.finditer(text[:LONGEST]) if (day := _day(m, today))))


def hours_named(text: str) -> set[tuple[int, int]]:
    return {at for m in _AN_HOUR.finditer(_plain(text)) if (at := _hour(m))}


def without_times(text: str) -> str:
    """The rest of it: what else it says in numbers."""
    return re.sub(r"\b\d{1,3}[- ]?min(ute)?s?\b", " ", _AN_HOUR.sub(" ", _A_DAY.sub(" ", _plain(text))), flags=re.IGNORECASE)


_ASKED = re.compile(r"\b(?:if|whether)\b|\b(?:would|could|can|will|shall|is|are|does|do) (?:you|we|it|that|this|there|(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|today|\d)", re.IGNORECASE)


def times_set(text: str, now: datetime) -> list[datetime]:
    """The times that it states ("your interview is on Monday at 11"), without those it only asks about ("does Monday at 11 suit you?")."""
    parts = re.split(r"([?!\n]|\.(?!\d))", _plain(text))
    return [t for sentence, end in zip(parts[::2], [*parts[1::2], ""]) if end != "?" and not _ASKED.search(sentence) for t in times_named(sentence, now)]


def day_to_come(text: str, today: date) -> date | None:
    """When "write again later" is: "in March" is its first day, "next month", "in three weeks", "next year". None when nothing of that kind is said."""
    text = text[:LONGEST].lower()
    if days := [d for d in days_named(text, today) if d > today]:
        return days[0] + timedelta(days=bool(re.search(r"\bafter\b", text)))
    if m := re.search(r"\bin (?:about |around )?(a|an|one|two|three|four|six|eight|\d{1,2}) (day|week|month)s?\b", text):
        n = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "six": 6, "eight": 8}.get(m[1]) or int(m[1])
        return today + timedelta(days=n * {"day": 1, "week": 7, "month": 30}[m[2]])
    first = lambda months: date(today.year + (today.month - 1 + months) // 12, (today.month - 1 + months) % 12 + 1, 1)  # noqa: E731
    if m := re.search(rf"\b(?:in|from|after|until|by|around|early|mid|end of|beginning of|start of) ({_M}|sept)[a-z]*\b(?: (20\d\d)\b)?(?! \d)", text):
        day = first((_MONTHS.index(m[1][:3]) + 1 - today.month) % 12 or 12)
        return day.replace(year=int(m[2])) if m[2] and int(m[2]) > day.year else day
    if "next month" in text:
        return first(1)
    if re.search(r"\b(?:next|new) year\b", text):
        return date(today.year + 1, 1, 11)  # when the first week back is over
    return today + timedelta(days=7) if "next week" in text else None


def hide_times(text: str) -> str:
    """Every day with an hour as <time>: for a reader who should not judge them, because they were looked up."""
    out = []
    for part in re.split(r"(?<=[.?!]) +|(\n+)", text[:LONGEST]):
        if part and hours_named(part):
            part = re.sub(r"<time>(?: ?[pa]m)?(?:[\s,–-]*(?:(?:at|on|or|and|from|to|until|the|between)\b)?[\s,–-]*<time>(?: ?[pa]m)?)+", "<time>", _AN_HOUR.sub("<time>", _A_DAY.sub("<time>", _plain(part))))
        out.append(part or "")
    return re.sub(r" ?(\n+) ?", r"\1", " ".join(x for x in out if x))


def times_named(text: str, now: datetime) -> list[datetime]:
    """The times it proposes, "tomorrow at 11" or "4pm GMT on Friday", in your own time zone: each with the day that belongs to it in the same sentence."""
    found = []
    for sentence in re.split(r"[?!\n]|\.(?!\d)", _plain(text)):
        days = [(m, day) for m in _A_DAY.finditer(sentence) if (day := _day(m, now.date()))]
        hours = [(m, at) for m in _AN_HOUR.finditer(sentence) if (at := _hour(m))] if days else []
        hours = [(m, at) for n, (m, at) in enumerate(hours) if not n or not _UNTIL.fullmatch(sentence, hours[n - 1][0].end(), m.start())]  # "from 2 to 3" begins at 2
        day_first = bool(hours) and days[0][0].start() < hours[0][0].start()
        zones = [(m.end(), ZoneInfo(_ZONES[z[1]])) for m, _ in hours if (z := _ZONE.match(sentence, m.end()))]
        for m, at in hours:
            before, after = [d for x, d in days if x.end() <= m.start()], [d for x, d in days if x.start() >= m.end()]
            day = (before[-1] if before else after[0]) if day_first else (after[0] if after else before[-1])  # "Friday at 3 or 4", but "3pm or 4pm on Friday"
            zone = next((z for end, z in zones if end >= m.end()), now.tzinfo)  # "2 to 3 pm GMT" says it once
            found.append(datetime(day.year, day.month, day.day, *at, tzinfo=zone).astimezone(now.tzinfo))
    return [t for t in dict.fromkeys(found) if t > now]


_CLAUSE = re.compile(r"[;?!\n]|\.(?!\d)|\s[—–-]\s|,\s(?=(?:but|could|would|can|how|is|do|so)\b)|\bbut\b", re.IGNORECASE)
_NO = re.compile(r"\b(?:not|cannot|unfortunately|afraid|busy|clash\w*|taken|unable)\b|n['’]t\b", re.IGNORECASE)


def times_offered(text: str, now: datetime) -> list[datetime | None]:
    """The times an answer says yes to or proposes, without those it turns down ("tomorrow at 10:30 does not suit me, could we say 11:00 or 14:00?"). None for an hour whose day is not clear."""
    found, day = [], None
    for clause in _CLAUSE.split(_plain(text)):
        named = [d for m in _A_DAY.finditer(clause) if (d := _day(m, now.date()))]
        here = times_named(clause, now)
        if not named and hours_named(clause):
            here = [t for t in times_named(f"{day:%Y-%m-%d} {clause}", now)] if day else [None]
        day = named[-1] if named else day
        if not _NO.search(clause):
            found += here
    return list(dict.fromkeys(found))


class Times:
    """Your calendar as it is now, for one answer. Raises when it cannot be read."""

    def __init__(self, calendar, now: datetime, held: list[Span] = (), own: set[str] = frozenset()):
        """``held``: times that you offered to somebody else, and that are still open. ``own``: entries of this very conversation: the interview that you say yes to does not make you busy."""
        self._calendar, self.now, self._held, self._own = calendar, now, list(held), own
        taken, full = self._read(f"next {DAYS} days")
        today = now.date()
        known = DAYS if not full else (max(start for start, _ in taken).date() - today).days if taken else 0  # a full page may leave out what comes after it
        self._free = {day: self._gaps(day, taken) for day in (today + timedelta(days=n) for n in range(min(DAYS, known)))}
        self._taken = {day: taken for day in self._free}

    def _read(self, when: str) -> tuple[list[Span], bool]:
        """What takes your time, from and until; and whether the page of events was full."""
        events, taken = self._calendar.events(when, PAGE, self.now)["events"], []
        for e in events:
            try:
                start, end = (x.astimezone(self.now.tzinfo) if x.tzinfo else x.replace(tzinfo=self.now.tzinfo) for x in (datetime.fromisoformat(e["start"]), datetime.fromisoformat(e.get("end") or e["start"])))
            except (KeyError, TypeError, ValueError):
                continue
            if not e.get("free") and e.get("id") not in self._own:
                taken.append((start, max(end, start + timedelta(days=1)) if e.get("all_day") else end))
        return sorted(taken), len(events) >= PAGE

    def _gaps(self, day: date, taken: list[Span]) -> list[Span]:
        at, until = (datetime(day.year, day.month, day.day, hour, tzinfo=self.now.tzinfo) for hour in DAY)
        if day == self.now.date():
            at = max(at, (self.now + timedelta(minutes=59)).replace(minute=0, second=0, microsecond=0))
        gaps = []
        for start, end in sorted([*taken, *self._held]):
            if start < until and end > at:
                gaps.append((at, start))
                at = end
        return [(a, b) for a, b in [*gaps, (at, until)] if b - a >= SHORTEST]

    def _on(self, day: date) -> list[Span]:
        if day not in self._free:
            self._taken[day] = self._read(day.isoformat())[0]
            self._free[day] = self._gaps(day, self._taken[day])
        return self._free[day]

    def fits(self, t: datetime, length: timedelta = SHORTEST) -> bool:
        """You are free then, and it is an hour at which people meet."""
        return any(a <= t and t + length <= b for a, b in self._on(t.date()))

    def clashes(self, start: datetime, end: datetime) -> bool:
        """Something else is in your calendar then."""
        self._on(start.date())
        return any(a < end and b > start for a, b in self._taken[start.date()])

    def text(self, words: str = "") -> str:
        """Your free times in the coming two weeks and on the days that ``words`` name, a line for each: "Thu 24 Dec (tomorrow): 08:00-10:00, 11:00-21:00"; then whether you are free at the
        times they propose."""
        today, near = self.now.date(), list(self._free)
        lines = []
        for day in sorted({*near, *[d for d in days_named(words, today) if d not in near][:3]}):
            away = (day - today).days
            gaps = ", ".join(f"{a:%H:%M}-{b:%H:%M}" for a, b in self._on(day)) or "not free"
            lines.append(f"{day:%a %d %b}{(' (today)', ' (tomorrow)')[away] if away < 2 else ''}: {gaps}")
        for t in times_named(words, self.now)[:4]:
            lines.append(f"They name {t:%a %d %b, %H:%M}: {'you are free then, so say yes' if self.fits(t) else 'you are NOT free then, so say that it does not suit you and offer two other times from this list'}.")
        return "\n".join(lines)
