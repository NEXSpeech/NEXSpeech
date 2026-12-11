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


def test_input_monitoring_off_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert permissions.input_monitoring_status() is None
    assert permissions.listen_trusted() is True


def _fake_quartz(monkeypatch, preflight):
    calls = []
    fake = types.ModuleType("Quartz")
    fake.CGPreflightListenEventAccess = lambda: calls.append("preflight") or preflight
    fake.CGRequestListenEventAccess = lambda: calls.append("request") or 1
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "Quartz", fake)
    return calls


def test_input_monitoring_status_only_checks(monkeypatch):
    calls = _fake_quartz(monkeypatch, preflight=0)
    assert permissions.input_monitoring_status() is False
    assert calls == ["preflight"]  # never shows macOS's dialog from a status poll


def test_open_input_monitoring_settings(monkeypatch):
    calls = []
    monkeypatch.setattr(permissions.subprocess, "run", lambda *a, **k: calls.append(a[0]))
    monkeypatch.setattr(sys, "platform", "linux")
    permissions.open_input_monitoring_settings()
    assert calls == []
    monkeypatch.setattr(sys, "platform", "darwin")
    permissions.open_input_monitoring_settings()
    assert calls == [["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"]]
