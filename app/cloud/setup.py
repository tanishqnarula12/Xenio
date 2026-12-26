"""Setting up XENIO Cloud from your Mac, step by step, and updating it later.

You make the server (one paste in Azure Cloud Shell, which only you are signed in to) and give XENIO the line it prints: the server's
address and its own key, so XENIO never talks to an impostor. The rest XENIO does over SSH with a key made only for this server. At the
end the server's firewall closes everything but your private network, SSH included: later updates go through Tailscale."""

from __future__ import annotations

import hashlib
import io
import ipaddress
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app import host
from app.mail.office import Office
from app.mail.room import MailError

log = logging.getLogger("xenio.cloud")

HERE = Path(__file__).parent / "server"
ROOT = Path(__file__).parents[2]
NAME = "xenio-cloud"
MODULES = ("app/__init__.py", "app/host.py", "app/cloud/*.py", "app/cloud/server/install.sh", "app/cloud/server/voice.sh", "app/voice/__init__.py", "app/voice/kokoro.py", "app/mail/*.py", "app/reminders.py", "app/safety/__init__.py", "app/safety/policy.py", "app/ui/__init__.py",
           "app/ui/push.py", "app/personal/__init__.py", "app/personal/quick.py", *(f"app/foundry/{n}.py" for n in ("__init__", "messages", "store", "webtools")), *(f"app/integrations/{n}.py" for n in ("__init__", "base", "calendar", "email", "google", "nabh")))
LINE = re.compile(r"XENIO\s+(\d{1,3}(?:\.\d{1,3}){3})\s+(ssh-ed25519\s+[A-Za-z0-9+/=]{40,100})")
_LOGIN = re.compile(r"https://login\.tailscale\.com/[\w./?=&%:-]+")


AGAIN = (4, 10, 20)  # seconds before each new try, when the line to the server broke
_NOT_THERE = re.compile(r"banner exchange|kex_exchange|timed out|refused|no route|unreachable|resolve|closed by UNKNOWN", re.IGNORECASE)  # said before any step began


def _ssh_program(name: str) -> str:
    """Windows brings OpenSSH too, in a folder that a program started from the Start menu may not have on its PATH."""
    if host.MAC:
        return f"/usr/bin/{name}"
    windows = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "OpenSSH", f"{name}.exe") if host.WINDOWS else ""
    return shutil.which(name) or (windows if os.path.exists(windows) else name)


class SetupError(Exception):
    """In words fit to show."""


class LineError(SetupError):
    """The line to the server broke. ``before``: nothing had begun on the server yet."""

    def __init__(self, words: str, before: bool = False):
        super().__init__(words)
        self.before = before


def bundle(page: Path, app: Path | None = None) -> bytes:
    """What the server runs: a few of XENIO's own files, the page, and the Android app for your phone to fetch. No setting, no key, nothing about you."""
    files = sorted({p for m in MODULES for p in ROOT.glob(m)})
    if not (page / "cloud.html").is_file():
        raise SetupError("XENIO's page for the server is not built: run npm run build in the ui folder")
    names = [(p.relative_to(ROOT).as_posix(), p) for p in files]
    names += [("page/" + p.relative_to(page).as_posix(), p) for p in sorted(page.rglob("*")) if p.is_file() and p.suffix != ".map"]
    names += [("page/xenio.apk", app)] if app and app.is_file() else []
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, path in names:
            info = tarfile.TarInfo(name)
            data = path.read_bytes()
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
        mark = code_mark().encode()
        info = tarfile.TarInfo("mark")
        info.size = len(mark)
        tar.addfile(info, io.BytesIO(mark))
    return out.getvalue()


def code_mark() -> str:
    """Another one whenever the server's own code changes, so XENIO can say that an update is there."""
    sha = hashlib.sha256()
    for p in sorted({p for m in MODULES for p in ROOT.glob(m)}):
        sha.update(p.read_bytes())
    return sha.hexdigest()[:12]


class Setup:
    def __init__(self, folder: Path, office: Office, *, page: Path, owner: Callable[[], str], proxy: Callable[[], list[str]], secrets: Callable[[], dict],
                 changed: Callable[[], None], run=subprocess.run, sleep=time.sleep):
        """``owner()``: who this Mac is on Tailscale ("" while it is not). ``proxy()``: the command that carries SSH over Tailscale.
        ``secrets()``: {"config": cloud.json, "google": the sign-in}, given only to the server."""
        self.folder, self.office, self.page, self.owner, self.proxy, self.secrets, self.changed = Path(folder), office, page, owner, proxy, secrets, changed
        self._run, self._sleep = run, sleep
        self.step = self.link = self.error = ""
        self.address = ""
        self._thread: threading.Thread | None = None

    # ---- what the page shows ----

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def state(self) -> dict:
        link = self.office.link
        mark = self.office.mark
        return {"linked": link is not None, "address": f"https://{link['host']}/" if link else "", "busy": self.busy, "step": self.step, "link": self.link, "error": self.error,
                "problem": self.office.cloud_problem, "phone_on": bool(self.owner()), "update": bool(link) and self._can_update(mark), "heard": self.office.heard or None}

    def _can_update(self, mark: str) -> bool:
        """``mark``: the code that the server says it runs; "" while it has not said so. A server that answers with an error never says it, and needs the button most (2026-12-24: it was gone)."""
        from app.mail.office import AWAY

        if not mark:
            return self.office.cloud_problem not in ("", AWAY)
        return mark != code_mark() or self._app() not in ("", self._sent())

    def _app(self) -> str:
        """The version of the Android app that this Mac has built, or ""."""
        try:
            return (self.folder / "android" / "version").read_text(encoding="utf-8").strip() if (self.folder / "android" / "XENIO.apk").is_file() else ""
        except OSError:
            return ""

    def _sent(self) -> str:
        """The one that the server has."""
        try:
            return (self.folder / "cloud_app").read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _say(self, step: str, link: str = "") -> None:
        self.step, self.link = step, link
        self.changed()

    # ---- you make the server ----

    def _key(self) -> Path:
        key = self.folder / "cloud_key"
        if not key.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            self._run([_ssh_program("ssh-keygen"), "-q", "-t", "ed25519", "-N", "", "-C", NAME, "-f", str(key)], check=True, capture_output=True, timeout=20)
        return key

    def script(self) -> str:
        public = self._key().with_suffix(".pub").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+ xenio-cloud", public):
            raise SetupError("XENIO's key for the server could not be read")
        return (HERE / "make.sh").read_text(encoding="utf-8").replace("@KEY@", public)

    # ---- XENIO sets it up ----

    def begin(self, line: str) -> None:
        found = LINE.search(" ".join(line.split()))
        if not found:
            raise SetupError("paste the whole line that starts with XENIO, as Azure printed it")
        try:
            address = ipaddress.ip_address(found.group(1))
        except ValueError:
            raise SetupError("that is not a server's address") from None
        if not address.is_global:
            raise SetupError("that is not a server's address")
        if not self.owner():
            raise SetupError("switch on XENIO on your phone first (Settings, Phone): the server joins the same private network")
        if self.office.link is not None:
            raise SetupError("XENIO Cloud is set up already")
        self._start(lambda: self._set_up(str(address), found.group(2)))

    def update(self) -> None:
        if self.office.link is None:
            raise SetupError("XENIO Cloud is not set up yet")
        self._start(self._update)

    def _start(self, work: Callable[[], None]) -> None:
        if self.busy:
            raise SetupError("XENIO is at it already")

        def go() -> None:
            self.error = ""
            try:
                work()
            except (SetupError, MailError) as exc:
                self.error = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown, never fatal
                log.exception("XENIO Cloud could not be set up")
                self.error = f"something went wrong ({type(exc).__name__}); details are in XENIO's log"
            self._thread = None
            self._say("")

        self._thread = threading.Thread(target=go, name="xenio-cloud-setup", daemon=True)
        self._thread.start()

    def _ssh(self, command: str, data: bytes | None = None, timeout: float = 60, may_fail: bool = False, again: bool = False) -> str:
        """``again``: this step may run twice, so it is tried again wherever the line breaks. Any other only when the server was not reached at all."""
        for wait in (*AGAIN, None):
            try:
                return self._ssh_once(command, data, timeout, may_fail)
            except LineError as exc:
                if wait is None or not (again or exc.before):
                    raise
                said, self.step = self.step, "The internet dropped: XENIO tries again"
                self.changed()
                self._sleep(wait)
                self.step = said
                self.changed()
        raise AssertionError

    def _ssh_once(self, command: str, data: bytes | None, timeout: float, may_fail: bool) -> str:
        options = ["-i", str(self._key()), "-o", f"UserKnownHostsFile={self.folder / 'cloud_hosts'}", "-o", f"HostKeyAlias={NAME}", "-o", "StrictHostKeyChecking=yes",
                   "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-F", "/dev/null" if host.MAC else "none"]
        if self.address == NAME:
            options += ["-o", "ProxyCommand=" + (subprocess.list2cmdline(self.proxy()) if host.WINDOWS else shlex.join(self.proxy()))]
        try:
            done = self._run([_ssh_program("ssh"), *options, f"xenio@{self.address}", command], input=data or b"", capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            if may_fail:
                return ""
            raise LineError("the server did not answer in time: your internet may be weak. Press it again when it is better") from None
        if done.returncode and not may_fail:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            log.warning("The server said: %s", " | ".join(said[-6:]))
            if "Host key verification failed" in done.stderr.decode("utf-8", "replace"):
                raise SetupError("the server's key is not the one Azure printed: nothing was sent to it")
            if done.returncode == 255:  # ssh's own: the line, not the step
                raise LineError("the line to the server broke: your internet may be weak. Press it again when it is better", before=bool(_NOT_THERE.search(" ".join(said[-6:]))))
            raise SetupError(f"the server refused a step: {(said or ['no reason given'])[-1][:200]}")
        return done.stdout.decode("utf-8", "replace") if not done.returncode else ""

    def _send_code(self, update: bool = False) -> None:
        app = self._app()
        has_it = update and app != "" and app == self._sent()  # 13 of 15 MB were a phone app that had not changed: four minutes on a phone's hotspot (2026-12-24)
        code = bundle(self.page, None if has_it else self.folder / "android" / "XENIO.apk")
        if update:
            self._say(f"Sending {max(1, round(len(code) / 1e6))} MB to the server" + ("" if has_it else ", with the new phone app: this takes some minutes on a weak line"))
        self._ssh("sudo rm -rf /opt/xenio-cloud.new && sudo mkdir -p /opt/xenio-cloud.new && sudo tar xz -C /opt/xenio-cloud.new", code, 180 + len(code) // 30_000, again=True)  # also over a weak line
        if update:
            self._say("Starting the new version on the server")
        self._ssh("sudo bash /opt/xenio-cloud.new/app/cloud/server/install.sh", timeout=900)
        (self.folder / "cloud_app").write_text(app, encoding="utf-8")

    def _tailscale(self) -> dict:
        try:
            return json.loads(self._ssh("sudo tailscale status --json", may_fail=True) or "{}")
        except ValueError:
            return {}

    def _set_up(self, address: str, host_key: str) -> None:
        self.address = address
        (self.folder / "cloud_hosts").write_text(f"{NAME} {host_key}\n", encoding="utf-8")
        self._say("Waiting for the server to start")
        for _ in range(30):
            if "ready" in self._ssh("echo ready", timeout=30, may_fail=True):
                break
            self._sleep(6)
        else:
            raise SetupError("the server does not answer. Is it running in Azure? If it was set up before, make a new one")
        self._say("Installing XENIO on the server (three or four minutes)")
        self._send_code()
        host = self._join_network()
        self._say("Opening its private address")
        self._ssh("sudo tailscale serve --bg --https=443 http://127.0.0.1:8770", timeout=60)
        self._reach(host)
        self._say("Moving your mail queue over")
        with self.office.still():
            packed = self.office.store.pack()
            given = self.secrets()
            given["config"] = {**given["config"], "owner": self.owner(), "host": host, "address": f"https://{host}/"}
            try:  # the server does nothing with any of this until this Mac has said hello to it, so there are never two post offices
                self._ssh("sudo sh -c 'cd /var/lib/xenio-cloud && tar x --no-same-permissions --no-same-owner && chown xenio-cloud:xenio-cloud *.json && chmod 600 *.json && "
                          "systemctl restart xenio-cloud'", self._secrets_tar(given, packed), 90)
                self._reach(host)
                self.office.join(host, packed)
                if self.office.cloud_problem or self.office.heard == 0:
                    raise SetupError("the server was set up, but does not answer this Mac. Your mail stays with the Mac; try again")
            except BaseException:
                self._ssh("sudo sh -c 'systemctl disable --now xenio-cloud; rm -f /var/lib/xenio-cloud/moving.json'", may_fail=True)
                self.office.unjoin(packed)
                raise
        self._say("Closing every door but your private network")
        self._ssh("sudo ufw default deny incoming && sudo ufw allow in on tailscale0 && sudo ufw allow 41641/udp && sudo ufw --force enable", timeout=60)
        self.address = NAME

    @staticmethod
    def _secrets_tar(given: dict, packed: dict) -> bytes:
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as tar:
            for name, value in (("cloud.json", given["config"]), ("google_token.json", given["google"]), ("moving.json", packed)):
                data = json.dumps(value).encode()
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(data), 0o600
                tar.addfile(info, io.BytesIO(data))
        return out.getvalue()

    def _join_network(self) -> str:
        """The server signs in to your Tailscale: you open the link, once. Its name on your network."""
        self._say("Joining your private network")
        for turn in range(200):
            now = self._tailscale()
            if now.get("BackendState") == "Running":
                me = now.get("Self") or {}
                host = str(me.get("DNSName") or "").rstrip(".").lower()
                owner = str(((now.get("User") or {}).get(str(me.get("UserID"))) or {}).get("LoginName") or "")
                if owner.lower() != self.owner().lower():
                    self._ssh("sudo tailscale logout", may_fail=True)
                    raise SetupError("the server was signed in with another Tailscale account than this Mac: use the same one")
                if not re.fullmatch(r"xenio-cloud[a-z0-9-]*\.[a-z0-9.-]+\.ts\.net", host):
                    raise SetupError("Tailscale gave the server no name")
                return host
            if turn % 40 == 0:  # asks for a link, and waits for you in the background
                self._ssh(f"sudo sh -c 'pkill -x tailscale; nohup tailscale up --hostname={NAME} >/dev/null 2>&1 </dev/null &'", may_fail=True)
            link = _LOGIN.fullmatch(str(now.get("AuthURL") or ""))
            self._say("Sign the server in to your private network" if link else "Joining your private network", link.group(0) if link else "")
            self._sleep(3)
        raise SetupError("nobody signed the server in: press Set up again and open the link")

    def _reach(self, host: str) -> None:
        for _ in range(24):  # the first time, Tailscale fetches a certificate for the address
            try:
                if self.office._line(host).ask("GET", "/alive", timeout=20).get("ok"):
                    return
            except (ConnectionError, MailError):
                pass
            self._sleep(5)
        raise SetupError("your Mac cannot reach the server over Tailscale. Is phone access on, and HTTPS allowed at login.tailscale.com/admin/dns?")

    def _update(self) -> None:
        self.address = NAME
        self._say("Updating the server")
        self._send_code(update=True)
        self._reach(self.office.link["host"])
        self.office.hello()
