# NEX Desktop App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship NEX as a normal Mac app (`.dmg`) and Windows app (installer) that opens one native window, works offline,
and can't be driven by other websites.

**Architecture:** Phase 1 fixes the existing code, testable with `python -m nex`: offline-first model loading, a
Host/Origin/token guard, a Mac Accessibility check, and path helpers. Phase 2 adds `nex/desktop.py`, which runs uvicorn
in a background thread and a pywebview window on the main thread. PyInstaller (onedir) packs it. Mac builds are made
locally and signed with a stable self-signed certificate; Windows builds run on GitHub Actions and are wrapped by Inno
Setup.

**Tech Stack:** Python 3.10, FastAPI/uvicorn, faster-whisper 1.2.1, pywebview (WKWebView / WebView2), PyInstaller, Inno
Setup 6, GitHub Actions, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-desktop-app-design.md` (revision 2). Read it before starting any task.

## Global Constraints

- Work on branch `desktop-app` (create it from `main` before Task 1). Never commit to `main`.
- The server only ever binds `127.0.0.1`.
- `python -m nex` and `pytest` keep working, and all existing tests (currently 96) pass after every task.
- Tests never press real keys (`NEX_DRY_RUN=1`, already set in `tests/conftest.py`), never open a window, never call the
  Accessibility prompt, and never touch the network.
- Never set `HF_HUB_OFFLINE` or `HF_HOME` globally.
- App data: Mac `~/Library/Application Support/NEX/`, Windows `%APPDATA%\NEX\`. Logs in `<appdata>/logs/nex.log`
  (1 MB × 3). Lock file `<appdata>/nex.lock`. DB `<appdata>/nex.db`.
- Bundle id `com.nexspeech.nex`. Signing identity name `NEX Self-Signed`. Version source `nex/__init__.py`
  `__version__ = "0.3.0"`.
- No `codesign_identity` in the PyInstaller spec, no `--options runtime`, no UPX, onedir only.
- Size limit: the build fails if `dist/NEX*` is above **170 MB**.
- User-facing text in the UI and in API errors shown by the UI is **Indonesian**, matching the existing UI.
- `.github/workflows/` must not use any repo secrets.

## Review Focus

1. **The user picks `base`/`small`/`medium` with no internet.** NEX must answer quickly with an Indonesian error saying
   the model needs internet once, not hang or crash. Test in Task 2:
   `test_get_transcriber_offline_miss_returns_503`.
2. **The user double-clicks NEX twice quickly.** The second copy must exit with a message, and the first keeps working.
   Test in Task 5: `test_single_instance_second_lock_fails`.
3. **The server fails to start** (import error, port taken). The window must show an error page with the log path, not
   vanish. Test in Task 5: `test_wait_for_server_false_when_nothing_listens`.
4. **Another page on the same machine but a different port** (e.g. a dev server at `127.0.0.1:3000`) calls NEX at
   `127.0.0.1:8000`. It must be rejected even though the hostname is allowed. Test in Task 3:
   `test_origin_with_other_port_rejected`.
5. **Someone opens the desktop app's URL in a normal browser** without the token. They get 403, and a reload inside the
   NEX window (cookie present) keeps working. Tests in Task 3: `test_token_mode_without_cookie_forbidden` and
   `test_token_mode_cookie_allows_reload`.

---

## Phase 1: fixes in the existing code

### Task 1: Paths, version and requirements groundwork

**Files:**
- Create: `nex/paths.py`, `requirements-dev.txt`, `tests/test_paths.py`
- Modify: `nex/__init__.py`, `nex/app.py:33` (FastAPI version) and `nex/app.py:410-412` (frontend mount),
  `requirements.txt`, `README.md` (dev install line), `.gitignore`

**Interfaces:**
- Produces (`nex/paths.py`, all return `pathlib.Path` unless noted; directories they return are created if missing, except
  `resource_dir`/`frontend_dir`):
  - `is_frozen() -> bool`: `getattr(sys, "frozen", False)`
  - `resource_dir() -> Path`: `Path(sys._MEIPASS)` when frozen, else the repo root (`Path(__file__).parent.parent`)
  - `frontend_dir() -> Path`: `resource_dir() / "frontend"`
  - `app_data_dir() -> Path`: darwin → `~/Library/Application Support/NEX`; win32 → `Path(os.environ["APPDATA"]) / "NEX"`;
    other → `~/.local/share/NEX`
  - `models_dir() -> Optional[Path]`: frozen → `app_data_dir() / "models"`; dev → `None` (Hugging Face's default cache)
  - `bundled_model_dir(size: str) -> Optional[Path]`: frozen only; `resource_dir() / "models" / size` if it contains
    `model.bin`, `config.json`, `vocabulary.txt` and `tokenizer.json`, else `None`
  - `log_dir() -> Path`: `app_data_dir() / "logs"`
  - `nex.__version__: str`

- [ ] **Step 1: Write failing tests in `tests/test_paths.py`**

```python
def test_app_data_dir_mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin"); monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.app_data_dir() == tmp_path / "Library/Application Support/NEX"
    assert paths.app_data_dir().is_dir()

def test_app_data_dir_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32"); monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.app_data_dir() == tmp_path / "NEX"

def test_dev_paths(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert paths.frontend_dir() == Path(nex.__file__).parent.parent / "frontend"
    assert paths.models_dir() is None and paths.bundled_model_dir("tiny") is None

def test_frozen_bundled_model_needs_tokenizer(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False); monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    d = tmp_path / "models/tiny"; d.mkdir(parents=True)
    for f in ("model.bin", "config.json", "vocabulary.txt"): (d / f).write_text("x")
    assert paths.bundled_model_dir("tiny") is None
    (d / "tokenizer.json").write_text("x")
    assert paths.bundled_model_dir("tiny") == d
    assert paths.frontend_dir() == tmp_path / "frontend"
```

- [ ] **Step 2: Run `pytest tests/test_paths.py -v`.** Expected: FAIL, `ModuleNotFoundError: nex.paths`.
- [ ] **Step 3: Implement `nex/paths.py`** per Interfaces. Add `__version__ = "0.3.0"` to `nex/__init__.py`. In
  `nex/app.py`, use `version=__version__` and mount `paths.frontend_dir()` instead of the `os.path.join(...)` path.
- [ ] **Step 4: Split requirements.** `requirements.txt` = `faster-whisper>=1.0`, `numpy`, `sounddevice`, `pynput`,
  `fastapi`, `uvicorn[standard]`, `pywebview>=5`. `requirements-dev.txt` = `-r requirements.txt`, `jiwer>=3.0`,
  `pytest`, `httpx`. In the README's Step 2 (both Windows and Mac), change `pip install -r requirements.txt` to
  `pip install -r requirements-dev.txt`. Add `build/`, `dist/` and `packaging/models/` to `.gitignore`.
- [ ] **Step 5: Run `pip install -r requirements-dev.txt && pytest -q`.** Expected: all tests pass (96 + 4 new).
- [ ] **Step 6: Commit** `feat: add paths helpers, version and runtime/dev requirements split`.

### Task 2: Offline-first model loading

**Files:**
- Create: `nex/models.py`, `tests/test_models.py`
- Modify: `nex/asr.py:27` (`WhisperModel(...)` call), `nex/app.py` `_get_transcriber` (lines ~128-146)

**Interfaces:**
- Consumes: `paths.bundled_model_dir`, `paths.models_dir` (Task 1)
- Produces (`nex/models.py`):
  - `class ModelUnavailable(RuntimeError)`
  - `resolve_model(size: str, download=None) -> str`: returns a local folder path. `download` defaults to
    `faster_whisper.utils.download_model` (imported lazily) and is injectable for tests.
    1. `paths.bundled_model_dir(size)` → return it.
    2. `download(size, local_files_only=True, cache_dir=paths.models_dir())` → return it. Any exception means a cache miss.
    3. `download(size, local_files_only=False, cache_dir=paths.models_dir())` → return it. Any exception →
       `raise ModelUnavailable(f"Model {size} perlu diunduh sekali dan butuh internet. Sambungkan ke internet lalu coba lagi.")`.
  - `Transcriber.__init__` loads `WhisperModel(resolve_model(model_size), ...)`. `self.model_size` still stores the size
    name.
  - `_get_transcriber` turns `ModelUnavailable` into `HTTPException(503, str(e))`.

- [ ] **Step 1: Write failing tests in `tests/test_models.py`**

```python
def test_bundled_model_wins(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "bundled_model_dir", lambda s: tmp_path)
    assert models.resolve_model("tiny", download=boom) == str(tmp_path)   # boom: a fake that fails if called

def test_cache_hit_never_goes_online(monkeypatch):
    calls = []
    def fake(size, local_files_only, cache_dir): calls.append(local_files_only); return "/cache/tiny"
    assert models.resolve_model("tiny", download=fake) == "/cache/tiny"
    assert calls == [True]

def test_cache_miss_downloads(monkeypatch):
    calls = []
    def fake(size, local_files_only, cache_dir):
        calls.append(local_files_only)
        if local_files_only: raise FileNotFoundError
        return "/dl/base"
    assert models.resolve_model("base", download=fake) == "/dl/base"
    assert calls == [True, False]

def test_offline_miss_raises_clear_error():
    def fake(size, local_files_only, cache_dir): raise OSError("network down")
    with pytest.raises(models.ModelUnavailable, match="Model small perlu diunduh sekali"):
        models.resolve_model("small", download=fake)
```

  In `tests/test_api.py`, add `test_get_transcriber_offline_miss_returns_503`: set `app.state.transcriber_factory` to a
  factory raising `ModelUnavailable("Model base perlu diunduh sekali ...")`, then `POST /api/model/load`. Assert `503` and
  that `detail` starts with `"Model base perlu diunduh sekali"`.
- [ ] **Step 2: Run `pytest tests/test_models.py tests/test_api.py -v`.** Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `nex/models.py`, the `asr.py` change and the `_get_transcriber` change per Interfaces. Make
  sure `app.state.loading` is still reset on error (the existing `finally` does this).
- [ ] **Step 4: Run `pytest -q`.** Expected: all pass.
- [ ] **Step 5: Manual offline check.** Run the timing script below twice, normally and with
  `HTTPS_PROXY=http://10.255.255.1:8080 HTTP_PROXY=http://10.255.255.1:8080`. Expected: `load` < 2 s both times (it was
  75 s before this task).
  `python -c "import time;from nex.asr import Transcriber;t=time.time();Transcriber('tiny');print('load',round(time.time()-t,1))"`
- [ ] **Step 6: Commit** `fix: load Whisper models offline-first instead of waiting on the Hub`.

### Task 3: Host/Origin guard and desktop token

**Files:**
- Create: `nex/security.py`, `tests/test_security.py`
- Modify: `nex/app.py` (add the middleware right after `app = FastAPI(...)`)

**Interfaces:**
- Produces (`nex/security.py`):
  - `ALLOWED_HOSTS = {"127.0.0.1", "localhost", "testserver"}` (hostnames, port ignored)
  - `COOKIE = "nex"`
  - `TOKEN: Optional[str] = None`. Module global; `None` means dev mode (no token). `desktop.py` sets it before serving.
  - `class LocalGuard` (pure ASGI; `__init__(self, app)`, `async __call__(scope, receive, send)`), for `http` and
    `websocket` scopes. Other scopes (lifespan) pass through. Rules, in order:
    1. Host header's hostname not in `ALLOWED_HOSTS` → reject.
    2. `Origin` present and not equal to `"http://" + <Host header>` (exact, port included) → reject.
    3. If `TOKEN` is set:
       - an HTTP request with query `t == TOKEN` → `302` to `/` with
         `Set-Cookie: nex=<TOKEN>; HttpOnly; SameSite=Strict; Path=/`;
       - otherwise the `nex` cookie must match `TOKEN` (compare with `secrets.compare_digest`), else reject.
    - Reject = HTTP `403` plain text `forbidden`; WebSocket `{"type": "websocket.close", "code": 1008}`.
  - `nex/app.py`: `app.add_middleware(LocalGuard)`.

- [ ] **Step 1: Write failing tests in `tests/test_security.py`** using `TestClient(app)`. Each test resets
  `security.TOKEN` with `monkeypatch.setattr(security, "TOKEN", ...)`.

```python
def test_foreign_host_forbidden():        assert c.get("/api/status", headers={"host": "attacker.example:8000"}).status_code == 403
def test_own_hosts_allowed():             # "127.0.0.1:8000", "localhost:8000", default testserver → 200
def test_foreign_origin_ws_closed():      # websocket_connect("/ws", headers={"origin": "http://attacker.example"}) raises WebSocketDisconnect, code 1008
def test_origin_with_other_port_rejected():
    r = c.get("/api/status", headers={"host": "127.0.0.1:8000", "origin": "http://127.0.0.1:3000"}); assert r.status_code == 403
def test_matching_origin_allowed():       # host 127.0.0.1:8000 + origin http://127.0.0.1:8000 → 200
def test_token_mode_without_cookie_forbidden():  # TOKEN="s3cret" → GET /api/status → 403
def test_token_mode_cookie_allows_reload():
    # TOKEN="s3cret"; r = c.get("/?t=s3cret", follow_redirects=False) → 302, location "/", set-cookie contains "nex=s3cret", "HttpOnly", "SameSite=Strict"
    # then c.get("/") → 200 and c.get("/api/status") → 200 (cookie kept by the client); the websocket connects
def test_wrong_token_forbidden():         # TOKEN="s3cret"; GET /?t=nope → 403
```

- [ ] **Step 2: Run `pytest tests/test_security.py -v`.** Expected: FAIL (`nex.security` missing).
- [ ] **Step 3: Implement** `nex/security.py` and register it in `nex/app.py`.
- [ ] **Step 4: Run `pytest -q`.** Expected: all pass, including every existing API and WebSocket test (they use
  `testserver` and no Origin).
- [ ] **Step 5: Manual check.** Run `python -m nex`, open `http://127.0.0.1:8000` in a browser, and confirm the UI works,
  including a mic check and the live WebSocket. Then
  `curl -s -o /dev/null -w "%{http_code}" -H "Host: attacker.example" http://127.0.0.1:8000/api/status` prints `403`.
- [ ] **Step 6: Commit** `fix: reject foreign Host/Origin and add desktop token guard`.

### Task 4: Mac Accessibility check and banner

**Files:**
- Create: `nex/permissions.py`, `tests/test_permissions.py`
- Modify: `nex/app.py` (`status()` and a new endpoint), `frontend/index.html` (banner markup next to the header chips
  around line 1373, its CSS next to `.chip.dry-run`, and JS in the initial-state block around line 2521)

**Interfaces:**
- Produces (`nex/permissions.py`):
  - `ax_trusted(prompt: bool = False) -> bool`: `True` when `sys.platform != "darwin"`; else
    `bool(HIServices.AXIsProcessTrustedWithOptions({HIServices.kAXTrustedCheckOptionPrompt: prompt}))`, imported lazily
  - `accessibility_status() -> Optional[bool]`: `None` off Mac, else `ax_trusted(False)`
  - `open_accessibility_settings() -> None`: on Mac,
    `subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])`; no-op
    elsewhere
- `/api/status` gains `"accessibility": permissions.accessibility_status()`.
- `POST /api/permissions/accessibility/open` → `204`, calls `open_accessibility_settings()`.

- [ ] **Step 1: Write failing tests.**
  - `tests/test_permissions.py`:
    - `test_not_mac_is_none_and_trusted`: with `sys.platform = "win32"`, `accessibility_status() is None` and
      `ax_trusted()` is `True`.
    - `test_mac_uses_hiservices_without_prompt`: monkeypatch `sys.platform="darwin"` and a fake `HIServices` module in
      `sys.modules` that records its options. Assert `accessibility_status() is False` when the fake returns 0, and that
      the recorded prompt option is `False`.
  - `tests/test_api.py`:
    - `test_status_reports_accessibility`: monkeypatch `nex.permissions.accessibility_status` to return `False`; assert
      `status["accessibility"] is False`.
    - `test_open_accessibility_settings_endpoint`: monkeypatch the opener and assert `204` and that it was called once.
- [ ] **Step 2: Run the new tests.** Expected: FAIL.
- [ ] **Step 3: Implement** `nex/permissions.py` and the two `app.py` changes.
- [ ] **Step 4: Add the banner to `frontend/index.html`.**
  - A hidden element `id="axBanner"`, styled like the existing cards and chips, with:
    - text: **"NEX belum bisa menekan tombol slide. Izinkan NEX di Pengaturan Sistem › Privasi & Keamanan ›
      Aksesibilitas."**
    - a button `id="axOpen"` labelled **"Buka Pengaturan"**, which `POST`s `/api/permissions/accessibility/open` and sets
      a flag `axAsked = true`.
  - `checkAccessibility()` fetches `/api/status` and shows the banner when `accessibility === false`, otherwise hides it.
    If `axAsked` is set and access is still false, it swaps the text to **"Sudah diizinkan? Tutup NEX lalu buka lagi
    agar izinnya terbaca."**
  - Call it from the initial-state block and on `window.addEventListener("focus", checkAccessibility)`.
- [ ] **Step 5: Run `pytest -q`.** Expected: all pass.
- [ ] **Step 6: Manual check on Mac.** Remove Terminal from Accessibility, run `python -m nex`, and open the page. The
  banner shows, and the button opens the Accessibility pane. Re-add Terminal, quit and rerun: the banner is gone.
- [ ] **Step 7: Commit** `feat: detect missing macOS Accessibility permission and show a banner`.

## Phase 2: the desktop app

### Task 5: Desktop entry point (`nex/desktop.py`)

**Files:**
- Create: `nex/desktop.py`, `tests/test_desktop.py`

**Interfaces:**
- Consumes: `paths.*` (Task 1), `security.TOKEN`/`LocalGuard` (Task 3), `permissions.ax_trusted` (Task 4)
- Produces (`nex/desktop.py`):
  - `install_av_stub() -> None`: if `"av"` isn't already in `sys.modules`, insert a `types.ModuleType("av")` whose
    module-level `__getattr__` raises `RuntimeError("av.<name>: PyAV not bundled; pass numpy audio")`
  - `setup_logging(log_dir: Path) -> None`: root logger → `RotatingFileHandler(log_dir/"nex.log", maxBytes=1_000_000,
    backupCount=3)`; `sys.excepthook` and `threading.excepthook` log the exception; `faulthandler.enable(<same open file>)`
  - `single_instance(path: Path) -> Optional[IO]`: OS lock (`fcntl.flock(LOCK_EX|LOCK_NB)` / `msvcrt.locking(LK_NBLCK, 1)`).
    Returns the open handle (the caller keeps it for the process lifetime), or `None` if it's already held
  - `free_port() -> int`: bind `("127.0.0.1", 0)`, read the port, close
  - `wait_for_server(url: str, timeout: float) -> bool`: poll `url` with `urllib` every 0.1 s; `False` on timeout
  - `smoke(port: int) -> int`: used by builds; returns 0 or exits non-zero with a message. Steps:
    1. `GET /?t=<TOKEN>`, keep the cookie, then `GET /api/status` → 200.
    2. A foreign Host → 403.
    3. With `HTTPS_PROXY`/`HTTP_PROXY` set to `http://10.255.255.1:8080` (and `NO_PROXY=127.0.0.1,localhost`), call
       `POST /api/model/load` and require 200 within 10 s.
  - `main(argv: Optional[list[str]] = None) -> None`, flags `--smoke`. Order:
    1. `install_av_stub()` if frozen.
    2. `setup_logging(paths.log_dir())`.
    3. Take the lock. If it's held: show a 360×160 pywebview window with the HTML "NEX sudah terbuka. Lihat jendela NEX
       yang ada." and exit.
    4. Set `os.environ["NEX_DB"] = str(paths.app_data_dir() / "nex.db")`. **Only then** `from nex.app import app`
       (`nex/db.py` reads `NEX_DB` at import time).
    5. `security.TOKEN = secrets.token_urlsafe(32)`.
    6. Start `uvicorn.Server` (subclass with `install_signal_handlers` as a no-op; `host="127.0.0.1"`, `port=free_port()`,
       `access_log=False`, `log_config=None`) in a daemon thread.
    7. `--smoke`: `sys.exit(smoke(port))`.
    8. If `wait_for_server(.../api/status, 20)` is False (a 403 still counts as "up"): open a window with the HTML "NEX
       gagal memulai. Detailnya ada di file log: <path>".
    9. Otherwise, on Mac on first launch (no `<appdata>/.ax_prompted` file yet), call `ax_trusted(prompt=True)` and create
       that file.
    10. Create the window: `webview.create_window("NEX", f"http://127.0.0.1:{port}/?t={TOKEN}", width=1280, height=820,
        min_size=(900, 600))`. Its `closed` handler stops any running session and mic check (reuse the same calls as
        `lifespan` shutdown in `nex/app.py`).
    11. `webview.start(gui="edgechromium" if os.name == "nt" else None, debug=False, private_mode=True)`.
    12. Set `server.should_exit = True`, `thread.join(3)`, `os._exit(0)`.
  - `if __name__ == "__main__": main()`.

- [ ] **Step 1: Write failing tests in `tests/test_desktop.py`** (no window, no uvicorn):

```python
def test_av_stub_raises_on_use():   # run in a subprocess: install_av_stub(); import av; av.open → RuntimeError "PyAV not bundled"
def test_av_stub_keeps_real_av(monkeypatch):  # with a sentinel module in sys.modules["av"], install_av_stub() leaves it untouched
def test_single_instance_second_lock_fails(tmp_path):
    first = desktop.single_instance(tmp_path / "nex.lock"); assert first is not None
    assert desktop.single_instance(tmp_path / "nex.lock") is None
    first.close(); assert desktop.single_instance(tmp_path / "nex.lock") is not None
def test_free_port_is_bindable():   # the returned port can be bound on 127.0.0.1
def test_wait_for_server_false_when_nothing_listens():  # wait_for_server(f"http://127.0.0.1:{free_port()}/", 0.5) is False and returns in < 2 s
def test_setup_logging_writes_file(tmp_path):  # after setup_logging(tmp_path), logging.getLogger("nex").error("x") → "x" in (tmp_path/"nex.log").read_text()
```

- [ ] **Step 2: Run `pytest tests/test_desktop.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement `nex/desktop.py`** per Interfaces.
- [ ] **Step 4: Run `pytest -q`.** Expected: all pass.
- [ ] **Step 5: Manual check (Mac, dev).** Run `python -m nex.desktop`:
  - A "NEX" window opens with the full UI; no browser tab; the terminal shows no uvicorn output.
  - A mic check works, and a session with `NEX_DRY_RUN=1` shows live transcripts.
  - A second `python -m nex.desktop` shows "NEX sudah terbuka".
  - Closing the window ends the process (`pgrep -f nex.desktop` is empty).
  - `~/Library/Application Support/NEX/nex.db` and `logs/nex.log` exist.
- [ ] **Step 6: Run `python -m nex.desktop --smoke`.** Expected: exit 0.
- [ ] **Step 7: Commit** `feat: add desktop entry point with native window`.

### Task 6: Mac build (PyInstaller, signing, dmg)

**Files:**
- Create: `packaging/nex.spec`, `packaging/fetch_model.py`, `packaging/build_mac.sh`, `packaging/README.md`

**Interfaces:**
- Consumes: `nex.desktop.main` (entry), `nex.__version__`, `paths.bundled_model_dir` layout (`<bundle>/models/tiny/`)
- Produces:
  - `packaging/fetch_model.py`: downloads `Systran/faster-whisper-tiny` into `packaging/models/tiny/` (via
    `download_model("tiny", output_dir=...)`), then asserts the four files exist.
  - `packaging/nex.spec`, shared by both platforms:
    - Entry: a script that calls `nex.desktop.main()`.
    - `datas`: `frontend/` → `frontend`, and `packaging/models/tiny` → `models/tiny`.
    - `collect_dynamic_libs("ctranslate2")`, `collect_data_files("faster_whisper")` (for its assets), and sounddevice's
      `_sounddevice_data`.
    - `excludes=["onnxruntime", "sympy", "mpmath", "av", "pytest", "PyObjCTest", "pip", "setuptools", "pygments", "tkinter", "jiwer", "rapidfuzz"]`.
    - Windows `hiddenimports`: `webview.platforms.edgechromium`, `webview.platforms.winforms`, `clr`, plus
      `collect_all("pythonnet")` and `collect_all("clr_loader")`.
    - `strip=True` on Mac, `upx=False`, onedir (`COLLECT`).
    - Mac `BUNDLE(name="NEX.app", bundle_identifier="com.nexspeech.nex", icon="packaging/NEX.icns", info_plist={...})`
      with:
      - `NSMicrophoneUsageDescription`: "NEX mendengarkan perintah suara Anda untuk mengganti slide. Suara diproses di
        laptop ini dan tidak disimpan."
      - `CFBundleShortVersionString`: `__version__`
      - `LSMinimumSystemVersion`: the oldest macOS version tested (fill in from the manual test)
      - `NSHighResolutionCapable`: `True`
    - Windows: `version=` file with product "NEX" and `__version__`; `icon="packaging/NEX.ico"`.
  - `packaging/build_mac.sh` (`set -euo pipefail`):
    1. Fail with instructions if `security find-certificate -c "NEX Self-Signed"` finds nothing.
    2. Create a clean venv in `build/venv` and `pip install -r requirements.txt pyinstaller`.
    3. Run `pytest -q` (with `requirements-dev.txt` in the dev venv).
    4. Run `fetch_model.py`.
    5. Make `NEX.icns` from `frontend/logo.png` with `sips` + `iconutil`.
    6. Run `pyinstaller packaging/nex.spec --noconfirm`.
    7. `codesign --force --deep -s "NEX Self-Signed" dist/NEX.app`, then `codesign --verify --deep --strict dist/NEX.app`,
       then `codesign -d -r- dist/NEX.app 2>&1 | grep -q "certificate leaf"` or fail.
    8. `dist/NEX.app/Contents/MacOS/NEX --smoke`.
    9. Print `du -sh dist/NEX.app`; fail above 170 MB.
    10. Make the dmg: a staging folder with `NEX.app` and an `Applications` symlink →
        `hdiutil create -volname NEX -srcfolder <staging> -format UDZO dist/NEX-<version>-mac.dmg`.
  - `packaging/README.md`: how to create the `NEX Self-Signed` certificate once (Keychain Access → Certificate Assistant
    → Create a Certificate…, Identity Type "Self-Signed Root", Certificate Type "Code Signing"), how to export it to a
    password-protected `.p12` and keep it outside the repo, and that one person makes all Mac releases.

- [ ] **Step 1: (User) create the `NEX Self-Signed` certificate** per `packaging/README.md`. Ask the user to do this;
  don't do it for them.
- [ ] **Step 2: Write `fetch_model.py`, `nex.spec` and `build_mac.sh`** per Interfaces.
- [ ] **Step 3: Run `bash packaging/build_mac.sh`.** Expected: tests pass, the codesign checks pass, smoke exits 0, the
  size line is ≤ 170 MB, and `dist/NEX-0.3.0-mac.dmg` exists. If smoke fails on a missing module, add it to
  `hiddenimports` and rerun. If an excluded package turns out to be needed, remove it from `excludes` and record why in
  the spec.
- [ ] **Step 4: Manual install check (from Finder, never Terminal).**
  - Open the dmg, drag NEX to Applications, open it, and go through "Open Anyway".
  - The mic prompt shows the Indonesian text, and the Accessibility banner appears.
  - After allowing Accessibility and reopening, a real PowerPoint or Google Slides session moves slides.
  - With Wi-Fi off, NEX still starts and loads `tiny` quickly.
- [ ] **Step 5: Update check.** Bump `__version__` to `0.3.1`, rebuild, and install over the old app. Microphone and
  Accessibility must still be granted without re-adding NEX. Record the result in `packaging/README.md`. If it fails,
  stop and tell the user: the README must not promise that permissions survive updates. Then set `__version__` back to
  `0.3.0`.
- [ ] **Step 6: Commit** `build: add Mac app build with stable self-signed signing and dmg`.

### Task 7: Windows installer and GitHub Actions

**Files:**
- Create: `packaging/nex.iss`, `packaging/build_windows.ps1`, `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `packaging/nex.spec`, `packaging/fetch_model.py` (Task 6), `nex.desktop --smoke` (Task 5)
- Produces:
  - `packaging/build_windows.ps1` (stops on error):
    1. Install PyInstaller from source with `PYINSTALLER_COMPILE_BOOTLOADER=1`
       (`pip install --no-binary pyinstaller pyinstaller`).
    2. `pip install -r requirements.txt`.
    3. Run `fetch_model.py`.
    4. Make `NEX.ico` from `frontend/logo.png` with Pillow, installed only in the build step.
    5. Run `pyinstaller packaging\nex.spec --noconfirm`.
    6. Fail if `Python.Runtime.dll` or `WebView2Loader.dll` / `Microsoft.Web.WebView2.Core.dll` is missing under
       `dist\NEX`.
    7. Run `dist\NEX\NEX.exe --smoke`.
    8. Fail if `dist\NEX` is over 170 MB.
    9. Run `ISCC.exe /DAppVersion=<version> packaging\nex.iss`.
  - `packaging/nex.iss`:
    - `AppName=NEX`, `AppVersion={#AppVersion}`, `PrivilegesRequired=lowest`,
      `DefaultDirName={localappdata}\Programs\NEX`.
    - A Start menu icon, an optional desktop icon (unchecked by default), and an uninstaller.
    - Output `NEX-{#AppVersion}-windows-setup.exe`.
    - `[Code]`: if `HKCU` or `HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}`
      has no `pv` value (or it is `0.0.0.0`), download and run Microsoft's Evergreen Bootstrapper
      (`https://go.microsoft.com/fwlink/p/?LinkId=2124703`) silently.
    - On uninstall, ask "Hapus juga data NEX (naskah, riwayat sesi, pengaturan)?" (default No). Delete
      `{userappdata}\NEX` only on Yes.
  - `.github/workflows/ci.yml`:
    - Job `tests`: `ubuntu-latest`, Python 3.10, `sudo apt-get install -y libportaudio2`,
      `pip install -r requirements-dev.txt` (if `pywebview` fails to install on Linux, install everything except it and
      note it in the workflow), then `pytest -q`. Runs on `push` and `pull_request`.
    - Job `windows`: `windows-latest`, Python 3.10, needs `tests`. Runs only when the ref is a `v*` tag or the event is
      `workflow_dispatch`. Steps:
      - install Inno Setup (`choco install innosetup -y`);
      - cache pip and `packaging/models`;
      - run `pwsh packaging/build_windows.ps1`;
      - upload the installer with `actions/upload-artifact`;
      - on tags, attach it to a GitHub Release with `softprops/action-gh-release`, using only the default `GITHUB_TOKEN`
        with `permissions: contents: write`.

- [ ] **Step 1: Write the three files** per Interfaces.
- [ ] **Step 2: Lint locally:** `python -c "import yaml,sys;yaml.safe_load(open('.github/workflows/ci.yml'))"` and
  `pytest -q`. Expected: both succeed.
- [ ] **Step 3: Commit** `build: add Windows installer and CI workflow`.
- [ ] **Step 4: (Needs the user's OK to push.)** Push branch `desktop-app` and tag `v0.3.0-rc1`. Expected: `tests` is
  green and `windows` uploads `NEX-0.3.0-rc1-windows-setup.exe`. If Actions is disabled on the teammate's repo, tell the
  user and offer to run it from their fork instead.
- [ ] **Step 5: Manual check on a real Windows 10/11 PC** (a teammate's is fine):
  - The installer runs without an admin prompt, and NEX appears in the Start menu.
  - SmartScreen → Run anyway.
  - The NEX window opens (a native window, not a browser tab).
  - A PowerPoint session moves slides.
  - Wi-Fi off still works.
  - Uninstall keeps the data when the answer is No.

### Task 8: README "Download and open NEX"

**Files:**
- Modify: `README.md` (new section above "Test it yourself")

- [ ] **Step 1: Write the section** with the exact steps from the spec's "Docs (README)" part (Mac and Windows), plus
  where the downloads are (GitHub Releases for Windows; the `.dmg` shared by the Mac release builder). Only say that Mac
  permissions survive updates if Task 6 Step 5 passed.
- [ ] **Step 2: Check** that every command and menu path in the section matches what was seen in the manual checks in
  Tasks 6 and 7.
- [ ] **Step 3: Commit** `docs: add download-and-open instructions for the desktop app`.
