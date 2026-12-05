"""XENIO asks macOS for its permissions once for each build of its app, never again at every start."""

from types import SimpleNamespace

import app.main as main


def test_permissions_are_asked_once_per_app_and_not_at_every_start(tmp_path, monkeypatch):
    from app.desktop import macos

    asked = []
    monkeypatch.setattr(macos, "trusted", lambda prompt=False: asked.append("accessibility") if prompt else False)
    monkeypatch.setattr(macos, "screen_access", lambda request=False: asked.append("screen") if request else False)
    monkeypatch.setattr(main, "load_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    who = ["orb Authority=XENIO Local Signing"]
    monkeypatch.setattr(main, "_app_identity", lambda: who[0])

    main._ask_for_mac_permissions()
    assert asked == ["accessibility", "screen"]  # the first start: macOS shows its own request
    main._ask_for_mac_permissions()
    main._ask_for_mac_permissions()
    assert asked == ["accessibility", "screen"]  # closing and opening XENIO again: no more asking
    who[0] = "orb CDHash=another-build"
    main._ask_for_mac_permissions()
    assert asked == ["accessibility", "screen"] * 2  # a different app to macOS (an ad hoc rebuild): asked once more


def test_nothing_is_asked_when_everything_is_allowed(tmp_path, monkeypatch):
    from app.desktop import macos

    asked = []
    monkeypatch.setattr(macos, "trusted", lambda prompt=False: True)
    monkeypatch.setattr(macos, "screen_access", lambda request=False: True)
    monkeypatch.setattr(main, "load_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    main._ask_for_mac_permissions()
    assert asked == [] and not (tmp_path / "permissions_asked.json").exists()
