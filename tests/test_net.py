"""Is it the internet? (app/net.py), and how the page hears of it."""

import asyncio

from app import net
from app.ui.assistant import AssistantState


async def test_the_middle_of_three_and_never_a_guess(monkeypatch):
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    took = await net.round_trip("127.0.0.1", port)
    assert took is not None and took < net.SLOW_S
    server.close()
    await server.wait_closed()
    assert await net.round_trip("127.0.0.1", port, timeout=1) is None

    for took, said in ((0.03, ""), (1.24, "Slow internet right now: 1.2 s for each step"), (None, "No answer from the internet right now")):
        async def measured(_host, took=took):
            return took

        monkeypatch.setattr(net, "round_trip", measured)
        assert await net.why_slow("x.example") == said


def test_it_is_said_only_while_that_answer_is_awaited():
    s = AssistantState(connection="connected")
    s.net = "Slow internet"
    assert "net" not in s.snapshot()
    s.turn_started("t1")
    assert "net" not in s.snapshot()  # a new question: not known yet
    s.net = "Slow internet"
    assert s.snapshot()["net"] == "Slow internet"
