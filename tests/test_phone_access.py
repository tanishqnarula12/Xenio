"""XENIO on your phone (app/ui/remote.py, app/ui/push.py): who gets through the second door, and what a phone may do there.
The door, the pairing, the server and the encryption are real; Tailscale and the push service are stand-ins."""

import http.client
import json
import os
import stat
import struct
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.safety.permissions import PermissionRequest
from app.safety.policy import RiskLevel
from app.ui import live, push
from app.ui.remote import COOKIE, PHONE_ROUTES, Remote, RemoteError, Tailnet
from tests.test_engineering_service import repo, service as eng_service, settings  # noqa: F401 - fixtures
from tests.test_ui_backend import call, stack, wait_for  # noqa: F401 - fixtures
from tests.where import not_on_windows, private

HOST, OWNER = "xenio.example-net.ts.net", "owner@example.com"


class FakeNet:
    host, owner, closed = HOST, OWNER, 0

    def look(self):
        return {"state": "ready", "address": f"https://{HOST}/", "owner": OWNER}

    def close(self):
        self.closed += 1


@pytest.fixture
def phone(stack, tmp_path):  # noqa: F811
    sent = []
    remote = Remote(stack.ctl, tmp_path / "data", tailnet=FakeNet(), port=0,
                    post=lambda url, body, headers: sent.append((url, body, headers)) or 201,
                    popen=lambda *a, **k: SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=lambda t: 0, args=a))
    remote._prepare_live = lambda: None  # nothing is compiled here
    stack.ctl.remote = remote
    remote.op("on", {})
    yield SimpleNamespace(remote=remote, sent=sent, tmp=tmp_path / "data", **vars(stack))
    remote.close()


def ask(p, method, path, body=None, key=None, host=HOST, user=OWNER, origin=f"https://{HOST}", headers=None):
    h = {**({"Tailscale-User-Login": user} if user else {}), **({"Cookie": f"{COOKIE}={key}"} if key else {}), **(headers or {})}
    return call(p.remote.server, method, "/api/v1" + path, body, token=False, host=host, origin=origin, headers=h)


def pair(p, name="Pixel"):
    p.remote.op("add", {})
    asked = ask(p, "POST", "/phone/ask", {"name": name})[1]
    p.remote.op("allow", {"id": asked["id"]})
    status, body, headers = ask(p, "POST", "/phone/check", {"id": asked["id"], "secret": asked["secret"]})
    assert status == 200 and body == {"state": "allowed"}
    return headers["Set-Cookie"].split(";")[0].partition("=")[2]


# ---- who gets in ------------------------------------------------------------------------------------------------------------

def test_only_your_own_tailscale_account_at_xenios_own_address_is_heard(phone):
    key = pair(phone)
    assert ask(phone, "GET", "/snapshot", key=key)[0] == 200
    assert ask(phone, "GET", "/snapshot", key=key, host="127.0.0.1:8766")[0] == 421
    assert ask(phone, "GET", "/snapshot", key=key, host="evil.example")[0] == 421
    assert ask(phone, "GET", "/snapshot", key=key, user="someone@else.com")[0] == 403
    assert ask(phone, "GET", "/snapshot", key=key, user=None)[0] == 403
    status, body, _ = ask(phone, "GET", "/snapshot", key=key, headers={"Tailscale-Funnel-Request": "?1"})
    assert status == 403 and "public internet" in body["error"]
    assert ask(phone, "GET", "/phone/hello", user="someone@else.com")[0] == 403  # not even the first question


def test_the_page_itself_needs_your_account_too_and_the_mac_key_is_worth_nothing_here(phone):
    s = phone.remote.server
    assert call(s, "GET", "/", token=False, host=HOST)[0] == 403
    assert call(s, "GET", "/", token=False, host=HOST, headers={"Tailscale-User-Login": OWNER})[0] == 200
    for key in (phone.server.token, s.token, s.team_token):
        assert ask(phone, "GET", "/snapshot", headers={"Authorization": f"Bearer {key}"})[0] == 401


def test_changing_something_needs_xenios_own_page_as_its_origin(phone):
    key = pair(phone)
    assert ask(phone, "POST", "/chat", {"text": "hi"}, key=key, origin="https://evil.example")[0] == 403
    assert ask(phone, "POST", "/chat", {"text": "hi"}, key=key, origin=None)[0] == 403  # missing is not enough here
    assert ask(phone, "POST", "/chat", {"text": "hi"}, key=key)[0] == 202


def test_nothing_listens_until_it_is_switched_on_and_switching_off_ends_it(phone):
    key = pair(phone)
    server = phone.remote.server
    phone.remote.op("off", {})
    assert phone.remote.server is None and phone.remote.tailnet.closed
    with pytest.raises(OSError):
        ask(SimpleNamespace(remote=SimpleNamespace(server=server)), "GET", "/snapshot", key=key)
    assert Remote(phone.ctl, phone.tmp, tailnet=FakeNet()).kept.on is False
    phone.remote.op("on", {})
    assert ask(phone, "GET", "/snapshot", key=key)[0] == 200  # the phone need not be added again
    assert wait_for(lambda: phone.remote.status()["state"] == "ready")


# ---- adding a phone ---------------------------------------------------------------------------------------------------------

def test_a_phone_is_added_only_while_you_are_adding_one_and_only_by_your_yes_on_the_mac(phone):
    assert ask(phone, "GET", "/phone/hello")[1] == {"adding": False}
    status, body, _ = ask(phone, "POST", "/phone/ask", {"name": "Pixel"})
    assert status == 409 and "Add a phone" in body["error"]
    phone.remote.op("add", {})
    asked = ask(phone, "POST", "/phone/ask", {"name": "Pixel\n 9 <b>"})[1]
    waiting = phone.remote.status()["asking"]
    assert waiting[0]["code"] == asked["code"] and waiting[0]["name"] == "Pixel 9 <b>" and len(asked["code"]) == 6
    assert "secret" not in json.dumps(waiting) and asked["secret"] not in json.dumps(phone.remote.status())
    proof = {"id": asked["id"], "secret": asked["secret"]}
    assert ask(phone, "POST", "/phone/check", proof)[1] == {"state": "waiting"}
    assert ask(phone, "POST", "/phone/check", {**proof, "secret": "guess"})[1] == {"state": "expired"}
    # the phone cannot say yes to itself: the Mac's routes do not exist at its door
    assert ask(phone, "POST", "/remote", {"op": "allow", "id": asked["id"]})[0] == 401
    phone.remote.op("allow", {"id": asked["id"]})
    headers = ask(phone, "POST", "/phone/check", proof)[2]
    assert all(w in headers["Set-Cookie"] for w in ("__Host-", "Secure", "HttpOnly", "SameSite=Strict", "Path=/"))
    assert ask(phone, "POST", "/phone/check", proof)[1] == {"state": "expired"}  # the key is handed over once
    assert phone.remote.status()["adding"] == 0  # and the next phone needs a new "Add a phone"


def test_refused_expired_and_too_many(phone, monkeypatch):
    phone.remote.op("add", {})
    asked = [ask(phone, "POST", "/phone/ask", {"name": f"P{i}"})[1] for i in range(3)]
    assert ask(phone, "POST", "/phone/ask", {"name": "P4"})[0] == 429
    phone.remote.op("refuse", {"id": asked[0]["id"]})
    assert ask(phone, "POST", "/phone/check", {"id": asked[0]["id"], "secret": asked[0]["secret"]})[1] == {"state": "refused"}
    later = time.monotonic() + 700
    monkeypatch.setattr("app.ui.remote.time.monotonic", lambda: later)
    assert ask(phone, "POST", "/phone/check", {"id": asked[1]["id"], "secret": asked[1]["secret"]})[1] == {"state": "expired"}
    with pytest.raises(RemoteError):
        phone.remote.op("allow", {"id": asked[2]["id"]})
    assert phone.remote.status()["devices"] == [] and ask(phone, "GET", "/phone/hello")[1] == {"adding": False}


def test_the_mac_keeps_only_a_fingerprint_in_a_file_only_you_can_read(phone):
    key = pair(phone)
    path = phone.tmp / "remote.json"
    text = path.read_text()
    assert key.partition(".")[2] not in text and private(path, 0o600)
    device_id = key.partition(".")[0]
    for bad in ("", device_id, f"{device_id}.", f"{device_id}.wrong", f"wrong.{key.partition('.')[2]}", f"{key}; {COOKIE}={key}"):
        assert ask(phone, "GET", "/snapshot", key=bad)[0] == 401


def test_removing_a_phone_ends_it_at_once_even_a_page_that_is_open(phone):
    key = pair(phone)
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", phone.remote.server.port, timeout=10)
    conn.request("GET", "/api/v1/events?since=0", headers={"Host": HOST, "Tailscale-User-Login": OWNER, "Cookie": f"{COOKIE}={key}"})
    stream = conn.getresponse()
    assert stream.status == 200
    got = []
    reader = threading.Thread(target=lambda: got.append(stream.read()), daemon=True)
    reader.start()
    time.sleep(0.2)
    phone.remote.op("remove", {"id": key.partition(".")[0]})
    phone.hub.publish("chat.user", {"text": "said after the phone was removed"})
    reader.join(5)
    assert not reader.is_alive() and b"after the phone was removed" not in got[0]
    assert ask(phone, "GET", "/snapshot", key=key)[0] == 401


# ---- what a phone may do -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [
    ("GET", "/remote"), ("POST", "/remote"), ("POST", "/voice/listen"), ("POST", "/voice/hands"), ("POST", "/voice/finish"), ("GET", "/voice/level"),
    ("POST", "/overlay/summon"), ("POST", "/overlay/status"), ("POST", "/aura/demo"), ("PUT", "/settings"), ("PUT", "/location"), ("PUT", "/skills/x"),
    ("GET", "/backup"), ("POST", "/backup"), ("POST", "/chats/share"), ("POST", "/chats/share/open"), ("POST", "/meetings/capture"),
    ("POST", "/foundry/start"), ("GET", "/anything/new")])
def test_what_belongs_to_the_mac_stays_on_the_mac(phone, method, path):
    status, body, _ = ask(phone, method, path, None if method == "GET" else {}, key=pair(phone))
    assert status == 403 and "on your Mac" in body["error"]


def test_every_route_on_the_phones_list_is_one_the_server_has(phone):
    key = pair(phone)
    for path in ("/snapshot", "/chats", "/approvals", "/tasks", "/notifications", "/phone/me", "/settings", "/learning/dsa", "/schedules", "/activity"):
        assert ask(phone, "GET", path, key=key)[0] == 200, path
    assert len(PHONE_ROUTES) > 20


def test_the_phone_uses_its_own_microphone_and_never_hears_of_the_macs(phone):
    key = pair(phone)
    phone.ctl.voice = SimpleNamespace(wake_available=True, wake_enabled=True, hush=lambda: None)
    phone.ctl.voice_problem = ""
    snap = ask(phone, "GET", "/snapshot", key=key)[1]
    assert snap["voice"]["engine"] is False and snap["voice"]["wake"] is False and snap["voice"]["stt"] is True
    assert snap["phone"] == {"name": "Pixel", "screen": False} and snap["overlay"] is None
    assert phone.remote.event({"type": "remote.changed", "data": {}}) is None
    assert phone.remote.event({"type": "voice.changed", "data": {"engine": True, "stt": True}})["data"] == {"engine": False, "stt": True, "wake": False, "problem": None}
    phone.ctl.voice = None


def test_a_request_from_the_phone_is_silent_on_the_mac_and_its_answer_follows_you(phone):
    key = pair(phone)
    spoken = []
    phone.ctl.voice = SimpleNamespace(speak_reply=lambda text: spoken.append(text), wake_available=False, wake_enabled=False)
    sub = subscription()
    assert ask(phone, "POST", "/phone/push", {"subscription": sub.raw}, key=key)[1] == {"notes": True}
    assert ask(phone, "GET", "/phone/me", key=key)[1]["notes"] is True
    status, body, _ = ask(phone, "POST", "/chat", {"text": "make a folder called Projects", "act": True}, key=key)
    assert status == 202
    assert wait_for(lambda: phone.sent)
    note = sub.open(phone.sent[0][1])
    assert note["title"] == "XENIO" and note["body"] == "Done. Your folder is ready." and note["page"] == "chat"
    assert not spoken and "phone" in phone.orch.contexts[-1]
    # the same words on the Mac: no note of the phone in them, and nothing sent there
    phone.sent.clear()
    call(phone.server, "POST", "/api/v1/chat", {"text": "and one called Notes", "quiet": True})
    assert wait_for(lambda: len(phone.orch.contexts) == 2)
    assert "phone" not in str(phone.orch.contexts[-1]) and not phone.sent
    phone.ctl.voice = None


def test_act_is_for_that_one_request_only(phone):
    from app.fastpath import ACT_NOW

    seen, key, real = [], pair(phone), phone.orch.process_text

    async def watch(text, **kw):
        seen.append(ACT_NOW.get())
        return await real(text, **kw)

    phone.orch.process_text = watch
    for body in ({"text": "like this", "act": True}, {"text": "what is the time"}, {"text": "hello", "act": "yes"}):
        ask(phone, "POST", "/chat", body, key=key)
        assert wait_for(lambda n=len(seen): len(seen) > n - 1 and not phone.ctl.turn_running())
        time.sleep(0.05)
    assert seen == [True, False, False]


def test_a_high_risk_yes_is_given_on_the_mac_a_no_from_anywhere(phone):
    import asyncio

    key = pair(phone)
    request = lambda level: PermissionRequest("terminal.delete", "delete a folder for good", level)  # noqa: E731
    risky = asyncio.run_coroutine_threadsafe(phone.gate.check(request(RiskLevel.HIGH_RISK)), phone.loop)
    assert wait_for(lambda: phone.ctl.confirmer.pending())
    approval = phone.ctl.confirmer.pending()[0]
    assert approval["strict"]
    status, body, _ = ask(phone, "POST", f"/approvals/{approval['id']}", {"decision": "approve", "confirm_text": "confirm"}, key=key)
    assert status == 403 and "on your Mac" in body["error"] and phone.ctl.confirmer.pending()
    assert ask(phone, "POST", f"/approvals/{approval['id']}", {"decision": "deny"}, key=key)[0] == 200
    assert risky.result(5).approved is False
    normal = asyncio.run_coroutine_threadsafe(phone.gate.check(request(RiskLevel.CONFIRM_REQUIRED)), phone.loop)
    assert wait_for(lambda: phone.ctl.confirmer.pending())
    approval = phone.ctl.confirmer.pending()[0]
    assert ask(phone, "POST", f"/approvals/{approval['id']}", {"decision": "approve"}, key=key)[0] == 200
    assert normal.result(5).approved is True


def test_the_screen_is_seen_only_when_you_allowed_it(phone, monkeypatch):
    key = pair(phone)
    monkeypatch.setattr("app.vision.capture.ScreenCapture.capture_screen", lambda self: SimpleNamespace(data=b"jpeg", mime="image/jpeg"))
    status, body, _ = ask(phone, "GET", "/phone/screen", key=key)
    assert status == 409 and "Settings" in body["error"]
    phone.remote.op("screen", {"on": True})
    status, body, headers = ask(phone, "GET", "/phone/screen", key=key)
    assert status == 200 and body == b"jpeg" and headers["Cache-Control"] == "no-store"
    assert any("looked at this Mac's screen" in str(e["data"]) for e in phone.hub.since(0)[0])


def test_the_macs_own_page_manages_it(phone):
    status, body, _ = call(phone.server, "GET", "/api/v1/remote")
    assert status == 200 and body["on"] and body["devices"] == []
    assert call(phone.server, "POST", "/api/v1/remote", {"op": "add"})[1]["adding"] > 500
    assert call(phone.server, "POST", "/api/v1/remote", {"op": "nonsense"})[0] == 422
    assert call(phone.server, "GET", "/api/v1/remote", token=False)[0] == 401


# ---- notifications ------------------------------------------------------------------------------------------------------------

def subscription(endpoint="https://fcm.googleapis.com/fcm/send/abc"):
    """A phone's side of Web Push: its keys, and opening what arrives."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key, auth = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    mine = push._point(key.public_key())

    def open_(body: bytes) -> dict:
        salt, size = body[:16], body[20]
        theirs = body[21:21 + size]
        shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        ikm = push._hkdf(auth, shared, b"WebPush: info\x00" + mine + theirs, 32)
        text = AESGCM(push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(
            push._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12), body[21 + size:], None)
        assert text.endswith(b"\x02")
        return json.loads(text[:-1])

    return SimpleNamespace(raw={"endpoint": endpoint, "keys": {"p256dh": push.b64(mine), "auth": push.b64(auth)}}, open=open_)


def test_the_encryption_gives_the_rfcs_own_example():
    sender = ec.derive_private_key(int.from_bytes(push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    sealed = push.seal(b"When I grow up, I want to be a watermelon",
                       "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg",
                       salt=push.unb64("DGv6ra1nlYgDCS1FRnbzlw"), sender=sender)
    assert push.b64(sealed) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6"
                                "cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_the_signature_is_one_a_push_service_accepts():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    pem = push.new_key()
    head = push.authorization("https://fcm.googleapis.com/fcm/send/abc", pem, now=1000)
    token, key = head.removeprefix("vapid t=").split(", k=")
    first, body, signature = token.split(".")
    raw = push.unb64(signature)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64(key)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{first}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    claims = json.loads(push.unb64(body))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["exp"] == 1000 + 12 * 3600 and "example.com" in claims["sub"]


@pytest.mark.parametrize("endpoint", ["http://fcm.googleapis.com/x", "https://evil.example/x", "https://127.0.0.1:8765/api/v1/chat",
                                      "https://fcm.googleapis.com.evil.example/x", "https://user@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", ""])
def test_xenio_only_sends_to_real_push_services(endpoint, phone):
    status, _, _ = ask(phone, "POST", "/phone/push", {"subscription": subscription(endpoint).raw}, key=pair(phone))
    assert status == 422


def test_questions_and_reminders_reach_the_phone_and_a_phone_that_left_is_forgotten(phone):
    key, sub = pair(phone), subscription()
    ask(phone, "POST", "/phone/push", {"subscription": sub.raw}, key=key)
    phone.ctl.announce_approval({"description": "send an email"})
    assert wait_for(lambda: phone.sent)
    time.sleep(0.1)
    assert len(phone.sent) == 1  # one question, one note
    note = sub.open(phone.sent[0][1])
    assert note["title"] == "XENIO needs your yes" and note["page"] == "inbox" and phone.sent[0][2]["Urgency"] == "high"
    phone.sent.clear()
    phone.ctl.desktop_notify("Reminder", "Call mom")
    assert wait_for(lambda: phone.sent) and sub.open(phone.sent[0][1])["body"] == "Call mom"
    phone.remote._post = lambda *a: 410
    phone.remote.notify("x", "y", wait=True)
    assert phone.remote.status()["devices"][0]["notes"] is False


# ---- Tailscale ------------------------------------------------------------------------------------------------------------------

class FakeCli:
    """The commands XENIO runs, answered from a small picture of Tailscale."""

    def __init__(self, state="Running", serving=None, funnel=False, serve_says=(0, "")):
        self.state, self.serving, self.funnel, self.serve_says, self.calls = state, serving, funnel, serve_says, []

    def run(self, args, **kw):
        words = [a for a in args[1:] if not a.startswith("--socket")]
        self.calls.append(words)
        out, code = "", 0
        if words[0] == "status":
            out = json.dumps({"BackendState": self.state, "AuthURL": "https://login.tailscale.com/a/abc123" if self.state == "NeedsLogin" else "",
                              "Self": {"DNSName": f"{HOST}.", "UserID": 7}, "User": {"7": {"LoginName": OWNER}}})
        elif words[:2] == ["serve", "status"]:
            out = json.dumps({"Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": self.serving}}}} if self.serving else {},
                              "AllowFunnel": {f"{HOST}:443": True} if self.funnel else None})
        elif words[:2] == ["serve", "reset"]:
            self.funnel, self.serving = False, None
        elif words[0] == "serve":
            code, out = self.serve_says
            if code == 124:
                raise subprocess.TimeoutExpired(args, 1, output=out.encode())
            self.serving = words[-1] if code == 0 else None
        return subprocess.CompletedProcess(args, code, out, "")

    def popen(self, args, **kw):
        self.calls.append(args)
        return SimpleNamespace(pid=999999, poll=lambda: None, terminate=lambda: None, wait=lambda t: 0)


def net(tmp_path, cli, found=True):
    return Tailnet(tmp_path / "ts", "http://127.0.0.1:8766", run=cli.run, popen=cli.popen, find=lambda n: f"/x/{n}" if found else None)


@not_on_windows("Tailscale's private line is a Windows service of its own there")
def test_tailscale_step_by_step(tmp_path):
    assert net(tmp_path, FakeCli(), found=False).look() == {"state": "missing"}
    cli = FakeCli("NeedsLogin")
    n = net(tmp_path, cli)
    assert n.look() == {"state": "starting"}
    daemon = next(c for c in cli.calls if c[0] == "/x/tailscaled")
    assert "--tun=userspace-networking" in daemon and f"--statedir={tmp_path / 'ts'}" in daemon  # its own, no password, no interface
    assert private(tmp_path / "ts", 0o700)
    assert n.look() == {"state": "sign_in", "link": "https://login.tailscale.com/a/abc123"}
    cli.state, cli.serve_says = "Running", (124, "Serve is not enabled on your tailnet.\nTo enable, visit:\n\n  https://login.tailscale.com/f/serve?node=n1\n")
    assert n.look() == {"state": "https", "link": "https://login.tailscale.com/f/serve?node=n1"} and n.host == ""  # not open yet
    cli.serve_says = (0, "")
    assert n.look() == {"state": "ready", "address": f"https://{HOST}/", "owner": OWNER} and (n.host, n.owner) == (HOST, OWNER)
    before = len(cli.calls)
    n.look()
    assert ["serve", "--bg", "--https=443", "http://127.0.0.1:8766"] not in cli.calls[before:]  # already so: left alone
    assert not any("funnel" in str(c).lower() for c in cli.calls)


def test_a_windows_pc_says_that_it_cannot_and_starts_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ui.remote.WINDOWS", True)
    cli = FakeCli()
    said = net(tmp_path, cli).look()
    assert said["state"] == "problem" and "does not work with a Windows PC yet" in said["why"] and cli.calls == []


@not_on_windows("Tailscale's private line is a Windows service of its own there")
def test_a_public_address_is_closed_the_moment_it_is_seen(tmp_path):
    cli = FakeCli(serving="http://127.0.0.1:8766", funnel=True)
    n = net(tmp_path, cli)
    n.look(), n.look()
    assert ["serve", "reset"] in cli.calls and cli.funnel is False and cli.serving == "http://127.0.0.1:8766"


# ---- the Mac's screen, live -------------------------------------------------------------------------------------------------

class FakeHelper:
    """native/live's side of the pipes: what it is told is kept, what it "films" is written by the test."""

    def __init__(self, *_a, **_k):
        out, self._film = os.pipe()
        inn, said = os.pipe()
        err, werr = os.pipe()
        os.close(werr)
        self.stdout, self.stderr, self.stdin = os.fdopen(out, "rb"), os.fdopen(err, "rb"), os.fdopen(said, "wb")
        self.orders, self.killed = [], False
        self._heard = threading.Thread(target=self._hear, args=(inn,), daemon=True)
        self._heard.start()

    def _hear(self, fd):
        with os.fdopen(fd, "r") as f:
            for line in f:
                self.orders.append(line.strip())
        self.end()

    def film(self, kind, data):
        os.write(self._film, struct.pack(">BI", kind, len(data)) + data)

    def end(self):
        if self._film is not None:
            film, self._film = self._film, None
            os.close(film)

    def wait(self, _t=None):
        self._heard.join(2)
        return 0

    def kill(self):
        self.killed = True


def test_live_video_goes_on_as_it_comes_and_says_it_is_still_there(phone):
    helper = FakeHelper()
    view = live.Live("x", popen=lambda *a, **k: helper)
    helper.film(0, b"{}")
    helper.film(1, b"whole")
    assert wait_for(lambda: len(view._queue) == 2)
    sent = view.records(lambda: True, every=0.1)
    assert next(sent) == struct.pack(">BI", 0, 2) + b"{}" + struct.pack(">BI", 1, 5) + b"whole"
    assert next(sent) == live.STILL_HERE  # a screen that stands still
    view.close()
    assert not helper.killed and list(sent) in ([], [live.STILL_HERE])  # its input closed: it ended by itself


def test_a_slow_phone_gets_less_video_not_late_video():
    helper = FakeHelper()
    view = live.Live("x", popen=lambda *a, **k: helper)
    helper.film(0, b"{}")
    helper.film(1, b"w" * 1000)
    for _ in range(14):
        helper.film(2, b"c" * 50_000)
    assert wait_for(lambda: "key" in helper.orders)
    assert helper.orders[:2] == ["bits 2000000", "key"]
    helper.film(2, b"change to a lost picture")
    helper.film(1, b"new whole")
    assert wait_for(lambda: view._queue and view._queue[-1].endswith(b"new whole"))
    got = next(view.records(lambda: True))
    assert got.startswith(struct.pack(">BI", 0, 2)) and b"lost" not in got and len(got) < 1000
    view.close()


def test_a_phone_sees_the_screen_live_only_when_allowed_and_only_while_it_may(phone):
    key, helpers = pair(phone), []

    def make():
        helpers.append(FakeHelper())
        return live.Live("x", popen=lambda *a, **k: helpers[-1])

    phone.remote._make_live = make
    assert ask(phone, "GET", "/phone/live", key=key)[0] == 409 and not helpers  # off until you allow it on the Mac
    assert ask(phone, "GET", "/phone/live")[0] == 401
    phone.remote.op("screen", {"on": True})

    def look():
        conn = http.client.HTTPConnection("127.0.0.1", phone.remote.server.port, timeout=10)
        conn.request("GET", "/api/v1/phone/live", headers={"Host": HOST, "Tailscale-User-Login": OWNER, "Cookie": f"{COOKIE}={key}"})
        return conn.getresponse()

    first = look()
    helpers[0].film(1, b"picture")
    assert first.status == 200 and first.read(12) == struct.pack(">BI", 1, 7) + b"picture"
    assert ask(phone, "POST", "/phone/live", {}, key=key)[0] == 200 and wait_for(lambda: "key" in helpers[0].orders)
    second = look()  # looked at again: the old view ends, one helper for one phone
    assert wait_for(lambda: helpers[0]._film is None) and second.status == 200
    phone.remote.op("screen", {"on": False})
    assert wait_for(lambda: helpers[1]._film is None, 6) and not phone.remote._watching
    assert any("looked at this Mac's screen" in str(e) for e in phone.hub.since(0)[0])


def test_the_live_helper_is_compiled_once_and_says_when_it_cannot_be(tmp_path, monkeypatch):
    monkeypatch.setattr(live.sys, "platform", "darwin")
    runs = []

    def run(args, **_k):
        runs.append(args)
        open(args[-1], "wb").close()

    assert live.build(tmp_path, run=run) == live.build(tmp_path, run=run) == tmp_path / "live" / "xenio-live"
    assert len(runs) == 1

    def broken(*_a, **_k):
        raise OSError("no swiftc")

    with pytest.raises(live.LiveError, match="command line tools"):
        live.build(tmp_path / "other", run=broken)


# ---- "Hey XENIO", said to the phone --------------------------------------------------------------------------------------

class FakeEars:
    """Hears the name in any sound that has a 7 in it."""
    made, resets = 0, 0

    def another(self):
        FakeEars.made += 1
        return FakeEars()

    def reset(self):
        FakeEars.resets += 1

    def process(self, samples):
        return "hey xenio" if 7 in samples else None


def listening(phone):
    FakeEars.made = FakeEars.resets = 0
    phone.remote._make_ears = FakeEars
    return pair(phone)


SOUND, NAME = b"\x01\x00" * 800, b"\x07\x00" * 800


def test_a_phone_hears_its_name_with_the_macs_ears_and_only_an_allowed_phone(phone):
    key = listening(phone)
    assert ask(phone, "POST", "/phone/hear", b"", key=key)[:2] == (200, {"wake": False})  # ears made ready
    assert ask(phone, "POST", "/phone/hear?fresh=1", SOUND, key=key)[1] == {"wake": False}
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[1] == {"wake": True}
    assert FakeEars.made == 1 and FakeEars.resets == 1  # one pair of ears, started afresh for a new sound only
    assert ask(phone, "POST", "/phone/hear", NAME)[0] == 401
    assert ask(phone, "POST", "/phone/hear", b"\x00" * 200_000, key=key)[0] == 413
    phone.remote.op("remove", {"id": phone.remote.status()["devices"][0]["id"]})
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[0] == 401 and not phone.remote._ears


def test_one_call_gets_one_answer_when_the_mac_and_the_phone_both_hear_it(phone):
    key = listening(phone)
    assert phone.ctl.woke("mac")
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[1] == {"wake": False, "mac": True}
    phone.ctl._woke = ("mac", phone.ctl._woke[1] - 10)  # that was a while ago
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[1] == {"wake": True}
    assert phone.ctl.woken_by_phone() and phone.ctl.woke("mac") is False
    phone.ctl._woke = ("", 0.0)
    phone.state.voice = "speaking"  # the Mac says "I'm XENIO" out loud
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[1]["wake"] is False
    phone.state.voice, phone.state.paused = "", True
    assert ask(phone, "POST", "/phone/hear", NAME, key=key)[1] == {"wake": False}


def test_a_mac_without_the_wake_word_says_so_plainly(phone):
    from app.voice.wakeword import WakeWordError
    key = listening(phone)

    def none():
        raise WakeWordError("sherpa-onnx is not installed")
    phone.remote._make_ears = none
    status, body, _ = ask(phone, "POST", "/phone/hear", SOUND, key=key)
    assert status == 503 and "cannot listen" in body["error"] and "sherpa" not in body["error"]


@pytest.mark.parametrize(("said", "asked"), [
    ("Hey Xenio, pause the music", "pause the music"), ("Hey, Zineo. Pause the music.", "Pause the music."), ("and then hey xenio open youtube", "open youtube"),
    ("Hey Genio", ""), ("say hi to Sergio", "say hi to Sergio"), ("Tell Rahul I am late", "Tell Rahul I am late")])
def test_the_name_that_woke_it_is_not_part_of_the_request(said, asked):
    from app.voice.speech_text import after_wake_words
    assert after_wake_words(said, "Xenio") == asked
