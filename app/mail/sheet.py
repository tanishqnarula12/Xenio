"""A list of companies the way people keep one: typed in a few lines, or a sheet (Excel or CSV) with a title above it, headings in any words, merged cells
and two addresses in one cell.

What each column holds is read from its heading, else from what stands in it. The page shows it before anything is made of it, and you can say otherwise.
Standard library only: it runs on your Mac and on XENIO Cloud."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from xml.etree import ElementTree

from app.integrations.base import clip
from app.mail import lookup
from app.mail.lookup import ADDRESS, FREE, NOT_A_HOME, SITE, title_of
from app.mail.rules import MailError

MAX_BYTES = 2_500_000
MAX_OPEN = 60_000_000  # what is packed inside: a small file can hold a very large one
MAX_ROWS = 500
MAX_COLUMNS = 40
CELL = 1200  # a job description in a cell is worth having
KINDS = ("company", "person", "title", "address", "role", "site", "note")

_NAMES = {
    "address": "email|emails|e mail|e mails|mail|mails|email address|email addresses|mail address|email id|email ids|mail id|mail ids|e mail id|hr email|hr mail|hr email id|hr mail id|"
               "contact email|recruiter email|work email|official email|company email|email to|to",
    "company": "company|companies|company name|name of company|name of the company|organisation|organization|organisation name|organization name|firm|firm name|startup|startup name|employer|"
               "client|account|account name|business|business name|company organisation|company organization|target company",
    "person": "name|names|hr|hr name|hr names|hr person|hr contact|contact|contact name|contact person|person|person name|full name|first name|recruiter|recruiter name|poc|poc name|spoc|"
              "point of contact|hiring manager|founder|founder name|manager name|name of hr|hr full name|to whom|addressee",
    "last": "last name|surname|family name",
    "title": "title|designation|hr title|hr designation|hr position|their title|their role|contact title|job title of contact|seniority",
    "role": "role|roles|position|positions|job|job role|job position|job title|job profile|profile|opening|openings|post|vacancy|applying for|role applied|role applied for|applied role|applied for|"
            "target role|internship role|role position|open role|open position|role name|position name",
    "site": "website|web site|websites|site|url|web|domain|company website|company site|company url|company domain|homepage|website url|website link|web address",
    "note": "note|notes|comment|comments|remark|remarks|details|about|why|description|job description|jd|requirements|skills|skills required|required skills|tech stack|stack|"
            "about company|about the company|job link|job url|jd link|posting|job posting|role link|careers page|career page",
}
_KIND = {name: kind for kind, names in _NAMES.items() for name in names.split("|")}
_WORKS_THERE = re.compile(r"\b(hr|hrbp|human resources?|talent|recruit\w*|people|acquisition|founder|co-?founder|ceo|cto|coo|chro|vp|president|partner|executive|head|manager|director|lead)\b", re.IGNORECASE)
EXAMPLES = re.compile(r"(^|[@.])example(\.(com|org|net|in))?$", re.IGNORECASE)  # the rows of XENIO's own sample
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


# ---- the file ----

def _text(cell: object) -> str:
    return " ".join(str(cell if cell is not None else "").replace("\u200b", "").replace("\ufeff", "").split())[:CELL]


def _csv(data: bytes) -> list[list[str]]:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")  # how Excel on Windows saves one
    if "\x00" in text[:2000]:
        raise MailError("that file is not a sheet XENIO can read: save it as Excel (.xlsx) or CSV")
    sample = "\n".join(text.splitlines()[:40])
    delimiter = max(("\t", ";", "|", ","), key=lambda d: (sample.count(d), d == ","))
    csv.field_size_limit(1_000_000)
    try:
        return [[_text(cell) for cell in row] for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]
    except csv.Error:
        raise MailError("that sheet could not be read: save it again as Excel (.xlsx) or CSV") from None


def _column(ref: str) -> int:
    at = 0
    for letter in re.match(r"[A-Z]*", ref).group(0):
        at = at * 26 + ord(letter) - 64
    return at - 1


def tabs(data: bytes) -> list[tuple[str, list[list[str]]]]:
    """An Excel file, each tab: its name and its cells as text. Merged cells hold the text in every one of them."""
    try:
        book = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in book.infolist()) > MAX_OPEN:
            raise MailError("that sheet is too large: at most 500 companies at a time")
        names = set(book.namelist())
        read = lambda name: ElementTree.fromstring(book.read(name))  # noqa: E731
        links = lambda name: {r.get("Id"): r.get("Target") or "" for r in read(name)} if name in names else {}  # noqa: E731
        shared = ["".join(t.text or "" for t in si.iter(_NS + "t") if t is not None) for si in read("xl/sharedStrings.xml").findall(_NS + "si")] if "xl/sharedStrings.xml" in names else []
        targets = links("xl/_rels/workbook.xml.rels")
        found = []
        for sheet in read("xl/workbook.xml").iter(_NS + "sheet"):
            target = targets.get(sheet.get(_LINK), "").lstrip("/")
            path = target if target.startswith("xl/") else f"xl/{target}"
            if path not in names or sheet.get("state") in ("hidden", "veryHidden"):
                continue
            folder, file = path.rsplit("/", 1)
            found.append((str(sheet.get("name") or ""), _tab(read(path), shared, links(f"{folder}/_rels/{file}.rels"))))
        return found
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError, IndexError, RuntimeError):
        raise MailError("that sheet could not be read: open it, save it as Excel (.xlsx) or CSV, and try again") from None


def _tab(root: ElementTree.Element, shared: list[str], links: dict) -> list[list[str]]:
    cells: dict[tuple[int, int], str] = {}
    number = 0
    for row in root.iter(_NS + "row"):
        number = int(row.get("r") or number + 1)
        if number > 20_000:
            break
        at = -1
        for c in row.findall(_NS + "c"):
            at = _column(c.get("r")) if c.get("r") else at + 1
            if at >= MAX_COLUMNS:
                break
            kind, value = c.get("t"), c.findtext(_NS + "v")
            if kind == "s" and value is not None:
                text = shared[int(value)]
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(_NS + "t"))
            elif kind == "e":
                text = ""  # "#REF!"
            else:
                text = value or ""
                if re.fullmatch(r"-?\d+\.0+", text):
                    text = text.split(".")[0]
            if text := _text(text):
                cells[number, at] = text
    for link in root.iter(_NS + "hyperlink"):  # a name that opens a new email
        target = links.get(link.get(_LINK), "")
        place = re.fullmatch(r"([A-Z]+)(\d+)", str(link.get("ref") or ""))
        if place and target.lower().startswith("mailto:") and (found := ADDRESS.search(target)):
            key = int(place[2]), _column(place[1])
            if not ADDRESS.search(cells.get(key, "")):
                cells[key] = f"{cells.get(key, '')} {found.group(0)}".strip()
    for merged in root.iter(_NS + "mergeCell"):
        ends = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", str(merged.get("ref") or ""))
        if ends and ends[1] == ends[3] and (text := cells.get((int(ends[2]), _column(ends[1])))):  # one company for several people
            for r in range(int(ends[2]) + 1, min(int(ends[4]), int(ends[2]) + MAX_ROWS) + 1):
                cells.setdefault((r, _column(ends[1])), text)
    if not cells:
        return []
    rows, width = sorted({r for r, _ in cells}), max(c for _, c in cells) + 1
    return [[cells.get((r, c), "") for c in range(width)] for r in rows]


# ---- what is what ----

def kind_of(heading: str) -> str:
    """What a column with this heading holds, or "" when that says nothing."""
    said = " ".join(re.sub(r"\(.*?\)|[^a-z0-9 ]+", " ", heading.lower().replace("'s", "")).split())
    said = re.sub(r"^(s no|sno|sr no|no|the|your|their) ", "", said)
    return _KIND.get(said, "")


def _share(cells: list[str], test) -> float:
    full = [c for c in cells if c]
    return sum(bool(test(c)) for c in full) / len(full) if full else 0.0


def _belongs(rows: list[list[str]], at: int, mail: int) -> tuple[float, float]:
    """How often the words of this column stand in the address's domain (a company), and before its @ (a person)."""
    there, before, n = 0, 0, 0
    for row in rows:
        found = ADDRESS.search(row[mail])
        words = [w for w in re.findall(r"[a-z]+", row[at].lower()) if len(w) > 2]
        if not found or not words:
            continue
        local, _, domain = found.group(0).lower().partition("@")
        if domain in FREE:
            continue
        n += 1
        there += words[0] in domain or "".join(words) in domain.replace("-", "")
        before += any(w in local for w in words)
    return (there / n, before / n) if n else (0.0, 0.0)


def _heads(rows: list[list[str]]) -> tuple[int, list[str]]:
    """The line with the headings (0: there is none, and the first line is a company) and what each column holds."""
    best, at = 0, 0
    for i, row in enumerate(rows[:15]):
        found = sum(bool(kind_of(c)) for c in row) if not any(ADDRESS.search(c) for c in row) else 0
        if found > best:
            best, at = found, i
    if best >= 2 or (best == 1 and sum(bool(c) for c in rows[at]) == 1 and len(rows) > at + 1):
        return at + 1, [kind_of(c) for c in rows[at]]
    return 0, []


def _kinds(rows: list[list[str]], heads: list[str]) -> list[str]:
    width = max(map(len, rows), default=0)
    column = lambda i: [row[i] for row in rows]  # noqa: E731
    kinds = [heads[i] if i < len(heads) else "" for i in range(width)]
    seen: set[str] = set()
    for i, kind in enumerate(kinds):
        if kind == "last":
            continue
        if kind in seen and kind != "note" or kind == "address" and not any(ADDRESS.search(c) for c in column(i)) or kind and not any(column(i)):
            kinds[i] = ""  # "Email" twice (the second is often "email sent?"), or an empty column
        elif kind == "role" and _share(column(i), _WORKS_THERE.search) > 0.6 and not any(lookup.wants_a_job(c) for c in column(i)):
            kinds[i] = "title"  # what they are there: "HR Manager"
        elif kind == "title" and _share(column(i), _WORKS_THERE.search) < 0.4:
            kinds[i] = "role"
        seen.add(kinds[i])
    free = [i for i in range(width) if not kinds[i] and any(column(i))]
    if "address" not in kinds and (found := [i for i in free if _share(column(i), ADDRESS.search) > 0.5]):
        kinds[found[0]] = "address"
    mail = kinds.index("address") if "address" in kinds else -1
    if heads and "company" not in kinds and "person" in kinds:  # a column called "Name"
        at = kinds.index("person")
        there, before = _belongs(rows, at, mail) if mail >= 0 else (1.0, 0.0)
        if there > before:
            kinds[at] = "company"
    if not heads:
        texts = [i for i in range(width) if not kinds[i] and _share(column(i), lambda c: re.search(r"[A-Za-z]{2}", c)) > 0.6]
        if "site" not in kinds and (found := [i for i in texts if _share(column(i), SITE.match) > 0.6]):
            kinds[found[0]] = "site"
        texts = [i for i in texts if not kinds[i]]
        if mail >= 0 and texts:
            marks = {i: _belongs(rows, i, mail) for i in texts}
            company = max(texts, key=lambda i: (marks[i][0], -i))
            person = max((i for i in texts if i != company), key=lambda i: (marks[i][1], -i), default=None)
            kinds[company] = "company"
            if person is not None and (marks[person][1] > 0.3 or len(texts) == 2):
                kinds[person] = "person"
        elif texts:
            kinds[texts[0]] = "company"
        for i in texts:
            if not kinds[i]:
                kinds[i] = "role" if "role" not in kinds and _share(column(i), lookup.wants_a_job) > 0.4 else "note" if "note" not in kinds else ""
    return kinds


def understand(rows: list[list[str]]) -> dict:
    """{"columns": [{"title", "kind"}], "rows": [[text]]}: lines without anything, repeated headings and serial numbers left out."""
    rows = [row for row in rows if any(row)]
    if not rows:
        raise MailError("that sheet is empty")
    width = min(MAX_COLUMNS, max(map(len, rows)))
    rows = [(row + [""] * width)[:width] for row in rows]
    start, heads = _heads(rows)
    titles = rows[start - 1] if start else []
    body = [row for row in rows[start:] if row != titles]
    if not body:
        raise MailError("that sheet has headings, but no companies under them")
    kinds = _kinds(body, heads)
    if "last" in kinds:
        last = kinds.index("last")
        if "person" in kinds:
            first = kinds.index("person")
            for row in body:
                row[first] = f"{row[first]} {row[last]}".strip()
        kinds[last] = "" if "person" in kinds else "person"
    if "company" in kinds and "address" in kinds:  # the company stands only at the first of its people
        company, mail, before = kinds.index("company"), kinds.index("address"), ("", "")
        for row in body:
            found = ADDRESS.search(row[mail])
            domain = found.group(0).lower().partition("@")[2] if found else ""
            if not row[company] and domain and domain == before[1] and domain not in FREE:
                row[company] = before[0]
            before = row[company], domain or (before[1] if row[company] == before[0] else "")
    keep = [i for i in range(width) if kinds[i] or (i < len(titles) and titles[i] or not titles) and any(row[i] for row in body)]
    return {"columns": [{"title": titles[i] if titles else "", "kind": kinds[i]} for i in keep], "rows": [[row[i] for i in keep] for row in body]}


def read(name: str, data: bytes) -> dict:
    """``understand`` for a file, with "name", "tab" (when it has several), "left_out" (rows past the limit) and "examples" (the sample's own rows, left out too)."""
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if len(data) > MAX_BYTES:
        raise MailError("that file is too large: a sheet of at most 2.5 MB")
    if suffix == "numbers":
        raise MailError("XENIO cannot open a Numbers file: in Numbers choose File, Export To, Excel, and add that one")
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise MailError("that is an old Excel file or a locked one: save it as .xlsx without a password")
    if data[:2] == b"PK":
        full = [(tab, rows) for tab, rows in tabs(data) if any(map(any, rows))]
        if not full:
            raise MailError("that sheet is empty")
    else:
        full = [("", _csv(data))]
    got = pick(full, name)
    return got if len(full) > 1 else {**got, "tab": ""}


def fits(rows: list[list[str]]) -> bool:
    """Its headings name companies, addresses or websites, and something stands under them."""
    rows = [r for r in rows if any(r)]
    start, heads = _heads(rows)
    return len(rows) > start and bool({"company", "address", "site"} & set(heads))


def pick(full: list[tuple[str, list[list[str]]]], name: str, wanted: str = "", sure: bool = False, limit: int = MAX_ROWS) -> dict:
    """The tab with the companies in it, understood. ``wanted``: the one you pointed at, taken when it has headings for them; ``sure``: taken in any case."""
    def weight(rows: list[list[str]]) -> tuple:
        return sum(bool(ADDRESS.search(c)) for row in rows for c in row), _heads([r for r in rows if any(r)])[0] > 0, len(rows)

    tab, rows = next((t for t in full if wanted and t[0] == wanted and (sure or fits(t[1]))), None) or max(full, key=lambda t: weight(t[1]))
    got = understand(rows)
    real = [row for row in got["rows"] if not any(EXAMPLES.search(word) for c in row for word in [*ADDRESS.findall(c), re.sub(r"^https?://(www\.)?|/.*$", "", c)])]
    if not real:
        raise MailError("only the example rows are in it: put your own companies under the headings")
    return {**got, "name": name[-80:], "tab": tab, "rows": real[:limit], "left_out": max(0, len(real) - limit), "examples": len(got["rows"]) - len(real)}


# ---- the sample you can fill in ----

SAMPLE = [["Company", "Contact name", "Email", "Role", "Website", "Note"],
          ["Acme Software (example)", "Priya Sharma", "priya@acme.example", "Backend intern", "acme.example", "Met their team at the college fest"],
          ["Bolt Labs (example)", "", "careers@bolt.example", "Data analyst intern", "", ""],
          ["Cedar Health (example)", "", "", "", "cedar.example", "XENIO looks for the address on their website"]]
HOW = [["Column", "Needed?", "What to put there"],
       ["Company", "Yes", "The company's name. This alone is enough: XENIO then looks for its website and a shared address there."],
       ["Contact name", "No", "The HR person or whoever you write to. The letter greets them by name."],
       ["Email", "No, but it is surer", "Their address. Two addresses in one cell are fine: the second is only written to if the first does not answer."],
       ["Role", "No, but letters get better", "The job this letter is about. XENIO picks what fits it from your resume and projects."],
       ["Website", "No", "The company's own website. XENIO reads it to write something true about them."],
       ["Note", "No", "Anything this letter should know, or a link to the job posting."],
       ["", "", "The order of the columns does not matter, other headings (HR Name, Mail ID, Position) are understood too, and more columns do no harm."],
       ["", "", f"Up to {MAX_ROWS} companies in one sheet. The three example rows are left out by themselves."]]


# ---- who to write to ----

_NOBODY = set("hr human resource resources hiring recruiter recruiters recruiting recruitment talent team manager department dept desk admin support info contact contacts career careers the of and to whom it "
              "may concern acquisition people office head sir madam mam maam dear na none nil unknown not known found available tbd".split())
_EMPTY = re.compile(r"^(n/?a|none|nil|null|unknown|tbd|not (known|found|available|applicable)|[-–—.?_*/ ]*)$", re.IGNORECASE)
_TITLES = re.compile(r"^(mr|mrs|ms|miss|dr|prof|shri|smt|er)\b\.?\s*", re.IGNORECASE)
_POSTING = re.compile(r"https?://[^\s,;|<>\"]+", re.IGNORECASE)
_JOB_PATH = re.compile(r"job|career|opening|position|vacanc|role|apply|intern|hiring", re.IGNORECASE)
LIMITS = {"company": 120, "person": 80, "title": 80, "role": 160, "note": CELL}


def _person(cell: str) -> str:
    """A name fit for a greeting, or "" when it is only "HR Team"."""
    name = " ".join(re.sub(r"\(.*?\)|\[.*?\]", " ", cell).split())
    name = _TITLES.sub("", name).strip(" -–,.")
    words = re.findall(r"[^\W\d_]+", name.lower())
    if not words or _EMPTY.match(name) or all(w in _NOBODY for w in words) or ADDRESS.search(name):
        return ""
    return name.title() if name == name.upper() or name == name.lower() else name


def key(one: dict) -> str:
    """What tells a row of a sheet from every other one: whom it writes to, else which company."""
    return one["address"] or f"{one['company'].lower()}|{one['site']}"


def people(kinds: list[str], rows: list[list[str]], limit: int = MAX_ROWS) -> list[dict]:
    """One person at one company in each: {"company", "person", "title", "address", "role", "site", "note"}. Two addresses in one cell are two people."""
    out, seen = [], set()
    for row in rows:
        one = dict.fromkeys(KINDS, "")
        for kind, cell in zip(kinds, row):
            cell = _text(cell)
            if kind in one and not _EMPTY.match(cell):
                one[kind] = f"{one[kind]} {cell}".strip() if kind == "note" else one[kind] or cell
        addresses = list(dict.fromkeys(a.lower().strip(".'") for a in ADDRESS.findall(one["address"]))) or [""]
        site = SITE.match(one["site"])
        if site and site[2] and _JOB_PATH.search(site[2]):  # the link of the job itself: worth reading
            one["note"] = f"{one['note']} {one['site']}".strip()
        one["site"] = site[1].lower() if site and not NOT_A_HOME.search(site[1]) else ""
        if typed := SITE.match(one["company"]):  # "Booking.com" is a name and a website, "https://acme.com/about" only a website
            one["site"] = one["site"] or typed[1].lower()
            if typed[2] or re.match(r"https?:|www\.", one["company"], re.IGNORECASE):
                one["company"] = title_of(typed[1].lower())
        domain = next((a.split("@")[1] for a in addresses if a and a.split("@")[1] not in FREE), "")
        one["company"] = one["company"] or (title_of(one["site"]) if one["site"] else title_of(domain) if domain else _person(one["person"]) or addresses[0])
        if not one["company"]:
            continue
        names = re.split(r"\s*(?:/|&|;|\||\band\b|,)\s*", one["person"]) if len(addresses) > 1 else [one["person"]]
        for i, address in enumerate(addresses):
            key = address or (one["company"].lower(), one["site"])
            if key in seen:
                continue
            seen.add(key)
            name = names[i] if len(names) == len(addresses) else one["person"] if i == 0 and len(names) == 1 else ""
            out.append({**{k: clip(v, LIMITS.get(k, 200)) for k, v in one.items()}, "address": address, "person": clip(_person(name), 80)})
    return out[:limit]


def parse_list(text: str) -> list[dict]:
    """Names, websites, addresses, or a table with or without headings: one company on each line, in the order they stand."""
    lines = [line.strip() for line in str(text or "").replace("\r", "\n").split("\n")]
    lines = [re.sub(r"^\s*(?:[-*•]|\d{1,3}[.)])\s+", "", line) for line in lines if line.strip(" ,;|\t")]
    if not lines:
        return []
    counts = {d: sum(line.count(d) for line in lines) for d in ("\t", ";", "|", ",")}
    delimiter = next((d for d in ("\t", ";", "|") if counts[d] >= len(lines) * 0.6), ",")
    rows = [[_text(cell) for cell in row] for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)]
    heads = [kind_of(cell) for cell in rows[0]]
    if len(rows) > 1 and not any(ADDRESS.search(c) for c in rows[0]) and (sum(map(bool, heads)) >= 2 or len(heads) == 1 and heads[0]):
        got = understand(rows)
        return people([c["kind"] for c in got["columns"]], got["rows"])
    return people(list(KINDS), [_typed(row) for row in rows])


def _typed(row: list[str]) -> list[str]:
    """One line without headings, in the order of KINDS: the address and the website are known by their looks, then the company, the person, and the rest is a note."""
    found, free = dict.fromkeys(KINDS, ""), []
    for cell in filter(None, row):
        address = ADDRESS.search(cell)
        if address and not found["address"]:
            found["address"] = address[0]
            free += [" ".join(rest.split())] if (rest := re.sub(r"[<>()\[\]:]", " ", cell.replace(address[0], " ")).strip(" -–,")) else []
        elif SITE.match(cell) and not found["site"]:
            found["site"] = cell
        else:
            free.append(cell)
    if found["address"] and found["address"].split("@")[1].lower() not in FREE and len(free) == 1 and len(row) == 1:  # "Priya Sharma <priya@acme.com>"
        found["person"] = free.pop(0)
    for key in ("company", "person"):
        if free and not found[key]:
            found[key] = free.pop(0)
    found["note"] = " ".join(free)
    return [found[k] for k in KINDS]


def as_list(rows: list[dict]) -> str:
    """The same people as text again, which ``parse_list`` reads: how a list made on the Mac reaches XENIO Cloud."""
    out = io.StringIO()
    table = csv.writer(out, lineterminator="\n")
    table.writerow(["company", "contact name", "designation", "email", "role", "website", "note"])
    table.writerows([r.get(k) or "" for k in KINDS] for r in rows)
    return out.getvalue()


def posting(note: str) -> str:
    """The link of a job's own page in a note, if it is one that programs may read (LinkedIn and the job boards say no)."""
    for found in _POSTING.findall(note or ""):
        url = found.rstrip(").,;'\"")
        host = re.sub(r"^https?://(www\.)?|[/:?#].*$", "", url.lower())
        if not NOT_A_HOME.search(host):
            return url
    return ""


if __name__ == "__main__":  # python -m app.mail.sheet ui/public/xenio-companies.xlsx
    import sys
    from pathlib import Path

    from app.foundry.deliverables import make_spreadsheet

    print(make_spreadsheet(Path(sys.argv[1]), [{"name": "Companies", "rows": SAMPLE}, {"name": "How to fill it in", "rows": HOW}])["ok"])
