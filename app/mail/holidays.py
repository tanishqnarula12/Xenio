"""Days on which no company reads a first letter: the public holidays of the country you live in, from Google's own public list. It is read once a week, needs no sign-in and says nothing about you.

What stands in this file is used when that list cannot be read. Standard library only."""

from __future__ import annotations

import logging
import re
import urllib.request
from collections.abc import Callable
from datetime import date, datetime, timedelta

log = logging.getLogger("xenio.mail")

URL = "https://calendar.google.com/calendar/ical/{country}%23holiday%40group.v.calendar.google.com/public/basic.ics"
READ_AGAIN, TRY_AGAIN = 7 * 86400, 6 * 3600
LONGEST = 4_000_000
INDIA = "en.indian"
# the clock you live by tells the country; elsewhere only New Year's Day is known
_COUNTRIES = {"Asia/Kolkata": INDIA, "Asia/Calcutta": INDIA, "Europe/London": "en.uk", "Europe/Berlin": "en.german", "Asia/Singapore": "en.singapore", "Asia/Dubai": "en.ae",
              **dict.fromkeys(("America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles", "America/Phoenix"), "en.usa"),
              **dict.fromkeys(("America/Toronto", "America/Vancouver", "America/Edmonton", "America/Winnipeg", "America/Halifax"), "en.canadian"),
              **dict.fromkeys(("Australia/Sydney", "Australia/Melbourne", "Australia/Brisbane", "Australia/Perth", "Australia/Adelaide"), "en.australian")}
EVERYWHERE = {"01-01": "New Year's Day"}
FIXED = {INDIA: {"01-26": "Republic Day", "08-15": "Independence Day", "10-02": "Gandhi Jayanti", "12-25": "Christmas"}}
MOVING = {INDIA: {"2027-03-10": "Eid", "2027-03-22": "Holi", "2027-03-26": "Good Friday", "2027-04-15": "Rama Navami", "2027-04-19": "Mahavir Jayanti", "2027-05-17": "Bakrid", "2027-05-20": "Buddha Purnima",
                  "2027-06-16": "Muharram", "2027-08-25": "Janmashtami", "2027-10-09": "Dussehra", "2027-10-29": "Diwali"}}


def country(zone: str, now: datetime) -> str:
    offset = now.utcoffset()
    return _COUNTRIES.get(zone) or (INDIA if not zone and offset == timedelta(hours=5, minutes=30) else "")


def fetch(where: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(URL.format(country=where), headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:  # noqa: S310 - a fixed address
        return r.read(LONGEST).decode("utf-8", "replace")


def read(text: str, since: date) -> dict[str, str]:
    """{"2027-03-22": "Holi"}: the public holidays in Google's list, not the days that are only marked in it ("Observance")."""
    out: dict[str, str] = {}
    for event in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", re.sub(r"\r?\n[ \t]", "", text), re.DOTALL):
        day, name, kind = (re.search(p, event) for p in (r"DTSTART;VALUE=DATE:(\d{4})(\d\d)(\d\d)", r"SUMMARY:([^\r\n]*)", r"DESCRIPTION:Public holiday\b(?! in )"))
        if not (day and name and kind):
            continue
        at = "-".join(day.groups())
        if since.isoformat() <= at:
            title = re.sub(r"\s*\(.*?\)|\\", "", name[1]).split("/")[0].strip()[:40]
            out.setdefault(at, title or "a holiday")
    return dict(sorted(out.items())[:80])


class Holidays:
    def __init__(self, store, now: Callable[[], datetime]):
        self.store, self.now = store, now

    def _where(self) -> str:
        return country(self.store.settings()["tz"], self.now())

    def name(self, day: date) -> str:
        """What holiday that is, or ""."""
        where, iso = self._where(), day.isoformat()
        kept = self.store.get("holidays") or {}
        listed = kept.get("days", {}) if kept.get("country") == where else {}
        return listed.get(iso) or FIXED.get(where, {}).get(iso[5:]) or EVERYWHERE.get(iso[5:]) or ("" if listed and iso <= max(listed) else MOVING.get(where, {}).get(iso, ""))

    def look(self) -> None:
        """Google's list once more, when the kept one is a week old. Called where waiting for the network holds nobody up."""
        where, at = self._where(), self.now()
        kept = self.store.get("holidays") or {}
        if not where or kept.get("country") == where and at.timestamp() < kept["next"]:
            return
        try:
            days = read(fetch(where), at.date() - timedelta(days=1))
        except (OSError, ValueError) as exc:
            log.info("The list of holidays could not be read: %s", type(exc).__name__)
            days = {}
        old = kept.get("days", {}) if kept.get("country") == where else {}
        self.store.put("holidays", {"country": where, "days": days or old, "next": at.timestamp() + (READ_AGAIN if days else TRY_AGAIN)})
