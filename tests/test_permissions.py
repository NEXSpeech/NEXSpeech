import sys
import types

from nex import permissions


def test_not_mac_is_none_and_trusted(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert permissions.accessibility_status() is None
    assert permissions.ax_trusted() is True


def test_mac_uses_hiservices_without_prompt(monkeypatch):
    seen = []
    fake = types.ModuleType("HIServices")
    fake.kAXTrustedCheckOptionPrompt = "AXTrustedCheckOptionPrompt"
    fake.AXIsProcessTrustedWithOptions = lambda opts: seen.append(opts) or 0
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "HIServices", fake)
    assert permissions.accessibility_status() is False
    assert seen == [{"AXTrustedCheckOptionPrompt": False}]


def test_open_settings_is_noop_off_mac(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(permissions.subprocess, "run", lambda *a, **k: calls.append(a))
    permissions.open_accessibility_settings()
    assert calls == []
