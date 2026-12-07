"""Pictures from the web for an answer: a real diagram or photo when seeing it teaches more than words (2026-12-07: "get
the photos from online ... where required").

The model never writes an address. It writes what to look for (an ``images`` block in its answer); this module asks
Wikimedia Commons and Openverse (WordPress's search of Creative Commons pictures from Flickr, museums and others), both
free with no key, and both holding openly licensed pictures with their author and licence. So a picture is never
invented, and each one shows where it came from. Google's and Bing's image APIs are closed to new users (2026-12-07).

The page cannot fetch other sites (its Content-Security-Policy allows only XENIO itself), so the bytes come through
here. That is not a way to fetch any address: a picture is asked for by the id this module gave it, and only an address
Commons itself returned, on Wikimedia's own image hosts, or Openverse's own copy of a picture it found, is ever fetched,
over https. Sizes and counts are capped.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from urllib.parse import urlsplit

import httpx

API = "https://commons.wikimedia.org/w/api.php"
HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
OPENVERSE = "https://api.openverse.org/v1/images/"
OPENVERSE_HOST = "api.openverse.org"
OPENVERSE_WAIT = 3.0    # seconds it may add to a search
OPENVERSE_REST = 300.0  # after it fails or is slow, Commons alone for this long
OPENVERSE_THUMB = re.compile(r"/v1/images/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/thumb/")
AGENT = "XENIO/1.0 (personal assistant; picture lookup for answers)"
WIDTH = 960
PER_QUERY = 3
MAX_QUERY = 120
MAX_BYTES = 6 * 1024 * 1024
KEEP_PICTURES = 60  # bytes kept in memory, most recent
KEEP_SEARCHES = 200
TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
STOP = {"a", "an", "the", "of", "in", "on", "for", "and", "or", "to", "with", "how", "what", "diagram", "image", "picture",
        "photo", "chart", "illustration", "structure", "process", "figure", "showing", "flow", "flowchart", "svg", "png"}
# Another language's copy of the same diagram ("AES-SubBytes-ar.svg"): the English one is wanted.
OTHER_LANGUAGE = re.compile(r"[-_ (](ar|de|fr|es|it|ru|zh|ja|pt|pl|nl|fa|he|uk|ko|cs|hu|sv|tr|vi|id|ca|el|ro|fi|da|no|th|bg|sr|hr|sk|sl|lt|lv|et|hi|bn|ta|ur|az|syc|ka|hy|eu|gl|ms|sq|mk|be|kk|uz|tl|sw|af|cy|ga|is|eo|ast|ar1)[-_ .)]",
                            re.IGNORECASE)


LANGUAGE_NAME = re.compile(r"\b(?:in|auf)\s+(?:arabic|german|french|spanish|italian|russian|chinese|japanese|portuguese|polish|dutch|persian|"
                           r"hebrew|ukrainian|korean|czech|hungarian|swedish|turkish|greek|catalan|romanian|hindi|deutsch)\b|\b(?:deutsch|fran[cç]ais|espa[nñ]ol)\b",
                           re.IGNORECASE)
# Not shown unasked in a lesson: a body opened up, a wound, a corpse.
GRAPHIC = re.compile(r"\b(?:autops\w*|cadaver\w*|corpse\w*|dissect\w*|gore|wound\w*|injur\w*|surgery|surgical|necrop\w*|dead|death|"
                     r"execution|nude|naked|graphic)\b", re.IGNORECASE)


def _licence(row: dict) -> str:
    """Openverse's licence code as people write it: "by-sa", "2.0" -> "CC BY-SA 2.0"."""
    code, version = str(row.get("license") or "").lower(), str(row.get("license_version") or "")
    if code == "pdm":
        return "Public domain"
    if code == "cc0":
        return "CC0"
    return f"CC {code.upper()} {version}".strip() if code else ""


class WebImageError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1]


def relevance(query: str, title: str) -> float:
    """How much of what was asked for the file's name holds (0..1): Commons' own search also returns pages that only
    mention a word somewhere, like a Roman diploma for "AES SubBytes"."""
    wanted = set(_words(query))
    if not wanted:
        return 0.0
    name = re.sub(r"[^a-z0-9]+", " ", title.lower())
    squashed = name.replace(" ", "")
    return sum(1 for w in wanted if re.search(rf"\b{re.escape(w)}", name) or (len(w) >= 5 and w in squashed)) / len(wanted)


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()[:160]


class WebImages:
    def __init__(self, client: httpx.Client | None = None, clock=time.monotonic):
        self._client = client
        self._clock = clock
        self._lock = threading.Lock()
        self._found: OrderedDict[str, dict] = OrderedDict()  # id -> what Commons said about it, with its address
        self._searches: OrderedDict[str, list[dict]] = OrderedDict()
        self._bytes: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._openverse_rests_until = 0.0

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), follow_redirects=False,
                                        headers={"User-Agent": AGENT})
        return self._client

    def search(self, query: str) -> list[dict]:
        """Up to PER_QUERY pictures that match ``query``: ``{"id", "title", "source", "license", "author", "width",
        "height"}``. An empty list when nothing fits (better no picture than a wrong one)."""
        query = re.sub(r"\s+", " ", str(query or "")).strip()[:MAX_QUERY]
        if not _words(query):
            return []
        key = query.lower()
        with self._lock:
            if key in self._searches:
                self._searches.move_to_end(key)
                return [self._public(i) for i in self._searches[key]]
        use_openverse = self._clock() >= self._openverse_rests_until
        pool = ThreadPoolExecutor(max_workers=2)
        asked = [pool.submit(self._commons, query)] + ([pool.submit(self._openverse, query)] if use_openverse else [])
        started = self._clock()
        results, failed = [], []
        try:
            for rank, future in enumerate(asked):
                try:  # Openverse is the extra: it never holds a picture back for long
                    rows = future.result() if rank == 0 else future.result(timeout=max(0.0, OPENVERSE_WAIT - (self._clock() - started)))
                    results += [(score, rank, index, found) for score, index, found in rows]
                except (WebImageError, FutureTimeout) as exc:
                    failed.append(str(exc) or "Openverse was too slow")
                    if rank == 1:
                        self._openverse_rests_until = self._clock() + OPENVERSE_REST
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        if len(failed) == len(asked):
            raise WebImageError(failed[0])
        picked = [(score, (rank, index), found) for score, rank, index, found in results]
        picked.sort(key=lambda p: (-p[0], p[1]))
        ids, seen_titles = [], set()
        with self._lock:
            for _score, _order, found in picked:
                if len(ids) >= PER_QUERY or found["title"].lower() in seen_titles:
                    continue
                seen_titles.add(found["title"].lower())
                pid = "wi_" + hashlib.sha256(found["address"].encode()).hexdigest()[:20]
                self._found[pid] = found
                self._found.move_to_end(pid)
                ids.append(pid)
            while len(self._found) > KEEP_SEARCHES * PER_QUERY:
                self._found.popitem(last=False)
            self._searches[key] = ids
            while len(self._searches) > KEEP_SEARCHES:
                self._searches.popitem(last=False)
            return [self._public(i) for i in ids]

    def _commons(self, query: str) -> list[tuple[float, int, dict]]:
        try:
            response = self.client.get(API, params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": "6", "gsrlimit": "12",
                "gsrsearch": f"{query} filetype:bitmap|drawing", "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata",
                "iiextmetadatafilter": "LicenseShortName|Artist|ObjectName", "iiurlwidth": str(WIDTH)})
            response.raise_for_status()
            pages = (response.json().get("query") or {}).get("pages") or {}
        except (httpx.HTTPError, ValueError) as exc:
            raise WebImageError(f"Wikimedia Commons did not answer ({type(exc).__name__})") from None
        picked: list[tuple[float, int, dict]] = []
        for page in pages.values() if isinstance(pages, dict) else []:
            info = (page.get("imageinfo") or [{}])[0]
            title = str(page.get("title") or "").removeprefix("File:")
            address = str(info.get("thumburl") or info.get("url") or "")
            mime = str(info.get("thumbmime") or info.get("mime") or "")
            if info.get("mime") == "image/svg+xml":
                mime = "image/png"  # Commons draws an SVG as a PNG at the asked width
            if (not title or not self.allowed(address) or mime not in TYPES or OTHER_LANGUAGE.search(title)
                    or LANGUAGE_NAME.search(title) or GRAPHIC.search(title)):
                continue
            score = relevance(query, title)
            if score < 0.5:
                continue
            meta = info.get("extmetadata") or {}
            picked.append((score, int(page.get("index") or 99), {
                "title": re.sub(r"\.\w{3,4}$", "", title).replace("_", " "),
                "source": str(info.get("descriptionurl") or ""), "address": address,
                "license": _plain((meta.get("LicenseShortName") or {}).get("value", "")),
                "author": _plain((meta.get("Artist") or {}).get("value", "")),
                "width": int(info.get("thumbwidth") or info.get("width") or 0),
                "height": int(info.get("thumbheight") or info.get("height") or 0), "site": "Wikimedia Commons"}))
        return picked

    def _openverse(self, query: str) -> list[tuple[float, int, dict]]:
        try:
            response = self.client.get(OPENVERSE, params={"q": query, "page_size": "12", "mature": "false"})
            response.raise_for_status()
            rows = response.json().get("results") or []
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            raise WebImageError(f"Openverse did not answer ({type(exc).__name__})") from None
        picked: list[tuple[float, int, dict]] = []
        for index, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict) or row.get("mature") or str(row.get("source") or "").lower() == "wikimedia":
                continue  # Commons' own pictures come from Commons
            ident = str(row.get("id") or "")
            title = re.sub(r"\s+", " ", str(row.get("title") or "")).strip()[:160]
            address = f"{OPENVERSE}{ident}/thumb/"
            tags = " ".join(str(t.get("name") or "") for t in row.get("tags") or [] if isinstance(t, dict))
            if (not title or not self.allowed(address) or LANGUAGE_NAME.search(title) or GRAPHIC.search(f"{title} {tags}")):
                continue
            score = relevance(query, title)
            if score < 0.5:
                continue
            landing = str(row.get("foreign_landing_url") or "")
            if urlsplit(landing).scheme != "https":
                landing = f"https://openverse.org/image/{ident}"
            provider = str(row.get("provider") or row.get("source") or "").strip()
            picked.append((score, index, {
                "title": title, "source": landing, "address": address, "license": _licence(row),
                "author": _plain(str(row.get("creator") or "")), "width": int(row.get("width") or 0),
                "height": int(row.get("height") or 0), "site": f"{provider.title()} via Openverse" if provider else "Openverse"}))
        return picked

    def _public(self, pid: str) -> dict:
        found = self._found.get(pid) or {}
        return {"id": pid, **{k: v for k, v in found.items() if k != "address"}}

    @staticmethod
    def allowed(address: str) -> bool:
        parts = urlsplit(address)
        if parts.scheme != "https" or parts.username or parts.port not in (None, 443):
            return False
        host = parts.hostname or ""  # Commons' own addresses carry "?utm_source=..."; Openverse's are exactly the thumbnail path
        return host in HOSTS or (host == OPENVERSE_HOST and not parts.query and bool(OPENVERSE_THUMB.fullmatch(parts.path)))

    def picture(self, pid: str) -> tuple[bytes, str]:
        """The bytes of a picture this module found, and their type."""
        with self._lock:
            if pid in self._bytes:
                self._bytes.move_to_end(pid)
                return self._bytes[pid]
            found = self._found.get(pid)
        if not found:
            raise WebImageError("that picture was not found by a search here", 404)
        address = found["address"]
        if not self.allowed(address):  # checked when found; again, in case
            raise WebImageError("that picture is not on Wikimedia or Openverse", 403)
        try:
            with self.client.stream("GET", address) as response:
                if response.status_code != 200:
                    raise WebImageError(f"the picture's site answered {response.status_code}")
                kind = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if kind not in TYPES:
                    raise WebImageError("that is not a picture XENIO shows", 415)
                data = bytearray()
                for chunk in response.iter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise WebImageError("that picture is too large", 413)
        except httpx.HTTPError as exc:
            raise WebImageError(f"the picture could not be fetched ({type(exc).__name__})") from None
        out = (bytes(data), kind)
        with self._lock:
            self._bytes[pid] = out
            while len(self._bytes) > KEEP_PICTURES:
                self._bytes.popitem(last=False)
        return out


__all__ = ["WebImages", "WebImageError", "relevance", "API", "HOSTS", "OPENVERSE"]
