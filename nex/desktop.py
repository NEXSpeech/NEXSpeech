"""NEX desktop app: one native window showing the UI, served by uvicorn on a random localhost port.

Run: python -m nex.desktop  (--smoke: start the server, check it, exit; used by builds)

Closing the window ends the process. Nothing at module level imports nex.app or nex.db: NEX_DB
must be set before nex.db is imported. A start-up failure is logged and shown in a native message box (pywebview may
be what failed). --smoke uses a fresh temporary app data folder, never the real one.
"""
import argparse
import contextlib
import faulthandler
import html
import http.client
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import IO, Optional

from . import keys, paths, security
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


def _check_window_backend() -> None:
    """Import pywebview's native backend for this OS (proves it's bundled) without opening a window."""
    import importlib

    if sys.platform == "darwin":
        names = ["webview", "webview.platforms.cocoa"]
    elif sys.platform == "win32":  # edgechromium loads the WebView2 interop DLLs: no display needed
        names = ["webview", "clr", "webview.platforms.winforms", "webview.platforms.edgechromium"]
    else:
        names = ["webview"]
    for name in names:
        try:
            importlib.import_module(name)
        except Exception as e:
            _fail(f"import {name}: {e!r}")
    print(f"smoke: window backend imports ok ({', '.join(names[1:]) or 'none for this OS'})")
    if sys.platform == "win32":  # informational: the build machine may lack the WebView2 runtime
        print(f"smoke: pywebview renderer here: {sys.modules['webview.platforms.winforms'].renderer}")


def smoke(port: int) -> int:
    """Check a freshly started server: token cookie, the UI page, Host guard, the window backend, and offline model
    loading."""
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

    status, _, body = _request(port, "GET", "/", cookie)
    if status != 200 or b"axBanner" not in body:
        _fail(f"GET / with the cookie gave {status} without the NEX page (is the frontend bundled?)")
    print("smoke: UI page ok")

    status, _, _ = _request(port, "GET", "/api/status", {**cookie, "Host": "evil.example"})
    if status != 403:
        _fail(f"foreign Host gave {status}, expected 403")
    print("smoke: foreign Host rejected")

    _check_window_backend()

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
    webview.start(gui="edgechromium" if sys.platform == "win32" else None)


def _native_alert(text: str) -> None:
    """Show text in the OS's own message box, without pywebview (it may be what failed). Never raises."""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, "NEX", 0x10 | 0x10000)  # MB_ICONERROR | MB_SETFOREGROUND
        elif sys.platform == "darwin":
            # the text goes in as an argument (argv), never into the script source: nothing in it is interpreted
            subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e", "activate",
                            "-e", 'display alert "NEX" message (item 1 of argv) as critical',
                            "-e", "end run", text], check=False)
        else:
            print(text, file=sys.stderr)
    except Exception:
        log.exception("could not show the message: %s", text)


def _show_message(text: str) -> None:
    """pywebview's small message window if it works, else the native message box."""
    try:
        _message_window(text)
    except Exception:
        log.exception("message window failed")
        _native_alert(text)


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


def _hard_exit(code: int) -> None:
    """os._exit: skip interpreter finalisation, which can hang on leftover GUI/.NET threads (Windows)."""
    for stream in (sys.stdout, sys.stderr):  # os._exit doesn't flush; None in a windowed (no console) build
        if stream is not None:
            with contextlib.suppress(Exception):
                stream.flush()
    os._exit(code)


def _smoke_data_dir() -> Path:
    """A fresh, empty app data folder for --smoke: the builder's real NEX (its lock, DB, logs) is never touched."""
    d = Path(tempfile.mkdtemp(prefix="nex-smoke-"))
    paths.use_app_data_dir(d)
    return d


def _run_smoke(port: int) -> int:
    try:
        return smoke(port)
    except SystemExit as e:  # _fail: print the reason ourselves, since the exit is os._exit
        print(e.code, file=sys.stderr)
        return 1


def _require_edge_webview2() -> None:
    """On Windows, pywebview quietly falls back to the old IE engine (MSHTML) when the WebView2 runtime is missing,
    and NEX's page doesn't work there: make that a start-up failure, so the native error shows instead."""
    if sys.platform != "win32":
        return
    import importlib

    renderer = getattr(importlib.import_module("webview.platforms.winforms"), "renderer", None)
    if renderer != "edgechromium":
        raise RuntimeError(f"WebView2 runtime not found (pywebview would use {renderer!r})")


def _run_window(app_module, port: int, log_file: Path) -> int:
    import webview
    _require_edge_webview2()
    if not wait_for_server(f"http://127.0.0.1:{port}/api/status", 20):
        log.error("server did not start")
        _show_message(FAILED_TO_START.format(path=log_file))
        return 1
    if paths.is_frozen() and sys.platform == "darwin":
        _prompt_accessibility_once()
    window = webview.create_window("NEX", f"http://127.0.0.1:{port}/?t={security.TOKEN}",
                                   width=1280, height=820, min_size=(900, 600))
    window.events.closed += lambda: _stop_activity(app_module)
    webview.start(gui="edgechromium" if sys.platform == "win32" else None, debug=False, private_mode=True)
    log.info("window closed")
    return 0


def main(argv: Optional[list] = None) -> None:
    global _lock
    parser = argparse.ArgumentParser(prog="NEX")
    parser.add_argument("--smoke", action="store_true", help="start, self-check, exit (for builds)")
    args = parser.parse_args(argv)

    if paths.is_frozen():
        install_av_stub()
    smoke_dir = _smoke_data_dir() if args.smoke else None  # before anything below touches app data
    setup_logging(paths.log_dir())
    log_file = paths.log_dir() / "nex.log"
    log.info("starting NEX (frozen=%s, smoke=%s)", paths.is_frozen(), args.smoke)

    _lock = single_instance(paths.app_data_dir() / "nex.lock")
    if _lock is None:
        log.info("another NEX is running")
        if args.smoke:  # can't happen with a fresh smoke folder
            sys.exit("smoke: FAIL: the smoke folder is locked")
        _show_message(ALREADY_OPEN)
        return

    try:  # macOS 26: pynput must read the keyboard layout here, on the main thread (see keys.py)
        keys.prepare_main_thread()
    except Exception:  # NEX still runs; the first key press or listener start may then fail on its own
        log.exception("could not read the keyboard layout")

    server = thread = None
    code = 1
    try:
        os.environ["NEX_DB"] = str(paths.app_data_dir() / "nex.db")
        from nex import app as app_module  # only now: nex.db reads NEX_DB at import time

        security.TOKEN = secrets.token_urlsafe(32)
        port = free_port()
        server = _make_server(app_module.app, port)
        thread = threading.Thread(target=server.run, name="uvicorn", daemon=True)
        thread.start()
        code = _run_smoke(port) if args.smoke else _run_window(app_module, port, log_file)
    except Exception as e:  # e.g. nex.db locked/corrupt/unwritable, pywebview missing, WebView2 missing
        log.exception("NEX failed to start")
        code = 1
        if args.smoke:
            print(f"smoke: FAIL: {e!r}", file=sys.stderr)
        else:
            _native_alert(FAILED_TO_START.format(path=log_file))
    finally:
        log.info("shutting down (exit code %s)", code)
        if server is not None:
            server.should_exit = True  # lifespan shutdown stops the session and mic check again (both idempotent)
            thread.join(3)
        logging.shutdown()
        if smoke_dir is not None:
            _lock.close()
            if code == 0:
                shutil.rmtree(smoke_dir, ignore_errors=True)  # best effort (Windows may hold nex.db open)
            else:
                print(f"smoke: logs kept in {smoke_dir}", file=sys.stderr)
        _hard_exit(code)


if __name__ == "__main__":
    main()
