"""While XENIO works where you can see it: the glow, the island's line and XENIO's own cursor follow its real steps."""

from app.live.aura import Aura, cursor_action, narrate


def test_each_step_reads_as_a_few_plain_words():
    assert narrate({"state": "acting", "action": "browser.press", "target": "Send"}) == "Pressing “Send”"
    assert narrate({"state": "acting", "action": "browser.type", "target": "Email address"}) == "Typing in “Email address”"
    assert narrate({"state": "acting", "action": "browser.open", "target": "https://www.linkedin.com/feed"}) == "Opening linkedin.com"
    assert narrate({"state": "acting", "action": "browser.read", "target": "Inbox"}) == "Reading the page"
    assert narrate({"state": "looking", "action": "look"}) == "Looking at the screen"
    assert narrate({"state": "acting", "action": "key", "target": "cmd+s"}) == "Pressing cmd+s"
    assert narrate({"state": "failed", "action": "browser.press", "target": "Send"}) == "That step did not work"
    assert cursor_action("browser.type") == "type" and cursor_action("browser.press") == "click" and cursor_action("browser.read") == "read"


def test_the_glow_comes_on_follows_each_step_and_goes_with_the_work():
    sent = []
    aura = Aura(sent.append)
    aura.begin("Working in your browser")
    assert sent[-1] == {"type": "aura", "on": True, "label": "Working in your browser"}
    said = aura.step({"state": "acting", "action": "browser.press", "target": "Send", "rect": [100, 200, 80, 30]})
    assert said == "Pressing “Send”"
    assert {"type": "aura", "on": True, "label": "Pressing “Send”"} in sent
    assert sent[-1] == {"type": "agentCursor", "x": 100, "y": 200, "w": 80, "h": 30, "action": "click", "label": "XENIO"}
    count = len(sent)
    aura.step({"state": "acting", "action": "browser.press", "target": "Send", "rect": [100, 200, 80, 30]})
    assert len(sent) == count  # the same step reported again moves nothing
    aura.end()
    assert sent[-2:] == [{"type": "aura", "on": False}, {"type": "agentCursor", "hide": True}]
    aura.end()
    assert len(sent) == count + 2  # once


def test_the_cursor_only_goes_where_xenio_really_acts():
    sent = []
    aura = Aura(sent.append)
    aura.step({"state": "acting", "action": "browser.open", "target": "example.com"})  # no place reported: no cursor
    aura.step({"state": "acting", "action": "click", "rect": ["x", 1, 2, 3]})  # nothing it can trust
    assert not any(m["type"] == "agentCursor" for m in sent)


def test_no_helper_means_nothing_is_drawn_and_nothing_fails():
    def broken(_command):
        raise OSError("the helper went away")

    aura = Aura(broken)
    aura.begin()
    assert aura.step({"state": "acting", "action": "browser.press", "target": "Next", "rect": [1, 2, 3, 4]}) == "Pressing “Next”"
    aura.end()
