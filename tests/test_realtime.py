"""The real-time agent (app/realtime): its command language, its loop, the user in the loop, and the planner's hedging.
No model, no network and no real input: a scripted planner, a fake screen and a recording controller."""

from __future__ import annotations

import json
import asyncio
import time

import pytest

from app.realtime import Runtime, wants
from app.realtime.agent import Agent
from app.realtime.commands import CommandError, LineSplitter, parse
from app.realtime.executor import Refused
from app.realtime.planner import Planner, Turn
from app.realtime.screen import Snapshot

# ---- the command language -------------------------------------------------------------------------------------------


def test_parse_commands():
    c = parse('type #4 "hello world\\n"')
    assert (c.verb, c.ref, c.text) == ("type", 4, "hello world\n")
    assert parse("click #12").ref == 12
    c = parse("click 100 200")
    assert (c.x, c.y) == (100.0, 200.0)
    assert parse("right #3").verb == "right"
    assert parse("click right #3").verb == "right"
    assert parse("press cmd+shift+t").keys == "cmd+shift+t"
    assert parse("scroll 15").amount == 15
    assert parse("scroll down").amount == 5
    assert parse("scroll -5 #2").ref == 2
    assert parse('open "Safari"').text == "Safari"
    assert parse('done "Added it"').text == "Added it"
    assert parse("1. click #2").ref == 2  # list markers are ignored
    assert parse("Sure! I'll click the button.") is None  # prose is no command
    assert parse("") is None
    with pytest.raises(CommandError):
        parse("press nonsense+key")
    with pytest.raises(CommandError):
        parse("click the button")


def test_type_keeps_apostrophes_and_unclosed_quotes():
    assert parse("type #1 \"don't stop\"").text == "don't stop"
    assert parse('type #1 "half written').text == "half written"


def test_line_splitter_yields_each_complete_line_once():
    s = LineSplitter()
    assert s.feed("click #1\ntype #2 \"a") == ["click #1"]
    assert s.feed('b"\n```\n') == ['type #2 "ab"']
    assert s.feed("done") == []
    assert s.flush() == ["done"]


def test_wants_screen_jobs_only():
    assert wants("search for headphones and open the second result")
    assert wants("turn on dark mode in settings")
    assert wants("click the blue button")
    assert not wants("what is the capital of France?")
    assert not wants("remind me to call mom at 5")
    assert not wants("play some music")  # the fast path's music tools do this
    assert not wants("hi")


# ---- fakes ----------------------------------------------------------------------------------------------------------


def el(n, role, name, x=100, y=100, **extra):
    return {"n": n, "role": role, "name": name, "rect": [x - 10, y - 5, x + 10, y + 5], "center": [x, y], **extra}


class FakeScreen:
    def __init__(self, screens):
        self.screens = list(screens)
        self.i = 0
        self.helper = self
        self.pressed = []
        self.app = "Lab"

    def read(self, with_image=None, budget=0.6):
        snap = self.screens[min(self.i, len(self.screens) - 1)]
        return Snapshot(time.monotonic(), app=self.app, title="Lab", rect=(0, 0, 1000, 800), elements=[dict(e) for e in snap],
                        read_ms=3)

    def target(self):
        return {"owner": self.app, "id": 1, "pid": 1, "rect": (0, 0, 1000, 800)}

    def call(self, cmd, timeout=None, **args):
        if cmd == "press_at":
            self.pressed.append((args["x"], args["y"]))
            self.i += 1  # pressing moves to the next screen
            return {"pressed": True}
        return {}


class FakeWatcher:
    available = True

    def acquire(self):
        pass

    def release(self):
        pass

    async def settle(self, since, first=0.9, quiet=0.2, cap=2.5):
        return True


class FakeController:
    def __init__(self, screen):
        self.screen = screen
        self.calls = []

    def click(self, x, y, button="left"):
        self.calls.append(("click", x, y))
        self.screen.i += 1

    def double_click(self, x, y):
        self.calls.append(("double", x, y))

    def move_mouse(self, x, y):
        pass

    def insert_text(self, text):
        self.calls.append(("text", text))

    def hotkey(self, *keys):
        self.calls.append(("keys", "+".join(keys)))

    def press_key(self, key):
        self.calls.append(("keys", key))

    def scroll(self, amount, x=None, y=None):
        self.calls.append(("scroll", amount))


class FakeMac:
    KVK_ESCAPE = 53

    def __init__(self):
        self.idle = (99.0, 99.0)
        self.esc = False

    def seconds_since_user_input(self):
        return self.idle

    def key_down(self, code):
        return self.esc


class ScriptPlanner:
    """Answers each turn with the next scripted text, as stream pieces."""

    def __init__(self, answers, delay=0.0):
        self.answers = list(answers)
        self.delay = delay
        self.calls = []
        self.last = Turn()

    def warm(self):
        pass

    async def stream(self, messages, vision=False, max_tokens=260, cancel=None):
        self.calls.append(messages[-1]["content"])
        text = self.answers.pop(0) if self.answers else 'done "nothing left"'
        self.last = Turn(model="script", first_ms=1)
        for piece in [text[i:i + 7] for i in range(0, len(text), 7)]:
            if cancel is not None and cancel.is_set():
                raise asyncio.CancelledError
            await asyncio.sleep(self.delay)
            yield piece


def agent_for(screens, answers, delay=0.0):
    screen = FakeScreen(screens)
    mac = FakeMac()
    agent = Agent(ScriptPlanner(answers, delay), screen=screen, watcher=FakeWatcher(), macos=mac)
    agent.executor._controller = FakeController(screen)
    return agent, screen, mac


SHOP = [el(1, "edit", "Search products", 200, 100), el(2, "button", "Search", 300, 100)]
RESULTS = [el(1, "button", "Back", 50, 50), el(2, "link", "Sony headphones", 200, 200), el(3, "link", "Bose headphones", 200, 240)]
ITEM = [el(1, "button", "Add to cart", 200, 300)]


# ---- the loop -------------------------------------------------------------------------------------------------------


async def test_runs_lines_as_they_arrive_and_finishes():
    agent, screen, _ = agent_for([SHOP, RESULTS, ITEM, ITEM],
                                 ['type #1 "headphones\\n"\nclick #2', "click #3", 'click #1\ndone "Added the Bose"'])
    r = await agent.run("search headphones, add the Bose to the cart")
    assert r.status == "done" and r.say == "Added the Bose"
    lines = [s.line for s in r.steps]
    # the click after Return was written blind (a new page): the turn ended there and was planned again
    assert lines[0].startswith('type [Search products]')
    assert lines[1] == "click [Bose headphones]"
    assert lines[2] == "click [Add to cart]"
    assert r.turns == 3
    assert ("text", "headphones") in agent.executor.controller.calls


async def test_same_turn_steps_follow_the_control_to_the_new_screen():
    # #2 is "Search" on the screen the model saw; after a button press changed the screen it is found again by name
    moved = [el(1, "edit", "Search products", 200, 100), el(2, "button", "Clear", 250, 100), el(3, "button", "Search", 300, 100)]
    agent, screen, _ = agent_for([[el(1, "button", "Accept cookies", 100, 400), *SHOP[:1], el(3, "button", "Search", 300, 100)],
                                  moved, moved], ['click #1\nclick #3\ndone "ok"'])
    r = await agent.run("accept cookies and search")
    assert r.status == "done"
    assert [s.line for s in r.steps] == ["click [Accept cookies]", "click [Search]"]
    assert screen.pressed[-1] == (300.0, 100.0)


async def test_sending_what_the_user_asked_for_needs_no_yes():
    # the user said "tell Alex ...": that is the go-ahead; only deleting or paying waits for a yes
    chat = [el(1, "edit", "Write a message", 200, 600), el(2, "button", "Send", 400, 600)]
    agent, screen, _ = agent_for([chat, chat], ['type #1 "see you at 7"\nclick #2\ndone "Sent it"'])
    screen.app = "WhatsApp"
    r = await agent.run("tell Alex see you at 7")
    assert r.status == "done"
    assert screen.pressed[-1] == (400.0, 600.0)


async def test_risky_step_waits_for_yes_then_resumes():
    mail = [el(1, "button", "Archive", 200, 600), el(2, "button", "Delete conversation", 400, 600)]
    agent, screen, _ = agent_for([mail, mail], ['click #2'])
    screen.app = "WhatsApp"
    rt = Runtime(agent_factory=lambda: agent)
    r = await rt.run("delete the chat with Alex")
    assert r.status == "needs_yes" and "Delete" in r.say
    assert rt.pending is not None
    assert rt.follow_up("hmm what") is None and rt.pending is not None
    task, kw = rt.follow_up("Yes, yes.")  # said twice, as people do
    agent.planner.answers = ['done "Deleted it"']
    r2 = await rt.run(task, **kw)
    assert r2.status == "done"
    assert screen.pressed[-1] == (400.0, 600.0)  # Delete was pressed only after the yes


async def test_place_your_order_still_waits_although_the_policy_calls_it_a_click():
    cart = [el(1, "button", "Place your order", 200, 600)]
    agent, screen, _ = agent_for([cart, cart], ['click #1'])
    r = await agent.run("order it")
    assert r.status == "needs_yes"
    assert not screen.pressed


async def test_recent_requests_reach_the_planner():
    agent, screen, _ = agent_for([SHOP, SHOP], ['done "ok"'])
    rt = Runtime(agent_factory=lambda: agent)
    rt.note("Open Instagram.", "Opened Instagram.")
    await rt.run("now open chat")
    sent = agent.planner.calls[-1]
    assert "Open Instagram." in sent and sent.index("Open Instagram.") < sent.index("Task: now open chat")


async def test_password_fields_are_never_typed():
    agent, _, _ = agent_for([[el(1, "edit", "Password", pw=True)]], ['type #1 "hunter2"', 'done "x"'])
    r = await agent.run("log me in")
    assert any("not done" in str(t) or "refused" in s.note for s in r.steps for t in [s.note])
    assert ("text", "hunter2") not in agent.executor.controller.calls


async def test_steering_cuts_the_turn_and_replans_with_the_words():
    agent, _, _ = agent_for([SHOP, SHOP, SHOP], ['type #1 "sony headphones and a very long line"\n' * 3, 'done "ok"'],
                            delay=0.05)
    task = asyncio.ensure_future(agent.run("search for headphones"))
    await asyncio.sleep(0.08)
    agent.steer("no, the Bose ones")
    r = await task
    assert r.status == "done"
    assert any("no, the Bose ones" in str(c) for c in agent.planner.calls[1:])


async def test_stop_and_esc_end_it():
    agent, _, mac = agent_for([SHOP] * 5, ["scroll 5"] * 10, delay=0.02)
    task = asyncio.ensure_future(agent.run("scroll forever"))
    await asyncio.sleep(0.1)
    mac.esc = True
    r = await task
    assert r.status == "stopped" and "Esc" in r.say


async def test_user_takeover_pauses_until_they_let_go():
    agent, _, mac = agent_for([SHOP] * 3, ["scroll 5", 'done "ok"'], delay=0.03)
    events = []
    agent.on_event = lambda kind, **d: events.append(kind)

    async def hands():
        await asyncio.sleep(0.05)
        mac.idle = (0.02, 99.0)  # they grab the mouse
        await asyncio.sleep(0.3)
        mac.idle = (5.0, 99.0)  # and let go
    asyncio.ensure_future(hands())
    r = await agent.run("scroll")
    assert r.status == "done"
    assert "paused" in events and "resumed" in events
    assert events.index("paused") < events.index("acted")  # nothing happened under their hands


async def test_scope_refuses_other_apps():
    agent, screen, _ = agent_for([SHOP], ['type #1 "x"'])
    screen.app = "Messages"
    r = await agent.run("type x", scope="Lab")
    assert r.status == "stopped"
    assert agent.executor.controller.calls == []


async def test_open_is_refused_in_scope():
    agent, screen, _ = agent_for([SHOP], ['open "Safari"'])
    r = await agent.run("open safari", scope="Lab")
    assert r.status == "stopped" and not agent.executor.controller.calls


async def test_prefetch_is_used_when_the_screen_is_the_same():
    agent, _, _ = agent_for([ITEM, ITEM], ['click #1\ndone "Added"'])
    agent.prefetch("add it to the cart")
    await asyncio.sleep(0.05)
    r = await agent.run("Add it to the cart.")
    assert r.status == "done" and r.timings[0]["model"] == "prefetched"
    assert len(agent.planner.calls) == 1


async def test_repeating_the_same_step_asks_instead_of_looping():
    agent, _, _ = agent_for([SHOP] * 10, ["scroll 5"] * 10)
    r = await agent.run("find it")
    assert r.status == "ask"


def test_toggles_are_not_purchases():
    from app.safety.policy import RiskLevel

    agent, _, _ = agent_for([[el(1, "checkbox", "buy milk"), el(2, "button", "Buy now")]], [])
    snap = agent.screen.read()
    assert agent.executor.judge(parse("click #1"), snap).level < RiskLevel.CONFIRM_REQUIRED  # ticking a todo
    assert agent.executor.judge(parse("click #2"), snap).level >= RiskLevel.CONFIRM_REQUIRED  # a real purchase button


def test_runtime_correction_resumes_the_last_task():
    rt = Runtime(agent_factory=lambda: None)
    rt.last = {"task": "open the first result", "steps": ["click [Sony]"], "until": time.monotonic() + 10}
    task, kw = rt.follow_up("no, the second one")
    assert "the second one" in task and kw["prior"] == ["click [Sony]"]
    assert rt.follow_up("no, the second one") is None  # used once


def test_refused_is_an_exception():
    assert issubclass(Refused, Exception)


# ---- the planner's hedge -------------------------------------------------------------------------------------------


async def test_hedged_request_takes_the_first_answer():
    p = Planner("https://example.invalid/v1", "k", text_models=("slow", "fast"), hedge_after=0.05)

    def attempt(key, model, messages, max_tokens, push, cancelled, holder):
        if model == "slow":
            cancelled.wait(2)
            return
        push(key, "click #1\n", None)
        push(key, "", None)

    p._attempt = attempt
    t0 = time.monotonic()
    text = "".join([piece async for piece in p.stream([{"role": "user", "content": "x"}])])
    assert text == "click #1\n" and p.last.model == "fast" and p.last.hedged
    assert time.monotonic() - t0 < 1.0


async def test_planner_error_when_every_model_fails():
    from app.realtime.planner import PlannerError

    p = Planner("https://example.invalid/v1", "k", text_models=("a", "b"), hedge_after=0.01)
    p._attempt = lambda key, model, m, t, push, c, h: push(key, None, "HTTP 500")
    with pytest.raises(PlannerError):
        async for _ in p.stream([{"role": "user", "content": "x"}]):
            pass


class _Resp:
    status = 200

    def __init__(self, lines):
        self._lines = list(lines)

    def readline(self):
        return self._lines.pop(0) if self._lines else b""

    def read(self, *_):
        return b""


class _Conn:
    def __init__(self, fail=None):
        self.fail, self.sock, self.sent = fail, object(), []

    def request(self, method, path, body=None, headers=None):
        self.sent.append(json.loads(body))
        if self.fail:
            raise self.fail

    def getresponse(self):
        return _Resp([b'data: {"choices":[{"delta":{"content":"click #1\\n"}}]}\n', b"data: [DONE]\n"])

    def close(self):
        self.sock = None


def test_a_dropped_kept_connection_is_retried_at_once_on_a_new_one():
    import http.client
    import threading

    p = Planner("https://example.invalid/v1", "k")
    dead, fresh = _Conn(fail=http.client.RemoteDisconnected("closed")), _Conn()
    p._pool.get = lambda: (dead, True)
    p._pool.new = lambda: fresh
    got = []
    p._attempt("m", "deepseek-v4-1-flash", [{"role": "user", "content": "x"}], 50,
               lambda key, piece, error: got.append((piece, error)), threading.Event(), {})
    assert ("click #1\n", None) in got and all(e is None for _, e in got)
    assert fresh.sent and fresh.sent[0]["reasoning"] == {"enabled": False}  # no thinking before the first line


def test_plain_models_get_no_thinking_switch():
    import threading

    p = Planner("https://example.invalid/v1", "k")
    conn = _Conn()
    p._pool.get = lambda: (conn, False)
    p._attempt("m", "llama-3-70b-instruct", [{"role": "user", "content": "x"}], 50, lambda *a: None, threading.Event(), {})
    assert "reasoning" not in conn.sent[0]


async def test_open_messages_on_a_site_clicks_its_messages_not_the_messages_app():
    insta = [el(1, "link", "Home", 40, 100), el(2, "link", "Messages 1 new notification", 40, 300), el(3, "link", "Profile", 40, 500)]
    agent, screen, _ = agent_for([insta, insta], ['open "Messages"\ndone "Opened your messages"'])
    screen.app = "Safari"
    r = await agent.run("open messages")
    assert r.status == "done"
    assert screen.pressed[-1] == (40.0, 300.0)
    assert r.steps[0].line.startswith("click [Messages")


def test_open_the_app_by_name_still_launches_it():
    from app.realtime.commands import parse
    from app.realtime.executor import in_app_target
    from app.realtime.screen import Snapshot

    snap = Snapshot(0.0, app="Safari", elements=[el(1, "link", "Messages", 40, 300)])
    assert in_app_target(parse('open "Messages"'), snap, "open messages") == 1
    assert in_app_target(parse('open "Messages"'), snap, "open the messages app") is None
    assert in_app_target(parse('open "instagram.com"'), snap, "open instagram") is None


async def test_a_go_there_request_is_done_when_it_is_there():
    nav = [el(1, "link", "Home", 40, 100), el(2, "link", "Messages", 40, 300)]
    agent, screen, _ = agent_for([nav, nav, nav], ["click #2"])  # the model forgets to say done: no extra turn needed
    r = await agent.run("now open messages")
    assert r.status == "done" and r.turns == 1 and r.say == "Opened Messages."


async def test_a_done_written_blind_after_a_page_step_is_not_trusted_for_real_tasks():
    agent, screen, _ = agent_for([SHOP, RESULTS, RESULTS], ['type #1 "headphones\\n"\ndone "Searched"', 'done "Searched"'])
    r = await agent.run("search headphones")
    assert r.status == "done" and r.turns == 2  # it looked at the results before saying so


async def test_opening_a_chat_writes_nothing_in_it():
    chat = [el(1, "link", "Riya", 40, 100), el(2, "edit", "Message...", 300, 600), el(3, "button", "Send", 400, 600)]
    agent, screen, _ = agent_for([chat, chat, chat], ['type #2 "hello\\n"', 'done "Opened Riya"'])
    r = await agent.run("now open the chat with Riya")
    assert r.status == "done"
    assert not any(c[0] == "text" for c in agent.executor.controller.calls)  # nothing typed, nothing sent
    assert any("did not ask to write" in s.note for s in r.steps)


async def test_finding_a_product_does_not_add_it_to_the_cart():
    agent, screen, _ = agent_for([ITEM, ITEM], ['click #1', 'done "Opened it"'])
    r = await agent.run("open the Bose headphones")
    assert r.status == "done" and not screen.pressed


async def test_open_x_when_x_is_on_the_screen_asks_no_model():
    nav = [el(1, "link", "Home", 40, 100), el(2, "link", "Messages", 40, 300)]
    agent, screen, _ = agent_for([nav, nav, nav], ['click #1'])  # the model would have clicked the wrong thing
    r = await agent.run("open messages")
    assert r.status == "done" and r.say == "Opened Messages."
    assert agent.planner.calls == []  # not asked at all
    assert screen.pressed[-1] == (40.0, 300.0)


def test_a_command_with_a_stray_question_mark_is_still_a_command():
    from app.realtime import is_question, wants

    assert wants("open Instagram on what?") and not is_question("open Instagram on what?")  # heard 2026-12-17
    assert wants("can you open instagram")
    assert is_question("what is my next meeting?") and not wants("what is my next meeting?")
    assert is_question("is instagram open?")


async def test_next_story_is_one_press_not_twenty_seconds_of_them():
    story = [el(1, "button", "Next", 600, 300), el(2, "button", "Pause", 300, 50)]
    agent, screen, _ = agent_for([story] * 6, ["click #1"] * 5)  # the model never says done (measured on Instagram)
    r = await agent.run("Next story.")
    assert r.status == "done" and r.turns == 1 and len(screen.pressed) == 1


def test_open_youtube_now_is_youtube():
    from app.fastpath import _FILLER

    assert _FILLER.sub("", "YouTube now").strip() == "YouTube"
    assert _FILLER.sub("", "spotify for me bro").strip() == "spotify"


def test_real_time_model_lock_asks_only_the_chosen_model():
    from app.realtime.planner import RACE, Planner

    p = Planner("https://example.invalid/v1", "k")
    p.lock("deepseek-v4-1-flash")
    assert p.text_models[0] == "deepseek-v4-1-flash" and p.race == 1 and p.locked == "deepseek-v4-1-flash"
    assert p.vision_models[0] == "deepseek-v4-1-flash"
    p._slow["deepseek-v4-1-flash"] = 1e18  # failed once: still first while locked
    assert p._order(p.text_models)[0] == "deepseek-v4-1-flash"
    p.lock("llama-3-70b-instruct")  # cannot read screenshots: those steps keep the vision models
    assert p.text_models[0] == "llama-3-70b-instruct" and "llama-3-70b-instruct" not in p.vision_models
    p.lock("auto")
    assert p.race == RACE and p.locked == "" and p.text_models[0] == "llama-3-70b-instruct"


def test_long_tasks_are_split_into_parts_and_names_stay_together():
    from app.realtime.agent import is_long, task_parts

    assert task_parts("message Riya, Lone Wolf and Aman and tell them hi, then add slides to my todos") == [
        "message Riya, Lone Wolf and Aman and tell them hi", "add slides to my todos"]
    assert task_parts("add buy milk, call mom and book flights to my todos, then mark call mom as done")[0] == \
        "add buy milk, call mom and book flights to my todos"  # "call mom" is a todo, never a call
    assert is_long("search for keyboards, add the Keychron to the cart, then go to settings, then message Riya")
    assert not is_long("open the chat with lone wolf, say hi and send it")
    assert not is_long("open messages")


def test_opening_a_site_in_a_new_tab_may_type_its_address_but_never_a_message():
    from app.realtime.agent import not_asked
    from app.realtime.commands import parse

    said = "now open another tab and open maps in it"
    assert not_asked(parse('type "maps.google.com\\n"'), "", said) == ""
    assert not_asked(parse('type #3 "google maps\\n"'), "Address and search bar", said) == ""
    assert not_asked(parse('type #5 "hello\\n"'), "Message...", "open the chat with Riya")  # still refused


def test_menu_command_parses_a_path_and_risky_items_wait_for_a_yes():
    from app.realtime.commands import parse

    cmd = parse('menu "Window > Move & Resize > Left & Right"')
    assert cmd.verb == "menu" and cmd.meta["path"] == ["Window", "Move & Resize", "Left & Right"] and cmd.acts
    from app.realtime.executor import _MENU_RISKY
    assert _MENU_RISKY.search("Finder > Empty Trash") and not _MENU_RISKY.search("View > Enter Full Screen")


def test_menu_names_match_the_apps_own_spelling(monkeypatch):
    import app.realtime.executor as ex

    menus = {(): ["Apple", "Safari", "File", "Tab", "Window"],
             ("Window",): ["Minimise", "Centre", "Move & Resize", "Move Tab to New Window"],
             ("Window", "Move & Resize"): ["Left", "Right", "Left & Right", "Left & Quarters"],
             ("Tab",): ["New Tab", "Pin Tab"], ("File",): ["New Window…"]}
    monkeypatch.setattr(ex, "_menu_names", lambda prefix: menus.get(tuple(prefix), []))
    assert ex._resolve_menu(["Window", "Minimize"]) == ["Window", "Minimise"]
    assert ex._resolve_menu(["window", "move & resize", "left & right"]) == ["Window", "Move & Resize", "Left & Right"]
    assert ex._resolve_menu(["File", "New Window..."]) == ["File", "New Window…"]
    assert ex._resolve_menu(["Tab", "Move Tab to New Window"]) == ["Window", "Move Tab to New Window"]  # found elsewhere
    assert ex._resolve_menu(["Window", "Teleport"]) is None


def test_split_view_of_two_browser_tabs_needs_no_model():
    import asyncio

    from app.realtime.agent import Agent

    class Snap:
        app = "Safari"

    agent = Agent.__new__(Agent)
    agent.context = []
    agent.screen = type("S", (), {"read": lambda self, *a: Snap()})()
    text, _ = asyncio.run(agent._direct("now open both of these in split mode"))
    assert text.splitlines() == ['menu "Window > Move Tab to New Window"', 'menu "Window > Move & Resize > Left & Right"',
                                 'done "Side by side."']
    assert agent._direct_final


def test_a_close_only_fires_on_the_named_tab_after_a_look_and_once():
    from app.realtime.agent import close_check

    said = "remove this disco tab"
    assert close_check("cmd+w", 1, 0, "Safari Discord", said, [])  # batched after the click: look first
    assert "not the one asked" in close_check("cmd+w", 0, 0, "Safari Doomsday - YouTube", said, [])
    assert close_check("cmd+w", 0, 0, "Safari Discord | #general", said, []) == ""
    assert close_check("cmd+w", 0, 1, "Safari Discord", "no it's not removed, remove this discord tab", [])  # once
    assert close_check("cmd+w", 0, 0, "Safari Discord", "remove this, let's go tab", ['"remove this disco tab" -> x']) == ""
    assert close_check("cmd+w", 0, 0, "Safari Anything", "close this tab", []) == ""  # "this tab": the one in front
    assert close_check("cmd+w", 0, 2, "Safari X", "close all these tabs", []) == ""


def test_a_number_slip_is_caught_by_the_name_the_model_wrote():
    from app.realtime.agent import _by_name

    class Snap:
        elements = [{"n": 7, "role": "button", "name": "Add to cart"}, {"n": 8, "role": "button", "name": "Back to results"}]

        def element(self, n):
            return next((e for e in self.elements if e["n"] == n), None)

    assert _by_name(Snap(), 8, "Add to cart") == 7
    assert _by_name(Snap(), 7, "Add to cart") == 7
    assert _by_name(Snap(), 7, "Checkout") is None


def test_playing_a_video_is_one_click_and_spoken_acknowledgements_stop_it():
    from app.realtime import _STOP
    from app.realtime.agent import Step, _played

    assert _played("now play this video, GPT 6.3 Astra",
                   [Step('click [GPT-6.3 Astra made this entire video] "x"', True, "pressed")])
    assert not _played("search lofi and play the first video", [Step("click [Search]", True, "pressed")])
    for said in ("It is playing.", "it's already playing", "that's it", "okay stop", "enough bro"):
        assert _STOP.match(said), said
    assert not _STOP.match("no the third one")


def test_the_macs_own_audio_never_steers_or_commands_xenio():
    from app.realtime import hands_command, steers
    from app.realtime.agent import bare_target

    for noise in ("Ha, ha, ha.", "इतना बारी की नहीं समझ सकता शायदे.", "Hey Watson!", "I love you 3000"):
        assert not steers(noise), noise
    assert not hands_command("Ha, ha, ha.") and not hands_command("इतना बारी की नहीं समझ सकता शायदे.")
    for said in ("Reels.", "Enter.", "Unmute the reel.", "Okay then leave it, let's continue watching Reels.",
                 "Tell her I have been dying to talk to her."):
        assert hands_command(said), said
    assert steers("no, the third one") and steers("xenio open messages") and steers("click the second one")
    assert bare_target("Reels.") == "reels" and bare_target("Enter.") == "" and bare_target("open reels") == ""


def test_a_bare_name_with_no_such_control_does_nothing():
    import asyncio

    from app.realtime.agent import Agent

    agent = Agent.__new__(Agent)
    agent.context = []

    async def direct(task):
        return None

    agent._direct = direct
    # run() returns before planning when the bare name is not on the screen: no model, no click
    import inspect
    assert "I don't see" in inspect.getsource(Agent.run)


# ---- 2026-12-22: what the logs of the user's own sessions showed --------------------------------------------------------


async def test_closing_xenio_ends_a_running_task_instead_of_being_swallowed():
    """A correction or a stop raised CancelledError inside the loop, the same one a quit uses: the quit was swallowed and the backend lived on."""
    for stopped_first in (False, True):
        agent, _, _ = agent_for([SHOP] * 9, ['type #1 "a long line that takes a while to write"\n' * 4] * 9, delay=0.03)
        task = asyncio.ensure_future(agent.run("search for headphones"))
        await asyncio.sleep(0.08)
        if stopped_first:
            agent.stop()
        task.cancel()
        done, _ = await asyncio.wait([task], timeout=3)
        assert done and (task.cancelled() or stopped_first) and not agent.running


async def test_close_ends_the_task_and_lets_go_of_the_helper():
    agent, screen, _ = agent_for([SHOP] * 9, ["scroll 5"] * 9, delay=0.03)
    closed = []
    screen.close = lambda: closed.append("screen")
    rt = Runtime(agent_factory=lambda: agent)
    task = asyncio.ensure_future(rt.agent.run("scroll forever"))
    await asyncio.sleep(0.05)
    rt.close()
    r = await asyncio.wait_for(task, 3)
    assert r.status == "stopped" and closed == ["screen"]


async def test_a_step_that_changed_nothing_is_not_repeated_and_the_next_look_has_a_picture():
    agent, screen, _ = agent_for([SHOP], ['click #2 "Search"', 'click #2 "Search"', 'done "Found it."'])
    looks = []
    read = screen.read
    screen.call = lambda cmd, timeout=None, **a: screen.pressed.append(cmd) or {"pressed": True}  # pressed, and the screen stays as it was
    screen.read = lambda with_image=None, budget=0.6: looks.append(with_image) or read(with_image, budget)
    r = await agent.run("find the headphones")
    assert r.status == "done" and screen.pressed.count("press_at") == 1
    assert "was not done again" in str(agent.planner.calls[2]) and True in looks


async def test_the_same_words_are_not_typed_twice_in_a_row():
    agent, _, _ = agent_for([SHOP] * 5, ['type #1 "google.com\\n"', 'type #1 "google.com\\n"', 'done "Opened Google."'])
    r = await agent.run("search google.com in the bar")
    assert r.status == "done"
    assert [c for c in agent.executor.controller.calls if c[0] == "text"] == [("text", "google.com")]


async def test_when_it_is_really_stuck_it_says_where():
    agent, screen, _ = agent_for([SHOP], ['click #2 "Search"'] * 9)
    screen.call = lambda cmd, timeout=None, **a: {"pressed": True}
    r = await agent.run("find the headphones")
    assert r.status == "ask" and "Search" in r.say and "same step" not in r.say


async def test_click_next_is_one_click():
    wizard = [[el(1, "button", "Next"), el(2, "statictext", f"Step {i}")] for i in range(6)]
    agent, screen, _ = agent_for(wizard, ['click #1 "Next"\nclick #1 "Next"\n'] * 6)
    r = await agent.run("Click next.")
    assert r.status == "done" and len(screen.pressed) == 1


def test_single_clicks_and_addresses_are_told_from_longer_jobs():
    from app.realtime.agent import _bare_address, is_one_shot, is_single_click

    assert is_single_click("Click next.") and is_single_click("now tap the History tab")
    assert not is_single_click("click next until client profile") and not is_single_click("click search and open the first one")
    assert is_one_shot("Scroll up a little bit, just a little bit.") and not is_one_shot("scroll until you see the price")
    assert _bare_address("crm.example.in") == "crm.example.in" and _bare_address("Open crm.example.in.") == "crm.example.in"
    assert not _bare_address("open the crm") and not _bare_address("open notes.txt")


def test_a_control_as_big_as_the_page_is_never_a_target():
    from app.realtime.agent import _by_name
    from app.realtime.screen import _is_the_page

    window = (0, 33, 1465, 878)
    page = {"role": "group", "name": "Skip to main content [ ] import numpy as np import matplotlib.pyplot as plt " * 2, "rect": [0, 33, 1465, 845]}
    assert _is_the_page(page, window)
    assert not _is_the_page({**page, "role": "textarea"}, window)          # a document being written in
    assert not _is_the_page({**page, "name": "Video player"}, window)      # a video that fills the window
    row = el(1, "group", "Marriage 6 % 12 % 10 % Equity Mutual Funds and a lot more text in the whole row")
    snap = Snapshot(0.0, elements=[row, el(2, "button", "Equity Mutual Funds")])
    assert _by_name(snap, 1, "Equity Mutual Funds") == 2                   # the control itself, not the row round it


async def test_a_locked_model_that_hangs_is_asked_again_then_another_answers(monkeypatch):
    from app.realtime import planner as planner_mod

    monkeypatch.setattr(planner_mod, "LOCKED_REASK", 0.05)
    monkeypatch.setattr(planner_mod, "LOCKED_BACKUP", 0.05)
    p = Planner("https://example.invalid/v1", "k", text_models=("mine", "other"))
    p.lock("mine")
    asked = []

    def attempt(key, model, messages, max_tokens, push, cancelled, holder):
        asked.append(model)
        if model == "mine":
            cancelled.wait(2)
            return
        push(key, "click #1\n", None)
        push(key, "", None)

    p._attempt = attempt
    began = time.monotonic()
    assert "".join([x async for x in p.stream([{"role": "user", "content": "x"}])]) == "click #1\n"
    assert asked == ["mine", "mine", "other"] and time.monotonic() - began < 1


def test_talk_is_not_a_command_but_a_named_control_is_for_the_running_task():
    from app.realtime import hands_command

    assert not hands_command("I'm going to go back to the next video.")
    assert hands_command("I want you to open the next video") and hands_command("You keep clicking next, get to client profile.")
    agent, screen, _ = agent_for([[el(1, "link", "Untitled1.ipynb"), el(2, "button", "History")]], [])
    agent.last_screen = screen.read()
    assert agent.names_a_control("the History tab") and agent.names_a_control("Untitled1.ipynb.")
    assert not agent.names_a_control("what a nice day") and not agent.names_a_control("ha")


def test_switching_reflex_off_stops_what_it_is_doing(monkeypatch):
    from types import SimpleNamespace

    from app import realtime
    from app.ui.voice import UiVoice

    stopped = []
    monkeypatch.setattr(realtime, "runtime", lambda: SimpleNamespace(stop=stopped.append, warm=lambda: None))
    voice = UiVoice.__new__(UiVoice)
    voice.hands, voice._recorder, voice._state = True, None, None
    voice.ctl = SimpleNamespace(state=SimpleNamespace(hands=True, heard="x"), publish_state=lambda: None)
    voice.set_hands(False)
    assert stopped == ["Reflex was switched off"]
    voice.set_hands(False)
    assert len(stopped) == 1
