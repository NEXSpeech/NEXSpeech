# NEX as a desktop app (Mac + Windows): design

Revision 2 (2026-12-04): updated after the external design review
(`NEX Desktop Packaging: Design Review`). Claims from the review were checked against this codebase. See
"Review outcome".

## Intent

Today, trying NEX takes about 15 minutes of setup: clone the repo, create a venv, pip install, run `python -m nex`, then
open `http://127.0.0.1:8000`. We want people (classmates, lecturers, testers) to **download NEX and open it like any other
app**: double-click the icon, a NEX window appears, and closing it quits NEX. They should never see a terminal, a browser
tab or a localhost address. The download should be as small as possible.

## Goals

- **Mac:** `NEX.app` in a `.dmg`. **Windows:** an installer that adds NEX to the Start menu (and optionally the desktop),
  plus an uninstaller.
- Opening NEX shows a single native window with today's UI. The only addition is a Mac permission banner (below).
- Works offline from the first launch, with the default `tiny` model included, and **never waits on the network** to
  load a model that is already on disk.
- Download target: **≤ 150 MB** per platform including the model (a naive build is ~350 MB or more). Windows may be a
  little bigger because of the .NET interop DLLs.
- Settings, scripts and session history are kept between launches and survive app updates.
- On Mac, Microphone and Accessibility permissions survive app updates.

## Non-goals

- Paid code signing or notarisation (Apple Developer ID $99/yr; Windows certificate). Users click "Open anyway" once.
- Auto-update. New versions are downloaded by hand.
- Linux, Intel Macs, Android/iOS.
- Any change to recognition or commands.
- An int8 re-conversion of the model in v1 (see "Later").

## Anti-goals (it fails even if it "works")

- A terminal window or browser tab appears, or the user has to know about a port.
- A web page or another site can make NEX press keys or read its data.
- Closing the window leaves NEX running in the background, still listening or able to press keys.
- Settings, history or Mac permissions are lost when the app is replaced with a newer version.
- NEX hangs on start when there is no internet.
- The dev workflow (`python -m nex`, `pytest`) breaks or gets slower.

## Constraints (from the code today)

- `frontend/index.html` uses only relative URLs (`fetch("/api/...")`, `ws://${location.host}/ws`) and **no**
  localStorage, sessionStorage or cookies (all state is in SQLite). So it works unchanged from any
  `http://127.0.0.1:<port>`, and a different port on each launch loses nothing.
- Audio is captured by Python (`sounddevice`), not the page. The **app** needs macOS Microphone permission, and
  Accessibility permission for `pynput`'s `Controller` (key posting). NEX uses no pynput `Listener`, so Input Monitoring
  is not needed.
- `nex/db.py`: `DB_PATH` defaults to `<repo>/data/nex.db` and honours `NEX_DB`.
- `nex/app.py:410`: the frontend is found at `<nex>/../frontend`.
- `nex/asr.py:27`: `WhisperModel(model_size, ...)` loads by **name** (`tiny` / `base` / `small` / `medium`; default
  `tiny`). See "Review outcome" item 1 for what that costs offline.
- `nex/app.py` has no Host or Origin checks. See "Review outcome" item 2.
- Unused at runtime (measured in `.venv` on Mac): `onnxruntime` 66 MB + `sympy` 55 MB (only for faster-whisper's VAD,
  imported lazily, never enabled by NEX); `av` 45 MB (imported at the top of `faster_whisper/audio.py`, but only used in
  `decode_audio`, which NEX never calls); `pytest`, `httpx`, `jiwer`/`rapidfuzz`, `pip`, `setuptools`, `pygments`,
  `PyObjCTest`.
- Versions in use: faster-whisper 1.2.1, ctranslate2 4.9.1, huggingface_hub 2.4.0, pynput 1.8.2, pyobjc 12.2.2 (including
  `pyobjc-framework-ApplicationServices`, which provides `HIServices`), Python 3.10.
- **Repo access:** the GitHub repo (`andrewemmanuelyohanson31-ship-it/NEXSpeech`, private) belongs to a teammate. The
  person doing this work can push but cannot change repo settings or add secrets. The design must not depend on repo
  secrets.

## Approaches considered

| | Approach | Size | Effort | Verdict |
|---|---|---|---|---|
| **A** | **pywebview window + NEX server in-process, packed with PyInstaller** | ~80–100 MB + model | Low: Python only, UI reused | **Chosen** |
| B | Tauri (Rust) shell + Python server as a sidecar | about the same | More: Rust toolchain, second build system, process lifecycle | Rejected |
| C | Electron shell + Python sidecar | +~150 MB Chromium | Medium | Rejected: works against size goal |
| D | Rebuild UI in Qt (PySide6) | +~100 MB Qt | High: rewrite ~2,500 lines | Rejected |

The user picked **A**, after rejecting a "launcher script that opens the browser" because it doesn't behave like a normal
app. The external review agreed with A.

## Review outcome

Checked on this codebase on 2026-12-04:

1. **Offline model load: confirmed, severe.** Loading `tiny` by name with Hugging Face unreachable took **75.2 s**
   (0.6 s online). Loading the same files by folder path took **0.1 s** either way. This affects today's dev version too.
2. **Unauthenticated localhost server: confirmed.** A request with `Host: attacker.example` got `200` from `/api/status`,
   and a WebSocket from `Origin: http://attacker.example` was accepted. `/api/session/action` presses keys. This affects
   today's dev version too.
3. **Ad-hoc signing resets Mac permissions on update:** accepted. It contradicts the "permissions survive updates"
   anti-goal. Not testable until there are two builds.
4. **Accessibility fails silently:** accepted (`pynput` gives no error when the process isn't trusted).
5. **Windows may fall back to a browser tab** if pywebview's backend isn't bundled: accepted.

Rejected or deferred from the review, with reasons:

- "15 s startup is suspicious": measured load is 0.6 s online. The only real stall is item 1.
- Pin `av<19`: not needed. Nothing in `nex/` or `eval/` decodes files with PyAV (`eval` uses `wave`).
- `tiny.en`: not applicable. NEX recognises Indonesian (`language="id"`).
- int8 model re-conversion: deferred. There are no recorded eval clips on this machine (`eval/data/` is missing), so
  accuracy can't be checked yet.
- "Copy diagnostics" button, saving the mic by name, dev-database migration: later.

## Design

### Phase 1: fixes in the existing code (before any packaging)

Each of these is built and tested with `python -m nex` and `pytest`, and benefits dev users too.

**1.1 Offline-first model loading** (`nex/asr.py`, `nex/paths.py`)
- If a bundled model folder exists for the requested size (only `tiny`, only in the packaged app), load it **by path**.
  The folder must contain `model.bin`, `config.json`, `vocabulary.txt` and `tokenizer.json`. Without
  `tokenizer.json`, faster-whisper fetches the tokenizer online.
- Otherwise, try `download_model(size, local_files_only=True, cache_dir=<models dir>)` first and load that path. Only on
  a genuine cache miss, download (online) and load.
- `<models dir>` is `<appdata>/models` in the packaged app and the normal Hugging Face cache in dev. It is passed as
  `download_root` / `cache_dir`, not set as a global `HF_HOME`. Never set `HF_HUB_OFFLINE` globally.
- If a download is needed and fails, the existing model-load error path reports a clear message ("needs internet once to
  download the <size> model") instead of hanging.
- Test: a unit test that loads with the network blocked (monkeypatched or a dead proxy) and asserts it returns quickly.

**1.2 Block other sites** (`nex/security.py`, `nex/app.py`, `nex/desktop.py`)
- An ASGI middleware covering both `http` and `websocket` scopes, **on in all modes**:
  - `Host` must be `127.0.0.1:<port>` or `localhost:<port>` (defeats DNS rebinding).
  - `Origin`, when present, must match the same host and port (defeats cross-site WebSocket hijacking).
  - Otherwise: HTTP `403`, WebSocket close `1008`.
  - The allowed hosts are configurable, so FastAPI's `TestClient` (`testserver`) still works in tests.
- **Desktop mode only:** a per-launch secret token. The window opens `/?t=<token>`. The server swaps it for an
  `HttpOnly; SameSite=Strict` cookie and redirects to `/`. Every later request and the WebSocket must carry the cookie.
  The frontend is unchanged. This stops other programs on the same computer from using NEX's Accessibility permission to
  press keys.
- Tests: foreign Host → 403, foreign Origin WebSocket → closed, own Host passes, and in token mode no cookie → 403.

**1.3 Accessibility check on Mac** (`nex/permissions.py`, `/api/status`, `frontend/index.html`)
- `ax_trusted(prompt=False)` uses `HIServices.AXIsProcessTrustedWithOptions`. It always returns true on Windows.
- `/api/status` gains `"accessibility": true|false|null` (null = not applicable).
- `POST /api/permissions/accessibility/open` opens the Accessibility pane of System Settings. It's called by a button.
- UI: when `accessibility` is false, a banner in Indonesian, styled like the existing cards, says NEX can't press keys
  until it's allowed. It has a button to open Settings. The status is re-checked when the window regains focus. If it's
  still false after the user allows it, the banner says to quit and reopen NEX.
- The prompting variant (`prompt=True`) is called once on first launch of the desktop app, never in tests.
- In dev, the check reports on the Terminal app, which is correct because Terminal is what presses the keys there.

**1.4 Groundwork**
- `nex/paths.py`: one place that answers "frontend folder", "app data folder", "models folder", "bundled model folder"
  and "log folder", for dev and frozen (`sys.frozen` / `sys._MEIPASS`) runs.
  - Mac app data: `~/Library/Application Support/NEX/`. Windows: `%APPDATA%\NEX\`.
- `nex/__init__.py`: `__version__`, the single version source used by the Mac bundle and the Windows installer.
- `requirements.txt` holds runtime dependencies only, plus `pywebview`. A new `requirements-dev.txt` holds `-r
  requirements.txt`, `pytest`, `httpx` and `jiwer`. The README's dev setup installs `requirements-dev.txt`.

### Phase 2: the desktop app

**Runtime** (`nex/desktop.py`)
1. Inject an `av` stand-in into `sys.modules` (frozen builds only) before anything imports faster-whisper. Any attribute
   access raises "PyAV not bundled; pass numpy audio".
2. Set up logging: a rotating file at `<appdata>/logs/nex.log` (1 MB × 3), `sys.excepthook`, `threading.excepthook`,
   and `faulthandler` to the same file.
3. Take an **OS file lock** (`fcntl.flock` / `msvcrt.locking`) on `<appdata>/nex.lock`. If it's already held, show a small
   "NEX is already open" message and exit. No IPC.
4. Set `NEX_DB=<appdata>/nex.db`.
5. Pick a free port on `127.0.0.1` and create the per-launch token. Start uvicorn (`install_signal_handlers` disabled,
   `access_log=False`, `log_config=None`) in a background thread, with the app wrapped in the guard from 1.2.
6. Wait for `/api/status`. If it doesn't answer within ~20 s, show the window with an error page (`load_html`) giving the
   log file path, instead of exiting silently.
7. Open the pywebview window "NEX" at `http://127.0.0.1:<port>/?t=<token>`, with `min_size` about 900×600 and
   `debug=False`. On Windows, force `gui="edgechromium"` so it never falls back silently. On Mac, call the Accessibility
   prompt once on first launch.
8. **Shutdown, one path:** the window's `closed` event stops any running session or mic check. After `webview.start()`
   returns (window closed, or Cmd+Q), set `server.should_exit`, wait up to 3 s for the thread, then `os._exit(0)`. Nothing
   is left that can press keys.

`python -m nex.desktop` runs the same window in dev. `nex/__main__.py` is unchanged.

**Size reduction**
- Build from a clean venv with runtime dependencies only.
- PyInstaller `excludes`: `onnxruntime`, `sympy`, `mpmath`, `av`, `pytest`, `PyObjCTest`, `pip`, `setuptools`,
  `pygments`, `tkinter`, plus anything else analysis shows is unused.
- Onedir (not onefile), with debug symbols stripped where safe, and no UPX.
- The `.dmg` and the installer are compressed.
- Every build prints its size and fails above a set limit (starting at 170 MB, tightened once real numbers are known).

**Mac packaging** (`packaging/nex.spec`, `packaging/build_mac.sh`)
- `NEX.app`: bundle id `com.nexspeech.nex`, `NSMicrophoneUsageDescription`, `CFBundleShortVersionString` from
  `__version__`, `LSMinimumSystemVersion` set to the oldest macOS actually tested, and an `.icns` icon made from the
  existing PNGs.
- **Signing:** a self-signed "Code Signing" certificate named `NEX Self-Signed`, created once in Keychain Access on the
  Mac that builds releases. PyInstaller ad-hoc signs as usual (no `codesign_identity`, because that turns on the hardened
  runtime, which breaks with self-signed certificates). `build_mac.sh` then re-signs the finished bundle with
  `codesign --force --deep -s "NEX Self-Signed"` (no `--options runtime`), runs `codesign --verify --deep --strict`, and
  fails if `codesign -d -r-` doesn't show a `certificate leaf` requirement.
- The certificate is exported to a password-protected `.p12` and kept somewhere safe outside the repo. Losing it changes
  NEX's identity, and every tester then has to allow permissions again. One person makes all Mac releases.
- `build_mac.sh` runs tests → builds → signs and verifies → runs the smoke test → makes `NEX-<version>-mac.dmg` with a
  drag-to-Applications layout.
- **Mac builds are local**, not on GitHub, because the certificate can't go into the teammate's repo secrets.

**Windows packaging** (`packaging/nex.spec`, `packaging/nex.iss`, GitHub Actions)
- PyInstaller: `hiddenimports` for `webview.platforms.edgechromium`, `webview.platforms.winforms` and `clr`, plus
  `collect_all("pythonnet")` and `collect_all("clr_loader")`, plus collected native libraries for `ctranslate2`,
  `tokenizers` and sounddevice's PortAudio. Windows version info (product, version) is embedded.
- The PyInstaller launcher is built from source in CI (`PYINSTALLER_COMPILE_BOOTLOADER=1`) to reduce antivirus false
  positives.
- **Inno Setup** `NEX-<version>-windows-setup.exe`:
  - `PrivilegesRequired=lowest`, installing to `{localappdata}\Programs\NEX`.
  - Start menu shortcut, optional desktop shortcut, and an uninstaller.
  - User data stays in `%APPDATA%\NEX` and is kept on uninstall unless "remove my data" is ticked.
  - Checks the WebView2 registry `pv` value and runs Microsoft's ~2 MB Evergreen Bootstrapper only if it's missing.

**Smoke test** (`nex.desktop --smoke`, run on every build)
- Starts the bundled server without a window and checks `/api/status`.
- Loads the bundled model **with networking disabled**.
- Checks that a foreign `Host` gets 403.
- On Windows, checks that the pythonnet / WebView2 interop DLLs exist in `dist/`.
- On Mac, checks the signature requirement (above).
- Exits 0.

**GitHub Actions** (`.github/workflows/ci.yml`; needs no repo secrets)
- `tests`: `ubuntu-latest` (with `libportaudio2` installed), running `pytest` with `NEX_DRY_RUN=1` on every push and PR.
- `windows`: `windows-latest`, only on `v*` tags or by hand (`workflow_dispatch`). It builds, runs the smoke test,
  uploads the installer as an artifact, and attaches it to a GitHub Release on tags.
- `pip` and the downloaded `tiny` model are cached.
- If Actions is disabled on the teammate's repo, the same workflow runs unchanged from a fork.

**The model in the bundle:** fetched once at build time from `Systran/faster-whisper-tiny` (float16, ~75 MB, with
`tokenizer.json`) into `packaging/models/tiny/`, which is gitignored, and bundled read-only.

### Docs (README)

A new top section, "Download and open NEX", followed by the existing developer setup.
- **Mac:**
  - Drag NEX to Applications **before** opening it.
  - First open: System Settings → Privacy & Security → "Open Anyway" (Control-click Open no longer works on macOS 15+).
  - Allow the Microphone prompt.
  - Allow NEX under Accessibility (the in-app banner links there).
  - Fallback: `xattr -dr com.apple.quarantine /Applications/NEX.app`.
- **Windows:**
  - SmartScreen: More info → Run anyway.
  - "Let desktop apps access your microphone" must be on.
  - Don't run PowerPoint as administrator, because Windows silently drops NEX's key presses into admin windows.

### Testing

- All existing tests keep passing.
- New unit tests: `paths.py` (dev vs frozen, Mac vs Windows), offline-first model loading, the Host/Origin/token guard,
  `ax_trusted` (mocked), and the single-instance lock.
- Smoke tests on both builds (above).
- **Manual checks before sharing** (Mac and a real Windows machine):
  - install and the first-run permission flow;
  - a full session with PowerPoint, Google Slides and Canva;
  - start with Wi-Fi off;
  - close and reopen (settings kept);
  - **install a second build over the first and confirm Mac permissions are still granted**. The review notes this
    signing trick is common practice but not documented by Apple, so the README only promises it once this check passes.

## Calls made by Claude (check these)

1. **Bundle the `tiny` model** (float16, ~75 MB), loaded by path.
2. **Apple Silicon only** for Mac.
3. **A Windows installer** (Inno Setup), per-user, with no admin prompt.
4. **Onedir + installer/dmg**, not a single self-unpacking file.
5. **Single-instance OS lock**, message only.
6. **App data folders** for the DB, downloaded models and logs; `download_root` rather than a global `HF_HOME`.
7. **Mac builds and signing on your own Mac**, and **Windows builds on GitHub Actions** with no secrets, because the repo
   belongs to a teammate.
8. **Host/Origin guard in all modes** (including dev), token in desktop mode only.
9. **A small UI addition** (the Accessibility banner) despite the "UI unchanged" goal.
10. **int8 model deferred** until there are eval recordings to check accuracy against.

## Later

- int8 re-conversion of `tiny` (~37 MB saved), after recording clips with `eval/record.py` and checking with
  `eval/run_eval.py`.
- "Copy diagnostics" button; saving the mic by name and reopening it after unplug or sleep; warning about admin windows on
  Windows.
- Intel Mac build; paid signing/notarisation if NEX goes beyond testers.

## Left to the builder

- Exact PyInstaller hidden imports and excludes beyond those listed, found by building and running the smoke test.
- Window default size; icon conversion; installer wording and DMG background.
- Exact wording of the Accessibility banner, in Indonesian, matching the existing UI's tone.

## Implementation notes (deviations)

Rulings made during implementation that differ from, or make precise, the design above:

1. **Host allow-list.** In production the Host/Origin guard allows exactly `{127.0.0.1, localhost}`. `testserver`
   (the Host header of Starlette's `TestClient`) is added only by the test suite (`tests/conftest.py`), never in
   `nex/security.py`.
2. **Minimum macOS.** `LSMinimumSystemVersion` is the `minos` of the bundled binaries (the launcher and the bundled
   Python library), currently **11.0**; the build fails if `Info.plist` doesn't match. Only macOS 26 has been tested.
3. **Accessibility prompt.** macOS's own Accessibility prompt is requested only in the frozen (packaged) app, once
   (marker file in app data); running from source never triggers it.
4. **Size limits.** `NEX.app` stays at 170 MB (140 MB built). Windows is 240 MB: the first real build was 223 MB,
   because `ctranslate2.dll` alone is 65 MB on Windows (CUDA kernels built in), plus .NET and the WebView2 DLLs.
