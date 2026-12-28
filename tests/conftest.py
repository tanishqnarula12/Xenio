from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import pytest

from app.config import Settings, load_settings
from app.desktop.macos import open_privacy_settings as REAL_OPEN_PRIVACY_SETTINGS  # noqa: F401 - for its own test

FAKE_AGENT = Path(__file__).with_name("fake_acp_agent.py")

BASE_ENV = {
    "XENIO_NAME": "Xenio",
    "STT_API_KEY": "nbh_testkey_stt_0123456789abcdef",
    "STT_API_URL": "https://stt.example.test/v1/audio/transcriptions",
    "TTS_API_KEY": "nbh_testkey_tts_0123456789abcdef",
    "TTS_API_URL": "https://tts.example.test/v1/audio/speech",
}


@pytest.fixture(autouse=True, scope="session")
def _dsa_rejected_in_tmp(tmp_path_factory):
    """Problems the DSA tests reject on purpose are kept in a throwaway folder, never in the real ~/.local/share/xenio/logs."""
    from app.teacher import dsa

    dsa.REJECTED_DIR = tmp_path_factory.mktemp("dsa-rejected")


@pytest.fixture(autouse=True)
def _no_system_settings(monkeypatch):
    """A simulated missing permission must never bring up the real System Settings during tests."""
    from app.desktop import macos

    opened: list[str] = []
    monkeypatch.setattr(macos, "open_privacy_settings", lambda kind, *a, **k: opened.append(kind) or True)
    return opened


@pytest.fixture(autouse=True)
def _no_list_of_holidays(monkeypatch):
    """Google's public list of holidays is never read in tests: only the days that XENIO knows by itself."""
    from app.mail import holidays

    def offline(_where):
        raise OSError("offline in tests")

    monkeypatch.setattr(holidays, "fetch", offline)


@pytest.fixture(autouse=True)
def _no_notifications(monkeypatch):
    """Tests never show a real notification on the Mac running them; the ones about notify() pass their own ``run``."""
    from app.desktop import notify as module

    real, shown = module.notify, []

    def quiet(title, message, subtitle="", sound=True, run=None):
        if run is not None:
            return real(title, message, subtitle, sound, run=run)
        shown.append((title, message, subtitle))
        return True

    monkeypatch.setattr(module, "notify", quiet)
    return shown


@pytest.fixture(autouse=True)
def _a_silent_mac(monkeypatch):
    """Tests never ask what the Mac running them plays, and never touch its volume (tests/test_mac_sound.py brings its own Mac)."""
    from app.voice import mac_sound

    def none():
        raise OSError("no sound in tests")

    monkeypatch.setattr(mac_sound, "CoreAudio", none)


@pytest.fixture(autouse=True)
def _nothing_prepared(monkeypatch):
    """Tests of the mailroom never read up on a company for an interview; tests/test_prep.py does, with made-up pages."""
    monkeypatch.setattr("app.mail.prep.Prep._in_background", lambda self, do: None)


class _NoWindows:
    def session_locked(self):
        return False

    def list_windows(self):
        return []

    list_hidden_windows = find_windows_all = list_windows

    def find_windows(self, query):
        return []

    def foreground_window(self):
        return None

    active_app_window = foreground_window


class _NoControls:
    def find(self, hwnd, query, limit=8, **_):
        return {"found": False, "elements": [], "complete": True}

    def focused(self, with_value=False):
        return {"found": False}

    def at(self, x, y):
        return {"found": False}


@pytest.fixture(autouse=True)
def _no_real_desktop(monkeypatch, tmp_path):
    """Tests never read the real screen or the windows of the Mac running them, and write no real measurements."""
    from app.desktop import apps, metrics
    from app.desktop.service import DesktopService
    from app.tools import desktop as desktop_tools
    from app.tools import vision as vision_tool

    def inert():
        return DesktopService(catalog=apps.AppCatalog(tmp_path, loader=lambda: []), uia=_NoControls(), windows=_NoWindows(),
                              data_dir=tmp_path)

    monkeypatch.setattr(desktop_tools, "_build_service", inert)
    monkeypatch.setattr(desktop_tools, "_service", None)
    monkeypatch.setattr(vision_tool, "_perception", None)
    monkeypatch.setattr(metrics, "_enabled", False)


class MemoryKey:
    """The vault's key for a test: the real Keychain is never touched."""

    def __init__(self):
        self.key = None

    def get(self):
        return self.key

    def create(self):
        self.key = b"k" * 32
        return self.key


if os.name == "nt":  # a commit waits for the disk, on a CI machine up to 0.2 s, and some tests live through weeks. Nothing here has to survive a power cut
    _connect = sqlite3.connect

    def _without_waiting(*args, **kw):
        db = _connect(*args, **kw)
        db.execute("PRAGMA synchronous=OFF")
        return db

    sqlite3.connect = _without_waiting


def pytest_make_parametrize_id(val):
    """A test is not named after a long text: pytest writes the name into the environment and the log, and one of five million letters took
    GitHub's Windows machines down (2026-12-27). None: pytest finds the name itself."""
    return f"{val[:24]!r}..." if isinstance(val, (str, bytes)) and len(val) > 2000 else None


def pytest_collection_modifyitems(items):
    """XENIO_SHARD=2/4: the second of four parts, file by file, so that CI can run them at the same time."""
    if part := os.environ.get("XENIO_SHARD"):
        mine, parts = (int(x) for x in part.split("/"))
        files = sorted({item.path for item in items})
        items[:] = [item for item in items if files.index(item.path) % parts == mine - 1]


def pytest_configure(config):
    config.addinivalue_line("markers", "real_permit: XENIO's work permit is checked for real (no request counts as running)")


@pytest.fixture(autouse=True)
def _own_data_folder(monkeypatch, tmp_path, request):
    """Tests never read the data folder of the XENIO running on this Mac (its work permit, its stop marker). XENIO's hands
    act only while a request runs, so by default one counts as running; a test marked real_permit checks the permit itself."""
    import os

    from app.desktop import stop

    if not os.environ.get("XENIO_DATA_DIR"):
        monkeypatch.setenv("XENIO_DATA_DIR", str(tmp_path / "xenio-data"))
    if request.node.get_closest_marker("real_permit") is None:
        real = stop.work_permitted
        monkeypatch.setattr(stop, "work_permitted", lambda folder=None: True if folder is None else real(folder))


@pytest.fixture(autouse=True)
def _no_real_vault(monkeypatch, tmp_path):
    """Tests never read or write the real Keychain, the real profile, or browser windows of the Mac running them."""
    from app.personal import vault
    from app.tools import autofill as autofill_tools

    keys = MemoryKey()
    monkeypatch.setattr(vault, "KeychainKey", lambda *a, **k: keys)
    monkeypatch.setattr(vault, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(autofill_tools, "_vault", None)
    monkeypatch.setattr(autofill_tools, "_engine", None)
    monkeypatch.setattr(autofill_tools, "_browser", None)
    from app.autofill import engine

    engine._filled_sensitive.clear()


@pytest.fixture
def make_settings(tmp_path: Path):
    """Settings built only from the given mapping (never the developer's real .env)."""

    def _make(**overrides: str) -> Settings:
        env = {
            **BASE_ENV,
            "XENIO_DATA_DIR": str(tmp_path / "data"),
            "XENIO_WORKSPACE": str(tmp_path / "workspace"),
            "HERMES_COMMAND": f'"{sys.executable}" "{FAKE_AGENT}"',
            "HERMES_STARTUP_TIMEOUT": "20",
            "HERMES_TURN_TIMEOUT": "20",
            **overrides,
        }
        return load_settings(env_file=tmp_path / "missing.env", environ=env)

    return _make


@pytest.fixture(autouse=True)
def _no_model_chat_titles(monkeypatch):
    """Chats are never named by a real model in tests (a test that wants a title gives its own namer)."""
    from app.ui import titles

    monkeypatch.setattr(titles, "make_title", lambda first, reply: None)
