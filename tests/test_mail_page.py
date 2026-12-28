"""The mail page's routes on the Mac and the phone, the model's writing tool, the server's set-up, and the private line."""

import os
import io
import json
import re
import subprocess
import sys
import tarfile
import time
from types import SimpleNamespace

import pytest

from app import host
from app.cloud import setup as setting
from app.cloud.setup import Setup, SetupError, bundle
from app.integrations.base import IntegrationError
from app.mail.office import Office
from app.mail.store import MailStore
from app.safety.policy import classify_personal_tool
from app.tools.personal import email_write
from tests.test_engineering_service import repo, service as eng_service, settings  # noqa: F401 - fixtures
from tests.test_mail_cloud import Clock, Gmail, Model
from tests.test_phone_access import HOST, ask, pair, phone  # noqa: F401 - fixtures
from tests.test_ui_backend import call, stack, wait_for  # noqa: F401 - fixtures


@pytest.fixture
def mail(phone):  # noqa: F811
    office = phone.ctl.post.office
    office.room.gmail, office.room._model = Gmail(), Model
    office.act("settings", {"on": True, "name": "Sam"})
    return phone


def test_the_phone_sees_the_queue_and_sends_but_does_not_manage_the_server(mail):
    key = pair(mail)
    status, s, _ = ask(mail, "POST", "/mail", {"op": "write", "to": "a@example.org", "subject": "Hi", "body": "Hello"}, key=key)
    assert status == 200 and s["waiting"][0]["id"] == s["made"] and "server" not in s
    status, s, _ = ask(mail, "POST", "/mail", {"op": "send", "id": s["made"]}, key=key)
    assert status == 200 and s["done"][0]["state"] == "sent" and len(mail.ctl.post.office.room.gmail.sent) == 1
    assert ask(mail, "POST", "/mail", {"op": "allow"}, key=key)[0] == 409
    assert ask(mail, "POST", "/cloud", {"op": "script"}, key=key)[0] == 403
    assert ask(mail, "GET", "/mail")[0] == 401


def test_the_mac_page_has_the_server_card_and_says_what_is_wrong_in_words(mail):
    status, s, _ = call(mail.server, "GET", "/api/v1/mail")
    assert status == 200 and s["where"] == "mac" and s["server"]["linked"] is False and s["server"]["phone_on"] is True
    status, s, _ = call(mail.server, "POST", "/api/v1/mail", {"op": "send", "id": "nope"})
    assert status == 409 and "not waiting" in s["error"]
    status, s, _ = call(mail.server, "POST", "/api/v1/cloud", {"op": "begin", "line": "XENIO 20.1.2.3 ssh-ed25519 " + "A" * 68})
    assert status == 409 and "Google" in s["error"]
    status, s, _ = call(mail.server, "POST", "/api/v1/mail", {"op": "allow"})
    assert status == 409 and "Google" in s["error"]


def test_what_the_server_is_told_survives_a_source_that_fails(mail, monkeypatch):
    monkeypatch.setattr(mail.ctl, "_dsa", lambda: 1 / 0)
    said = mail.ctl.post.said()
    assert "dsa" not in said and {"tasks", "reminders", "brief_at", "phones"} <= set(said)
    json.dumps(said)


def test_the_server_is_told_what_it_needs_to_talk_with_you(mail, monkeypatch):
    from app import location

    mail.ctl.task_create({"title": "Lab file", "due": "2026-12-26"})
    mail.ctl.memory_change({"action": "add", "store": "user", "text": "Studies at a college in Jaipur."})
    monkeypatch.setattr(location, "load", lambda base=None: {"label": "Jaipur", "lat": 26.9, "lon": 75.8, "source": "you"})
    said = mail.ctl.post.said()
    assert [(t["title"], t["due"]) for t in said["todo"]] == [("Lab file", "2026-12-26")] and said["todo"][0]["id"].isdigit()
    assert said["about"] == "Studies at a college in Jaipur." and said["place"] == {"label": "Jaipur", "lat": 26.9, "lon": 75.8}
    assert said["phone"] == f"https://{HOST}/"


def test_the_mac_does_what_only_it_can_keep(mail, monkeypatch):
    kept = []

    class Reminders:
        def create(self, text, when):
            kept.append((text, when.schedule, when.once))
            return {"id": "r9"}

        def remove(self, reminder_id):
            if reminder_id != "r9":
                raise IntegrationError("there is no such reminder")
            kept.append("removed")
            return {"id": reminder_id}

    monkeypatch.setattr(mail.ctl, "_reminders", Reminders)
    settle, tasks = mail.ctl.post.settle, lambda: [(t.title, t.due) for t in mail.ctl._tasks().list(status="open", limit=9)]
    settle({"do": "task_add", "title": "Buy milk", "due": "2026-12-26"})
    assert tasks() == [("Buy milk", "2026-12-26")]
    (task,) = mail.ctl._tasks().list(status="open", limit=9)
    for gone in (str(task.id), str(task.id), "999"):  # done, done already, never there
        settle({"do": "task_done", "task": gone})
    assert tasks() == []
    settle({"do": "remember", "text": "Sam is vegetarian."})
    assert "Sam is vegetarian." in mail.ctl._memory_files().entries("user")
    settle({"do": "reminder_add", "text": "Stretch", "schedule": "0 9 * * *"})
    settle({"do": "reminder_off", "reminder": "r9"})
    settle({"do": "reminder_off", "reminder": "gone"})
    assert kept == [("Stretch", "0 9 * * *", False), "removed"]
    with pytest.raises(Exception):  # what does not work is raised: the office tries it again, and then says so
        settle({"do": "task_add", "title": ""})


def test_what_you_said_to_the_server_is_in_your_chats(mail):
    at, spoken, history = time.time() - 9 * 3600, mail.ctl.post.spoken, mail.ctl.history
    spoken([{"n": 1, "who": "you", "text": "Put milk on my list", "at": at, "did": None}, {"n": 2, "who": "xenio", "text": "It is on your list.", "at": at + 5, "did": ["On your list: milk"]}])
    spoken([{"n": 3, "who": "you", "text": "Thanks", "at": at + 3600, "did": None}])
    (chat,) = history.list()
    assert [(m["role"], m["text"], m["via"]) for m in history.messages(chat["id"])] == [("user", "Put milk on my list", "phone"), ("assistant", "It is on your list.\n\n- On your list: milk", "phone"), ("user", "Thanks", "phone")]
    spoken([{"n": 4, "who": "you", "text": "Will it rain?", "at": at + 8.5 * 3600, "did": None}])  # hours later: another chat
    assert len(history.list()) == 2
    history.delete_all()  # you threw them away: it starts a new one instead of failing
    spoken([{"n": 5, "who": "you", "text": "And tomorrow?", "at": at + 8.6 * 3600, "did": None}])
    assert len(history.list()) == 1


def test_the_model_can_only_put_a_letter_in_the_queue(tmp_path, monkeypatch):
    monkeypatch.setenv("XENIO_DATA_DIR", str(tmp_path))
    d = classify_personal_tool("xenio_email_write", {"to": "a@example.org", "body": "Hi"})
    assert d.level.name == "SAFE_WRITE" and not d.blocked
    out = email_write({"to": "Asha <a@example.org>", "subject": "Hi", "body": "Hello"}, SimpleNamespace())
    assert out.success and "NOT sent" in out.message
    assert not email_write({"to": "Asha", "subject": "Hi", "body": "Hello"}, SimpleNamespace()).success
    store = MailStore(tmp_path)
    (letter,) = store.letters(("waiting",))
    assert letter["to_address"] == "a@example.org" and store.letters(("holding", "sending", "sent")) == []
    store.close()


# ---- setting up the server ----

@pytest.fixture
def page(tmp_path):
    (tmp_path / "page" / "assets").mkdir(parents=True)
    (tmp_path / "page" / "cloud.html").write_text("cloud")
    (tmp_path / "page" / "assets" / "a.js.map").write_text("{}")
    return tmp_path / "page"


def test_the_bundle_runs_by_itself_and_holds_nothing_of_yours(page, tmp_path):
    with tarfile.open(fileobj=io.BytesIO(bundle(page))) as tar:
        names = tar.getnames()
        tar.extractall(tmp_path / "out", filter="data")
    assert "page/cloud.html" in names and not [n for n in names if n.endswith((".map", ".env", ".db")) or "token" in n]
    done = subprocess.run([sys.executable, "-c", "import app.cloud.service, app.cloud.watch, app.reminders, sys; print(app.__file__, 'numpy' in sys.modules)"], cwd=tmp_path / "out",
                          capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}})
    assert done.returncode == 0, done.stderr
    assert str(tmp_path) in done.stdout and "False" in done.stdout


def test_the_android_app_goes_along_and_a_newer_one_is_an_update(tmp_path, page, monkeypatch):
    s, office = make(tmp_path, page, Server(), Answers())
    office.link, office.mark = {"host": "xenio-cloud.tail1.ts.net", "since": 0, "notes": 0}, setting.code_mark()
    assert s.state()["update"] is False
    built = tmp_path / "mac" / "android"
    built.mkdir(parents=True)
    (built / "xenio.keystore").write_text("secret")
    (built / "version").write_text("1.0.7")
    assert s.state()["update"] is False  # its number alone is no app
    (built / "XENIO.apk").write_bytes(b"PK app")
    assert s.state()["update"] is True
    with tarfile.open(fileobj=io.BytesIO(bundle(page, built / "XENIO.apk"))) as tar:
        assert tar.extractfile("page/xenio.apk").read() == b"PK app" and not [n for n in tar.getnames() if "keystore" in n]
    s._send_code()
    assert s.state()["update"] is False
    (built / "version").write_text("1.0.8")
    assert s.state()["update"] is True


class Server:
    """Stands in for ssh, and remembers what it was asked."""

    def __init__(self, owner="sam@example.com"):
        self.commands, self.owner, self.signed_in, self.files = [], owner, False, {}

    def __call__(self, args, input=None, **_kw):  # noqa: A002
        if "ssh-keygen" in args[0]:
            return subprocess.run(args, capture_output=True)
        self.args, command = args, args[-1]
        self.commands.append(command)
        out = ""
        if command == "echo ready":
            out = "ready"
        elif "tailscale status" in command:
            if self.signed_in:
                out = json.dumps({"BackendState": "Running", "Self": {"DNSName": "xenio-cloud.tail1.ts.net.", "UserID": 7}, "User": {"7": {"LoginName": self.owner}}})
            else:
                self.signed_in, out = True, json.dumps({"BackendState": "NeedsLogin", "AuthURL": "https://login.tailscale.com/a/abc"})
        elif "/var/lib/xenio-cloud && tar x" in command:
            with tarfile.open(fileobj=io.BytesIO(input)) as tar:
                self.files = {n: json.loads(tar.extractfile(n).read()) for n in tar.getnames()}
        return SimpleNamespace(returncode=0, stdout=out.encode(), stderr=b"")


class Answers:
    def __init__(self, ok=True):
        self.ok = ok

    def ask(self, method, path, body=None, timeout=0):
        if path == "/alive":
            return {"ok": True}
        if not self.ok:
            raise ConnectionError("no")
        return {"mail": {"version": "1", "on": True, "waiting": [], "done": [], "mail": []}, "notes": [], "took": [], "mark": "old", "google": ""}


def make(tmp_path, page, server, answers):
    office = Office(tmp_path / "mac", Gmail(), Model, tell=lambda *a, **k: None, changed=lambda: None, line=lambda _h: answers, clock=Clock())
    links = []
    s = Setup(tmp_path / "mac", office, page=page, owner=lambda: "sam@example.com", proxy=lambda: ["tailscale", "nc", "h", "22"],
              secrets=lambda: {"config": {"nabh_key": "k", "phones": [], "push_key": "p"}, "google": {"refresh_token": "g"}}, changed=lambda: links.append(s.link) if s.link else None,
              run=server, sleep=lambda _s: None)
    s.links = links
    return s, office


GOOD = "XENIO 20.1.2.3 ssh-ed25519 " + "A" * 68


def test_setting_up_moves_the_post_and_closes_the_doors(tmp_path, page):
    server = Server()
    s, office = make(tmp_path, page, server, Answers())
    office.act("write", {"to": "a@example.org", "body": "Hi"})
    assert "@KEY@" not in s.script() and "ssh-ed25519 " in s.script() and "PRIVATE" not in s.script()
    s.begin(f"Done. Copy this:\n {GOOD}\n")
    wait_for(lambda: not s.busy, 10)
    assert s.error == "" and s.state()["linked"] and s.links == ["https://login.tailscale.com/a/abc"]
    assert server.files["cloud.json"]["owner"] == "sam@example.com" and server.files["cloud.json"]["host"] == "xenio-cloud.tail1.ts.net"
    assert len(server.files["moving.json"]["letters"]) == 1 and office.store.letters(("waiting",)) == []
    assert "ufw --force enable" in server.commands[-1] and not any("nabh" in c or "refresh" in c for c in server.commands)
    assert (tmp_path / "mac" / "cloud_hosts").read_text().startswith("xenio-cloud ssh-ed25519 ") and "StrictHostKeyChecking=yes" in " ".join(server.args)
    assert s.state()["update"] is True  # it runs other code than this Mac has
    s.update()
    wait_for(lambda: not s.busy, 10)
    assert "ProxyCommand=tailscale nc h 22" in " ".join(server.args)


def test_a_server_of_someone_else_or_one_that_does_not_answer_gets_nothing(tmp_path, page):
    server = Server(owner="eve@example.net")
    s, office = make(tmp_path, page, server, Answers())
    s.begin(GOOD)
    wait_for(lambda: not s.busy, 10)
    assert "another Tailscale account" in s.error and server.files == {} and office.link is None

    server = Server()
    s, office = make(tmp_path / "2", page, server, Answers(ok=False))
    office.act("write", {"to": "a@example.org", "body": "Hi"})
    s.begin(GOOD)
    wait_for(lambda: not s.busy, 10)
    assert "stays with the Mac" in s.error and office.link is None and len(office.store.letters(("waiting",))) == 1 and not office.moving
    assert any("disable --now" in c for c in server.commands)

    class Refuses(Server):
        def __call__(self, args, input=None, **kw):  # noqa: A002
            out = super().__call__(args, input, **kw)
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"No space left on device") if "&& tar x" in args[-1] else out

    server = Refuses()
    s, office = make(tmp_path / "3", page, server, Answers())
    office.act("write", {"to": "a@example.org", "body": "Hi"})
    s.begin(GOOD)
    wait_for(lambda: not s.busy, 10)
    assert "No space left" in s.error and office.link is None and len(office.store.letters(("waiting",))) == 1 and "disable --now" in server.commands[-1]  # never two post offices


class Drops(Server):
    """The line breaks ``times`` times at one step, as over a weak hotspot."""

    def __init__(self, at, words, times):
        super().__init__()
        self.at, self.words, self.times = at, words, times

    def __call__(self, args, input=None, **kw):  # noqa: A002
        out = super().__call__(args, input, **kw)
        if self.at in args[-1] and self.times:
            self.times -= 1
            return SimpleNamespace(returncode=255, stdout=b"", stderr=self.words)
        return out


TIMED_OUT = b"Connection timed out during banner exchange\nConnection to UNKNOWN port 65535 timed out"


@pytest.mark.parametrize(("at", "words", "times", "tries", "error"), [
    ("tar xz", TIMED_OUT, 2, 3, ""), ("tar xz", b"client_loop: send disconnect: Broken pipe", 1, 2, ""), ("install.sh", TIMED_OUT, 1, 2, ""),
    ("install.sh", b"client_loop: send disconnect: Broken pipe", 1, 1, "the line to the server broke"),  # it may still be at it: never twice at once
    ("tar xz", TIMED_OUT, 99, 4, "the line to the server broke: your internet may be weak"),
])
def test_an_update_goes_on_when_the_internet_drops(tmp_path, page, at, words, times, tries, error):
    server = Drops(at, words, times)
    s, _ = make(tmp_path, page, server, Answers())
    steps = []
    s.changed = lambda: steps.append(s.step)
    s.address = "xenio-cloud"
    try:
        s._send_code()
        said = ""
    except SetupError as exc:
        said = str(exc)
    assert said.startswith(error) and bool(said) == bool(error) and "UNKNOWN" not in said
    assert sum(at in c and "sudo" in c for c in server.commands) == tries and ("The internet dropped: XENIO tries again" in steps) == (tries > 1)


@pytest.mark.parametrize("line", ["", "XENIO 1.2.3 ssh-ed25519 AAAA", "XENIO 192.168.1.2 ssh-ed25519 " + "A" * 68, "XENIO 999.1.1.1 ssh-ed25519 " + "A" * 68, "20.1.2.3"])
def test_only_the_line_azure_printed(tmp_path, page, line):
    s, _ = make(tmp_path, page, Server(), Answers())
    with pytest.raises(SetupError):
        s.begin(line)


def test_the_server_scripts_are_valid_bash():
    bash = host.git_bash() if host.WINDOWS else "bash"  # the first "bash" on a PC may be the one of a Linux that is not installed
    for name in ("make.sh", "install.sh"):
        assert subprocess.run([bash, "-n", str(setting.HERE / name)], capture_output=True).returncode == 0


def test_the_private_line_is_closed_when_tailscale_is_not_running(phone):  # noqa: F811
    from app.ui.remote import Tailnet

    with pytest.raises(ConnectionError):
        Tailnet(phone.tmp / "t", "http://127.0.0.1:1", find=lambda _n: "/bin/true").dial("xenio-cloud.x.ts.net")


def test_the_phone_and_the_mac_have_the_same_chats(mail, tmp_path):
    """The whole way: the Mac's list goes to the server, what you say there comes into the Mac's list, and nothing is there twice."""
    from app.cloud.service import Cloud
    from tests.test_talk import Box, Diary, Script

    folder = tmp_path / "server"
    folder.mkdir()
    (folder / "cloud.json").write_text("{}")
    model, now = Script(), [time.time()]
    cloud = Cloud(folder, gmail=Box(), calendar=Diary(), model=lambda: model, clock=lambda: now[0])

    class Direct:
        def ask(self, method, path, body=None, timeout=0):
            return json.loads(json.dumps(cloud.ask(method, path, json.loads(json.dumps(body or {})))))

    office, history = mail.ctl.post.office, mail.ctl.history
    office._line, office.link, office.clock = lambda _host: Direct(), {"host": "x"}, lambda: now[0]

    def meet(times=2):
        for _ in range(times):
            now[0] += 40
            office.hello()

    def say(words, answer):
        model.plan = [answer]
        list(cloud.talk.follow(cloud.talk.say(words)))

    here = lambda: sorted(c["id"] for c in history.list())  # noqa: E731
    there = lambda: cloud.ask("POST", "/api/chats", {})["chats"]  # noqa: E731
    goa = history.start("Plan a trip to Goa")
    history.add(goa, {"id": "1", "role": "user", "text": "Plan a trip to Goa", "at": "2026-12-20T10:00:00"})
    history.add(goa, {"id": "2", "role": "assistant", "text": "Take the night train.", "at": "2026-12-20T10:00:05"})
    meet()
    assert [c["id"] for c in there()] == [goa]

    say("Tell me about the hills", "They are green.")
    meet()
    assert len(here()) == 2 and [c["id"] for c in there()] == [goa]  # on the phone it is the chat that you are in
    cloud.ask("POST", "/api/chats", {"op": "carry", "id": goa})
    say("And what does it cost?", "900 rupees.")
    meet(3)
    assert len(here()) == 2 and [m["text"] for m in history.messages(goa)][-2:] == ["And what does it cost?", "900 rupees."]
    cloud.ask("POST", "/api/talk/clear", {})
    assert sorted(c["id"] for c in there()) == here()
    assert cloud.ask("POST", "/api/chats", {"op": "read", "id": goa})["messages"][-1]["text"] == "900 rupees."

    say("A new thing", "Yes.")
    cloud.ask("POST", "/api/talk/clear", {})  # before the Mac heard of it
    assert len(there()) == 3
    meet(3)
    assert len(here()) == 3 and sorted(c["id"] for c in there()) == here()
    history.delete(goa)
    meet()
    assert goa not in [c["id"] for c in there()] and len(there()) == 2
    cloud.store.close()


def test_every_button_of_the_mail_page_gets_through_the_mac():
    """"Delete" was once built for the page and for the server, and forgotten in between."""
    from app.ui.post import FROM_A_PHONE

    types = (setting.ROOT / "ui" / "src" / "mail" / "types.ts").read_text(encoding="utf-8")
    said = types.split("export type MailOp =")[1].split(";")[0]
    ops = set(re.findall(r'"(\w+)"', re.sub(r"`[^`]*`", "", said)))
    for start, rest in re.findall(r"`(\w+)\$\{([^}]*)\}`", said):
        ops |= {start + word for word in re.findall(r'"(\w+)"', rest)}
    assert {"prospect_delete", "campaign_start", "prep_call", "send"} <= ops
    assert ops - set(FROM_A_PHONE) == {"allow", "sample"}  # those only on the Mac itself


def test_a_company_is_deleted_through_the_macs_own_server(stack):  # noqa: F811
    ctl = stack.ctl if hasattr(stack, "ctl") else stack[0]
    store = ctl.post.office.store
    store.insert("campaigns", {"id": "K1", "name": "x", "state": "paused", "goal": "g", "about": "", "how": "", "per_day": 5, "follow": 0, "weekdays": 1, "from_time": "09:30", "to_time": "17:30", "each_first": 0, "attach": "", "why": "", "made": 1, "changed": 1})
    store.insert("prospects", {"id": "P1", "campaign": "K1", "n": 1, "company": "Acme", "person": "", "address": "a@acme.example", "site": "", "sure": 0, "note": "", "state": "skipped", "step": 0, "subject": "", "body": "", "facts": "", "thread": "",
                               "letter": "", "why": "", "stance": "", "answer": "", "tries": 0, "changed": 1, "anyway": 0})
    out = ctl.post_op("mail", "prospect_delete", {"id": "K1", "ids": ["P1"]})
    assert out["campaign"]["people"] == [] and store.one("prospects", "P1")["gone"] == 1


def test_the_phone_app_is_sent_only_when_it_is_another_one(tmp_path, page):
    """2026-12-24: every update took four minutes on a hotspot, because 13 of its 15 MB were an app that had not changed."""
    server = Server()
    s, _ = make(tmp_path, page, server, Answers())
    s.address, sent = "xenio-cloud", []
    ssh = s._ssh
    s._ssh = lambda command, data=None, *a, **k: (sent.append(data) if data else None, ssh(command, data, *a, **k))[1]
    app = s.folder / "android"
    app.mkdir(exist_ok=True)
    (app / "XENIO.apk").write_bytes(b"PK app")
    has_app = lambda: "page/xenio.apk" in tarfile.open(fileobj=io.BytesIO(sent[-1]), mode="r:gz").getnames()  # noqa: E731
    for version, comes in (("1.0.1", True), ("1.0.1", False), ("1.0.2", True)):
        (app / "version").write_text(version)
        s._send_code(update=True)
        assert has_app() is comes, version
    s._send_code()  # a new server has none, whatever the last one had
    assert has_app()
    assert "/opt/xenio-cloud/page/xenio.apk" in (setting.HERE / "install.sh").read_text()  # the server keeps the one it has


def test_a_server_with_an_error_can_be_updated(tmp_path, page):
    """2026-12-24: the button came only after a hello that worked, so a server that refused every hello could not be repaired from the page."""
    from app.mail.office import AWAY

    s, office = make(tmp_path, page, Server(), Answers())
    office.link, office.mark = {"host": "xenio-cloud.tail1.ts.net", "since": 0, "notes": 0}, ""
    office.cloud_problem = "Your server has a problem: XENIO Cloud hit an internal error"
    assert s.state()["update"] is True
    for quiet in ("", AWAY):  # nothing is known yet, or nobody is there to update
        office.cloud_problem = quiet
        assert s.state()["update"] is False
    office.mark = "older"
    assert s.state()["update"] is True


def test_the_map_asks_what_is_being_done_with_few_words(mail):
    office = mail.ctl.post.office
    with office.room.work.on("read", "Priya"):
        status, s, _ = call(mail.server, "GET", "/api/v1/mail/work")
    assert status == 200 and [(x["step"], x["who"]) for x in s["work"]["now"]] == [("read", "Priya")] and len(json.dumps(s)) < 2000
    assert ask(mail, "GET", "/mail/work")[0] == 401 and ask(mail, "GET", "/mail/work", key=pair(mail))[0] == 200


def test_with_a_server_the_map_asks_that_one_and_an_older_one_not_at_all(mail, monkeypatch):
    office = mail.ctl.post.office
    asked = []
    monkeypatch.setattr(office, "link", {"host": "x"})
    monkeypatch.setattr(office, "_ask", lambda method, path, *a: asked.append((method, path)) or {"work": {"now": [], "ended": []}, "version": "2"})
    office._seen, office._asked = {"version": "1"}, office.clock()
    assert office.at_work() == {"work": None} and not asked
    office._seen = {"version": "1", "work": {}}
    assert office.at_work()["version"] == "2" and asked == [("GET", "/api/mail/work")]
    from app.mail.office import HELLO_EVERY
    assert office.clock() - office._asked >= HELLO_EVERY - 1.5  # something changed there: the whole of it is fetched in a moment
