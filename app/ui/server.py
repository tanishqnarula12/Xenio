"""The UI's local web server: ``http://127.0.0.1:<port>``, standard library only.

* Listens on 127.0.0.1 only. The ``Host`` header must name this server (no DNS rebinding); a browser request that
  changes something must come from this server's own page (``Origin``).
* Every ``/api/`` call carries the per-start token (``Authorization: Bearer …``). XENIO opens the browser with it in
  the URL fragment (never sent to a server, never logged); the page keeps it for the tab's lifetime only. No other
  page, and no command an agent runs, can call the API.
* The UI's files are served with a strict Content-Security-Policy (no inline script, no other origins).
* ``GET /api/v1/events`` is a Server-Sent-Events stream of ``app.ui.events`` envelopes; ``?since=<seq>`` replays what a
  reconnecting page missed, or sends ``stream.reset`` when that is too old (the page then reloads its snapshot).

* XENIO on your phone is a second server of this class with a ``door`` (app/ui/remote.py): also on 127.0.0.1, reached only
  through your private Tailscale network, with its own checks and its own short list of routes. This one never changes.

Each request runs in its own thread; work on XENIO's components goes through ``UiController``.
"""

from __future__ import annotations

import hmac
import json
import logging
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, parse_qs, urlsplit

from app import host as computer
from app.ui.approvals import ApprovalError
from app.ui.controller import SHARE_LIMIT, UiController, UiError, ui_dist
from app.ui.remote import ASKING_ROUTES, RemoteError
from app.voice.speech_text import after_wake_words

log = logging.getLogger("xenio.ui")

MAX_JSON = 256_000  # a 32,000-character message, escaped
MAX_MAIL = 3_800_000  # a campaign's PDF (2.5 MB) as text
MAX_HEARD = 128_000  # four seconds of a phone's sound, listened to for "Hey XENIO"
UPLOAD_LIMIT = 80 * 1024 * 1024
DRAIN_CAP = 4 * 1024 * 1024  # a too-large request up to this size is read (and dropped) so its 413 arrives
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
       "frame-src http://127.0.0.1:*; frame-ancestors 'none'; form-action 'self'")  # the one thing it may frame: an app the team built, running on this Mac
SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                    "Cross-Origin-Opener-Policy": "same-origin", "Permissions-Policy": "camera=(), geolocation=()"}
KEEPALIVE_SECONDS = 15.0
NOT_BUILT = (b"<!doctype html><meta charset=utf-8><title>XENIO</title><body style='font:16px system-ui;background:"
             b"#090a0c;color:#f5f5f7;padding:48px'><h1>The XENIO interface is not built yet</h1><p>Run <code>npm "
             b"install && npm run build</code> in the <code>ui</code> folder, then reload this page.</p>")


class _HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A page that closes its event stream is normal; anything else is logged once, without request content."""
        import sys

        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        log.exception("UI connection failed")


# What XENIO Code's team token may do: start, follow, read and approve/cancel/apply War Room runs. apply still waits for
# your answer through the PermissionGate (the orb, Approvals). Not push, not pull requests, nothing else in XENIO.
TEAM_ROUTES = (("GET", re.compile(r"/api/v1/engineering/runs")), ("POST", re.compile(r"/api/v1/engineering/runs")),
               ("GET", re.compile(r"/api/v1/engineering/runs/[\w-]{4,40}(/diff|/report)?")),
               ("POST", re.compile(r"/api/v1/engineering/runs/[\w-]{4,40}/(approve|cancel|apply)")))


class UiServer:
    def __init__(self, controller: UiController, host: str = "127.0.0.1", port: int = 8765, token: str | None = None,
                 dist: Path | None = None, extra_origins: tuple[str, ...] = (), door=None):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("the XENIO UI only listens on this computer (127.0.0.1)")
        self.controller = controller
        self.token = token or secrets.token_urlsafe(32)
        self.team_token = secrets.token_urlsafe(32)  # XENIO Code's door to the War Room: TEAM_ROUTES only (app/code/team.py)
        self.dist = dist or ui_dist()
        self.extra_origins = tuple(extra_origins)
        self.door = door  # app/ui/remote.py: this server is the phone's, not this Mac's
        self.stopping = threading.Event()
        self.closing = False  # XENIO was quit and is ending: every answer says so (app/main.py waits for it, then starts anew)
        self.show = None  # () -> opens XENIO's window; set by app/main.py where there is no Mac app to do it
        self._once: dict[str, float] = {}  # one-time codes for a window that XENIO opens itself -> until when
        self._once_lock = threading.Lock()
        self.httpd = _HTTPServer((host, port), _handler_for(self))
        self.port = self.httpd.server_address[1]
        self.host = host
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def launch_url(self) -> str:
        return f"{self.url}#token={self.token}"

    def window_url(self) -> str:
        """For a window that XENIO opens by a command: everybody can read a command, so it holds a code that works once, for a minute."""
        code = secrets.token_urlsafe(24)
        with self._once_lock:
            now = time.monotonic()
            self._once = {c: until for c, until in self._once.items() if until > now} | {code: now + 60}
        return f"{self.url}#once={code}"

    def redeem(self, code: str) -> str:
        with self._once_lock:
            return self.token if self._once.pop(code, 0) > time.monotonic() else ""

    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}", f"[::1]:{self.port}"}

    def allowed_origins(self) -> set[str]:
        return {f"http://{h}" for h in self.allowed_hosts()} | set(self.extra_origins)

    def start(self) -> None:
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="xenio-ui", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.controller.hub.wake_all()
        self.httpd.shutdown()
        self.httpd.server_close()


def _handler_for(server: UiServer):
    ctl = server.controller

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "XENIO"
        sys_version = ""

        def log_message(self, fmt, *args):  # never the URL (it can hold a query) or a body
            log.debug("ui %s %s", self.command, urlsplit(self.path).path)

        # ---- plumbing ----------------------------------------------------------------------------------------------

        def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for key, value in {**SECURITY_HEADERS, **(extra or {})}.items():
                self.send_header(key, value)
            if server.closing:
                self.send_header("X-XENIO-Closing", "1")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"),
                       "application/json; charset=utf-8", {"Cache-Control": "no-store"})

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        def _host_ok(self) -> bool:
            return (self.headers.get("Host") or "").lower() in server.allowed_hosts()

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            return origin is None or origin in server.allowed_origins()

        def _token_ok(self) -> bool:
            auth = self.headers.get("Authorization") or ""
            given = auth[7:] if auth.startswith("Bearer ") else ""
            return bool(given) and hmac.compare_digest(given.encode(), server.token.encode())

        def _team_ok(self, method: str, path: str) -> bool | None:
            """None: not the team token. True/False: the team token, on a route it may (not) use."""
            auth = self.headers.get("Authorization") or ""
            given = auth[7:] if auth.startswith("Bearer ") else ""
            if not given or not hmac.compare_digest(given.encode(), server.team_token.encode()):
                return None
            return any(m == method and rx.fullmatch(path) for m, rx in TEAM_ROUTES)

        def _body(self, limit: int = MAX_JSON) -> bytes:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise UiError("bad Content-Length", 400) from None
            if length > limit:
                # Read what is still coming before saying no, or the client is mid-send when the answer comes and sees a
                # reset instead of "too large" (seen in CI, 2026-12-06). Past DRAIN_CAP the connection is just closed.
                self.close_connection = True
                if length <= DRAIN_CAP:
                    left = length
                    while left > 0:
                        chunk = self.rfile.read(min(65536, left))
                        if not chunk:
                            break
                        left -= len(chunk)
                raise UiError("the request is too large", 413)
            return self.rfile.read(length) if length > 0 else b""

        def _raw_body(self, limit: int) -> bytes:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise UiError("the request has no size", 411) from None
            if length <= 0:
                raise UiError("that file is empty", 422)
            if length > limit:
                raise UiError("that file is too large: at most 80 MB", 413)
            return self.rfile.read(length)

        def _payload(self, limit: int = MAX_JSON) -> dict:
            raw = self._body(limit)
            if not raw:
                return {}
            try:
                data = json.loads(raw)
            except ValueError:
                raise UiError("the request body is not valid JSON", 400) from None
            if not isinstance(data, dict):
                raise UiError("the request body must be a JSON object", 400)
            return data

        # ---- methods -----------------------------------------------------------------------------------------------

        def do_GET(self):
            self._dispatch("GET")

        def do_HEAD(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def _dispatch(self, method: str) -> None:
            if server.door is not None:
                self._phone_dispatch(method)
                return
            if not self._host_ok():
                self._error(421, "this server only answers requests addressed to 127.0.0.1")
                return
            parts = urlsplit(self.path)
            path, query = parts.path, parse_qs(parts.query)
            if not path.startswith("/api/"):
                if method != "GET":
                    self._error(405, "method not allowed")
                    return
                self._static(path)
                return
            if method != "GET" and not self._origin_ok():
                self._error(403, "requests that change something must come from XENIO's own page")
                return
            if method == "POST" and path in ("/api/v1/window", "/api/v1/window/key"):
                self._window(path)
                return
            team = self._team_ok(method, path)
            if team is False:
                self._error(403, "XENIO Code's token only reaches the War Room's runs (start, follow, approve, cancel, apply)")
                return
            if team is None and not self._token_ok():
                self._error(401, "missing or wrong XENIO UI token: open the address XENIO printed when it started")
                return
            self._answer(method, path, query)

        def _window(self, path: str) -> None:
            """The only two without the session's key. A second start of XENIO asks the running one for its window: nothing comes back, and a website cannot
            send that header. And the window's one-time code becomes the key."""
            try:
                payload = self._payload(4096)
            except UiError as exc:
                return self._error(exc.status, str(exc))
            if path.endswith("/key"):
                key = server.redeem(str(payload.get("code") or "")) if self.headers.get("Origin") else ""
                return self._json(200, {"key": key}) if key else self._error(401, "that window's code was used already: open XENIO again")
            if self.headers.get("X-XENIO-Show") != "1" or self.headers.get("Origin") or server.show is None:
                return self._error(403, "no")
            threading.Thread(target=server.show, name="xenio-show", daemon=True).start()
            return self._json(200, {"ok": True})

        def _answer(self, method: str, path: str, query: dict) -> None:
            try:
                self._api(method, path, query)
            except (UiError, RemoteError) as exc:
                self._error(exc.status, str(exc))
            except ApprovalError as exc:
                self._error(exc.status, str(exc))
            except (BrokenPipeError, ConnectionResetError):
                pass
            except TimeoutError:
                self._error(504, "XENIO did not finish that in time")
            except Exception:  # noqa: BLE001 - never a stack trace to the browser
                log.exception("UI request failed: %s %s", method, path)
                self._error(500, "XENIO hit an internal error; details are in XENIO's log")

        # ---- a phone's requests (app/ui/remote.py) ---------------------------------------------------------------------

        phone: dict | None = None  # the device asking, once it has shown its key

        def _phone_dispatch(self, method: str) -> None:
            door = server.door
            self.phone = None
            if server.stopping.is_set():  # switched off: a connection kept open is not a way in
                self.close_connection = True
                self._error(503, "phone access is switched off")
                return
            try:
                door.outside(self.headers)
            except RemoteError as exc:
                self.close_connection = True
                self._error(exc.status, str(exc))
                return
            parts = urlsplit(self.path)
            path, query = parts.path, parse_qs(parts.query)
            if not path.startswith("/api/"):
                if method != "GET":
                    self._error(405, "method not allowed")
                else:
                    self._static(path)
                return
            if method != "GET" and self.headers.get("Origin") != door.origin():  # here it must be named, never missing
                self._error(403, "requests that change something must come from XENIO's own page")
                return
            if (method, path) in ASKING_ROUTES:
                try:
                    self._asking(path)
                except (UiError, RemoteError) as exc:
                    self._error(exc.status, str(exc))
                return
            self.phone = door.device(self.headers)
            if self.phone is None:
                self._error(401, "this phone is not added to XENIO")
                return
            if not door.may(method, path):
                self._error(403, "that can only be done on your Mac")
                return
            self._answer(method, path, query)

        def _asking(self, path: str) -> None:
            door, p = server.door, {} if self.command != "POST" else self._payload()
            if path.endswith("/hello"):
                return self._json(200, door.hello())
            if path.endswith("/ask"):
                return self._json(200, door.ask(str(p.get("name") or "")))
            state, key = door.check(str(p.get("id") or ""), str(p.get("secret") or ""))
            body = json.dumps({"state": state}).encode()
            self._send(200, body, "application/json; charset=utf-8", {"Cache-Control": "no-store", **({"Set-Cookie": door.cookie(key)} if key else {})})

        def _phone_api(self, method: str, route: str) -> bool:
            """The few routes only a phone has. True: answered."""
            door, phone = server.door, self.phone
            if route == "/phone/me":
                self._json(200, door.me(phone))
            elif route == "/phone/screen":
                data, kind = door.screen(phone)
                self._send(200, data, kind, {"Cache-Control": "no-store"})
            elif route == "/phone/live":
                if method == "POST":
                    door.slower(phone)
                    self._json(200, {"ok": True})
                else:
                    self._live(*door.watch(phone))
            elif route == "/phone/hear":
                self._json(200, door.hear(phone, self._body(limit=MAX_HEARD), "fresh" in parse_qs(urlsplit(self.path).query)))
            elif route == "/phone/push":
                self._json(200, door.subscribe(phone, self._payload()))
            elif route == "/phone/leave":
                door.remove(phone["id"])
                self._send(200, b'{"ok": true}', "application/json; charset=utf-8", {"Cache-Control": "no-store", "Set-Cookie": door.cookie(None)})
            else:
                return False
            return True

        def _live(self, records, done) -> None:
            self.close_connection = True
            try:
                self.send_response(200)
                for name, value in {"Content-Type": "application/octet-stream", "Cache-Control": "no-store", "Connection": "close",
                                    **SECURITY_HEADERS}.items():
                    self.send_header(name, value)
                self.end_headers()
                for record in records:
                    self.wfile.write(record)
                    self.wfile.flush()
            except OSError:
                pass  # the phone stopped looking
            finally:
                done()

        # ---- the API -------------------------------------------------------------------------------------------------

        def _api(self, method: str, path: str, query: dict) -> None:
            q = lambda key, default="": (query.get(key) or [default])[0]  # noqa: E731

            def qi(key: str, default: int, low: int, high: int) -> int:
                raw = q(key, str(default)) or str(default)
                if not re.fullmatch(r"\d{1,9}", raw):
                    raise UiError(f"{key} must be a whole number", 422)
                return max(low, min(int(raw), high))
            route = path[len("/api/v1"):] if path.startswith("/api/v1/") else None
            if route is None:
                raise UiError("unknown API version", 404)
            m = re.fullmatch
            phone = {"id": self.phone["id"], "act": False} if self.phone is not None else None
            if phone is not None and self._phone_api(method, route):
                return None
            if phone is None and route == "/remote":  # this Mac's own page only: a phone never manages phones
                if method == "GET":
                    return self._json(200, ctl.remote_op("status", {}))
                if method == "POST":
                    p = self._payload()
                    return self._json(200, ctl.remote_op(str(p.get("op") or ""), p))
            if method == "GET" and route == "/snapshot":
                snap = ctl.snapshot()
                return self._json(200, server.door.snapshot(snap, self.phone) if phone is not None else snap)
            if phone is None and method == "POST" and route == "/quit":  # where there is no menu bar or Dock to quit from
                if ctl.quit is None:
                    raise UiError("quit XENIO from its menu", 409)
                threading.Timer(0.3, ctl.quit).start()  # the page hears yes first
                return self._json(200, {"ok": True})
            if method == "GET" and route == "/events":
                return self._events(qi("since", 0, 0, 10**9))
            if method == "POST" and route == "/chat":
                p = self._payload()
                if phone is not None:
                    phone["act"] = p.get("act") is True
                return self._json(202, ctl.chat(str(p.get("text") or ""), "voice" if p.get("via") == "voice" else "text",
                                                quiet=p.get("quiet") is True, files=p.get("files") if isinstance(p.get("files"), list) else None,
                                                phone=phone))
            if method == "POST" and route == "/uploads":
                return self._json(200, ctl.upload(unquote(self.headers.get("X-File-Name") or "file"), self._raw_body(UPLOAD_LIMIT)))
            if method == "POST" and route == "/chat/cancel":
                return self._json(200, ctl.cancel())
            if method == "POST" and route == "/chat/new":
                return self._json(200, ctl.new_conversation())
            if method == "GET" and route == "/chats":
                return self._json(200, ctl.chat_list(q("q")[:200]))
            if method == "POST" and route == "/chat/edit":
                p = self._payload()
                return self._json(202, ctl.chat_edit(str(p.get("message") or ""), str(p.get("text") or ""),
                                                     p.get("files") if isinstance(p.get("files"), list) else None, phone=phone))
            if method == "POST" and route == "/chat/regenerate":
                return self._json(202, ctl.chat_regenerate(str(self._payload().get("message") or ""), phone=phone))
            if method == "POST" and route == "/chat/branch":
                return self._json(200, ctl.chat_branch(str(self._payload().get("message") or "")))
            if method == "POST" and route == "/chats/share":
                try:
                    data = json.loads(self._body(SHARE_LIMIT) or b"{}")
                except ValueError:
                    raise UiError("the request body is not valid JSON", 400) from None
                return self._json(200, ctl.chat_share_save(data if isinstance(data, dict) else {}))
            if method == "POST" and route == "/chats/share/open":
                p = self._payload()
                return self._json(200, ctl.chat_share_open(str(p.get("name") or ""), p.get("reveal") is True))
            if method == "GET" and (hit := m(r"/chats/(chat_[0-9a-f]{16})/messages", route)):
                return self._json(200, ctl.chat_all(hit.group(1)))
            if method == "POST" and route == "/chats":
                if self._payload().get("action") == "delete_all":
                    return self._json(200, ctl.chat_delete_all())
                raise UiError("unknown action", 422)
            if method == "POST" and (hit := m(r"/chats/(chat_[0-9a-f]{16})", route)):
                body = self._payload()
                action = body.get("action")
                if action == "open":
                    return self._json(200, ctl.chat_open(hit.group(1)))
                if action == "delete":
                    return self._json(200, ctl.chat_delete(hit.group(1)))
                if action in ("pin", "unpin"):
                    return self._json(200, ctl.chat_pin(hit.group(1), action == "pin"))
                if action == "rename":
                    return self._json(200, ctl.chat_rename(hit.group(1), str(body.get("title") or "")))
                raise UiError("unknown action", 422)
            if method == "POST" and route == "/assistant/pause":
                return self._json(200, ctl.set_paused(bool(self._payload().get("paused"))))
            if method == "POST" and route == "/assistant/dismiss":
                return self._json(200, ctl.dismiss_error())
            if method == "GET" and route == "/approvals":
                return self._json(200, ctl.approvals())
            if method == "POST" and route == "/overlay/status":
                return self._json(200, ctl.overlay_status(self._payload()))
            if method == "POST" and route == "/overlay/summon":
                return self._json(200, ctl.overlay_summon(self._payload()))
            if method == "POST" and route == "/overlay/metric":
                return self._json(200, ctl.overlay_metric(self._payload()))
            if method == "GET" and route == "/location":
                return self._json(200, ctl.location())
            if method == "PUT" and route == "/location":
                return self._json(200, ctl.save_location(self._payload()))
            if method == "POST" and route == "/reminders":
                p = self._payload()
                return self._json(200, ctl.create_reminder(str(p.get("text") or ""), str(p.get("when") or "")))
            if method == "DELETE" and (hit := m(r"/reminders/([0-9a-f]{6,32})", route)):
                return self._json(200, ctl.remove_reminder(hit.group(1)))
            if method == "POST" and route == "/approvals/grant/end":
                return self._json(200, ctl.end_grant())
            if method == "POST" and (hit := m(r"/approvals/([0-9a-f]{6,32})", route)):
                p = self._payload()
                if phone is not None:
                    server.door.decide_ok(hit.group(1), str(p.get("decision") or ""))
                return self._json(200, ctl.decide(hit.group(1), str(p.get("decision") or ""),
                                                  str(p.get("confirm_text") or "")))
            if method == "GET" and route == "/engineering/runs":
                return self._json(200, ctl.runs())
            if method == "POST" and route == "/engineering/runs":
                return self._json(202, ctl.run_start(self._payload()))
            if method == "GET" and (hit := m(r"/engineering/runs/([\w-]{4,40})", route)):
                return self._json(200, ctl.run_detail(hit.group(1)))
            if method == "GET" and (hit := m(r"/engineering/runs/([\w-]{4,40})/diff", route)):
                return self._json(200, ctl.run_diff(hit.group(1)))
            if method == "GET" and (hit := m(r"/engineering/runs/([\w-]{4,40})/report", route)):
                return self._json(200, ctl.run_report(hit.group(1)))
            if method == "POST" and (hit := m(r"/engineering/runs/([\w-]{4,40})/(approve|cancel|apply|push|pull_request)",
                                              route)):
                return self._json(200, ctl.run_action(hit.group(1), hit.group(2)))
            if method == "POST" and route == "/phantom/answer":  # Go / Not now on Phantom Mode's 30-second card
                return self._json(200, ctl.phantom_answer(self._payload()))
            if method == "GET" and route == "/meetings/events":  # replay: everything after a sequence number
                return self._json(200, ctl.meeting_events(q("meeting"), int(q("since", "0") or 0)))
            if method == "GET" and route == "/meetings":  # every meeting, newest first
                return self._json(200, ctl.meeting_list())
            if method == "GET" and route == "/meetings/transcript":  # the lines so far: rebuilt once, then followed live
                return self._json(200, ctl.meeting_transcript(str((query.get("meeting") or [""])[0])))
            if method == "POST" and route == "/meetings/team":  # ask XENIO's team to do something for this meeting
                return self._json(200, ctl.meeting_team(self._payload()))
            if method == "GET" and route == "/models":  # which models can be XENIO's brain, with measured times
                return self._json(200, ctl.models())
            if method == "POST" and route == "/models":  # you pick one in the chat
                return self._json(200, ctl.choose_model(self._payload()))
            if method == "POST" and route == "/models/effort":  # how hard it thinks: the slider beside the model
                return self._json(200, ctl.choose_effort(self._payload()))
            if method == "GET" and route == "/meetings/upcoming":  # your calendar's coming meetings (Phase 9)
                return self._json(200, ctl.meeting_upcoming(q("fresh") == "1"))
            if method == "GET" and route == "/meetings/briefing":  # one meeting's briefing: made once, again only on change
                return self._json(200, ctl.meeting_briefing(q("event"), q("fresh") == "1"))
            if method == "GET" and route == "/meetings/participation":  # Silent / Proactive and your rules, for one meeting
                return self._json(200, ctl.meeting_participation_state(q("meeting")))
            if method == "POST" and route == "/meetings/participation":
                return self._json(200, ctl.meeting_participation_set(self._payload()))
            if method == "POST" and route == "/meetings/nudge":  # dismiss something XENIO raised
                return self._json(200, ctl.meeting_nudge(self._payload()))
            if method == "GET" and route == "/meetings/board":  # the meeting's whiteboard, its versions, its Miro link
                return self._json(200, ctl.meeting_board_state(q("meeting")))
            if method == "POST" and route == "/meetings/board/op":  # you change one item on the board
                return self._json(200, ctl.meeting_board_op(self._payload()))
            if method == "POST" and route == "/meetings/board/restore":  # the board as it was at a version
                return self._json(200, ctl.meeting_board_restore(self._payload()))
            if method == "POST" and route == "/meetings/board/miro":  # put the board in Google Meet (Miro), or take it out
                return self._json(200, ctl.meeting_board_miro(self._payload()))
            if method == "POST" and route == "/meetings/command":  # the meeting room's console: what you type to XENIO
                return self._json(200, ctl.meeting_command(self._payload()))
            if method == "POST" and route == "/meetings/edit":  # you change a note, decision, task, question or the name
                return self._json(200, ctl.meeting_edit(self._payload()))
            if method == "POST" and route == "/meetings/job":  # pause, cancel or resume a team job
                return self._json(200, ctl.meeting_job(self._payload()))
            if method == "POST" and route == "/meetings/approve":  # your one yes (or no) on a team proposal
                return self._json(200, ctl.meeting_approve(self._payload()))
            if method == "GET" and route == "/meetings/capture":
                return self._json(200, ctl.meeting_capture({"action": "status"}))
            if method == "POST" and route == "/meetings/capture":  # start / pause / resume / stop: the user's own word
                return self._json(200, ctl.meeting_capture(self._payload()))
            if method == "POST" and route == "/aura/demo":  # see the glow and XENIO's cursor, nothing done
                return self._json(200, ctl.aura_demo())
            if method == "POST" and route == "/phantom/choose":  # after "is this a bot?": take over, or XENIO joins openly
                return self._json(200, ctl.phantom_choose(self._payload()))
            if method == "POST" and route == "/phantom/stop":
                return self._json(200, {"stopped": ctl.phantom_stop("you pressed Stop on its panel")})
            if method == "GET" and route == "/foundry":
                return self._json(200, ctl.foundry_overview())
            if method == "GET" and (hit := m(r"/foundry/workflows/([\w-]{4,40})", route)):
                return self._json(200, ctl.foundry_command("state", {"workflow": hit.group(1)}))
            if method == "GET" and (hit := m(r"/foundry/live/([\w-]{4,40})/([\w-]{1,80})", route)):
                return self._send(200, ctl.foundry_picture(hit.group(1), hit.group(2)), "image/jpeg", {"Cache-Control": "no-store"})
            if method == "GET" and (hit := m(r"/foundry/file/([\w-]{4,40})/(.{1,400})", route)):
                data, kind, name = ctl.foundry_file(hit.group(1), unquote(hit.group(2)))
                extra = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
                if kind in ("application/octet-stream",):
                    extra["Content-Disposition"] = 'attachment; filename="' + re.sub(r'[^\w. -]', "_", name)[:120] + '"'
                return self._send(200, data, kind, extra)
            if method == "POST" and (hit := m(r"/foundry/([a-z_]{3,30})", route)):
                return self._json(200, ctl.foundry_command(hit.group(1), self._payload()))
            if method == "GET" and route == "/agents":
                return self._json(200, ctl.agents())
            if method == "GET" and route == "/tasks":
                return self._json(200, ctl.tasks(q("status", "all")))
            if method == "POST" and route == "/tasks":
                return self._json(201, ctl.task_create(self._payload()))
            if method == "POST" and (hit := m(r"/tasks/(\d{1,9})", route)):
                return self._json(200, ctl.task_update(int(hit.group(1)), self._payload()))
            if method == "DELETE" and (hit := m(r"/tasks/(\d{1,9})", route)):
                return self._json(200, ctl.task_delete(int(hit.group(1))))
            if method == "GET" and route == "/projects":
                return self._json(200, ctl.projects())
            if method == "GET" and route == "/schedules":
                return self._json(200, ctl.schedules())
            if method == "GET" and route == "/memory":
                return self._json(200, ctl.memory_entries(q("q")[:200]))
            if method == "POST" and route == "/memory":
                return self._json(200, ctl.memory_change(self._payload()))
            if method == "GET" and route == "/profile":
                return self._json(200, ctl.profile())
            if method == "POST" and route == "/profile":
                return self._json(200, ctl.profile_change(self._payload()))
            if method == "GET" and route == "/web-images":
                return self._json(200, ctl.web_images(q("q")[:200]))
            if method == "GET" and (hit := m(r"/web-images/(wi_[0-9a-f]{20})", route)):
                data, kind = ctl.web_image(hit.group(1))
                return self._send(200, data, kind, {"Cache-Control": "private, max-age=3600"})
            if method == "GET" and route == "/images":
                return self._json(200, ctl.image_list())
            if method == "POST" and route == "/images":
                return self._json(202, ctl.image_make(self._payload()))
            if method == "GET" and (hit := m(r"/images/(img_[0-9a-f]{16})/file", route)):
                data, kind = ctl.image_file(hit.group(1))
                return self._send(200, data, kind, {"Cache-Control": "no-store"})
            if method == "GET" and (hit := m(r"/images/(img_[0-9a-f]{16})", route)):
                return self._json(200, ctl.image(hit.group(1)))
            if method == "POST" and (hit := m(r"/images/(img_[0-9a-f]{16})", route)):
                return self._json(200, ctl.image_change(hit.group(1), self._payload()))
            if method == "GET" and route == "/learning":
                return self._json(200, ctl.learning())
            if method == "POST" and route == "/learning":
                return self._json(200, ctl.learning_change(self._payload()))
            if method == "GET" and (hit := m(r"/learning/topics/(\d{1,9})", route)):
                return self._json(200, ctl.learning_topic(int(hit.group(1))))
            if method == "GET" and (hit := m(r"/learning/lessons/(\d{1,9})", route)):
                return self._json(200, ctl.lesson(int(hit.group(1))))
            if method == "GET" and route == "/learning/dsa":
                return self._json(200, ctl.dsa_status())
            if method == "GET" and (hit := m(r"/learning/dsa/report/(week|month)", route)):
                return self._json(200, ctl.dsa_report(hit.group(1)))
            if method == "GET" and (hit := m(r"/learning/dsa/day/(\d{4}-\d{2}-\d{2})", route)):
                return self._json(200, ctl.dsa_day(hit.group(1)))
            if method == "GET" and route == "/learning/dsa/pace":
                return self._json(200, ctl.dsa_pace())
            if method == "GET" and route == "/learning/dsa/problems":
                return self._json(200, ctl.dsa_problems())
            if method == "GET" and route == "/learning/dsa/profile":
                return self._json(200, ctl.dsa_profile())
            if method == "GET" and (hit := m(r"/learning/dsa/(\d{1,9})", route)):
                return self._json(200, ctl.dsa_problem(int(hit.group(1))))
            if method == "GET" and route == "/context":
                return self._json(200, ctl.context_brief(q("q")[:200]))
            if method == "GET" and route == "/activity":
                return self._json(200, ctl.activity(qi("limit", 200, 1, 500), qi("offset", 0, 0, 10**6), q("kind", "all")[:20]))
            if method == "GET" and route == "/audit":
                return self._json(200, ctl.audit(qi("limit", 200, 1, 500)))
            if method == "GET" and route == "/desktop-stats":
                return self._json(200, ctl.desktop_stats())
            if method == "PUT" and (hit := m(r"/skills/([A-Za-z0-9][A-Za-z0-9._-]{0,80})", route)):
                return self._json(200, ctl.skill_toggle(hit.group(1), self._payload().get("enabled") is True))
            if method == "GET" and route == "/health":
                return self._json(200, ctl.health(force=q("force") == "1"))
            if method == "GET" and route == "/tools":
                return self._json(200, ctl.tools())
            if method == "GET" and route == "/settings":
                return self._json(200, ctl.ui_settings())
            if method == "PUT" and route == "/settings":
                return self._json(200, ctl.save_ui_settings(self._payload()))
            if method == "POST" and route == "/voice/listen":
                return self._json(200, ctl.voice_listen())
            if method == "POST" and route == "/voice/hands":
                return self._json(200, ctl.voice_hands(bool(self._payload().get("on"))))
            if method == "POST" and route == "/voice/dictating" and phone is None:  # a phone has its own microphone
                return self._json(200, ctl.voice_dictating(self._payload().get("on") is True))
            if method == "POST" and route == "/voice/finish":
                return self._json(200, ctl.voice_finish())
            if method == "GET" and route == "/notifications":
                return self._json(200, ctl.notifications_op("list", {}))
            if method == "POST" and route == "/notifications":
                p = self._payload()
                return self._json(200, ctl.notifications_op(str(p.get("op") or ""), p))
            if method == "GET" and route == "/mail/work":
                return self._json(200, ctl.post_op("mail", "work", {}, phone is not None))
            if method == "GET" and route == "/mail":
                return self._json(200, ctl.post_op("mail", "", {}, phone is not None))
            if method == "POST" and route == "/mail":
                p = self._payload(MAX_MAIL)
                return self._json(200, ctl.post_op("mail", str(p.get("op") or "?"), p, phone is not None))
            if route == "/plan" and method in ("GET", "POST"):  # your day, which your server keeps
                p = self._payload() if method == "POST" else {}
                return self._json(200, ctl.post_op("plan", str(p.get("op") or ("?" if method == "POST" else "")), p))
            if method == "POST" and route == "/cloud" and phone is None:  # your Mac only
                p = self._payload()
                return self._json(200, ctl.post_op("cloud", str(p.get("op") or ""), p))
            if method == "GET" and route == "/brief":
                return self._json(200, ctl.brief_op("get", {"fresh": q("fresh") == "1"}))
            if method == "POST" and route == "/brief":
                p = self._payload()
                return self._json(200, ctl.brief_op(str(p.get("op") or ""), p))
            if method == "GET" and route == "/backup":
                return self._json(200, ctl.backup_op("status", {}))
            if method == "POST" and route == "/backup":
                p = self._payload()
                return self._json(200, ctl.backup_op(str(p.get("op") or ""), p))
            if method == "GET" and route == "/voice/level":
                return self._json(200, ctl.voice_level())
            if method == "POST" and route == "/voice/transcribe":
                audio = self._body(limit=12_000_000)
                said = ctl.transcribe(audio, self.headers.get("Content-Type") or "audio/wav")
                if self.phone is not None:  # it starts with the "Hey XENIO" that woke it
                    said = {**said, "text": after_wake_words(said["text"], ctl.settings.name)}
                return self._json(200, said)
            if method == "POST" and route == "/voice/speak":
                p = self._payload()
                audio = ctl.speak(str(p.get("text") or ""), str(p.get("voice") or ""))
                return self._send(200, audio, "audio/wav", {"Cache-Control": "no-store"})
            raise UiError("not found", 404)

        def _events(self, since: int) -> None:
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            for key, value in SECURITY_HEADERS.items():
                self.send_header(key, value)
            self.end_headers()
            seq, door, phone = since, server.door, self.phone
            events, gap = ctl.hub.since(seq)
            ctl.hub.attach()
            try:
                if gap:
                    self._sse({"v": 1, "seq": ctl.hub.seq, "id": "reset", "type": "stream.reset", "data": {}})
                    seq, events = ctl.hub.seq, []
                while not server.stopping.is_set():
                    if phone is not None and not door.still(phone["id"]):
                        return  # removed on the Mac: nothing more, not even what already happened
                    for event in events:
                        shown = event if phone is None else door.event(event)
                        if shown is not None:
                            self._sse(shown)
                        seq = max(seq, event["seq"])
                    if not events:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    events, gap = ctl.hub.wait(seq, KEEPALIVE_SECONDS)
                    if gap:
                        self._sse({"v": 1, "seq": ctl.hub.seq, "id": "reset", "type": "stream.reset", "data": {}})
                        seq, events = ctl.hub.seq, []
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
            finally:
                ctl.hub.detach()

        def _sse(self, event: dict) -> None:
            data = json.dumps(event, ensure_ascii=False, default=str)
            self.wfile.write(f"id: {event['seq']}\ndata: {data}\n\n".encode("utf-8"))
            self.wfile.flush()

        # ---- the page ------------------------------------------------------------------------------------------------

        def _static(self, path: str) -> None:
            dist = server.dist
            index = dist / "index.html"
            if not index.is_file():
                self._send(200, NOT_BUILT, "text/html; charset=utf-8", {"Content-Security-Policy": CSP})
                return
            rel = path.lstrip("/") or "index.html"
            target = (dist / rel).resolve()
            if not target.is_relative_to(dist.resolve()) or not target.is_file():
                target = index  # the app routes itself (hash routes); unknown paths get the page
            kind = computer.file_type(target.name) or "application/octet-stream"
            if kind.startswith("text/") or kind in ("application/javascript", "application/json"):
                kind += "; charset=utf-8"
            # only the built files carry their own fingerprint in the name; the page and its worker are asked for again
            built = target.parent.name == "assets"
            cache = "public, max-age=31536000, immutable" if built else "no-cache"
            self._send(200, target.read_bytes(), kind, {"Content-Security-Policy": CSP, "Cache-Control": cache})

    return Handler
