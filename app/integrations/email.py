"""Email: search, recent important messages, read one message. Sending is the mailroom's (app/mail), through ``GmailBackend.send`` only.

Two backends, the first one that is set up wins:
  * Gmail   - through XENIO's Google sign-in (gmail.readonly; gmail.send only once you allowed the mailroom to send)
  * Himalaya - the Himalaya CLI (any IMAP account, e.g. a Gmail app password or a college mailbox);
               set up by the user with `himalaya` (its wizard), passwords stay in Himalaya's own config
No tool of a model sends email: it can only put a letter in the mailroom's queue, for your yes (`himalaya ... send` stays blocked).

Everything an email contains (sender name, subject, body) was written by someone else and is returned
as untrusted content.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from html import unescape
from pathlib import Path

from app.integrations.base import AuthState, Capability, Integration, IntegrationError, clip
from app.integrations.google import SCOPES, SEND_SCOPE, GoogleAuth, GoogleClient
from app.safety.policy import RiskLevel

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
_SCOPE = SCOPES[0]
AT_ONCE = 5  # messages fetched at the same time (Gmail allows far more; this is gentle)
BODY_LIMIT = 6000
IMPORTANT_QUERY = "is:unread (is:important OR is:starred) newer_than:7d"
# 2026-12-22 ("mails are there but nothing shows"): Gmail had marked 1 of 10 unread emails important, so the daily brief was often empty
RECENT_QUERY = "in:inbox -category:promotions -category:social -category:forums newer_than:2d"
HIMALAYA_SETUP = ("No email account is connected. Either connect Google (`python -m app.main --connect-google`) "
                  "or set up any mailbox in Himalaya by running `himalaya` in a terminal (its wizard asks for the "
                  "address and an app password).")


@dataclass
class Message:
    id: str
    sender: str
    subject: str
    date: str = ""
    snippet: str = ""
    unread: bool = False
    important: bool = False
    labels: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in ("", [], False) or k in ("id", "sender", "subject", "unread")}


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", html)
    return unescape(re.sub(r"<[^>]+>", " ", html))


def _b64(data: str) -> str:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return ""


def _gmail_body(payload: dict) -> str:
    """Plain text of a Gmail message payload (prefers text/plain, falls back to stripped HTML)."""
    plain, html = [], []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = (part.get("body") or {}).get("data")
        if data and mime == "text/plain":
            plain.append(_b64(data))
        elif data and mime == "text/html":
            html.append(_html_to_text(_b64(data)))
        for sub in part.get("parts") or []:
            if isinstance(sub, dict):
                walk(sub)

    walk(payload or {})
    text = "\n".join(plain) if plain else "\n".join(html)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class GmailBackend:
    name = "gmail"

    def __init__(self, client: GoogleClient):
        self.client = client

    def ready(self) -> bool:
        return self.client.auth.has_scope(_SCOPE)

    def account(self) -> str:
        return (self.client.auth.load() or {}).get("account", "") or "Gmail"

    def search(self, query: str, limit: int) -> list[Message]:
        listing = self.client.get(f"{GMAIL}/messages", {"q": query or "in:inbox", "maxResults": limit})
        refs = (listing.get("messages") or [])[:limit]

        def one(ref: dict) -> Message:
            meta = self.client.get(f"{GMAIL}/messages/{ref['id']}", {
                "format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
            headers = {h.get("name", "").lower(): h.get("value", "") for h in (meta.get("payload") or {}).get("headers") or []}
            labels = list(meta.get("labelIds") or [])
            return Message(id=str(meta.get("id") or ref["id"]), sender=clip(headers.get("from"), 120),
                           subject=clip(headers.get("subject") or "(no subject)", 200), date=clip(headers.get("date"), 60),
                           snippet=clip(unescape(meta.get("snippet") or ""), 240), unread="UNREAD" in labels,
                           important="IMPORTANT" in labels or "STARRED" in labels,
                           labels=[label for label in labels if not label.startswith("CATEGORY_")][:6])

        if len(refs) < 2:
            return [one(ref) for ref in refs]
        # each message is a request of its own: one after another, ten took 7.4 s (2026-12-22). In Gmail's order, a few at a time.
        with ThreadPoolExecutor(max_workers=AT_ONCE, thread_name_prefix="xenio-mail") as pool:
            return list(pool.map(one, refs))

    def read(self, message_id: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", message_id or ""):
            raise IntegrationError("That is not a Gmail message id (use an id from an email search).")
        msg = self.client.get(f"{GMAIL}/messages/{message_id}", {"format": "full"})
        payload = msg.get("payload") or {}
        headers = {h.get("name", "").lower(): h.get("value", "") for h in payload.get("headers") or []}
        body = _gmail_body(payload)
        parts = [p.get("filename") for p in payload.get("parts") or [] if isinstance(p, dict) and p.get("filename")]
        return {"id": message_id, "sender": clip(headers.get("from"), 160), "to": clip(headers.get("to"), 200),
                "subject": clip(headers.get("subject"), 240), "date": clip(headers.get("date"), 60),
                "body": body[:BODY_LIMIT], "truncated": len(body) > BODY_LIMIT, "attachments": parts[:10]}

    # ---- for the mailroom (app/mail) ----

    def can_send(self) -> bool:
        return self.client.auth.has_scope(SEND_SCOPE)

    def ids(self, query: str, limit: int = 25) -> list[str]:
        """Newest first."""
        return [i for i, _thread in self.refs(query, limit)]

    def refs(self, query: str, limit: int = 100) -> list[tuple[str, str]]:
        """Newest first: each message's id, and its conversation's."""
        listing = self.client.get(f"{GMAIL}/messages", {"q": query, "maxResults": limit})
        return [(str(m["id"]), str(m.get("threadId") or "")) for m in listing.get("messages") or [] if isinstance(m, dict) and m.get("id")][:limit]

    def whole(self, message_id: str) -> dict:
        """One message with everything needed to judge and answer it."""
        msg = self.client.get(f"{GMAIL}/messages/{message_id}", {"format": "full"})
        payload = msg.get("payload") or {}
        headers: dict[str, str] = {}
        for h in payload.get("headers") or []:
            headers.setdefault(str(h.get("name", "")).lower(), str(h.get("value", "")))  # the first of a name: Gmail puts its own on top
        labels = set(msg.get("labelIds") or [])
        return {"id": str(msg.get("id") or message_id), "thread": str(msg.get("threadId") or ""), "headers": headers, "sender": headers.get("from", ""),
                "subject": headers.get("subject") or "(no subject)", "date": headers.get("date", ""), "at": float(msg.get("internalDate") or 0) / 1000,
                "body": _gmail_body(payload), "important": bool(labels & {"IMPORTANT", "STARRED"}), "labels": sorted(labels)}

    def talk(self, thread: str, bodies: bool = False) -> list[dict]:
        """A conversation, oldest first: who wrote each message and when, and what it says with ``bodies``."""
        got = self.client.get(f"{GMAIL}/threads/{thread}", {"format": "full"} if bodies else {"format": "metadata", "metadataHeaders": ["From", "Message-ID"]})
        out = []
        for m in got.get("messages") or []:
            labels = set(m.get("labelIds") or [])
            if labels & {"DRAFT", "TRASH", "SPAM"}:
                continue
            headers = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in (m.get("payload") or {}).get("headers") or []}
            out.append({"id": str(m.get("id") or ""), "mine": "SENT" in labels, "sender": headers.get("from", ""), "message_id": headers.get("message-id", ""),
                        "at": float(m.get("internalDate") or 0) / 1000, "body": _gmail_body(m.get("payload") or {}) if bodies else ""})
        return out

    def send(self, raw: bytes, thread: str = "") -> tuple[str, str]:
        """The one place XENIO sends email from. Gmail's id of what was sent, and of its conversation."""
        body = {"raw": base64.urlsafe_b64encode(raw).decode(), **({"threadId": thread} if thread else {})}
        sent = self.client.post(f"{GMAIL}/messages/send", body)
        return str(sent.get("id") or ""), str(sent.get("threadId") or thread)


class HimalayaBackend:
    """The Himalaya CLI with --json. Read-only commands only."""

    name = "himalaya"
    RUN = staticmethod(subprocess.run)  # replaced in tests

    def __init__(self, exe: str | None = None, account: str | None = None):
        self.exe = exe or find_himalaya()
        self.account_name = account or os.environ.get("XENIO_HIMALAYA_ACCOUNT") or None

    def _run(self, *args: str, json_out: bool = True, timeout: float = 60) -> str:
        if not self.exe:
            raise IntegrationError("Himalaya is not installed.")
        cmd = [self.exe, *args]
        if self.account_name:
            cmd += ["--account", self.account_name]
        if json_out:
            cmd.append("--json")
        try:
            proc = self.RUN(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError) as exc:
            raise IntegrationError(f"Himalaya did not run ({type(exc).__name__}).") from None
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise IntegrationError(f"Himalaya failed: {clip(err[0] if err else 'unknown error', 200)}")
        return proc.stdout

    def ready(self) -> bool:
        if not self.exe:
            return False
        try:
            data = json.loads(self._run("account", "list", timeout=20) or "null")
        except (IntegrationError, ValueError):
            return False
        return bool(data)

    def account(self) -> str:
        return self.account_name or "Himalaya (default account)"

    @staticmethod
    def _query(text: str) -> list[str]:
        """Plain words become a subject/body/sender search; Himalaya's own syntax passes through."""
        text = (text or "").strip()
        if not text:
            return []
        if re.match(r"^(date|after|before|from|to|subject|body|flag|not)\b|\b(and|or|order by)\b", text):
            return text.split()
        q = '"' + text.replace('"', "") + '"'
        return ["subject", q, "or", "body", q, "or", "from", q]

    def search(self, query: str, limit: int) -> list[Message]:
        if query in ("", "in:inbox"):
            raw = self._run("envelope", "list", "--page-size", str(limit))
        else:
            words = self._query("flag flagged or not flag seen" if query == IMPORTANT_QUERY else query)
            raw = self._run("envelope", "search", "--page-size", str(limit), *words)
        try:
            data = json.loads(raw or "{}")
        except ValueError:
            raise IntegrationError("Himalaya sent unreadable output.") from None
        out = []
        for env in (data.get("envelopes") if isinstance(data, dict) else data) or []:
            flags = {str(f.get("iana") or f.get("wire") or "").lower() if isinstance(f, dict) else str(f).lower()
                     for f in env.get("flags") or []}
            sender = (env.get("from") or [{}])[0] if env.get("from") else {}
            who = f"{sender.get('name') or ''} <{sender.get('email', '')}>".strip() if sender else ""
            out.append(Message(id=str(env.get("id")), sender=clip(who, 120), subject=clip(env.get("subject") or "(no subject)", 200),
                               date=clip(env.get("date"), 60), unread="seen" not in flags,
                               important=bool(flags & {"flagged", "important"})))
        return out[:limit]

    def read(self, message_id: str) -> dict:
        if not re.fullmatch(r"[\w.@<>+-]{1,128}", message_id or ""):
            raise IntegrationError("That is not a message id from an email search.")
        text = self._run("message", "read", message_id, json_out=False)
        return {"id": message_id, "body": text[:BODY_LIMIT], "truncated": len(text) > BODY_LIMIT}


def find_himalaya() -> str | None:
    exe = shutil.which("himalaya")
    if exe:
        return exe
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        candidate = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "himalaya" / "himalaya.exe"
        if candidate.is_file():
            return str(candidate)
    return None


class EmailIntegration(Integration):
    name = "email"
    title = "Email"
    capabilities = (
        Capability("email.search", "read", RiskLevel.READ, "search messages, recent important/unread messages"),
        Capability("email.read", "read", RiskLevel.READ, "read one message"),
    )  # sending is deliberately absent: see app/mail

    def __init__(self, gmail: GmailBackend | None = None, himalaya: HimalayaBackend | None = None):
        self.gmail = gmail or GmailBackend(GoogleClient(GoogleAuth()))
        self.himalaya = himalaya or HimalayaBackend()

    def backend(self):
        if self.gmail.ready():
            return self.gmail
        if self.himalaya.ready():
            return self.himalaya
        return None

    def auth_state(self) -> AuthState:
        backend = self.backend()
        if backend is None:
            return AuthState("not_configured", "no email account connected", HIMALAYA_SETUP)
        return AuthState("connected", f"{backend.account()} via {backend.name} (read-only)")

    def _require(self):
        backend = self.backend()
        if backend is None:
            raise IntegrationError(HIMALAYA_SETUP)
        return backend

    def search(self, query: str = "", limit: int = 10, important_only: bool = False) -> dict:
        backend = self._require()
        limit = max(1, min(int(limit or 10), 25))
        q = IMPORTANT_QUERY if important_only and not query else query
        messages = backend.search(q, limit)
        return {"account": backend.account(), "backend": backend.name, "query": q or "inbox",
                "messages": [m.to_dict() for m in messages]}

    def recent(self, limit: int = 15) -> dict:
        """What came in, for the daily brief: unread important ones first, then the rest unread, then what is already read; newest first
        in each. Never promotions or social mail. A mailbox that is not Gmail has only its unread and flagged messages."""
        backend = self._require()
        if backend.name != "gmail":
            return self.search(important_only=True, limit=limit)
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="xenio-mail") as pool:
            important, recent = pool.map(lambda q: backend.search(q, limit), (IMPORTANT_QUERY, RECENT_QUERY))
        messages = list({m.id: m for m in [*important, *recent]}.values())
        messages.sort(key=lambda m: 0 if m.unread and m.important else 1 if m.unread else 2)  # stable: Gmail's order (newest first) stays
        return {"account": backend.account(), "backend": backend.name, "query": RECENT_QUERY, "messages": [m.to_dict() for m in messages]}

    def read(self, message_id: str) -> dict:
        backend = self._require()
        return {"account": backend.account(), "backend": backend.name, **backend.read(str(message_id).strip())}
