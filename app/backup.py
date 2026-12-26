"""Backups of XENIO's own data to the owner's Google Drive, encrypted on this Mac first.

What is kept: the learning databases (solves, re-solves, mistakes, lessons, learned memory), chats, personal tasks and
reminders, meetings, the Foundry, settings, pictures and uploads. What is NOT: sign-ins and secrets (the Google
token, the vault and the profile vault, which XENIO's policy treats as secrets), logs, downloaded models, caches.

How: each SQLite database is copied with SQLite's own backup (consistent while XENIO runs), everything goes into one
tar.gz, and that is sealed with AES-256-GCM under a key made from the owner's passphrase (scrypt). Google only ever holds
the sealed file. The passphrase stays in the macOS Keychain ("XENIO Backup"), so daily backups need no one; it is never
sent to the page or to Google. Without it a backup cannot be opened: by anyone, XENIO included.

Drive access is ``drive.file``: XENIO sees only the files it made (a "XENIO Backups" folder), never the rest of the Drive.
The 14 newest backups are kept. A restore (``python -m app.main --restore-backup``) runs only while XENIO is stopped and
first moves today's files aside, so a restore can itself be undone.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import socket
import re
import sqlite3
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from app import host
from app.keys import Keys, KeysError
from app.logging_setup import event

log = logging.getLogger("xenio.backup")

MAGIC = b"XENIOBK1"
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
KEEP = 14
DAY = 24 * 3600
MIN_PASSPHRASE = 10
FOLDER_NAME = "XENIO Backups"
KEYCHAIN_SERVICE = "XENIO Backup"
DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
TIMEOUT = 120
PIECE = 1024 * 1024  # an upload goes in pieces (Google wants multiples of 256 KB), each with its own TIMEOUT: on 2026-12-24 one of 2 MB took 76 s
WAITS = (2, 5, 15, 30, 60)  # seconds before each new try when the connection drops; a piece that arrives starts them again
SLEEP: Callable[[float], None] = time.sleep  # replaced in tests

DATABASES = ("learning.db", "learned.db", "chats.db", "personal.db", "meetings.db")
FILES = ("sources.jsonl", "model_choice.json", "proactive_state.json", "engineering_roles.toml")
FOLDERS = ("foundry", "images", "uploads", "ui")
NEVER = {"google_token.json", "profile_vault.db", "vault", ".env"}  # secrets: never in a backup, sealed or not

URLOPEN: Callable = urllib.request.urlopen  # replaced in tests
_SECRETISH = re.compile(r"token|secret|credential|password|passwd|api[_-]?key|\.key$|\.pem$|figma|mcp|auth|cookie|\.env|^servers\.json$", re.I)


def secret_file(path: Path) -> bool:
    """XENIO writes its own secrets owner-only (the Figma bridge token, MCP servers' settings): such a file is left out
    unless it is a database, and so is anything named like a token or a key. On Windows only the name tells."""
    if _SECRETISH.search(path.name):
        return True
    try:
        owner_only = stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    except OSError:
        return True
    return owner_only and path.suffix != ".db"


class BackupError(Exception):
    """Words fit to show: never a passphrase, never a token."""


class Offline(BackupError):
    """The connection dropped, or Google had a moment: worth another try."""


# ---- the passphrase ------------------------------------------------------------------------------------------------------

class KeychainSecret:
    """The passphrase in the macOS Keychain (the login keychain, readable by this user only)."""

    def __init__(self, service: str = KEYCHAIN_SERVICE, account: str = "passphrase"):
        self.service, self.account = service, account

    def get(self) -> str:
        if not host.MAC:
            try:
                return Keys(self.service).get(self.account)
            except KeysError:
                return ""
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", self.service, "-a", self.account, "-w"],
                           capture_output=True, text=True)
        return r.stdout.rstrip("\n") if r.returncode == 0 else ""

    def set(self, value: str) -> None:
        if not host.MAC:
            try:
                Keys(self.service).put(self.account, value)
            except KeysError as exc:
                raise BackupError(str(exc)) from None
            return
        r = subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-s", self.service, "-a", self.account,
                            "-w", value], capture_output=True, text=True)
        if r.returncode != 0:
            raise BackupError("the passphrase could not be saved in the Keychain")


# ---- sealing ------------------------------------------------------------------------------------------------------------------

def _key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=SCRYPT["n"], r=SCRYPT["r"], p=SCRYPT["p"],
                          maxmem=64 * 1024 * 1024, dklen=32)


def seal(data: bytes, passphrase: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, data, MAGIC + salt)


def unseal(blob: bytes, passphrase: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 28 + 16:
        raise BackupError("that is not a XENIO backup")
    salt, nonce = blob[8:24], blob[24:36]
    try:
        return AESGCM(_key(passphrase, salt)).decrypt(nonce, blob[36:], MAGIC + salt)
    except InvalidTag:
        raise BackupError("wrong passphrase, or the backup was damaged") from None


# ---- the archive ---------------------------------------------------------------------------------------------------------------

def pack(data_dir: Path, now: float | None = None) -> tuple[bytes, dict]:
    """XENIO's data as one tar.gz (databases copied consistently), with a manifest of what is in it."""
    data_dir = Path(data_dir)
    buf = io.BytesIO()
    manifest = {"format": 1, "created": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "files": []}
    with tempfile.TemporaryDirectory(prefix="xenio-backup-") as tmp, tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in DATABASES:
            src = data_dir / name
            if not src.is_file():
                continue
            copy = Path(tmp) / name
            source, target = sqlite3.connect(f"file:{src}?mode=ro", uri=True), sqlite3.connect(copy)
            try:
                source.backup(target)
            finally:
                source.close()
                target.close()
            tar.add(copy, arcname=name)
            manifest["files"].append(name)
        for name in FILES:
            if (data_dir / name).is_file():
                tar.add(data_dir / name, arcname=name)
                manifest["files"].append(name)
        for name in FOLDERS:
            folder = data_dir / name
            if not folder.is_dir():
                continue
            for path in sorted(folder.rglob("*")):
                rel = path.relative_to(data_dir)
                if path.is_file() and not path.is_symlink() and not (set(rel.parts) & NEVER) and not secret_file(path):
                    tar.add(path, arcname=str(rel))
            manifest["files"].append(name + "/")
        body = json.dumps(manifest, indent=1).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size, info.mtime = len(body), int(now or time.time())
        tar.addfile(info, io.BytesIO(body))
    return buf.getvalue(), manifest


def unpack(archive: bytes, into: Path) -> dict:
    """Into an empty folder; refuses anything outside it, links, and the secrets a backup never holds."""
    into = Path(into)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        members = []
        for m in tar.getmembers():
            parts = Path(m.name).parts
            if m.name.startswith("/") or ".." in parts or not (m.isfile() or m.isdir()) or set(parts) & NEVER:
                raise BackupError(f"the backup holds something XENIO will not restore ({m.name[:60]})")
            members.append(m)
        tar.extractall(into, members=members, filter="data")
    try:
        return json.loads((into / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise BackupError("the backup has no manifest") from None


# ---- Google Drive (only XENIO's own files) -----------------------------------------------------------------------------------

class Drive:
    def __init__(self, auth):
        self.auth = auth

    def _call(self, method: str, url: str, *, params: dict | None = None, body: bytes | None = None,
              headers: dict | None = None, raw: bool = False, piece: bool = False):
        query = urllib.parse.urlencode(params or {})
        full = f"{url}?{query}" if query else url
        for attempt in (0, 1):
            try:
                token = self.auth.access_token(force_refresh=attempt == 1)
            except Exception as exc:  # noqa: BLE001 - IntegrationError and friends: their words are safe
                raise BackupError(str(exc)) from None
            req = urllib.request.Request(full, data=body, method=method,
                                         headers={"Authorization": f"Bearer {token}", **(headers or {})})
            try:
                with URLOPEN(req, timeout=TIMEOUT) as resp:
                    data = resp.read()
                    if raw:
                        return data, dict(resp.headers.items())
                    return json.loads(data.decode("utf-8")) if data.strip() else {}
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    continue
                if piece and exc.code == 308:  # "go on": an upload that is not complete yet, with what has arrived
                    return b"", {**dict((exc.headers or {}).items()), "unfinished": "yes"}
                text = ""
                try:
                    text = json.loads(exc.read().decode("utf-8", "replace")).get("error", {}).get("message", "")
                except (ValueError, AttributeError, OSError):
                    pass
                if exc.code == 403 and ("has not been used" in text or "disabled" in text):
                    raise BackupError("the Google Drive API is off in your Google Cloud project: enable it "
                                      "(console.cloud.google.com/apis/library/drive.googleapis.com), then back up again") from None
                if exc.code in (401, 403):
                    raise BackupError("Google refused Drive access: connect Google Drive again from Settings") from None
                raise (Offline if exc.code >= 500 or exc.code == 429 else BackupError)(
                    f"Google Drive answered {exc.code}{': ' + text[:120] if text else ''}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise Offline(f"could not reach Google Drive ({getattr(exc, 'reason', exc)})") from None
        raise BackupError("Google refused Drive access")  # pragma: no cover

    def folder(self) -> str:
        q = f"name = '{FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        found = self._call("GET", DRIVE, params={"q": q, "fields": "files(id)", "spaces": "drive"}).get("files") or []
        if found:
            return found[0]["id"]
        made = self._call("POST", DRIVE, params={"fields": "id"}, headers={"Content-Type": "application/json"},
                          body=json.dumps({"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}).encode())
        return made["id"]

    def upload(self, folder: str, name: str, blob: bytes) -> dict:
        meta = json.dumps({"name": name, "parents": [folder], "appProperties": {"xenio": "backup"}}).encode()
        _, head = self._call("POST", UPLOAD, params={"uploadType": "resumable"}, body=meta, raw=True,
                             headers={"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "application/octet-stream",
                                      "X-Upload-Content-Length": str(len(blob))})
        where = next((v for k, v in head.items() if k.lower() == "location"), "")
        if not where.startswith("https://www.googleapis.com/upload/drive/"):
            raise BackupError("Google Drive did not start the upload")
        return self._send(where, blob)

    def _send(self, where: str, blob: bytes) -> dict:
        """The file in pieces. When the connection drops, Google is asked how much arrived and the rest goes on from there:
        in one go, 29 MB had to fit into one timeout, which a slow connection never managed."""
        url, _, query = where.partition("?")
        params, total, at, tries, ask = dict(urllib.parse.parse_qsl(query)), len(blob), 0, 0, False
        while True:
            part = b"" if ask else blob[at:at + PIECE]
            span = f"bytes */{total}" if ask else f"bytes {at}-{at + len(part) - 1}/{total}"
            try:
                body, head = self._call("PUT", url, params=params, body=part, raw=True, piece=True,
                                        headers={"Content-Type": "application/octet-stream", "Content-Range": span})
            except Offline:
                if tries >= len(WAITS):
                    raise
                SLEEP(WAITS[tries])
                tries, ask = tries + 1, True
                continue
            if "unfinished" not in head:
                return json.loads(body.decode("utf-8")) if body.strip() else {}
            arrived = next((int(v.rsplit("-", 1)[1]) + 1 for k, v in head.items() if k.lower() == "range"), 0)
            if arrived > at:
                tries = 0
            elif not ask:  # a piece that was taken and did not count: not for ever
                if tries >= len(WAITS):
                    raise BackupError("Google Drive did not take the upload")
                tries += 1
            at, ask = arrived, False

    def list(self, folder: str) -> list[dict]:
        q = f"'{folder}' in parents and trashed = false"
        return self._call("GET", DRIVE, params={"q": q, "orderBy": "createdTime desc", "spaces": "drive", "pageSize": 100,
                                                "fields": "files(id,name,size,createdTime)"}).get("files") or []

    def delete(self, file_id: str) -> None:
        self._call("DELETE", f"{DRIVE}/{urllib.parse.quote(file_id)}")

    def download(self, file_id: str) -> bytes:
        data, _ = self._call("GET", f"{DRIVE}/{urllib.parse.quote(file_id)}", params={"alt": "media"}, raw=True)
        return data


# ---- the service -------------------------------------------------------------------------------------------------------------------

class Backups:
    def __init__(self, data_dir: Path, auth=None, secret=None, clock: Callable[[], float] = time.time):
        from app.integrations.google import GoogleAuth

        self.data_dir = Path(data_dir)
        self.auth = auth or GoogleAuth(self.data_dir)
        self.secret = secret or KeychainSecret()
        self.clock = clock
        self.state_path = self.data_dir / "backup_state.json"
        self._lock = threading.Lock()
        self.running = False
        self.connecting = False

    # state on disk: when it last worked, what went wrong, whether it runs daily
    def _state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"daily": True}

    def _save(self, **changes) -> dict:
        state = {**self._state(), **changes}
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        tmp.replace(self.state_path)
        return state

    def drive_ready(self) -> tuple[bool, str]:
        from app.integrations.google import DRIVE_SCOPE

        data = self.auth.load()
        if not data:
            return False, "Google is not connected"
        if DRIVE_SCOPE not in (data.get("scopes") or []):
            return False, "Google is connected without Drive permission"
        return True, str(data.get("account") or "")

    def status(self) -> dict:
        state = self._state()
        ready, who = self.drive_ready()
        return {"drive": ready, "account": who if ready else "", "drive_problem": "" if ready else who,
                "passphrase": bool(self.secret.get()), "daily": bool(state.get("daily", True)), "running": self.running,
                "connecting": self.connecting, "last_ok": state.get("last_ok", ""), "last_name": state.get("last_name", ""),
                "last_size": state.get("last_size", 0), "last_error": state.get("last_error", ""),
                "last_try": state.get("last_try", ""), "keep": KEEP, "backups": state.get("backups", [])}

    def set_passphrase(self, passphrase: str) -> dict:
        if len(passphrase or "") < MIN_PASSPHRASE:
            raise BackupError(f"use at least {MIN_PASSPHRASE} characters: it is the only key to your backups")
        self.secret.set(passphrase)
        return self.status()

    def set_daily(self, on: bool) -> dict:
        self._save(daily=bool(on))
        return self.status()

    def run(self, why: str = "now") -> dict:
        """One backup: pack, seal, upload, keep the newest 14. Raises BackupError (also kept in the state)."""
        if not self._lock.acquire(blocking=False):
            raise BackupError("a backup is already running")
        self.running = True
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock()))
        try:
            ready, why_not = self.drive_ready()
            if not ready:
                raise BackupError(f"{why_not}: connect Google Drive in Settings first")
            passphrase = self.secret.get()
            if not passphrase:
                raise BackupError("set a backup passphrase first")
            started = time.monotonic()
            archive, manifest = pack(self.data_dir, self.clock())
            blob = seal(archive, passphrase)
            drive = Drive(self.auth)
            folder = drive.folder()
            name = f"xenio-backup-{time.strftime('%Y%m%d-%H%M%S', time.localtime(self.clock()))}.xenio"
            drive.upload(folder, name, blob)
            kept = drive.list(folder)
            for old in kept[KEEP:]:
                drive.delete(old["id"])
            kept = kept[:KEEP]
            seconds = round(time.monotonic() - started, 1)
            event(log, "Backup uploaded", why=why, size=len(blob), files=len(manifest["files"]), seconds=seconds)
            self._save(last_ok=stamp, last_try=stamp, last_name=name, last_size=len(blob), last_error="",
                       backups=[{"name": f.get("name"), "size": int(f.get("size") or 0), "created": f.get("createdTime")} for f in kept])
            return {**self.status(), "seconds": seconds, "contents": manifest["files"]}
        except BackupError as exc:
            self._save(last_try=stamp, last_error=str(exc))
            event(log, "Backup failed", logging.WARNING, why=why, error=str(exc))
            raise
        finally:
            self.running = False
            self._lock.release()

    def due(self) -> bool:
        """The daily one: on, set up, and the last good one more than a day ago (a failure waits an hour)."""
        state = self._state()
        if not state.get("daily", True) or not self.secret.get() or not self.drive_ready()[0]:
            return False

        def ago(key: str) -> float:
            try:
                return self.clock() - time.mktime(time.strptime(state[key], "%Y-%m-%dT%H:%M:%S"))
            except (KeyError, ValueError, TypeError):
                return float("inf")

        return ago("last_ok") >= DAY and ago("last_try") >= 3600

    def maybe_daily(self) -> bool:
        if not self.due():
            return False
        try:
            self.run("daily")
            return True
        except BackupError:
            return False


def xenio_is_running(port: int = 8765) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def restore(data_dir: Path, blob: bytes, passphrase: str, clock: Callable[[], float] = time.time) -> dict:
    """Put a backup back. Today's versions of every restored file move to backups/before-restore-<time>/ first."""
    data_dir = Path(data_dir)
    archive = unseal(blob, passphrase)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(clock()))
    staging = data_dir / f".restore-{stamp}"
    aside = data_dir / "backups" / f"before-restore-{stamp}"
    staging.mkdir(parents=True)
    moved: list[tuple[Path, Path]] = []

    def move(here: Path, there: Path) -> None:
        # On Windows a move that cannot be a rename would copy and then delete only half of a folder that is in use
        for left in range(20, -1, -1):
            try:
                (os.rename if host.WINDOWS else shutil.move)(str(here), str(there))
                break
            except PermissionError:  # a virus scanner looks at every new file for a moment
                if not host.WINDOWS or not left:
                    raise
                time.sleep(0.1)
        moved.append((here, there))

    try:
        manifest = unpack(archive, staging)
        aside.mkdir(parents=True, exist_ok=True)
        for entry in manifest.get("files", []):
            name = entry.rstrip("/")
            if not name or "/" in name or name in NEVER or not (staging / name).exists():
                continue
            if (data_dir / name).exists():
                move(data_dir / name, aside / name)
            for side in ("-wal", "-shm", "-journal"):  # a database's leftovers belong to the old copy
                if (data_dir / (name + side)).exists():
                    move(data_dir / (name + side), aside / (name + side))
            move(staging / name, data_dir / name)
        return {"restored": manifest.get("files", []), "created": manifest.get("created", ""), "aside": str(aside)}
    except PermissionError as exc:  # Windows: a file that a program has open cannot be moved. All of the backup or none of it
        for here, there in reversed(moved):
            shutil.move(str(there), str(here))
        raise BackupError(f"{Path(exc.filename or 'a file').name} is open in another program. Close it (and XENIO), then try again: nothing was changed") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
