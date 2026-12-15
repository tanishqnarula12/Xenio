"""Backups to Google Drive (app/backup.py): sealed on the Mac, secrets never included, only XENIO's own Drive files, and a
restore that can be undone. Google is faked at the HTTP level; packing, sealing and restoring are real."""

import io
import json
import sqlite3
import tarfile
import time
import urllib.error
from pathlib import Path

import pytest

from app import backup as B
from app.integrations.google import DRIVE_SCOPE

PASS = "correct horse battery"


class FakeSecret:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeAuth:
    def __init__(self, scopes=(DRIVE_SCOPE,)):
        self.data = {"refresh_token": "r", "scopes": list(scopes), "account": "owner@example.com"}

    def load(self):
        return self.data

    def access_token(self, force_refresh=False):
        return "ya29.test-token"


class FakeResp:
    def __init__(self, body=b"", headers=None):
        self.body, self.headers = body, headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeDrive:
    """Google Drive's REST API, just enough: folders, resumable uploads, lists, deletes, downloads."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.n = 0
        self.calls = []
        self.fail: int | None = None

    def __call__(self, req, timeout=0):
        url, method = req.full_url, req.get_method()
        self.calls.append((method, url))
        assert req.headers["Authorization"] == "Bearer ya29.test-token"
        if self.fail:
            raise urllib.error.HTTPError(url, self.fail, "x", {}, io.BytesIO(json.dumps({"error": {"message": "Google Drive API has not been used in project 1 before or it is disabled"}}).encode()))
        if method == "GET" and "/files?" in url and "q=" in url:
            from urllib.parse import parse_qs, urlsplit

            q = parse_qs(urlsplit(url).query)["q"][0]
            if "mimeType" in q:
                found = [{"id": i} for i, f in self.files.items() if f.get("folder")]
            else:
                found = sorted((dict(id=i, **{k: v for k, v in f.items() if k != "blob"}) for i, f in self.files.items()
                                if not f.get("folder")), key=lambda f: f["createdTime"], reverse=True)
            return FakeResp(json.dumps({"files": found}).encode())
        if method == "POST" and url.startswith(B.DRIVE):
            self.n += 1
            self.files[f"folder{self.n}"] = {"folder": True}
            return FakeResp(json.dumps({"id": f"folder{self.n}"}).encode())
        if method == "POST" and url.startswith(B.UPLOAD):
            meta = json.loads(req.data)
            assert meta["parents"] and meta["appProperties"] == {"xenio": "backup"}
            self.pending = meta
            return FakeResp(b"", {"Location": "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=abc"})
        if method == "PUT":
            self.n += 1
            fid = f"file{self.n}"
            self.files[fid] = {"name": self.pending["name"], "size": str(len(req.data)), "blob": req.data,
                               "createdTime": f"2026-12-{self.n:02d}T00:00:00Z"}
            return FakeResp(json.dumps({"id": fid}).encode())
        if method == "DELETE":
            self.files.pop(url.rsplit("/", 1)[1])
            return FakeResp(b"")
        if method == "GET" and "alt=media" in url:
            return FakeResp(self.files[url.split("/files/")[1].split("?")[0]]["blob"])
        raise AssertionError(f"unexpected {method} {url}")


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "xenio"
    d.mkdir()
    with sqlite3.connect(d / "learning.db") as c:
        c.execute("create table solves (title text)")
        c.execute("insert into solves values ('Two Sum')")
    (d / "model_choice.json").write_text('{"model": [1]}')
    (d / "images").mkdir()
    (d / "images" / "a.png").write_bytes(b"png")
    # secrets that must never leave: the Google sign-in, the vault, the profile vault
    (d / "google_token.json").write_text('{"refresh_token": "SECRET-REFRESH"}')
    (d / "profile_vault.db").write_bytes(b"SECRET-PROFILE")
    (d / "vault").mkdir()
    (d / "vault" / "k").write_text("SECRET-VAULT")
    (d / "foundry").mkdir()
    (d / "foundry" / "foundry.db").write_bytes(b"db")
    (d / "foundry" / "figma.json").write_text('{"token": "SECRET-FIGMA"}')
    (d / "foundry" / "servers.json").write_text('[{"env": {"KEY": "SECRET-MCP"}}]')
    (d / "foundry" / "servers.json").chmod(0o600)
    (d / "logs").mkdir()
    (d / "logs" / "x.log").write_text("log")
    return d


@pytest.fixture
def drive(monkeypatch):
    fake = FakeDrive()
    monkeypatch.setattr(B, "URLOPEN", fake)
    return fake


def service(data, secret=PASS, scopes=(DRIVE_SCOPE,), clock=time.time):
    return B.Backups(data, auth=FakeAuth(scopes), secret=FakeSecret(secret), clock=clock)


# ---- what is in a backup, sealed ---------------------------------------------------------------------------------------------

def test_pack_holds_the_data_and_never_a_secret(data):
    archive, manifest = B.pack(data)
    names = tarfile.open(fileobj=io.BytesIO(archive)).getnames()
    assert {"learning.db", "model_choice.json", "images/a.png", "foundry/foundry.db", "manifest.json"} <= set(names)
    assert "foundry/figma.json" not in names and "foundry/servers.json" not in names  # owner-only or token-named: secrets
    assert not [n for n in names if "google_token" in n or "vault" in n or n.startswith("logs")]
    assert b"SECRET" not in archive and "learning.db" in manifest["files"]


def test_sealed_is_unreadable_and_opens_only_with_the_passphrase(data):
    archive, _ = B.pack(data)
    blob = B.seal(archive, PASS)
    assert blob.startswith(B.MAGIC) and archive[:200] not in blob and b"Two Sum" not in blob
    assert B.unseal(blob, PASS) == archive
    with pytest.raises(B.BackupError, match="wrong passphrase"):
        B.unseal(blob, "not the passphrase")
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(B.BackupError, match="damaged"):
        B.unseal(tampered, PASS)
    with pytest.raises(B.BackupError, match="not a XENIO backup"):
        B.unseal(b"hello" * 20, PASS)


def test_unpack_refuses_paths_outside_and_secrets(tmp_path):
    for bad in ("../evil", "/etc/x", "google_token.json", "vault/k"):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo(bad)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        out = tmp_path / bad.replace("/", "_").replace(".", "d")
        out.mkdir()
        with pytest.raises(B.BackupError, match="will not restore"):
            B.unpack(buf.getvalue(), out)


# ---- Google Drive ------------------------------------------------------------------------------------------------------------------

def test_a_backup_goes_sealed_into_xenios_own_folder(data, drive):
    s = service(data)
    out = s.run()
    uploaded = [f for f in drive.files.values() if not f.get("folder")]
    assert len(uploaded) == 1 and uploaded[0]["name"].startswith("xenio-backup-") and uploaded[0]["name"].endswith(".xenio")
    blob = uploaded[0]["blob"]
    assert b"Two Sum" not in blob and b"SECRET" not in blob  # Google holds only the sealed file
    assert out["last_ok"] and out["last_error"] == "" and out["passphrase"] is True
    assert "passphrase" not in json.dumps(out).replace('"passphrase": true', "")  # never the passphrase itself
    assert PASS not in json.dumps(out)
    s.run()
    assert sum(1 for f in drive.files.values() if f.get("folder")) == 1  # the folder is made once


def test_only_the_newest_14_are_kept(data, drive):
    s = service(data)
    for _ in range(B.KEEP + 3):
        s.run()
    assert sum(1 for f in drive.files.values() if not f.get("folder")) == B.KEEP
    assert len(s.status()["backups"]) == B.KEEP


def test_without_drive_permission_or_passphrase_it_says_what_to_do(data, drive):
    with pytest.raises(B.BackupError, match="without Drive permission"):
        service(data, scopes=("https://www.googleapis.com/auth/calendar.events",)).run()
    with pytest.raises(B.BackupError, match="passphrase"):
        service(data, secret="").run()
    assert drive.calls == []
    s = service(data)
    with pytest.raises(B.BackupError, match="short|at least"):
        s.set_passphrase("short")


def test_drive_api_off_is_explained(data, drive):
    drive.fail = 403
    s = service(data)
    with pytest.raises(B.BackupError, match="Drive API is off"):
        s.run()
    assert "Drive API is off" in s.status()["last_error"]


def test_daily_runs_once_a_day_and_a_failure_waits_an_hour(data, drive):
    now = [time.time()]
    s = service(data, clock=lambda: now[0])
    assert s.maybe_daily() is True
    now[0] += 3600
    assert s.maybe_daily() is False  # done today
    now[0] += B.DAY
    drive.fail = 500
    assert s.maybe_daily() is False and s.status()["last_error"]
    drive.fail = None
    now[0] += 600
    assert s.due() is False  # a failure waits an hour
    now[0] += 3600
    assert s.maybe_daily() is True
    s.set_daily(False)
    now[0] += 2 * B.DAY
    assert s.due() is False


# ---- restore ---------------------------------------------------------------------------------------------------------------------

def test_restore_puts_it_back_and_keeps_todays_files_aside(data, drive, tmp_path):
    s = service(data)
    s.run()
    blob = next(f["blob"] for f in drive.files.values() if not f.get("folder"))
    with sqlite3.connect(data / "learning.db") as c:
        c.execute("delete from solves")
    (data / "model_choice.json").write_text("{}")
    out = B.restore(data, blob, PASS)
    with sqlite3.connect(data / "learning.db") as c:
        assert c.execute("select title from solves").fetchall() == [("Two Sum",)]
    assert json.loads((data / "model_choice.json").read_text()) == {"model": [1]}
    aside = Path(out["aside"])
    assert (aside / "model_choice.json").read_text() == "{}"  # the restore can be undone
    assert (data / "google_token.json").read_text() == '{"refresh_token": "SECRET-REFRESH"}'  # sign-ins untouched
    assert not list(data.glob(".restore-*"))


def test_restore_with_the_wrong_passphrase_changes_nothing(data, drive):
    s = service(data)
    s.run()
    blob = next(f["blob"] for f in drive.files.values() if not f.get("folder"))
    before = (data / "model_choice.json").read_text()
    with pytest.raises(B.BackupError):
        B.restore(data, blob, "wrong passphrase!")
    assert (data / "model_choice.json").read_text() == before and not list(data.glob(".restore-*"))


# ---- Settings, through the server --------------------------------------------------------------------------------------------

from tests.test_ui_backend import call, stack  # noqa: E402,F401 - fixtures
from tests.test_engineering_service import repo, settings  # noqa: E402,F401 - fixtures


def test_settings_set_the_passphrase_and_back_up(stack, data, drive):  # noqa: F811
    stack.ctl._backups = service(data, secret="")
    status, body, _ = call(stack.server, "GET", "/api/v1/backup")
    assert status == 200 and body["passphrase"] is False and body["drive"] is True
    status, body, _ = call(stack.server, "POST", "/api/v1/backup", {"op": "passphrase", "passphrase": "short"})
    assert status == 422
    status, body, _ = call(stack.server, "POST", "/api/v1/backup", {"op": "passphrase", "passphrase": PASS})
    assert status == 200 and body["passphrase"] is True and PASS not in json.dumps(body)
    status, body, _ = call(stack.server, "POST", "/api/v1/backup", {"op": "now"})
    assert status == 200 and body["running"] is True
    for _ in range(100):
        if not stack.ctl.backups.running:
            break
        time.sleep(0.05)
    status, body, _ = call(stack.server, "GET", "/api/v1/backup")
    assert body["last_ok"] and body["last_error"] == "" and len(body["backups"]) == 1
    status, body, _ = call(stack.server, "POST", "/api/v1/backup", {"op": "daily", "on": False})
    assert body["daily"] is False
    status, _, _ = call(stack.server, "POST", "/api/v1/backup", {"op": "nope"})
    assert status == 400
