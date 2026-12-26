"""Edit a message, get a new answer, branch a chat, share a chat (as in ChatGPT and Claude): the record and the model both see only
what is left, nothing after the point you went back to."""

import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

from app import host
from app.ui.controller import UiError
from app.ui.history import ChatHistory
from tests.test_chat_history import events, stack, talk  # noqa: F401 - the fixture is used by name
from tests.where import slashes


def settle(s):
    end = time.time() + 3
    while time.time() < end and (s.state.turn is not None or not s.ctl._turn_task.done()):
        time.sleep(0.005)


def texts(s, chat=None):
    return [m["text"] for m in s.ctl.history.messages(chat or s.ctl.chat_id)]


class TestTheRecord:
    def test_truncate_and_branch(self, tmp_path):
        h = ChatHistory(tmp_path / "c.db")
        a = h.start("one")
        for i, (role, text) in enumerate([("user", "one"), ("assistant", "1"), ("user", "two"), ("assistant", "2")]):
            h.add(a, {"id": f"m{i}", "role": role, "text": text})
        b = h.branch(a, "m1")
        assert [m["text"] for m in h.messages(b)] == ["one", "1"] and h.title(b) == "Branch · One"
        assert [m["text"] for m in h.truncate(a, "m2")] == ["one", "1"]
        assert h.list()[0]["messages"] == 2 or h.list()[1]["messages"] == 2
        assert h.truncate(a, "absent") is None and h.branch(a, "absent") is None
        assert [m["text"] for m in h.messages(b)] == ["one", "1"]  # a branch is its own copy


class TestInTheApp:
    def test_editing_an_earlier_message_replaces_what_came_after_and_the_model_starts_from_what_is_left(self, stack):  # noqa: F811
        talk(stack, "first")
        talk(stack, "second")
        sessions = stack.orch.sessions
        mine = [m for m in stack.ctl.history.messages(stack.ctl.chat_id) if m["text"] == "second"][0]
        stack.ctl.chat_edit(mine["id"], "second, changed")
        settle(stack)
        assert texts(stack) == ["first", "answer to first", "second, changed", "answer to second, changed"]
        words, context = stack.orch.asked[-1]
        assert words == "second, changed" and stack.orch.sessions == sessions + 1
        assert "answer to first" in context and "answer to second" not in context.replace("answer to second, changed", "")
        assert events(stack, "chat.opened")[-1]["conversation"][-1]["text"] == "answer to first"

    def test_editing_the_first_message_renames_the_chat(self, stack):  # noqa: F811
        talk(stack, "hello")
        first = stack.ctl.history.messages(stack.ctl.chat_id)[0]
        stack.ctl.chat_edit(first["id"], "good morning")
        settle(stack)
        assert texts(stack) == ["good morning", "answer to good morning"]
        assert stack.ctl.chat_list()["chats"][0]["title"] == "Good morning"

    def test_a_new_answer_asks_the_same_again(self, stack):  # noqa: F811
        talk(stack, "tell me a joke")
        answer = stack.ctl.history.messages(stack.ctl.chat_id)[-1]
        stack.ctl.chat_regenerate(answer["id"])
        settle(stack)
        assert texts(stack) == ["tell me a joke", "answer to tell me a joke"]
        assert [w for w, _ in stack.orch.asked] == ["tell me a joke", "tell me a joke"]
        assert len(stack.ctl.chat_list()["chats"]) == 1

    def test_branching_opens_a_new_chat_and_leaves_this_one(self, stack):  # noqa: F811
        talk(stack, "one")
        talk(stack, "two")
        original = stack.ctl.chat_id
        first_answer = stack.ctl.history.messages(original)[1]
        out = stack.ctl.chat_branch(first_answer["id"])
        assert out["id"] != original and stack.ctl.chat_id == out["id"]
        assert texts(stack) == ["one", "answer to one"] and texts(stack, original) == ["one", "answer to one", "two", "answer to two"]
        talk(stack, "three")
        words, context = stack.orch.asked[-1]
        assert words == "three" and "answer to one" in context and "two" not in context  # it knows the branch, not what came after
        assert texts(stack, original)[-1] == "answer to two"

    def test_only_your_messages_are_edited_and_only_what_is_there(self, stack):  # noqa: F811
        talk(stack, "hi")
        answer = stack.ctl.history.messages(stack.ctl.chat_id)[-1]
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_edit(answer["id"], "x")
        assert caught.value.status == 422
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_regenerate("nope")
        assert caught.value.status == 404
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_edit(stack.ctl.history.messages(stack.ctl.chat_id)[0]["id"], "   ")
        assert caught.value.status == 422
        assert texts(stack) == ["hi", "answer to hi"]  # a refused edit changes nothing

    def test_nothing_changes_while_it_is_answering(self, stack):  # noqa: F811
        import asyncio

        talk(stack, "one")
        mine = stack.ctl.history.messages(stack.ctl.chat_id)[0]
        stack.orch.hold = asyncio.Event()
        stack.ctl.chat("busy", quiet=True)
        time.sleep(0.05)
        for act in (lambda: stack.ctl.chat_edit(mine["id"], "x"), lambda: stack.ctl.chat_branch(mine["id"])):
            with pytest.raises(UiError) as caught:
                act()
            assert caught.value.status == 409
        stack.loop.call_soon_threadsafe(stack.orch.hold.set)
        settle(stack)


class TestSharing:
    PAGE = "<!doctype html><html><head><title>x</title></head><body><script>alert(1)</script><p>hi</p></body></html>"

    def test_a_page_is_saved_in_downloads_where_no_script_can_run(self, stack, tmp_path, monkeypatch):  # noqa: F811
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        out = stack.ctl.chat_share_save({"title": "AES / rounds <b>", "html": self.PAGE})
        saved = tmp_path / "Downloads" / out["name"]
        assert saved.is_file() and slashes(out["saved"]).startswith("~/Downloads/XENIO - AES  rounds b")
        page = saved.read_text()
        assert "default-src 'none'" in page and page.index("Content-Security-Policy") < page.index("<script>")
        again = stack.ctl.chat_share_save({"title": "AES / rounds <b>", "html": self.PAGE})
        assert again["name"] != out["name"]  # never over another

    def test_only_a_page_it_saved_can_be_opened(self, stack, tmp_path, monkeypatch):  # noqa: F811
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        opened = []
        monkeypatch.setattr("app.ui.controller.subprocess.run", lambda args, **kw: opened.append(args))
        monkeypatch.setattr(host, "reveal", lambda target: opened.append(["open", "-R", str(target)]))  # Windows and Linux
        out = stack.ctl.chat_share_save({"title": "t", "html": self.PAGE})
        stack.ctl.chat_share_open(out["name"], reveal=True)
        assert opened == [["open", "-R", str(tmp_path / "Downloads" / out["name"])]]
        (tmp_path / "Downloads" / "other.html").write_text("x")
        for name in ("other.html", "../../etc/passwd", ""):
            with pytest.raises(UiError) as caught:
                stack.ctl.chat_share_open(name, reveal=False)
            assert caught.value.status == 404
        assert len(opened) == 1

    def test_a_pdf_is_printed_in_the_sandbox_without_network_and_saved(self, stack, tmp_path, monkeypatch):  # noqa: F811
        from types import SimpleNamespace

        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setattr("app.code.tools.find_browser", lambda: tmp_path / "chrome-headless-shell")
        seen = {}

        def runner(argv, cwd, writable, network=True, **kw):
            seen.update(argv=argv, writable=writable, network=network)
            page = Path(url2pathname(urlsplit(argv[-1]).path))
            seen["page"] = page.read_text()
            out = next(a for a in argv if a.startswith("--print-to-pdf=")).split("=", 1)[1]
            Path(out).write_bytes(b"%PDF-1.4 " + b"x" * 200)
            return SimpleNamespace(output="", returncode=0)

        stack.ctl._pdf_runner = runner
        out = stack.ctl.chat_share_save({"title": "AES", "html": self.PAGE, "format": "pdf"})
        saved = tmp_path / "Downloads" / out["name"]
        assert out["format"] == "pdf" and saved.suffix == ".pdf" and saved.read_bytes().startswith(b"%PDF")
        assert seen["network"] is False and "default-src 'none'" in seen["page"]
        assert all(str(w).startswith(str(Path(seen["argv"][-1].removeprefix("file://")).parent)) for w in seen["writable"])
        assert not Path(seen["argv"][-1].removeprefix("file://")).parent.exists()  # the work folder is gone

    def test_no_pdf_says_why_and_saves_nothing(self, stack, tmp_path, monkeypatch):  # noqa: F811
        from types import SimpleNamespace

        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setattr("app.code.tools.find_browser", lambda: None)
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_share_save({"title": "t", "html": self.PAGE, "format": "pdf"})
        assert caught.value.status == 424 and "web page" in str(caught.value)
        monkeypatch.setattr("app.code.tools.find_browser", lambda: tmp_path / "chrome")
        stack.ctl._pdf_runner = lambda *a, **k: SimpleNamespace(output="crashed", returncode=1)
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_share_save({"title": "t", "html": self.PAGE, "format": "pdf"})
        assert caught.value.status == 502
        assert not (tmp_path / "Downloads").exists() or not list((tmp_path / "Downloads").iterdir())

    @pytest.mark.parametrize("html", [None, "", "<html>no doctype</html>", "<!doctype html><body>no head</body>", 42])
    def test_only_a_page_is_saved(self, stack, tmp_path, monkeypatch, html):  # noqa: F811
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        with pytest.raises(UiError) as caught:
            stack.ctl.chat_share_save({"title": "t", "html": html})
        assert caught.value.status == 422
        assert not (tmp_path / "Downloads").exists() or not list((tmp_path / "Downloads").iterdir())

    def test_the_whole_chat_can_be_read_for_its_page(self, stack):  # noqa: F811
        for i in range(3):
            talk(stack, f"q{i}")
        out = stack.ctl.chat_all(stack.ctl.chat_id)
        assert out["title"] == "Q0" and len(out["messages"]) == 6
        with pytest.raises(UiError):
            stack.ctl.chat_all("chat_" + "0" * 16)


class TestOverHttp:
    def test_the_new_routes_need_the_token_and_this_page(self, stack, tmp_path, monkeypatch):  # noqa: F811
        import http.client
        import json

        from app.ui.server import UiServer

        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        talk(stack, "over the wire")
        answer = stack.ctl.history.messages(stack.ctl.chat_id)[-1]
        server = UiServer(stack.ctl, port=0)
        server.start()
        try:
            def call(method, path, body=None, token=True, origin=True):
                conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
                headers = {"Host": f"127.0.0.1:{server.port}", "Content-Type": "application/json"}
                if origin:
                    headers["Origin"] = f"http://127.0.0.1:{server.port}" if origin is True else origin
                if token:
                    headers["Authorization"] = f"Bearer {server.token}"
                conn.request(method, "/api/v1" + path, json.dumps(body) if body is not None else None, headers)
                response = conn.getresponse()
                return response.status, json.loads(response.read() or b"{}")

            chat = stack.ctl.chat_id
            assert call("GET", f"/chats/{chat}/messages", token=False)[0] == 401
            assert call("POST", "/chats/share", {"title": "t", "html": TestSharing.PAGE}, origin="https://evil.example")[0] == 403
            assert len(call("GET", f"/chats/{chat}/messages")[1]["messages"]) == 2
            status, saved = call("POST", "/chats/share", {"title": "t", "html": TestSharing.PAGE})
            assert status == 200 and (tmp_path / "Downloads" / saved["name"]).is_file()
            assert call("POST", "/chat/branch", {"message": answer["id"]})[0] == 200
            assert stack.ctl.chat_id != chat
            assert call("POST", "/chat/regenerate", {"message": "absent"})[0] == 404
        finally:
            server.stop()


class TestSendingIsNotRefusedForNothing:
    """2026-12-07: "sometimes when i click send after sending a chat it shows not sent"."""

    def test_a_dropped_hermes_does_not_refuse_the_message_the_turn_starts_it_again(self, stack):  # noqa: F811
        stack.state.connection = "disconnected"
        talk(stack, "hello again")
        assert texts(stack)[-2:] == ["hello again", "answer to hello again"]

    def test_a_message_sent_while_xenio_starts_waits_for_it(self, stack):  # noqa: F811
        import threading

        stack.state.connection = "initializing"
        threading.Timer(0.3, lambda: setattr(stack.state, "connection", "connected")).start()
        started = time.time()
        talk(stack, "early bird")
        assert time.time() - started >= 0.25 and texts(stack)[-2:] == ["early bird", "answer to early bird"]

    def test_still_starting_after_the_wait_says_so(self, stack, monkeypatch):  # noqa: F811
        stack.state.connection = "initializing"
        monkeypatch.setattr("app.ui.controller.START_WAIT", 0.2)
        with pytest.raises(UiError) as caught:
            stack.ctl._wait_for_start(0.2)
            raise stack.ctl._refusal()
        assert caught.value.status == 503 and "still starting" in str(caught.value)

    def test_paused_is_still_refused(self, stack):  # noqa: F811
        stack.state.paused = True
        with pytest.raises(UiError) as caught:
            stack.ctl.chat("hi", quiet=True)
        assert caught.value.status == 409
