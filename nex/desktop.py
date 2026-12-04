"""NEX desktop app: one native window showing the UI, served by uvicorn on a random localhost port.

Run: python -m nex.desktop  (--smoke: start the server, check it, exit; used by builds)

Closing the window ends the process. Nothing at module level imports nex.app or nex.db: NEX_DB
must be set before nex.db is imported.
"""
import argparse
import contextlib
import faulthandler
import html
import http.client
import logging
import os
import secrets
import socket
import sys
import threading
import time
import types
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import IO, Optional

from . import paths, security
from .permissions import ax_trusted

log = logging.getLogger("nex.desktop")

ALREADY_OPEN = "NEX sudah terbuka. Lihat jendela NEX yang ada."
FAILED_TO_START = "NEX gagal memulai. Detailnya ada di file log: {path}"
_DEAD_PROXY = "http://10.255.255.1:8080"
_lock: Optional[IO] = None  # the single-instance lock, held for the life of the process


def install_av_stub() -> None:
    """faster-whisper imports PyAV at import time; the app passes numpy audio, so PyAV isn't bundled."""
    if "av" in sys.modules:
        return
    stub = types.ModuleType("av")

    def __getattr__(name):
        if name.startswith("__"):  # import machinery and introspection probe dunders: stay a plain module
            raise AttributeError(name)
        raise RuntimeError(f"av.{name}: PyAV not bundled; pass numpy audio")

    stub.__getattr__ = __getattr__
    sys.modules["av"] = stub


class _LogHandler(RotatingFileHandler):
    """Rotation closes the open file, so point faulthandler at the new one (else it'd write to a dead fd)."""

    def doRollover(self):
        super().doRollover()
        if self.stream:
            faulthandler.enable(self.stream)


def setup_logging(log_dir: Path) -> None:
    handler = _LogHandler(log_dir / "nex.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    def excepthook(exc_type, exc, tb):
        log.critical("unhandled exception", exc_info=(exc_type, exc, tb))

    def thread_excepthook(args):
        log.critical("unhandled exception in thread %s", getattr(args.thread, "name", "?"),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook
    faulthandler.enable(handler.stream)


def single_instance(path: Path) -> Optional[IO]:
    """Hold an OS lock on path. The open handle is the lock: keep it. None if another process holds it."""
    f = open(path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never route localhost via a proxy


def wait_for_server(url: str, timeout: float) -> bool:
    """True once url answers at all (any HTTP status, e.g. 403 without the cookie, means it's up)."""
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        try:
            _local.open(url, timeout=min(1.0, remaining)).close()
            return True
        except urllib.error.HTTPError:
            return True
        except OSError:  # URLError, refused, timed out
            time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))


def _fail(msg: str) -> None:
    log.error("smoke: %s", msg)
    raise SystemExit(f"smoke: FAIL: {msg}")


def _request(port, method, path, headers=None, timeout=5.0):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)  # direct: no proxy, no redirects
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.getheader("set-cookie") or "", resp.read()
    finally:
        conn.close()


def smoke(port: int) -> int:
    """Check a freshly started server: token cookie, Host guard, and offline model loading."""
    if not wait_for_server(f"http://127.0.0.1:{port}/api/status", 20):
        _fail("server did not start within 20 s")

    status, set_cookie, _ = _request(port, "GET", f"/?t={security.TOKEN}")
    prefix = f"{security.COOKIE}="
    if status != 302 or not set_cookie.startswith(prefix):
        _fail(f"GET /?t=<token> gave {status} with no {security.COOKIE} cookie")
    cookie = {"Cookie": set_cookie.split(";", 1)[0]}
    status, _, _ = _request(port, "GET", "/api/status", cookie)
    if status != 200:
        _fail(f"GET /api/status with the cookie gave {status}")
    print("smoke: token cookie ok")

    status, _, _ = _request(port, "GET", "/api/status", {**cookie, "Host": "evil.example"})
    if status != 403:
        _fail(f"foreign Host gave {status}, expected 403")
    print("smoke: foreign Host rejected")

    os.environ["HTTPS_PROXY"] = os.environ["HTTP_PROXY"] = _DEAD_PROXY  # simulate no network for the Hub
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    start = time.monotonic()
    try:
        status, _, body = _request(port, "POST", "/api/model/load", cookie, timeout=10)
    except OSError as e:
        _fail(f"POST /api/model/load: {e!r}")
    took = time.monotonic() - start
    if status != 200 or took > 10:
        _fail(f"POST /api/model/load gave {status} in {took:.1f} s: {body[:300]!r}")
    print(f"smoke: model loaded offline in {took:.1f} s")
    print("smoke: ok")
    return 0


def _message_window(text: str) -> None:
    import webview
    webview.create_window("NEX", html=(
        '<body style="font-family:system-ui,sans-serif;margin:24px;font-size:15px">'
        f"<p>{html.escape(text)}</p></body>"), width=360, height=160)
    webview.start()


def _make_server(app, port):
    import uvicorn

    class Server(uvicorn.Server):
        @contextlib.contextmanager
        def capture_signals(self):  # newer uvicorn's install_signal_handlers; the GUI owns signals
            yield

    return Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_config=None))


def _stop_activity(app_module) -> None:
    """Window closed: stop the mic check and any session (the same calls as app.lifespan's shutdown)."""
    app_module._stop_mic_check()
    if app_module.app.state.engine:
        app_module.app.state.engine.stop()


def _prompt_accessibility_once() -> None:
    marker = paths.app_data_dir() / ".ax_prompted"
    if marker.exists():
        return
    try:
        ax_trusted(prompt=True)
    except Exception:
        log.exception("accessibility prompt failed")
    marker.touch()


def main(argv: Optional[list] = None) -> None:
    global _lock
    parser = argparse.ArgumentParser(prog="NEX")
    parser.add_argument("--smoke", action="store_true", help="start, self-check, exit (for builds)")
    args = parser.parse_args(argv)

    if paths.is_frozen():
        install_av_stub()
    setup_logging(paths.log_dir())
    log.info("starting NEX (frozen=%s, smoke=%s)", paths.is_frozen(), args.smoke)

    _lock = single_instance(paths.app_data_dir() / "nex.lock")
    if _lock is None:
        log.info("another NEX is running")
        if args.smoke:
            sys.exit("smoke: FAIL: another NEX is running")
        _message_window(ALREADY_OPEN)
        return

    os.environ["NEX_DB"] = str(paths.app_data_dir() / "nex.db")
    from nex import app as app_module  # only now: nex.db reads NEX_DB at import time

    security.TOKEN = secrets.token_urlsafe(32)
    port = free_port()
    server = _make_server(app_module.app, port)
    thread = threading.Thread(target=server.run, name="uvicorn", daemon=True)
    thread.start()

    if args.smoke:
        sys.exit(smoke(port))

    import webview
    started = wait_for_server(f"http://127.0.0.1:{port}/api/status", 20)
    if not started:
        log.error("server did not start")
        _message_window(FAILED_TO_START.format(path=paths.log_dir() / "nex.log"))
    else:
        if paths.is_frozen() and sys.platform == "darwin":
            _prompt_accessibility_once()
        window = webview.create_window("NEX", f"http://127.0.0.1:{port}/?t={security.TOKEN}",
                                       width=1280, height=820, min_size=(900, 600))
        window.events.closed += lambda: _stop_activity(app_module)
        webview.start(gui="edgechromium" if os.name == "nt" else None, debug=False, private_mode=True)

    log.info("window closed, shutting down")
    server.should_exit = True  # lifespan shutdown stops the session and mic check again (both idempotent)
    thread.join(3)
    logging.shutdown()
    os._exit(0 if started else 1)


if __name__ == "__main__":
    main()
