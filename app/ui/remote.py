"""XENIO on your phone: a second door, closed until you open it.

The interface's own server stays as it was: this Mac only, with a key made at each start. This is another one, for your own
devices, and three things stand in front of it:

1. **Your private network.** It listens on 127.0.0.1 too. The only way in from outside is Tailscale, which XENIO runs for
   itself (its own process and folder, no change to the Mac's network, no administrator password): encrypted from the phone
   to the Mac, and reachable only by devices signed in to YOUR Tailscale account. Nothing is put on the public internet;
   a request through Tailscale's public "Funnel" is refused.
2. **Your account.** Tailscale says who is asking; anyone but the account this Mac is signed in with is refused.
3. **Your yes, on this Mac.** A phone asks to be added while you are adding one, shows a six digit code, and you allow it
   here. It gets its own key (a cookie no script can read); the Mac keeps only the key's fingerprint, and Remove ends it at
   once, open pages included.

A phone can talk to XENIO, give it work on the Mac, answer its questions and read its pages. It cannot open the Mac's
microphone, change XENIO's settings, manage devices or backups, or say yes to a high-risk action: ``PHONE_ROUTES`` is the
whole list of what it reaches, so a new route is closed to it until it is added there.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from app.host import LINUX, WINDOWS
from app.logging_setup import event
from app.mail import aloud
from app.ui import live, push
from app.voice.wakeword import WakeWordError, create_phone_detector

log = logging.getLogger("xenio.remote")

PORT = 8766
COOKIE = "__Host-xenio"
COOKIE_DAYS = 400  # the longest a browser keeps one
ADDING_SECONDS = 600  # "Add a phone" stays open this long
MAX_ASKING = 3
MAX_DEVICES = 10
TAILSCALE_NAME = "xenio"
SEEN_EVERY = 300.0  # "last seen" is written to the file at most this often
SCREEN_NOTED_EVERY = 300.0
MAX_WATCHING = 3

_RUN = r"/engineering/runs/[\w-]{4,40}"
_CHAT = r"/chats/chat_[0-9a-f]{16}"
_IMG = r"/images/img_[0-9a-f]{16}"
# Everything a phone may reach. Left out on purpose: the Mac's microphone and orb, settings, location, skills, backups,
# sharing (it opens files on the Mac), starting to record a meeting, the War Room's buttons.
PHONE_ROUTES = tuple((method, re.compile("/api/v1" + route)) for method, route in (
    ("GET", r"/(snapshot|events|chats|approvals|models|agents|tasks|projects|schedules|memory|profile|learning|context|activity|audit|"
            r"health|tools|settings|notifications|brief|images|web-images|desktop-stats|foundry|meetings|location)"),
    ("GET", r"/mail(/work)?"), ("POST", r"/mail"), ("POST", r"/(chat|uploads|tasks|reminders|memory|learning|images|models|notifications|brief|profile)"),
    ("POST", r"/chat/(cancel|new|edit|regenerate|branch)"), ("GET", _CHAT + "/messages"), ("POST", _CHAT),
    ("POST", r"/assistant/(pause|dismiss)"), ("POST", r"/approvals/(grant/end|[0-9a-f]{6,32})"),
    ("POST", r"/tasks/\d{1,9}"), ("DELETE", r"/tasks/\d{1,9}"), ("DELETE", r"/reminders/[0-9a-f]{6,32}"),
    ("GET", r"/engineering/runs"), ("POST", r"/engineering/runs"), ("GET", _RUN + "(/diff|/report)?"),
    ("POST", _RUN + "/(approve|cancel|apply|push|pull_request)"), ("POST", r"/phantom/(answer|choose|stop)"),
    ("GET", r"/meetings/(events|transcript|upcoming|briefing|participation|board|capture)"),
    ("POST", r"/meetings/(team|command|edit|job|approve|nudge)"),
    ("GET", r"/foundry/(workflows/[\w-]{4,40}|live/[\w-]{4,40}/[\w-]{1,80}|file/[\w-]{4,40}/.{1,400})"),
    ("GET", r"/web-images/wi_[0-9a-f]{20}"), ("GET", _IMG + "(/file)?"), ("POST", _IMG),
    ("GET", r"/learning/(topics|lessons)/\d{1,9}"), ("GET", r"/learning/dsa(/.{1,60})?"),
    ("POST", r"/voice/(transcribe|speak)"),
    ("GET", r"/phone/(me|screen|live)"), ("POST", r"/phone/(push|leave|live|hear)")))
# before a phone is added, only these answer
ASKING_ROUTES = {("GET", "/api/v1/phone/hello"), ("POST", "/api/v1/phone/ask"), ("POST", "/api/v1/phone/check")}


class RemoteError(Exception):
    def __init__(self, message: str, status: int = 403):
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _print_of(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def device_name(raw: str) -> str:
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(raw or "")).split())[:40]
    return text or "A phone"


# ---- what is kept ----------------------------------------------------------------------------------------------------

class Kept:
    """``remote.json`` in XENIO's data folder, readable by you only: the switches, the devices (fingerprints, never keys) and
    XENIO's signing key for notifications."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        raw = raw if isinstance(raw, dict) else {}
        self.on = raw.get("on") is True
        self.awake = raw.get("awake") is True
        self.screen = raw.get("screen") is True
        self.push_key = str(raw.get("push_key") or "")
        self.devices: list[dict] = [d for d in raw.get("devices") or [] if isinstance(d, dict) and d.get("id") and d.get("print")]

    def save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump({"on": self.on, "awake": self.awake, "screen": self.screen, "push_key": self.push_key, "devices": self.devices}, f, indent=1)
            os.chmod(tmp, 0o600)
            tmp.replace(self.path)


@dataclass
class Asking:
    """A phone waiting to be allowed."""

    id: str
    name: str
    code: str
    secret_print: str
    until: float
    state: str = "waiting"  # waiting, allowed, refused
    at: str = field(default_factory=_now)


# ---- Tailscale, run by XENIO for itself ---------------------------------------------------------------------------------

def _find(name: str) -> str | None:
    return shutil.which(name) or next((p for p in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}", f"/usr/bin/{name}", f"/usr/sbin/{name}")
                                       if os.access(p, os.X_OK)), None)


_LOGIN_LINK = re.compile(r"https://login\.tailscale\.com/[\w./?=&%:-]+")


class Tailnet:
    """XENIO's own Tailscale: a process in "userspace" mode with its own folder, so it needs no password, makes no network
    interface and leaves another Tailscale on this Mac alone. ``look`` moves it one step on and says where it stands:
    missing, starting, sign_in (link), https (link), ready (address, owner), or problem (why)."""

    def __init__(self, folder: Path, target: str, run=subprocess.run, popen=subprocess.Popen, find: Callable[[str], str | None] = _find):
        self.folder, self.target = folder, target
        self._run, self._popen, self._find = run, popen, find
        self.daemon: subprocess.Popen | None = None
        self._up: subprocess.Popen | None = None
        self.host = self.owner = ""

    @property
    def socket(self) -> Path:
        return self.folder / "ts.sock"

    def _cli(self, *args: str, timeout: float = 10.0) -> subprocess.CompletedProcess | None:
        cli = self._find("tailscale")
        if cli is None:
            return None
        try:
            return self._run([cli, f"--socket={self.socket}", *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:  # "serve" waits for you to allow HTTPS: what it said so far has the link
            text = lambda b: b.decode("utf-8", "ignore") if isinstance(b, bytes) else (b or "")  # noqa: E731
            return subprocess.CompletedProcess(args, 124, text(exc.stdout), text(exc.stderr))
        except OSError:
            return None

    def _json(self, *args: str) -> dict:
        done = self._cli(*args)
        try:
            data = json.loads(done.stdout) if done is not None and done.stdout else {}
        except ValueError:
            data = {}
        return data if isinstance(data, dict) else {}

    def _start_daemon(self) -> bool:
        program = self._find("tailscaled")
        if program is None:
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        os.chmod(self.folder, 0o700)
        self._end_left_over()
        out = (self.folder / "tailscaled.log").open("wb")  # started afresh each time: never grows without end
        try:
            self.daemon = self._popen([program, "--tun=userspace-networking", f"--statedir={self.folder}", f"--socket={self.socket}",
                                       "--no-logs-no-support"], stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        finally:
            out.close()
        (self.folder / "pid").write_text(str(self.daemon.pid))
        return True

    def _end_left_over(self) -> None:
        """One a crashed XENIO left behind, and only that: the process must be tailscaled with this very folder."""
        try:
            pid = int((self.folder / "pid").read_text())
            command = self._run(["/bin/ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5).stdout
        except (OSError, ValueError, subprocess.SubprocessError):
            return
        if "tailscaled" in command and f"--statedir={self.folder}" in command:
            try:
                os.kill(pid, signal.SIGTERM)
                time.sleep(0.5)
            except OSError:
                pass

    def look(self) -> dict:
        if WINDOWS:  # Tailscale's private line there belongs to its own Windows service, which XENIO cannot run for itself
            return {"state": "problem", "why": "XENIO on your phone does not work with a Windows PC yet. It does with a Mac and with Linux."}
        if self._find("tailscale") is None or self._find("tailscaled") is None:
            return {"state": "missing"}
        if self.daemon is None or self.daemon.poll() is not None:
            if not self._start_daemon():
                return {"state": "missing"}
            return {"state": "starting"}
        status = self._json("status", "--json")
        where = status.get("BackendState") or ""
        if where == "NeedsMachineAuth":
            return {"state": "problem", "why": "Tailscale wants this Mac approved: open login.tailscale.com/admin/machines and approve “xenio”."}
        if where in ("NeedsLogin", "Stopped"):
            self.host = self.owner = ""
            if self._up is None or self._up.poll() is not None:  # asks for a sign-in link, and waits until you are signed in
                self._up = self._popen([self._find("tailscale"), f"--socket={self.socket}", "up", "--json", f"--hostname={TAILSCALE_NAME}"],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            link = _LOGIN_LINK.fullmatch(str(status.get("AuthURL") or ""))
            return {"state": "sign_in", "link": link.group(0)} if link else {"state": "starting"}
        if where != "Running":
            return {"state": "starting"}
        me = status.get("Self") or {}
        host = str(me.get("DNSName") or "").rstrip(".").lower()
        owner = str(((status.get("User") or {}).get(str(me.get("UserID"))) or {}).get("LoginName") or "")
        if not host or not owner:
            return {"state": "problem", "why": "Tailscale is signed in, but gave this Mac no name. Switch MagicDNS on at login.tailscale.com/admin/dns."}
        serving = self._serve(host)
        if serving is not None:
            return serving
        self.host, self.owner = host, owner
        return {"state": "ready", "address": f"https://{host}/", "owner": owner}

    def _serve(self, host: str) -> dict | None:
        """The address on your private network hands requests to XENIO's phone door. None: it does."""
        now = self._json("serve", "status", "--json")
        if any((now.get("AllowFunnel") or {}).values()):  # never on the public internet, whoever asked for it
            self._cli("serve", "reset")
            event(log, "A public address for XENIO was closed", logging.WARNING)
            now = {}
        handler = (((now.get("Web") or {}).get(f"{host}:443") or {}).get("Handlers") or {}).get("/") or {}
        if handler.get("Proxy") == self.target:
            return None
        done = self._cli("serve", "--bg", "--https=443", self.target, timeout=12)
        said = f"{done.stdout}\n{done.stderr}" if done is not None else ""
        if done is not None and done.returncode == 0:
            return None
        link = _LOGIN_LINK.search(said)
        if link:
            return {"state": "https", "link": link.group(0)}
        return {"state": "problem", "why": f"Tailscale could not open the private address: {push.clip(said, 200) or 'no answer'}"}

    def dial(self, host: str) -> ssl.SSLSocket:
        """A TLS connection to another of your own devices (XENIO Cloud). Tailscale carries it over a pair of sockets only this process
        holds: no port is opened on this Mac that another program could use to get into your network."""
        cli = self._find("tailscale")
        if cli is None or self.daemon is None or self.daemon.poll() is not None:
            raise ConnectionError("Tailscale is not running")
        ours, theirs = socket.socketpair()
        try:
            carrier = self._popen([cli, f"--socket={self.socket}", "nc", host, "443"], stdin=theirs, stdout=theirs, stderr=subprocess.DEVNULL)
        finally:
            theirs.close()
        ours.settimeout(20)
        try:
            return ssl.create_default_context().wrap_socket(ours, server_hostname=host)
        except OSError:
            ours.close()
            raise
        finally:  # it ends when our side closes
            threading.Thread(target=carrier.wait, name="xenio-line", daemon=True).start()

    def sign_out(self) -> None:
        self._cli("logout", timeout=15)

    def close(self) -> None:
        for process in (self._up, self.daemon):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()
        self._up = self.daemon = None
        self.host = self.owner = ""
        try:
            (self.folder / "pid").unlink(missing_ok=True)
        except OSError:
            pass


# ---- the door --------------------------------------------------------------------------------------------------------------

class Remote:
    """The switch, the devices, the notifications, and the second server while it is on."""

    def __init__(self, ctl, data_dir: Path, tailnet: Tailnet | None = None, port: int = PORT, post=None, popen=subprocess.Popen):
        self.ctl = ctl
        self.kept = Kept(data_dir / "remote.json")
        self.apps: Callable[[], dict] = dict  # XENIO's own app on your phone, which the server knows (app/mail/office.py)
        self.port = port
        self.tailnet = tailnet or Tailnet(data_dir / "tailscale", f"http://127.0.0.1:{port}")
        self.server = None
        self.where: dict = {"state": "off"}
        self._post = post
        self._popen = popen
        self._awake: subprocess.Popen | None = None
        self._asking: dict[str, Asking] = {}
        self._adding_until = 0.0
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._screen_noted = 0.0
        self._seen_saved = 0.0
        self._data_dir = data_dir
        self._watching: dict[str, live.Live] = {}  # one live view for each phone
        self._ears: dict[str, tuple] = {}  # each phone's own "Hey XENIO" ears: (detector, lock)
        self._ear_model = None
        self._ear_lock = threading.Lock()
        self._make_ears = lambda: create_phone_detector(ctl.settings)
        self._make_live = lambda: live.Live(live.build(self._data_dir))

    # ---- on and off ----

    def start(self) -> None:
        """At XENIO's start: only when you left it on."""
        if self.kept.on:
            self._open()

    def _open(self) -> None:
        from app.ui.server import UiServer

        with self._lock:
            if self.server is None:
                try:
                    self.server = UiServer(self.ctl, port=self.port, door=self)
                except OSError as exc:
                    self._say({"state": "problem", "why": f"Port {self.port} on this Mac is in use ({exc.strerror or exc})."})
                    return
                self.server.start()
            self._say({"state": "starting"})
            if self._thread is None or self._stop.is_set() or not self._thread.is_alive():
                self._stop = threading.Event()
                self._thread = threading.Thread(target=self._keep, args=(self._stop,), name="xenio-remote", daemon=True)
                self._thread.start()
            self._keep_awake()
            if self.kept.screen:
                self._prepare_live()

    def close(self) -> None:
        """Off (or XENIO is closing): every phone's page ends now."""
        with self._lock:
            self._stop.set()
            self._wake.set()
            server, self.server = self.server, None
            self._asking.clear()
            self._adding_until = 0.0
            watching = list(self._watching.values())
            self._watching.clear()
        for view in watching:
            view.close()
        if server is not None:
            server.stop()
        self.tailnet.close()  # a question to it that is still open ends with it
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(8)
            self.tailnet.close()  # and nothing it started in that moment stays
        self._keep_awake(False)
        self._say({"state": "off"})

    def _keep(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                now = self.tailnet.look()
            except Exception as exc:  # noqa: BLE001 - looked at again
                log.exception("Tailscale could not be read")
                now = {"state": "problem", "why": f"Tailscale could not be read ({type(exc).__name__})"}
            if stop.is_set():
                return
            self._say(now)
            self._wake.wait(20 if now["state"] == "ready" else 2 if now["state"] in ("starting", "sign_in", "https") else 10)
            self._wake.clear()

    def _say(self, now: dict) -> None:
        if now != self.where:
            if now["state"] != self.where["state"]:
                event(log, "Phone access", state=now["state"])
            self.where = now
            self._changed()

    def _changed(self) -> None:
        self.ctl.hub.publish("remote.changed", {})  # no detail in it, and never sent to a phone

    def _keep_awake(self, on: bool | None = None) -> None:
        want = (self.kept.on and self.kept.awake) if on is None else on
        running = self._awake is not None and self._awake.poll() is None
        if want and not running and LINUX and shutil.which("systemd-inhibit"):
            self._awake = self._popen(["systemd-inhibit", "--what=sleep:idle", "--who=XENIO", "--why=Your phone can reach XENIO", "tail", f"--pid={os.getpid()}", "-f", "/dev/null"],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif want and not running and os.path.exists("/usr/bin/caffeinate"):
            # -s: only while the charger is in; -w: ends with XENIO, whatever happens to it
            self._awake = self._popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif not want and running:
            self._awake.terminate()
            self._awake.wait(3)
            self._awake = None

    # ---- what the Mac's Settings page does (never a phone) ----

    def status(self) -> dict:
        with self._lock:
            self._tidy()
            left = max(0, int(self._adding_until - time.monotonic()))
            return {"on": self.kept.on, "awake": self.kept.awake, "screen": self.kept.screen, **{k: self.where.get(k) for k in ("state", "link", "address", "why")},
                    "adding": left, "asking": [{"id": a.id, "name": a.name, "code": a.code, "at": a.at} for a in self._asking.values() if a.state == "waiting"],
                    "devices": [self._shown(d) for d in self.kept.devices]}

    @staticmethod
    def _shown(d: dict) -> dict:
        return {"id": d["id"], "name": d.get("name") or "A phone", "added": d.get("added") or "", "seen": d.get("seen") or "", "notes": bool(d.get("push"))}

    def op(self, op: str, payload: dict) -> dict:
        if op == "on":
            self.kept.on = True
            self.kept.save()
            self._open()
            self.ctl.record_system("Phone access switched on")
        elif op == "off":
            self.kept.on = False
            self.kept.save()
            self.close()
            self.ctl.record_system("Phone access switched off")
        elif op == "link":  # Tailscale's own page, opened in your browser: you sign in there, never here
            link = str(self.where.get("link") or "")
            if not _LOGIN_LINK.fullmatch(link):
                raise RemoteError("there is nothing to open right now", 409)
            import webbrowser

            webbrowser.open(link)
        elif op == "add":
            if not self.kept.on:
                raise RemoteError("switch phone access on first", 409)
            if len(self.kept.devices) >= MAX_DEVICES:
                raise RemoteError(f"at most {MAX_DEVICES} devices: remove one first", 409)
            self._adding_until = time.monotonic() + ADDING_SECONDS
            self._changed()
        elif op == "done":
            self._adding_until = 0.0
            self._changed()
        elif op in ("allow", "refuse"):
            self._answer(str(payload.get("id") or ""), op == "allow")
        elif op == "remove":
            self.remove(str(payload.get("id") or ""))
        elif op in ("awake", "screen"):
            setattr(self.kept, op, payload.get("on") is True)
            self.kept.save()
            self._keep_awake()
            if op == "screen":
                self.ctl.record_system(f"Phones {'may' if self.kept.screen else 'may not'} see this Mac's screen")
                if self.kept.screen:
                    self._prepare_live()
            self._changed()
        elif op == "test":
            if not self.notify("XENIO", "Notifications reach your phone.", wait=True):
                raise RemoteError("no phone took it: open XENIO on the phone, then Menu, and switch notifications on", 409)
        else:
            raise RemoteError(f"unknown action: {op}", 422)
        return self.status()

    def _answer(self, asking_id: str, yes: bool) -> None:
        with self._lock:
            self._tidy()
            asking = self._asking.get(asking_id)
            if asking is None or asking.state != "waiting":
                raise RemoteError("that phone is not asking any more: try again on the phone", 409)
            asking.state = "allowed" if yes else "refused"
            asking.until = time.monotonic() + 120  # time for the phone to collect its answer
            if yes:
                self._adding_until = 0.0
        self.ctl.record_system(f"{asking.name} was {'allowed to use XENIO' if yes else 'refused'}")
        self._changed()

    def remove(self, device_id: str) -> None:
        with self._lock:
            gone = next((d for d in self.kept.devices if d["id"] == device_id), None)
            if gone is None:
                raise RemoteError("that device is not on the list", 404)
            self.kept.devices = [d for d in self.kept.devices if d["id"] != device_id]
            self._ears.pop(device_id, None)
            self.kept.save()
        self.ctl.record_system(f"{gone.get('name') or 'A phone'} was removed: it cannot use XENIO any more")
        self._changed()  # also wakes its open stream, which then ends

    # ---- who is at the door ----

    def _tidy(self) -> None:
        now = time.monotonic()
        self._asking = {k: a for k, a in self._asking.items() if a.until > now}

    def outside(self, headers) -> None:
        """Steps 1 and 2, before anything else is read. Raises RemoteError."""
        host, owner = self.tailnet.host, self.tailnet.owner
        if headers.get("Tailscale-Funnel-Request"):
            raise RemoteError("XENIO never answers from the public internet")
        if not host or (headers.get("Host") or "").lower() not in (host, f"{host}:443"):
            raise RemoteError("this is not XENIO's address", 421)
        if len(headers.get_all("Tailscale-User-Login") or []) != 1 or not hmac.compare_digest(
                (headers.get("Tailscale-User-Login") or "").encode(), owner.encode()):
            raise RemoteError("XENIO only answers its owner's own devices")

    def origin(self) -> str:
        return f"https://{self.tailnet.host}"

    def device(self, headers) -> dict | None:
        """Step 3: the device whose key this is."""
        jar = [part.strip().partition("=") for part in (headers.get("Cookie") or "").split(";")]
        given = [value for name, _, value in jar if name == COOKIE]
        if len(given) != 1:
            return None
        device_id, _, secret = given[0].partition(".")
        with self._lock:
            found = next((d for d in self.kept.devices if hmac.compare_digest(d["id"].encode(), device_id.encode())), None)
            if found is None or not secret or not hmac.compare_digest(found["print"].encode(), _print_of(secret).encode()):
                return None
            found["seen"] = _now()
            if time.monotonic() - self._seen_saved > SEEN_EVERY or not self._seen_saved:
                self._seen_saved = time.monotonic()
                self.kept.save()
            return found

    def still(self, device_id: str) -> bool:
        return any(d["id"] == device_id for d in self.kept.devices)

    @staticmethod
    def may(method: str, path: str) -> bool:
        return any(m == method and rx.fullmatch(path) for m, rx in PHONE_ROUTES)

    # ---- adding a phone ----

    def hello(self) -> dict:
        return {"adding": time.monotonic() < self._adding_until}

    def ask(self, name: str) -> dict:
        with self._lock:
            self._tidy()
            if time.monotonic() >= self._adding_until:
                raise RemoteError("On your Mac, open XENIO, then Settings, and press “Add a phone”. Then try again here.", 409)
            if len(self._asking) >= MAX_ASKING:
                raise RemoteError("too many phones are asking: wait a few minutes", 429)
            codes = {a.code for a in self._asking.values()}
            code = next(c for c in iter(lambda: f"{secrets.randbelow(10**6):06d}", None) if c not in codes)
            secret = secrets.token_urlsafe(32)
            asking = Asking(secrets.token_hex(8), device_name(name), code, _print_of(secret), self._adding_until)
            self._asking[asking.id] = asking
        self._changed()
        self.ctl.desktop_notify("A phone wants to use XENIO", f"{asking.name} shows the code {code[:3]} {code[3:]}. Allow it in XENIO's Settings, if it is yours.")
        return {"id": asking.id, "secret": secret, "code": code, "seconds": int(asking.until - time.monotonic())}

    def check(self, asking_id: str, secret: str) -> tuple[str, str | None]:
        """How it stands for the phone that asked; once, when allowed, its key."""
        with self._lock:
            self._tidy()
            asking = self._asking.get(asking_id)
            if asking is None or not hmac.compare_digest(asking.secret_print.encode(), _print_of(secret).encode()):
                return "expired", None
            if asking.state == "waiting":
                return "waiting", None
            del self._asking[asking_id]
            if asking.state != "allowed":
                return "refused", None
            key, device_id = secrets.token_urlsafe(32), secrets.token_hex(8)
            self.kept.devices.append({"id": device_id, "name": asking.name, "print": _print_of(key), "added": _now(), "seen": _now()})
            self.kept.save()
        self._changed()
        return "allowed", f"{device_id}.{key}"

    @staticmethod
    def cookie(key: str | None) -> str:
        life = COOKIE_DAYS * 86400 if key else 0
        return f"{COOKIE}={key or ''}; Path=/; Max-Age={life}; Secure; HttpOnly; SameSite=Strict"

    # ---- what a phone sees of XENIO ----

    def me(self, device: dict) -> dict:
        self._signing_key()
        return {"name": device.get("name"), "notes": bool(device.get("push")), "push_key": push.public_key(self.kept.push_key), "screen": self.kept.screen}

    def snapshot(self, data: dict, device: dict) -> dict:
        return {**data, "voice": self.voice(data.get("voice") or {}), "overlay": None, "phone": {"name": device.get("name"), "screen": self.kept.screen}}

    @staticmethod
    def voice(info: dict) -> dict:
        """The Mac's ears and mouth are not the phone's: its page records and plays by itself."""
        return {**info, "engine": False, "wake": False, "problem": None}

    def event(self, sent: dict) -> dict | None:
        kind = str(sent.get("type") or "")
        if kind.startswith(("remote.", "overlay.")):
            return None
        if kind == "voice.changed":
            return {**sent, "data": self.voice(sent.get("data") or {})}
        return sent

    def decide_ok(self, approval_id: str, decision: str) -> None:
        """A no is always fine. A yes to something high-risk is given at the Mac."""
        if decision != "deny" and any(r["id"] == approval_id and r.get("strict") for r in self.ctl.confirmer.pending()):
            raise RemoteError("This one is high-risk, so the yes has to be given on your Mac. You can say no from here.")

    # ---- "Hey XENIO", said to the phone ----

    def _ears_of(self, device_id: str) -> tuple:
        with self._ear_lock:
            if device_id not in self._ears:
                if self._ear_model is None:
                    self._ear_model = self._make_ears()
                self._ears[device_id] = (self._ear_model.another(), threading.Lock())
            return self._ears[device_id]

    def hear(self, device: dict, sound: bytes, fresh: bool) -> dict:
        """A moment of sound from a phone whose "Hey XENIO" is on: was it said? Nothing is kept, written down or passed on.
        ``fresh``: a new sound, not the last one going on. No sound at all: get ready."""
        try:
            ears, lock = self._ears_of(device["id"])
        except WakeWordError as exc:
            event(log, "Wake word for phones is not available", logging.WARNING, why=str(exc))
            raise RemoteError("Your Mac cannot listen for \"Hey XENIO\" at the moment.", 503) from None
        samples = np.frombuffer(sound[:len(sound) // 2 * 2], dtype="<i2")
        with lock:
            if fresh:
                ears.reset()
            heard = bool(samples.size) and ears.process(samples) is not None
        if not heard or self.ctl.state.paused:
            return {"wake": False}
        if not self.ctl.woke(device["id"]):
            return {"wake": False, "mac": True}  # the Mac beside it heard you too, and is already on it
        event(log, "Wake word from a phone")
        return {"wake": True}

    def _may_look(self, device: dict) -> None:
        if not self.kept.screen:
            raise RemoteError("Seeing the screen is off. Switch it on, on your Mac: Settings, Phone.", 409)
        if time.monotonic() - self._screen_noted > SCREEN_NOTED_EVERY or not self._screen_noted:
            self._screen_noted = time.monotonic()
            self.ctl.record_system(f"{device.get('name')} looked at this Mac's screen")

    def watch(self, device: dict):
        """The Mac's screen, live, until the phone stops looking, is removed, or you switch it off. Nothing is kept.
        Returns the records to send, and what to call when the phone is gone."""
        self._may_look(device)
        with self._lock:
            before = self._watching.pop(device["id"], None)  # the same phone looking again: the old view ends
            if len(self._watching) >= MAX_WATCHING:
                raise RemoteError("Enough phones are watching already.", 429)
        if before is not None:
            before.close()
        try:
            view = self._make_live()
        except (live.LiveError, OSError) as exc:
            raise RemoteError(str(exc) or "Live video could not start.", 503) from None
        with self._lock:
            self._watching[device["id"]] = view

        def done() -> None:
            with self._lock:
                if self._watching.get(device["id"]) is view:
                    del self._watching[device["id"]]
            if why := view.close():
                event(log, "Live video ended", logging.WARNING, why=why)

        return view.records(lambda: self.kept.on and self.kept.screen and self.still(device["id"]) and self._watching.get(device["id"]) is view), done

    def _prepare_live(self) -> None:
        """Compiled before it is first wanted, so the first look does not wait."""
        def work() -> None:
            try:
                live.build(self._data_dir)
            except live.LiveError as exc:
                event(log, "Live video is not available", logging.WARNING, why=str(exc))
        threading.Thread(target=work, name="xenio-live-build", daemon=True).start()

    def slower(self, device: dict) -> None:
        """The phone says its pictures arrive late."""
        if view := self._watching.get(device["id"]):
            view.slower()

    def screen(self, device: dict) -> tuple[bytes, str]:
        """One picture of the Mac's screen, now, never kept: for a phone that cannot play the live video."""
        self._may_look(device)
        from app.vision.capture import CaptureError, ScreenCapture

        try:
            shot = ScreenCapture(max_edge=1600).capture_screen()
        except CaptureError as exc:
            raise RemoteError(str(exc), 503) from None
        return shot.data, shot.mime

    # ---- notifications ----

    def _signing_key(self) -> None:
        with self._lock:
            if not self.kept.push_key:
                self.kept.push_key = push.new_key()
                self.kept.save()

    def subscribe(self, device: dict, raw: dict) -> dict:
        self._signing_key()
        with self._lock:
            if raw.get("off") is True:
                device.pop("push", None)
            else:
                try:
                    device["push"] = push.clean_subscription(raw.get("subscription") if isinstance(raw.get("subscription"), dict) else {})
                except push.PushError as exc:
                    raise RemoteError(str(exc), 422) from None
            self.kept.save()
        self._changed()
        return {"notes": bool(device.get("push"))}

    def notify(self, title: str, message: str, page: str = "home", ttl: int = 12 * 3600, urgent: bool = False, only: str | None = None,
               tag: str = "", wait: bool = False, say: str = "") -> bool:
        """To every phone that asked for notifications (or ``only`` one, for an answer to what was asked there). Works wherever the phone is, Tailscale on or off.
        True when at least one took it (known only with ``wait``)."""
        if not self.kept.on or not self.kept.push_key:
            return False
        with self._lock:
            one = next((d for d in self.kept.devices if d["id"] == only), {})
        there = {} if one.get("push") else self.apps()  # XENIO Mobile opens this Mac's page too, and has notifications of its own
        apps = [{"id": a["id"], "push": a, "app": True} for a in there.get("apps") or [] if a.get("endpoint") and a.get("id")]
        phones = apps or [d for d in self.kept.devices if d.get("push") and only in (None, d["id"])]  # nothing comes twice
        if not phones:
            return False
        note = {"title": push.clip(title, 80) or "XENIO", "body": push.clip(message, 400), "page": page, "tag": tag, "n": int(time.time() * 1000) % 2_000_000_000}  # each its own: the same reminder comes again tomorrow
        if apps:  # it reads them to you
            note["say"] = aloud.short(say) if say else aloud.words(title, message, tag)
        if apps and self.tailnet.host:
            note["mac"] = f"https://{self.tailnet.host}/"  # where the app opens what only this Mac has
        took = []

        def work() -> None:
            for d in phones:
                sub = d.get("push")
                try:
                    push.send(sub, note, self.kept.push_key, ttl, urgent or d.get("app") is True, **({"post": self._post} if self._post else {}))
                    took.append(d["id"])
                except push.PushGone:
                    with self._lock:
                        if d.get("push") == sub:
                            d.pop("push", None)
                            self.kept.save()
                    self._changed()
                except Exception as exc:  # noqa: BLE001 - a note must never break what made it; the note is on the Mac too
                    event(log, "A phone notification did not go", logging.WARNING, why=str(exc)[:160])

        thread = threading.Thread(target=work, name="xenio-push", daemon=True)
        thread.start()
        if wait:
            thread.join(20)
        return bool(took)


__all__ = ["COOKIE", "PHONE_ROUTES", "PORT", "Remote", "RemoteError", "Tailnet"]
