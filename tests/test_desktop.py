import faulthandler
import logging
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import pytest

import nex
from nex import desktop, paths, security


def test_av_stub_raises_on_use():
    # a subprocess: the stub must win over a real PyAV that may be installed in this venv
    code = (
        "import sys; sys.modules.pop('av', None)\n"
        "from nex.desktop import install_av_stub; install_av_stub()\n"
        "import av\n"
        "try:\n"
        "    av.open\n"
        "except RuntimeError as e:\n"
        "    print(e)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
                         cwd=Path(__file__).parent.parent)
    assert out.returncode == 0, out.stderr
    assert "av.open: PyAV not bundled" in out.stdout


def test_av_stub_keeps_real_av(monkeypatch):
    sentinel = types.ModuleType("av")
    monkeypatch.setitem(sys.modules, "av", sentinel)
    desktop.install_av_stub()
    assert sys.modules["av"] is sentinel


def test_single_instance_second_lock_fails(tmp_path):
    first = desktop.single_instance(tmp_path / "nex.lock")
    assert first is not None
    assert desktop.single_instance(tmp_path / "nex.lock") is None
    first.close()
    again = desktop.single_instance(tmp_path / "nex.lock")
    assert again is not None
    again.close()


def test_free_port_is_bindable():
    port = desktop.free_port()
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))


def test_wait_for_server_false_when_nothing_listens():
    start = time.monotonic()
    assert desktop.wait_for_server(f"http://127.0.0.1:{desktop.free_port()}/", 0.5) is False
    assert time.monotonic() - start < 2


def test_setup_logging_writes_file(tmp_path):
    root = logging.getLogger()
    before = list(root.handlers), root.level, sys.excepthook, threading.excepthook
    try:
        desktop.setup_logging(tmp_path)
        logging.getLogger("nex").error("x")
        for h in root.handlers:
            h.flush()
        assert "x" in (tmp_path / "nex.log").read_text()
    finally:
        for h in list(root.handlers):
            if h not in before[0]:
                root.removeHandler(h)
                h.close()
        root.setLevel(before[1])
        sys.excepthook, threading.excepthook = before[2], before[3]
        faulthandler.enable(sys.__stderr__)  # don't leave it pointing at the closed log file


def test_smoke_data_dir_is_a_fresh_temp_dir(monkeypatch):
    monkeypatch.setattr(paths, "_app_data_override", None)
    real = paths.app_data_dir()
    d = desktop._smoke_data_dir()
    try:
        assert d.is_dir() and not any(d.iterdir())
        assert d.parent == Path(tempfile.gettempdir()).resolve() or d.parent == Path(tempfile.gettempdir())
        assert d != real
        # the lock, NEX_DB (both under app_data_dir) and the logs all land in it
        assert paths.app_data_dir() == d and paths.log_dir() == d / "logs"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_native_alert_mac_passes_text_as_an_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    text = 'Gagal "x" \\ \'; do shell script "rm -rf ~" --'
    desktop._native_alert(text)
    (args, kw), = calls
    assert args[0] == "/usr/bin/osascript" and args[-1] == text
    assert all(text not in a for a in args[:-1]) and not kw.get("shell")


def test_native_alert_windows_uses_messagebox(monkeypatch):
    import ctypes

    calls = []
    user32 = types.SimpleNamespace(MessageBoxW=lambda *a: calls.append(a))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=user32), raising=False)
    desktop._native_alert("teks")
    assert calls and calls[0][1:3] == ("teks", "NEX")


def test_native_alert_never_raises(monkeypatch):
    def broken(*a, **k):
        raise OSError("no osascript")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", broken)
    desktop._native_alert("x")


def test_show_message_falls_back_to_native_alert(monkeypatch):
    alerts = []

    def no_webview(text):
        raise ImportError("No module named 'webview'")

    monkeypatch.setattr(desktop, "_message_window", no_webview)
    monkeypatch.setattr(desktop, "_native_alert", alerts.append)
    desktop._show_message("pesan")
    assert alerts == ["pesan"]


def test_show_message_prefers_the_webview_window(monkeypatch):
    shown, alerts = [], []
    monkeypatch.setattr(desktop, "_message_window", shown.append)
    monkeypatch.setattr(desktop, "_native_alert", alerts.append)
    desktop._show_message("pesan")
    assert shown == ["pesan"] and alerts == []


class _Exited(Exception):
    def __init__(self, code):
        self.code = code


@pytest.fixture
def isolated_main(monkeypatch, tmp_path):
    """main() with app data in tmp_path, no log handler, a recorded native alert and no real os._exit."""
    monkeypatch.setattr(paths, "_app_data_override", tmp_path)
    monkeypatch.setattr(desktop, "setup_logging", lambda d: None)
    monkeypatch.setenv("NEX_DB", ":memory:")  # main() overrides it; restore it afterwards
    monkeypatch.setattr(security, "TOKEN", None)  # main() sets a token; later tests expect dev mode
    alerts = []
    monkeypatch.setattr(desktop, "_native_alert", alerts.append)

    def fake_exit(code):
        raise _Exited(code)

    monkeypatch.setattr(desktop, "_hard_exit", fake_exit)
    yield types.SimpleNamespace(alerts=alerts, log_file=tmp_path / "logs" / "nex.log")
    if desktop._lock is not None:
        desktop._lock.close()
        desktop._lock = None


def test_main_shows_native_error_when_app_import_fails(monkeypatch, isolated_main):
    # e.g. a locked, corrupt or unwritable nex.db: DB() runs when nex.app is imported
    monkeypatch.delattr(nex, "app", raising=False)
    monkeypatch.setitem(sys.modules, "nex.app", None)  # makes "from nex import app" raise ImportError
    with pytest.raises(_Exited) as ei:
        desktop.main([])
    assert ei.value.code == 1
    assert isolated_main.alerts == [desktop.FAILED_TO_START.format(path=isolated_main.log_file)]


class _FakeServer:
    def __init__(self):
        self.should_exit = False
        self.stopped = threading.Event()

    def run(self):
        while not self.should_exit:
            time.sleep(0.01)
        self.stopped.set()


class _Event:
    def __iadd__(self, handler):
        return self


def _fake_webview(start):
    wv = types.ModuleType("webview")
    wv.create_window = lambda *a, **k: types.SimpleNamespace(events=types.SimpleNamespace(closed=_Event()))
    wv.start = start
    return wv


def test_main_shows_native_error_and_stops_server_when_window_fails(monkeypatch, isolated_main):
    def start(**kw):
        raise RuntimeError("WebView2 runtime not found")

    server = _FakeServer()
    monkeypatch.setattr(desktop, "_make_server", lambda app, port: server)
    monkeypatch.setattr(desktop, "wait_for_server", lambda url, timeout: True)
    monkeypatch.setitem(sys.modules, "webview", _fake_webview(start))
    with pytest.raises(_Exited) as ei:
        desktop.main([])
    assert ei.value.code == 1
    assert isolated_main.alerts == [desktop.FAILED_TO_START.format(path=isolated_main.log_file)]
    assert server.should_exit and server.stopped.is_set()


def test_main_window_closed_normally_exits_0(monkeypatch, isolated_main):
    server = _FakeServer()
    monkeypatch.setattr(desktop, "_make_server", lambda app, port: server)
    monkeypatch.setattr(desktop, "wait_for_server", lambda url, timeout: True)
    monkeypatch.setitem(sys.modules, "webview", _fake_webview(lambda **kw: None))
    with pytest.raises(_Exited) as ei:
        desktop.main([])
    assert ei.value.code == 0 and isolated_main.alerts == []
    assert server.should_exit and server.stopped.is_set()


def test_main_server_timeout_uses_webview_error_page(monkeypatch, isolated_main):
    shown = []
    server = _FakeServer()
    monkeypatch.setattr(desktop, "_make_server", lambda app, port: server)
    monkeypatch.setattr(desktop, "wait_for_server", lambda url, timeout: False)
    monkeypatch.setattr(desktop, "_message_window", shown.append)
    monkeypatch.setitem(sys.modules, "webview", _fake_webview(lambda **kw: None))
    with pytest.raises(_Exited) as ei:
        desktop.main([])
    assert ei.value.code == 1
    assert shown == [desktop.FAILED_TO_START.format(path=isolated_main.log_file)] and isolated_main.alerts == []
    assert server.should_exit


def test_windows_without_webview2_is_a_startup_failure(monkeypatch):
    # pywebview quietly falls back to the old IE engine (MSHTML) when WebView2 is missing; NEX's page needs Chromium
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "webview.platforms.winforms", types.SimpleNamespace(renderer="mshtml"))
    with pytest.raises(RuntimeError, match="WebView2"):
        desktop._require_edge_webview2()
    monkeypatch.setitem(sys.modules, "webview.platforms.winforms", types.SimpleNamespace(renderer="edgechromium"))
    desktop._require_edge_webview2()


def test_require_edge_webview2_is_a_no_op_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "webview.platforms.winforms", None)  # would raise ImportError if imported
    desktop._require_edge_webview2()


def test_main_reads_keyboard_layout_on_main_thread_before_the_server(monkeypatch, isolated_main):
    # macOS 26 kills the app when pynput reads the keyboard layout off the main thread (keys.py)
    order = []
    monkeypatch.setattr(desktop.keys, "prepare_main_thread",
                        lambda: order.append(("layout", threading.current_thread())))
    server = _FakeServer()

    def make_server(app, port):
        order.append(("server", None))
        return server

    monkeypatch.setattr(desktop, "_make_server", make_server)
    monkeypatch.setattr(desktop, "wait_for_server", lambda url, timeout: True)
    monkeypatch.setitem(sys.modules, "webview", _fake_webview(lambda **kw: None))
    with pytest.raises(_Exited):
        desktop.main([])
    assert order == [("layout", threading.main_thread()), ("server", None)]


def test_main_starts_even_if_keyboard_layout_read_fails(monkeypatch, isolated_main):
    def boom():
        raise OSError("no keyboard layout")

    monkeypatch.setattr(desktop.keys, "prepare_main_thread", boom)
    monkeypatch.setattr(desktop, "_make_server", lambda app, port: _FakeServer())
    monkeypatch.setattr(desktop, "wait_for_server", lambda url, timeout: True)
    monkeypatch.setitem(sys.modules, "webview", _fake_webview(lambda **kw: None))
    with pytest.raises(_Exited) as ei:
        desktop.main([])
    assert ei.value.code == 0 and isolated_main.alerts == []
