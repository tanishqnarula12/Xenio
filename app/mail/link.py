"""A Google Sheet that a campaign follows: you paste its link once, and whoever fills it (you, a friend, another assistant on Mondays) only adds rows.

XENIO opens it with the permission to look at sheets (never to change one), or without any when everybody with the link may see it. Which of
its rows are new is decided in app/mail/outreach.py. Standard library only: it runs on your Mac and on XENIO Cloud."""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request

from app.integrations.base import IntegrationError, clip
from app.integrations.google import SHEETS_SCOPE
from app.mail import sheet
from app.mail.rules import MailError

API = "https://sheets.googleapis.com/v4/spreadsheets"
LINK = re.compile(r"(?:https?://)?docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})[^\s,;|<>\"']*", re.IGNORECASE)
MAX_TABS = 8
DEEP = 3000  # rows looked at: such a sheet grows every week
TIMEOUT = 25


class Locked(MailError):
    """Only you can change that: XENIO was never allowed to look at sheets."""


class _InsideGoogle(urllib.request.HTTPRedirectHandler):
    """The sign-in that goes with the question is shown to Google only."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        at = urllib.parse.urlsplit(newurl)
        host = at.hostname or ""
        if at.scheme != "https" or not host.endswith((".google.com", ".googleusercontent.com")):
            raise urllib.error.HTTPError(newurl, 403, "it leads away from Google", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


URLOPEN = urllib.request.build_opener(_InsideGoogle).open  # replaced in tests


def find(text: object) -> tuple[str, str, str] | None:
    """(the link as it stands there, the sheet, its tab or "") of the first Google Sheet named in a text."""
    found = LINK.search(str(text or ""))
    if not found:
        return None
    tab = re.search(r"[#?&]gid=(\d+)", found[0])
    return found[0], found[1], tab[1] if tab else ""


def address(doc: str, gid: str = "") -> str:
    return f"https://docs.google.com/spreadsheets/d/{doc}/edit" + (f"#gid={gid}" if gid else "")


def allowed(client) -> bool:
    return client is not None and client.auth.has_scope(SHEETS_SCOPE)


def read(client, doc: str, gid: str = "", sure: bool = False) -> dict:
    """What ``sheet.read`` gives, for the tab with the companies in it, and "gid": that tab. ``client``: app.integrations.google.GoogleClient, or None.
    ``sure``: this tab and no other. Raises MailError for what only you can put right, IntegrationError when Google cannot be reached."""
    name, found = _with_permission(client, doc, gid, sure and bool(gid)) if allowed(client) else _handed_out(None, doc, gid, sure)
    full = [(tab, rows) for _, tab, rows in found if any(map(any, rows))]
    if not full:
        raise MailError("that sheet is empty")
    wanted = next((tab for number, tab, _ in found if number == gid), "") if gid else ""
    got = sheet.pick(full, name, wanted, sure, DEEP)
    return {**got, "gid": next((number for number, tab, _ in found if tab == got["tab"]), gid)}


def _with_permission(client, doc: str, gid: str, sure: bool) -> tuple[str, list[tuple[str, str, list[list[str]]]]]:
    try:
        book = client.get(f"{API}/{doc}", {"fields": "properties.title,sheets.properties(sheetId,title,hidden,sheetType)"})
        tabs = [x["properties"] for x in book.get("sheets") or [] if not x["properties"].get("hidden") and x["properties"].get("sheetType", "GRID") == "GRID"]
        if sure:
            tabs = [x for x in tabs if str(x.get("sheetId", 0)) == gid]
            if not tabs:
                raise MailError("the tab with the companies is not in that sheet any more: paste the link again")
        tabs = sorted(tabs, key=lambda x: str(x.get("sheetId", 0)) != gid)[:MAX_TABS]
        ranges = ["'" + str(x["title"]).replace("'", "''") + f"'!A1:AN{DEEP}" for x in tabs]
        values = client.get(f"{API}/{doc}/values:batchGet", {"ranges": ranges, "fields": "valueRanges.values"}).get("valueRanges") or [] if ranges else []
    except IntegrationError as exc:
        why = str(exc)
        if "HTTP 403" in why and re.search(r"disabled|has not been used", why):  # the project of your sign-in never used this service
            try:
                return _handed_out(client, doc, gid, sure)
            except MailError:
                project = str((client.auth.load() or {}).get("client_id", "")).split("-")[0]
                raise MailError("Google's service for sheets is still off in your Google project: open "
                                f"https://console.cloud.google.com/apis/library/sheets.googleapis.com?project={project} and press Enable, then try again in a minute") from None
        if "HTTP 403" in why or "HTTP 404" in why:
            raise MailError(f"{(client.auth.load() or {}).get('account') or 'your Google account'} cannot open that sheet: check the link, or share the sheet with that address") from None
        if "HTTP 400" in why:
            raise MailError("that is an Excel file kept in Drive: open it, choose File, Save as Google Sheets, and paste the link of the new one") from None
        raise
    rows = [[[sheet._text(str(cell)) for cell in row] for row in (v.get("values") or [])] for v in values]
    return str((book.get("properties") or {}).get("title") or "Google Sheet"), [(str(x.get("sheetId", 0)), str(x["title"]), r) for x, r in zip(tabs, rows)]


def _handed_out(client, doc: str, gid: str, sure: bool) -> tuple[str, list[tuple[str, str, list[list[str]]]]]:
    name, found = _exported(client, doc, gid)
    if gid and not sure and not sheet.fits(found[0][2]):  # the link was copied while another tab was open
        first = _exported(client, doc, "")[1]
        return name, first if sheet.fits(first[0][2]) else found
    return name, found


def _exported(client, doc: str, gid: str) -> tuple[str, list[tuple[str, str, list[list[str]]]]]:
    """One tab as Google hands it out for downloading."""
    url = f"https://docs.google.com/spreadsheets/d/{doc}/export?format=csv" + (f"&gid={gid}" if gid else "")
    try:
        with URLOPEN(urllib.request.Request(url, headers={"Authorization": f"Bearer {client.auth.access_token()}"} if client else {}), timeout=TIMEOUT) as answer:
            kind, data = str(answer.headers.get("Content-Type") or ""), answer.read(sheet.MAX_BYTES + 1)
            file = re.search(r"filename\*=UTF-8''([^;]+)", str(answer.headers.get("Content-Disposition") or ""))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise Locked("XENIO may not open that sheet yet: allow it once, on Google's own page") from None
        if exc.code in (400, 404, 410):
            raise MailError("there is no sheet behind that link: copy it again from the top of the page") from None
        raise IntegrationError(f"Google did not hand out the sheet (HTTP {exc.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise IntegrationError(f"Could not reach Google ({clip(getattr(exc, 'reason', exc), 80)}).") from None
    if "html" in kind:  # Google's sign-in page
        raise Locked("XENIO may not open that sheet yet: allow it once, on Google's own page")
    if len(data) > sheet.MAX_BYTES:
        raise MailError("that sheet is too large: at most 2.5 MB")
    name, _, tab = urllib.parse.unquote(file[1]).removesuffix(".csv").rpartition(" - ") if file else ("", "", "")
    return name or "Google Sheet", [(gid, tab, sheet._csv(data))]
