import faulthandler
import logging
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

from nex import desktop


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
