"""Where a company can be written to, and what it says about itself. (The list itself is read in sheet.py.)

An address comes from your list or from the company's OWN website, where it is published for exactly this. It is never guessed (a wrong
guess bounces, and bounces hurt your own address), and a person's private-looking address found on a page is left alone: only shared ones
like careers@ or hello@ are taken."""

from __future__ import annotations

import html
import re
import urllib.parse
from collections.abc import Set
from concurrent.futures import ThreadPoolExecutor

from app.foundry.webtools import WebError, WebTools, page_text

ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")
_CODED = re.compile(r'(?:data-cfemail="|/cdn-cgi/l/email-protection#)([0-9a-fA-F]{8,400})')
SITE = re.compile(r"^(?:https?://)?(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24})(/\S*)?$", re.IGNORECASE)
FREE = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "icloud.com", "me.com", "proton.me", "protonmail.com",
        "rediffmail.com", "aol.com", "zoho.com", "zohomail.in", "gmx.com", "mail.com", "yandex.com"}
JOBS = ("careers", "career", "jobs", "job", "internships", "internship", "intern", "recruiting", "recruitment", "recruit", "hiring", "talent", "hr", "people", "campus")
OPEN = ("hello", "hi", "hey", "contact", "contactus", "connect", "team", "founders", "info", "office", "mail", "enquiry", "enquiries", "inquiry", "inquiries", "reachus", "getintouch")
TRADE = ("partnerships", "partners", "partnership", "business", "sales", "bd", "marketing", "press")
_JOB_GOAL = re.compile(r"\b(intern\w*|jobs?|roles?|position|hiring|placement|full[- ]time|part[- ]time|vacanc\w*|apply|application|opening|trainee|fresher)\b", re.IGNORECASE)
NOT_A_HOME = re.compile(r"(^|\.)(linkedin|facebook|instagram|twitter|x|youtube|wikipedia|crunchbase|glassdoor|indeed|naukri|ambitionbox|zaubacorp|tofler|justdial|indiamart|bloomberg|"
                         r"pitchbook|tracxn|github|medium|reddit|quora|zoominfo|rocketreach|apollo|signalhire|g2|capterra|trustpilot|google|play|apps|apple)\.", re.IGNORECASE)
_PLAIN = {"pvt", "private", "ltd", "limited", "inc", "llc", "llp", "corp", "corporation", "co", "company", "gmbh", "plc", "the", "and", "of", "group", "india", "technologies", "technology",
          "labs", "lab", "solutions", "systems", "services", "software", "studio", "studios", "global", "international"}
_USEFUL = re.compile(r"career|job|join|hiring|contact|about|work-?with|team|intern", re.IGNORECASE)

class Later(Exception):
    """The web did not answer: worth another try, nothing is known yet."""


def title_of(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ").title()


def wants_a_job(goal: str) -> bool:
    return bool(_JOB_GOAL.search(goal or ""))


def _words(name: str) -> list[str]:
    all_words = re.findall(r"[a-z0-9]+", name.lower())
    return [w for w in all_words if w not in _PLAIN] or all_words


def is_site_of(name: str, domain: str, title: str, text: str) -> bool:
    """The page is this company's own: its name is in the address or the title, all of it."""
    words = _words(name)
    if not words:
        return False
    flat = re.sub(r"[^a-z0-9]", "", domain.rsplit(".", 1)[0].lower())
    if "".join(words) in flat:
        return True
    heading = set(re.findall(r"[a-z0-9]+", f"{title} {text[:600]}".lower()))
    return all(w in heading for w in words) and any(w in flat for w in words)


def _same_house(domain: str, site: str) -> bool:
    strip = lambda d: ".".join(d.split(".")[-3:] if re.search(r"\.(co|com|ac|org|net|gov)\.[a-z]{2}$", d) else d.split(".")[-2:])  # noqa: E731
    return strip(domain) == strip(site)


def shown(markups: list[str]) -> set[str]:
    """Every address on these pages, also those that Cloudflare writes as a code for people's browsers to turn back."""
    out = set()
    for markup in markups:
        out |= {match.lower().strip(".'-") for match in ADDRESS.findall(html.unescape(urllib.parse.unquote(markup)))}
        for code in _CODED.findall(markup):
            key, *letters = bytes.fromhex(code[:len(code) // 2 * 2])
            out |= {match.lower() for match in ADDRESS.findall("".join(chr(x ^ key) for x in letters))}
    return out


def is_shared(address: str) -> bool:
    """careers@ or hello@, not a person's own."""
    return _role_of(address) in (*JOBS, *OPEN, *TRADE)


def instead(markups: list[str], site: str, job: bool, wrong: Set[str]) -> str:
    """Another address that the company publishes for this, or ""."""
    address = pick_address(markups, site, job, wrong)
    return "" if job and _role_of(address) in TRADE else address


def for_jobs(address: str) -> bool:
    return _role_of(address) in JOBS


def pages(web: WebTools, site: str, key: str) -> list[str]:
    """The front page and the ones where addresses stand. Raises WebError when the site does not answer."""
    url, markup = _home(web, site, key)
    return [markup, *(m for m in _pages(web, _links(markup, url, site), key) if m)]


def pick_address(markups: list[str], site: str, job: bool, wrong: Set[str] = frozenset()) -> str:
    """The best shared address the company publishes, or "" when there is none (or only people's own). ``wrong``: known not to work."""
    found = {address: _role_of(address) for address in shown(markups) - wrong if _same_house(address.partition("@")[2], site)}
    order = (*JOBS, *OPEN, *TRADE) if job else (*OPEN, *TRADE, *JOBS)
    ranked = [(order.index(role), len(address), address) for address, role in found.items() if role in order]
    return min(ranked)[2] if ranked else ""


def _role_of(address: str) -> str:
    return re.sub(r"[^a-z]", "", address.partition("@")[0])


def _links(markup: str, base: str, site: str) -> list[str]:
    out = []
    for href, words in re.findall(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", markup, re.S | re.I):
        url = urllib.parse.urljoin(base, html.unescape(href.strip()))
        parts = urllib.parse.urlsplit(url)
        if parts.scheme in ("http", "https") and _same_house(parts.hostname or "", site) and _USEFUL.search(parts.path + " " + re.sub(r"<[^>]+>", "", words)[:60]):
            url = urllib.parse.urlunsplit(parts._replace(fragment="", query=""))
            if url not in out and url.rstrip("/") != base.rstrip("/"):
                out.append(url)
    rank = lambda u: next((i for i, word in enumerate(("career", "job", "contact", "about")) if word in u.lower()), 9)  # noqa: E731
    return sorted(out, key=rank)[:3]


def _home(web: WebTools, domain: str, job: str) -> tuple[str, str]:
    """The front page's address and markup."""
    problem: WebError | None = None
    for url in (f"https://{domain}/", f"https://www.{domain}/" if not domain.startswith("www.") else ""):
        if url:
            try:
                return url, web.markup(url, job)
            except WebError as exc:
                problem = exc
    raise problem or WebError("no answer")


def _words_of(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9+#]+", text.lower()) if len(w) > 2 and w not in ("intern", "internship", "engineer", "developer", "for", "and", "the", "job", "role")]


def about_role(text: str, role: str, size: int = 700) -> str:
    """The part of a careers page that is about this role, or ""."""
    words = _words_of(role)
    if not words:
        return ""
    low, best, at = text.lower(), 0, -1
    for found in re.finditer("|".join(map(re.escape, words)), low):
        score = sum(w in low[max(0, found.start() - 80):found.start() + size - 80] for w in words)
        if score > best:
            best, at = score, max(0, found.start() - 80)
    return text[at:at + size].strip() if best * 2 > len(words) else ""


def _pages(web: WebTools, urls: list[str], key: str) -> list[str]:
    """Several pages at once: on a slow line one after the other took 40 seconds. "" for one that did not come."""
    def one(url: str) -> str:
        try:
            return web.markup(url, key)
        except WebError:
            return ""

    if len(urls) < 2:
        return [one(url) for url in urls]
    with ThreadPoolExecutor(len(urls), thread_name_prefix="xenio-look") as pool:
        return list(pool.map(one, urls))


def company(web: WebTools, name: str, site: str, sure: bool, job: bool, key: str, need_address: bool = True, role: str = "", posting: str = "") -> dict:
    """{"site", "address", "facts", "why", "pages"}: the company's own site, where to write, what it says about itself, and the pages that were read. ``sure``: you gave the site yourself.
    ``role``: what is said about it goes first. ``posting``: the address of the job's own page."""
    page = None
    unreachable = False
    if site:
        try:
            url, markup = _home(web, site, key)
        except WebError as exc:
            unreachable = "could not be reached" in str(exc) or "too long" in str(exc)
        else:
            title, text = page_text(markup)
            if sure or is_site_of(name, site, title, text):
                page = site, url, markup, title, text
    if page is None and not sure:
        try:
            results = web.search(f"{name} official website contact", key)
        except WebError as exc:
            if "nothing was found" in str(exc):
                results = []
            else:
                raise Later(str(exc)) from None
        for r in results[:4]:
            domain = (urllib.parse.urlsplit(r["url"]).hostname or "").lower().removeprefix("www.")
            if not domain or NOT_A_HOME.search(domain) or not is_site_of(name, domain, r["title"], r.get("snippet") or ""):
                continue
            try:
                url, markup = _home(web, domain, key)
            except WebError:
                continue
            title, text = page_text(markup)
            page = domain, url, markup, title, text
            break
    posted = _pages(web, [posting], key)[0] if posting else ""
    job_page = page_text(posted)[1][:1500]
    first = [f"The job posting says:\n{job_page}"] if job_page else []
    if page is None:
        if sure and unreachable and not job_page:
            raise Later("its website did not answer")
        return {"site": site if sure else "", "address": "", "facts": "".join(first), "why": "XENIO did not find its own website", "pages": [posted] if posted else []}
    domain, url, markup, title, text = page
    more = [m for m in _pages(web, _links(markup, url, domain), key) if m]
    texts = [page_text(m)[1] for m in more]
    if role and not job_page and (said := next(filter(None, (about_role(t, role) for t in texts)), "")):
        first = [f"About the role, from its careers page:\n{said}"]
    facts = [*first, f"{title}\n{text[:1800]}", *(t[:700] for t in texts)]
    address = pick_address([markup, *more], domain, job) if need_address else ""
    address = "" if job and _role_of(address) in TRADE else address
    if need_address and not address:  # published, but on another page or by somebody else: still only a shared one at its own domain
        try:
            found = web.search(f"{name} {'careers' if job else 'contact'} email @{domain}", key)
            address = pick_address([f"{r['title']} {r.get('snippet') or ''}" for r in found], domain, job)
        except WebError:
            pass
        address = "" if job and _role_of(address) in TRADE else address
    return {"site": domain, "address": address, "facts": "\n\n".join(facts)[:3800], "why": "" if address or not need_address else "its website shows no shared address",
            "pages": [markup, *more, *([posted] if posted else [])]}
