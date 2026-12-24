"""XENIO's brain: your pick in the chat, and never stuck on a model that stopped working (particle-1:free, 2026-12-02)."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.hermes.models import ModelChoice, provider_model

LIST = {"data": [
    {"id": "nvidia/nemotron-3.5-super-vl:free", "name": "Nemotron 3.5 Super", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    {"id": "google/gemma-4-31b-it:free", "name": "Gemma 4", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    {"id": "acme/new-thing:free", "name": "New thing", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    {"id": "acme/no-tools:free", "name": "No tools", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": []},
    {"id": "acme/paid", "name": "Paid", "pricing": {"prompt": "0.1", "completion": "0.2"}, "supported_parameters": ["tools"]},
    {"id": "scaledown/toolcall:free", "name": "x", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
]}


def make(tmp_path, listing=LIST):
    home = tmp_path / "hermes"
    (home / "logs").mkdir(parents=True)
    (home / "logs" / "errors.log").write_text("old line: This model is unavailable for free\n")  # before XENIO started: not news
    return ModelChoice(tmp_path, fetch=lambda url: listing, hermes_home=home), home / "logs" / "errors.log"


def test_the_choice_shows_measured_models_and_todays_free_ones_that_can_use_tools(tmp_path):
    c, _ = make(tmp_path)
    cat = c.catalog("openrouter:nvidia/nemotron-3.5-super-vl:free")
    assert cat["current"] == "openrouter:nvidia/nemotron-3.5-super-vl:free"
    assert cat["measured"][0]["seconds"] == 2.5 and any(m["id"] == "custom:nabh:deepseek-v4-pro" for m in cat["measured"])
    assert [m["id"] for m in cat["more"]] == ["openrouter:acme/new-thing:free"]  # free, tools, not measured; never paid or tool-less
    c.save("custom:nabh:glm-5-2")
    assert c.current("anything") == "custom:nabh:glm-5-2"  # your pick wins over the config


def test_a_free_model_openrouter_withdrew_is_no_longer_offered(tmp_path):
    c, _ = make(tmp_path, {"data": [m for m in LIST["data"] if not m["id"].startswith("nvidia/")]})
    ids = [m["id"] for m in c.catalog()["measured"]]
    assert "openrouter:nvidia/nemotron-3.5-super-vl:free" not in ids and "custom:nabh:deepseek-v4-pro" in ids


def test_openrouter_unreachable_still_offers_the_measured_ones(tmp_path):
    def down(url):
        raise OSError("offline")
    c = ModelChoice(tmp_path, fetch=down, hermes_home=tmp_path / "nohermes")
    assert len(c.catalog()["measured"]) >= 5 and c.catalog()["more"] == []


def test_a_model_refused_for_good_is_noticed_once_and_a_passing_hiccup_is_not(tmp_path):
    c, log = make(tmp_path)
    current = "openrouter:particle-ai/particle-1:free"
    assert c.refused_since_last_look(current) == ""  # the old line was there before
    with open(log, "a") as f:
        f.write("2026-12-02 23:08:54 ERROR agent: Streaming failed: Error code: 429 rate limited, retry\n")
    assert c.refused_since_last_look(current) == ""  # a 429 passes
    with open(log, "a") as f:
        f.write("2026-12-02 23:08:55 ERROR agent: Error code: 404 - {'error': {'message': 'This model is unavailable for free. "
                "The paid version is available now - use this slug instead: particle-ai/particle-1'}}\n")
    assert c.refused_since_last_look(current) == "OpenRouter says it is no longer free"
    assert c.refused_since_last_look(current) == ""  # only once
    assert c.next_after(current) == "custom:nabh:deepseek-v4-1-flash"  # what does not expire, the cheapest good one first
    assert c.next_after("custom:nabh:deepseek-v4-1-flash") == "custom:nabh:deepseek-v4-pro"


def test_ids_name_their_provider():
    assert provider_model("custom:nabh:glm-5-2") == ("nabh", "glm-5-2")
    assert provider_model("openrouter:nvidia/nemotron-3.5-super-vl:free") == ("openrouter", "nvidia/nemotron-3.5-super-vl:free")


def test_picking_a_model_switches_the_session_and_is_remembered(tmp_path):
    from app.ui.controller import UiController, UiError

    c, _ = make(tmp_path)
    switched = []

    async def set_model(mid):
        switched.append(mid)
    hermes = SimpleNamespace(set_model=set_model, preferred_model="")
    published = []
    host = SimpleNamespace(model_choice=lambda: c, _config_model=lambda: "openrouter:nvidia/nemotron-3.5-super-vl:free",
                           orchestrator=SimpleNamespace(hermes=hermes), run=lambda coro, timeout=0: asyncio.run(coro),
                           record_system=lambda *a, **k: None, hub=SimpleNamespace(publish=lambda k, d: published.append((k, d))))
    host.models = lambda: UiController.models(host)
    UiController.choose_model(host, {"model": "custom:nabh:deepseek-v4-pro"})
    assert switched == ["custom:nabh:deepseek-v4-pro"] and c.current() == "custom:nabh:deepseek-v4-pro"
    assert published[-1][0] == "model.changed"
    with pytest.raises(UiError):
        UiController.choose_model(host, {"model": "openrouter:acme/paid"})  # not offered: never sent to Hermes
    assert json.loads((tmp_path / "model_choice.json").read_text())["model"] == "custom:nabh:deepseek-v4-pro"


def test_the_session_gets_your_model_from_the_first_turn(tmp_path):
    from app.hermes.adapter import HermesAcpClient

    sent = []

    class Conn:
        async def request(self, method, params, timeout=None):
            sent.append((method, params))
            return {}
    client = HermesAcpClient.__new__(HermesAcpClient)
    client._conn, client._session_id, client.preferred_model = Conn(), "s1", "custom:nabh:glm-5-2"
    asyncio.run(client._apply_model())
    assert sent == [("session/set_model", {"sessionId": "s1", "modelId": "custom:nabh:glm-5-2"})]


def test_the_nabh_key_for_hermes_is_kept_current_in_the_keychain():
    from app.hermes.models import sync_nabh_key

    class KC:
        store = {}

        def get(self, a):
            return self.store.get(a, "")

        def put(self, a, v):
            self.store[a] = v
    kc = KC()
    assert sync_nabh_key("testsecretvalue-1", kc) is True and kc.store["nabh"] == "testsecretvalue-1"
    assert sync_nabh_key("testsecretvalue-1", kc) is False  # unchanged: not written again
    assert sync_nabh_key("", kc) is False
