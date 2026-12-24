"""Which model is XENIO's brain: your choice in the chat, and never stuck on one that stopped working.

* **The choice.** The models measured on this Mac (2026-12-05, warm, inside XENIO's own Hermes session, with XENIO's whole
  prompt and tools) are offered with their real times, plus OpenRouter's free models that can call tools, read live from
  OpenRouter's public list (so a model that went away is no longer offered). Your pick is kept (``model_choice.json``)
  and applied to every session from then on (ACP ``session/set_model``), without restarting anything.
* **Never stuck.** Free models expire: particle-1:free started answering 404 "unavailable for free" around 2026-12-02 and
  every reply then cost 3 failed tries plus a fallback, 13-20 s. XENIO now watches Hermes' own error log; when the model in
  use is refused (gone, no longer free, no endpoints, out of credit), it switches to the next working one by itself and
  tells you which and why.

Ids are Hermes' own: ``openrouter:<model>`` or ``custom:nabh:<model>`` (the ``nabh`` provider in Hermes' config.yaml, whose
key XENIO passes as an environment variable and never writes down).
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.request
from pathlib import Path

from app.logging_setup import event

log = logging.getLogger("xenio.hermes.models")

OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"
LIVE_TTL = 6 * 3600.0

# Measured 2026-12-05 on this Mac: two warm turns in XENIO's own Hermes session ("17 times 3", "say thanks"), and a 3-file
# read-add-write agent task through Hermes. All listed ones got the agent task right.
MEASURED: list[dict] = [
    {"id": "openrouter:nvidia/nemotron-3.5-super-vl:free", "label": "Nemotron 3.5 Super (free)", "provider": "OpenRouter",
     "seconds": 2.5, "free": True, "expires": True, "note": "fastest measured; free models can be withdrawn"},
    {"id": "custom:nabh:deepseek-v4-1-flash", "label": "DeepSeek V4.1 Flash", "provider": "Nabh", "seconds": 4.7, "free": False, "expires": False,
     "note": "cheapest good one, about Rs 2 for a small task; does not expire"},  # measured 2026-12-24: the same agent task right in 7.6 s
    {"id": "custom:nabh:deepseek-v4-pro", "label": "DeepSeek V4 Pro", "provider": "Nabh", "seconds": 5.0, "free": False,
     "expires": False, "note": "strong at tools and code; does not expire"},
    {"id": "custom:nabh:glm-5-2", "label": "GLM 5.2", "provider": "Nabh", "seconds": 5.5, "free": False, "expires": False,
     "note": "good writer and reviewer"},
    {"id": "custom:nabh:gpt-oss-20b", "label": "GPT-OSS 20B", "provider": "Nabh", "seconds": 5.6, "free": False, "expires": False, "note": ""},
    {"id": "custom:nabh:llama-3-70b-instruct", "label": "Llama 3 70B", "provider": "Nabh", "seconds": 5.8, "free": False, "expires": False, "note": ""},
    {"id": "custom:nabh:kimi-k2-7-code", "label": "Kimi K2.7 Code", "provider": "Nabh", "seconds": 6.1, "free": False, "expires": False,
     "note": "made for code"},
    {"id": "openrouter:google/gemma-4-31b-it:free", "label": "Gemma 4 31B (free)", "provider": "OpenRouter", "seconds": 6.6,
     "free": True, "expires": True, "note": ""},
    {"id": "custom:nabh:minimax-m3", "label": "MiniMax M3", "provider": "Nabh", "seconds": 6.8, "free": False, "expires": False, "note": ""},
    {"id": "custom:nabh:gpt-oss-120b", "label": "GPT-OSS 120B", "provider": "Nabh", "seconds": None, "free": False, "expires": False,
     "note": "slower on long tasks (20.9 s on the 3-file task)"},
]
NOT_OFFERED = {"scaledown/toolcall:free"}  # measured: no answer in 2 minutes
# What counts as "this model is gone": not a passing hiccup (a timeout, one 429), but a refusal that will not change
_REFUSED = re.compile(r"unavailable for free|no endpoints found|model.{0,40}(not found|does not exist|not a valid model|"
                      r"deprecated|has been removed|no longer available)|NotFoundError|insufficient credits|"
                      r"requires more credits|402", re.I)


def provider_model(model_id: str) -> tuple[str, str]:
    if model_id.startswith("custom:nabh:"):
        return "nabh", model_id[len("custom:nabh:"):]
    if model_id.startswith("openrouter:"):
        return "openrouter", model_id[len("openrouter:"):]
    return "", model_id


class ModelChoice:
    """``data_dir`` keeps the choice; ``fetch(url)`` reads OpenRouter's public model list (no key)."""

    def __init__(self, data_dir: Path, fetch=None, clock=time.time, hermes_home: Path | None = None,
                 providers=None, only_nabh: str = ""):
        """``providers()``: the ones there is a key for ("nabh", "openrouter"); only their models are offered. None: all. ``only_nabh``: the one model
        of Nabh's free plan."""
        self.path = Path(data_dir) / "model_choice.json"
        self._fetch = fetch or _fetch_json
        self._clock = clock
        self._providers, self._only_nabh = providers, only_nabh
        self._live: tuple[float, list[dict]] = (0.0, [])
        self.errors_log = (hermes_home or Path.home() / ".hermes") / "logs" / "errors.log"
        self._log_pos = self.errors_log.stat().st_size if self.errors_log.exists() else 0  # only what happens from now on

    # ---- the choice ------------------------------------------------------------------------------------------------------

    def current(self, config_default: str = "") -> str:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8")).get("model") or ""
        except (OSError, ValueError):
            saved = ""
        return saved or config_default

    def save(self, model_id: str, why: str = "you chose it") -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"model": model_id, "why": why, "at": self._clock()}), encoding="utf-8")
        tmp.replace(self.path)

    # ---- what can be chosen --------------------------------------------------------------------------------------------

    def live_free(self) -> list[dict]:
        """OpenRouter's free models that can call tools, as listed now (cached a few hours). Empty if OpenRouter is down."""
        at, cached = self._live
        if cached and self._clock() - at < LIVE_TTL:
            return cached
        try:
            data = self._fetch(OPENROUTER_MODELS).get("data") or []
        except Exception as exc:  # the list is a convenience: the measured ones are still offered
            event(log, "OpenRouter model list not read", logging.INFO, error=str(exc)[:120])
            return cached
        out = []
        for m in data:
            mid, price = str(m.get("id") or ""), m.get("pricing") or {}
            free = mid.endswith(":free") or (price.get("prompt") == "0" and price.get("completion") == "0")
            if free and "tools" in (m.get("supported_parameters") or []) and mid not in NOT_OFFERED and mid != "openrouter/free":
                out.append({"id": f"openrouter:{mid}", "label": str(m.get("name") or mid)[:60], "provider": "OpenRouter",
                            "seconds": None, "free": True, "expires": True, "note": "not measured here",
                            "context": m.get("context_length")})
        self._live = (self._clock(), out)
        return out

    def catalog(self, config_default: str = "") -> dict:
        have = self._providers() if self._providers is not None else {"nabh", "openrouter"}
        live = self.live_free() if "openrouter" in have else []
        live_ids = {m["id"] for m in live}
        measured = []
        for m in MEASURED:  # a measured free model OpenRouter no longer lists is not offered
            if m["provider"] == "OpenRouter" and live and m["id"] not in live_ids:
                continue
            provider, name = provider_model(m["id"])
            if provider not in have or (provider == "nabh" and self._only_nabh not in ("", name)):  # no key for it, or not on this plan
                continue
            measured.append(m)
        known = {m["id"] for m in measured}
        return {"current": self.current(config_default), "measured": measured,
                "more": [m for m in live if m["id"] not in known][:30], "listed_at": self._live[0] or None}

    def next_after(self, model_id: str, config_default: str = "") -> str:
        """The first measured model after this one that is not it and is not an expiring one that just failed."""
        ids = [m["id"] for m in self.catalog(config_default)["measured"]]
        for mid in ids:
            if mid != model_id and provider_model(mid)[0] == "nabh":  # what does not expire, first
                return mid
        return next((mid for mid in ids if mid != model_id), "")

    # ---- noticing a model that stopped working --------------------------------------------------------------------------

    def refused_since_last_look(self, model_id: str) -> str:
        """The first new line in Hermes' error log saying the model in use is refused for good, or ''."""
        if not self.errors_log.exists():
            return ""
        size = self.errors_log.stat().st_size
        if size < self._log_pos:  # the log was rotated
            self._log_pos = 0
        with open(self.errors_log, "rb") as f:
            f.seek(self._log_pos)
            new = f.read(min(size - self._log_pos, 2_000_000)).decode("utf-8", "replace")
        self._log_pos = size
        _prov, model = provider_model(model_id)
        base = model.split(":")[0]
        for line in new.splitlines():
            if _REFUSED.search(line) and (base in line or "unavailable for free" in line or "NotFoundError" in line):
                return _plain_reason(line)
        return ""


def sync_nabh_key(key: str, keychain=None) -> bool:
    """Hermes' ``nabh`` provider reads its key from the Keychain (``key_cmd``, so the gateway has it too): kept equal to the
    key in XENIO's settings. Returns True when it had to be written."""
    if not key:
        return False
    if keychain is None:
        from app.foundry.mcp import Keychain

        keychain = Keychain()
    if keychain.get("nabh") == key:
        return False
    keychain.put("nabh", key)
    return True


def _plain_reason(line: str) -> str:
    if "unavailable for free" in line:
        return "OpenRouter says it is no longer free"
    if re.search(r"no endpoints found", line, re.I):
        return "OpenRouter has no server for it any more"
    if re.search(r"credit|402", line, re.I):
        return "the account is out of credit for it"
    return "the provider no longer serves it"


def _fetch_json(url: str) -> dict:
    from app.integrations.nabh import _ssl_context

    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "XENIO"})
    with urllib.request.urlopen(req, timeout=15, context=_ssl_context()) as resp:
        return json.loads(resp.read())


__all__ = ["ModelChoice", "MEASURED", "provider_model", "sync_nabh_key"]
