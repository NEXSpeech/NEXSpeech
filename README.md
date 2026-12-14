# NEX Speech: "Nex Slide? Just Say So."

Real-time, **fully local** voice control for presentation slides (COMP6822001 Speech Recognition final project).
Say **"next / lanjut"**, **"back / balik / previous"** or **"slide 2 / slide dua"**, and NEX presses the key in
PowerPoint, Google Slides or Canva. No cloud speech API: recognition runs on the laptop with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper).

```
Mic ─► sounddevice (16 kHz, 0.25 s blocks) ─► StreamingRecognizer ─► faster-whisper (local)
                                                │ partial text every ~1 s ─────────────┐
                                                │ final text after 0.6 s silence        │
                                                ▼                                       ▼
                                   speech-to-action (nex/commands.py)        FastAPI WebSocket ─► web UI
                                                ▼                                       │
                                   pynput: → / ← / "N⏎"                       SQLite (text only)
```

## Download and open NEX
NEX is also a desktop app: no Python or terminal needed. Pick your system below.

### Mac (Apple Silicon only)
1. Get `NEX-<version>-mac.dmg` from the teammate who built it. It is shared directly, not on GitHub Releases. It runs on Apple Silicon (M1 or newer), not on Intel Macs. It declares macOS 11 or newer, but has only been tested on macOS 26.
2. Open the dmg and drag **NEX** into **Applications** *before* opening it.
3. First open: the app is signed with a self-signed certificate, not by Apple, so macOS blocks it. Try to open it once, then go to System Settings → Privacy & Security and click **Open Anyway**. (Control-click → Open no longer works on macOS 15 and newer.)
4. Allow the **Microphone** prompt.
5. On the first launch macOS also shows its own Accessibility dialog ("NEX" would like to control this computer using accessibility features), before the banner in NEX's window. Click **Open System Settings** there and allow NEX, or **Deny** and use the banner in step 6.
6. NEX shows a banner "NEX belum bisa menekan tombol slide…". Click **Buka Pengaturan**, allow NEX under **Accessibility**, then quit and reopen NEX.
7. NEX also follows the slide keys you press yourself (arrows, Page Up/Down, a clicker), so its slide count stays right. On Mac that needs **Input Monitoring**: macOS asks the first time you start a session, and if it isn't allowed NEX shows a banner "NEX belum bisa mengikuti tombol slide…". Click **Buka Pengaturan**, allow NEX under **Input Monitoring**, then quit and reopen NEX. Without it, voice commands still work, but the slide count can drift when you change slides by hand.
8. If macOS says the app is damaged, run this once in Terminal, then open it again:
   ```bash
   xattr -dr com.apple.quarantine /Applications/NEX.app
   ```

### Windows
1. Download `NEX-<version>-windows-setup.exe` from this repo's **GitHub Releases** page and run it. This repository is private, so only people with access to it can download from Releases: testers need access to the repo, or someone with access shares the installer with them another way. It installs for your user only (no admin prompt) and adds a Start menu entry (a desktop shortcut is optional). WebView2 is installed automatically if it is missing.
2. SmartScreen may warn that the app is unrecognised: click **More info**, then **Run anyway**.
3. Make sure **Let desktop apps access your microphone** is on (Windows Settings → Privacy & security → Microphone).
4. **Don't run PowerPoint as administrator.** Windows silently drops NEX's key presses into admin windows.
5. To uninstall, use Settings → Apps. It asks whether to delete NEX data (scripts, history, settings); the default is No.

### Good to know
- NEX works offline from the first launch with the built-in `tiny` model. Other model sizes need internet once to download.
- Your data lives in `~/Library/Application Support/NEX/` (Mac) or `%APPDATA%\NEX\` (Windows).
- After installing a newer version on Mac, if NEX can't press keys or follow your own slide keys, remove NEX from Accessibility (or Input Monitoring) and add it again.

## Test it yourself: step by step
It takes about 15 minutes. You test in 3 stages: in the terminal first, then on the web page, then with real slides.

### Step 0: What you need
- A Windows or Mac laptop with a microphone. A headset or clip-on mic works best.
- **Python 3.10–3.12.** Check with `python --version` (on Mac: `python3 --version`).
- **Git.** Check with `git --version`.
- Internet the first time only, for the packages and the Whisper model (about 75 MB). After that NEX works offline.
- Access to this repo. It's private, so ask the owner to add your GitHub account.

### Step 1: Download the code
```bash
git clone https://github.com/andrewemmanuelyohanson31-ship-it/NEXSpeech.git
cd NEXSpeech
```

### Step 2: Install
Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
```
Mac:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```
- If Windows says "running scripts is disabled", run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.
- Every new terminal needs the `activate` line again before the commands below.
- **Mac only:** in System Settings → Privacy & Security, give your Terminal app **Microphone**, **Accessibility** and **Input Monitoring** permission. Without them NEX can't hear you, press keys, or follow the slide keys you press yourself.

### Step 3: Check the install
```bash
python -m pytest tests
```
All tests should pass. If not, stop here and send the error to the team.

### Step 4: Find your microphone
```bash
python -m nex.try_mic --list
```
Note the number of the mic you want. The one marked `<- default` is used unless you choose another.
In the web page you can also check a mic before a session: in the "Sesi baru" card, pick it under **Mikrofon** (the check starts at once and the choice is saved for the next session) or press **Cek mikrofon**, and watch the live level bar ("Mengukur kebisingan…" while it measures the room, then "Bagus", "Terlalu pelan, dekatkan mikrofon" or "Coba bicara"). "Tidak ada sinyal" means NEX gets no audio at all: allow microphone access for NEX (macOS: System Settings › Privacy & Security › Microphone; Windows: Privacy › Microphone) and check again. Then press **Tes** and say a command such as "lanjut" to see what NEX heard, e.g. `"lanjut" → Slide berikutnya ✓` ("Suara terdengar, tapi tidak ada kata yang dikenali" = it heard sound but no words). The list is re-read when the page opens, and the saved mic is looked up again whenever a check or session starts; **↻** re-reads it by hand after you plug in a mic. No keys are pressed during a check. It stops when you press **Stop**, after 20 s without a test, when you leave the page, and when a session starts.

### Step 5: Test 1, in the terminal (no slides, no keys pressed)
```bash
python -m nex.try_mic                 # add --device 3 to use mic number 3
```
1. Wait for `Loaded in … s` (about 15 s; the first time it also downloads the model).
2. **Stay quiet** until it says `Listening`. It's measuring the room noise.
3. Say each of these on its own, with a short pause after each one:
   - "lanjut", "next", "slide selanjutnya" → should show `NEXT slide`
   - "balik", "previous" → should show `PREVIOUS slide`
   - "slide tiga", "slide 5", "balik ke slide dua", "slide pertama" → should show `GO TO slide …`
   - "slide terakhir" → should show `LAST slide`
   - "stop", "berhenti", "mulai" → should show `none` (pause with the **Jeda** button instead)
4. Then say normal sentences that contain command words, such as "dan selanjutnya kita bahas fitur" or "kita kembali ke topik". These should show `none`.
5. Press **Ctrl+C** to stop. It prints the average, best and worst time.

Each line of output means:
- `YOU SAID`: what Whisper heard
- `ACTION`: what NEX would do with the slides
- `TIME`: how long after you stopped talking the action was ready, split into waiting for silence and recognition time
- `RTF`: processing time ÷ audio length; below 1 means it keeps up with real time

### Step 6: Test 2, the live web page (still no keys pressed)
Start the server in **dry-run mode**, so it only shows what it would do:
```powershell
$env:NEX_DRY_RUN="1"        # Windows PowerShell   (Mac: export NEX_DRY_RUN=1)
python -m nex
```
1. Open **http://127.0.0.1:8000** in your browser.
2. Optionally, enter how many slides your deck has in "Jumlah slide".
3. Click **Mulai sesi**, then stay quiet until the status turns green and says **Mendengarkan**.
4. Speak the commands from Step 5. You should see:
   - grey italic text while you talk (partial transcription)
   - each finished sentence added to **Transkrip live**
   - an orange label on each recognized command, and the slide number and **Latensi** updating
5. Click **Akhiri sesi** to see the summary: duration, number of commands, latency P50/P95 and real-time factor.
6. Stop the server with **Ctrl+C** in the terminal.

### Step 7: Test 3, with real slides
1. Open a **new terminal** so dry-run mode is off. Go to the folder, activate (Step 2), and run `python -m nex`.
2. Open your deck in PowerPoint or Google Slides and start the slideshow.
3. In the browser, open http://127.0.0.1:8000 and click **Mulai sesi**. Wait for **Mendengarkan**.
4. **Click the slideshow window once.** Keys go to whichever window is in front.
5. Say "lanjut", "balik" and "slide tiga", and watch the slides move.
6. For **Canva**: if "slide 5" doesn't jump, switch to arrow mode. Stop the session, open http://127.0.0.1:8000/docs, then use **PUT /api/settings** → *Try it out* with `{"jump_mode": "arrows"}`.

### Step 8: Try other settings (optional)
- More accurate but slower: `python -m nex.try_mic --model base`
- Auto-detect Indonesian or English: `python -m nex.try_mic --language ""`
- For the web page, change the same settings with **PUT /api/settings** on `/docs`, for example `{"model": "base"}` or `{"language": ""}`. Only do this while no session is running.
- If `TIME` goes above about 2 s or `RTF` above 1, your laptop is too slow for that model. Go back to `tiny`.
- **Wake word:** if normal sentences move your slides, turn on **Kata Pemicu (Wake Word)** in the **Pintasan** drawer (or `{"wake_word": true}` with **PUT /api/settings**). Then only commands that start with "NEX" work: "NEX lanjut", "NEX slide empat", "NEX mulai". Change it only while no session is running.

### Step 9: Share what you found
Send the team:
- your laptop (CPU, Windows or Mac), microphone, and the model you used
- which commands worked and which didn't, with the exact `YOU SAID` text when NEX misheard you
- your average `TIME` from Step 5
- any normal sentence that moved a slide by mistake
- which presentation apps worked in Step 7

These notes are for the team's own testing. The report's experiments and user tests have their own procedure; see `NEX_Step_by_Step_Guide.md`.

### If something goes wrong
- **Nothing happens when you talk:** the wrong mic is selected (Step 4), or there was noise during the quiet start. Restart and stay quiet until `Listening`.
- **Text appears but the slide doesn't move:** dry-run mode is still on (open a new terminal), the slideshow isn't the window in front, or on Mac the Accessibility permission is missing.
- **NEX's slide number is wrong after you change slides by hand:** on Mac the Input Monitoring permission is missing, so NEX can't follow the keys you press yourself.
- **"Address already in use":** another NEX server is still running. Close that terminal.
- **`pip install` fails:** check that your Python version is 3.10–3.12.
- **Very slow:** use `--model tiny` (the default) and close other heavy apps.

### Good to know
- NEX only accepts connections from your own computer, because it can press keys.
- Only text is saved (`data/nex.db`); audio is never saved by the app.
- The first session downloads the Whisper model once; after that everything works without internet.

## Speech-to-action model (`nex/commands.py`)
The model has two stages: **ASR → rule-based intent classifier.** Each *finished utterance* is classified as:

| Say | Action |
|---|---|
| next, lanjut, next slide, slide selanjutnya, oke lanjut | `next` (→) |
| back, balik, previous, previous slide, slide sebelumnya, kembali ke slide sebelumnya | `prev` (←) |
| slide 2, slide dua, slide ke-5, slide kedua, slide ketiga, slide nomor tiga, slide dua belas, slide three, go to slide seven, balik ke slide 3 | `goto N` (types N, then Enter; on a Mac with the top-row digit keys, since PowerPoint ignores keypad digits) |
| slide pertama, first slide, kembali ke slide pertama | `goto 1` |
| slide terakhir, last slide | go to the last slide (needs "Jumlah slide" filled in) |
| batal, undo | `undo`: back to the slide before NEX's last move (also the **Batalkan** button) |

Built for real talks, where command words also appear inside explanations:
1. **The whole utterance must be a command.** The only extra words allowed are fillers (oke, ya, kita, ke, tolong, please, go, to…). "kembali ke topik", "next step" and "di slide dua tadi" do nothing.
2. **Everyday explanation words count only next to "slide".** *selanjutnya, berikutnya, maju, sebelumnya, kembali, mundur* alone do nothing. "slide selanjutnya" works.
3. **The tail of a long sentence never triggers.** Speech is cut every 8 s. A piece that continues a cut, rather than starting after a real pause, is flagged `after_cut` and ignored.

Other rules:
- Commands fire only on **final** text, never on partial text, so one "next" can't fire twice.
- **Fuzzy matching** (`difflib`, cutoff 0.8) absorbs small ASR slips: lanjud → lanjut, bali → balik, slaid → slide.
- **Slide count stays in sync.** NEX follows the presenter's own →/←/PageDown/PageUp/Home/End and number+Enter (keyboard or clicker) and ignores the keys it pressed itself. After a mouse click, or when starting mid-deck, type the slide that is showing in the **Slide** box at the bottom of the page.
- "slide N" takes priority over next/back. A 1 s cooldown follows each voice action, and jumps past the last slide are rejected.
- **Undo** walks back through the last 20 slide moves (voice and button), so saying "batal" twice undoes two moves. Shortcuts (layar hitam…) are not undone. "batal" inside a sentence ("acaranya batal karena hujan") does nothing.
- **Removed after live tests** (Whisper in Indonesian mode misheard them): pausing and resuming by voice ("stop", "berhenti", "mulai"; use the **Jeda** / **Lanjutkan** button), "prev" (heard as "spec", "press"; "previous" still works) and English ordinals ("third slide"). While paused, NEX doesn't transcribe at all. "slide terakhir" still works but is left out of the in-app list, because it needs **Jumlah slide** filled in. A second round removed "lanjutkan", "slide berikutnya", "batalkan", "salah slide" and the word "blackout" ("layar hitam" / "black screen" stay), the laser and pen shortcuts, and every app's exit shortcut (Escape ended the slide show).
- The trade-off is a **brief pause before and after a command**. `tests/test_commands.py` lists 20 explanation phrases that must never move a slide.

**Optional wake word** (setting `wake_word`, off by default). When it is on, an utterance only counts if it **starts** with "NEX" (after fillers such as oke, ya, hei): "NEX lanjut", "NEX slide empat", "NEX layar hitam". The rest is classified with the rules above.
- Whisper has no word "NEX", so these spellings count as the wake word: *nex, next, neks, necks, nexs*. *nek* (a real Indonesian/Javanese word), *neck* and *nexus* do not. The wake word is matched before fuzzy matching, so it is never read as a command word.
- "next" is both a spelling of NEX and a next-slide word. Only the **first** word is the wake word: "next lanjut" and "next next" → next slide, "next slide 4" → slide 4, but "next" or "next slide" alone does nothing.
- NEX in the middle of a sentence does nothing ("kita lihat nex lanjut").
- With the wake word on, the Whisper prompt starts with "NEX lanjut, NEX balik, …" so Whisper tends to write "NEX".
- To compare false triggers with and without it: `python eval/run_eval.py eval/data/manifest.csv --wake-word` (results go to `eval/results/<model>_wake_clips.csv`). Command clips must then be recorded with "NEX" in front.

## Real-time pipeline (`nex/asr.py`)
- Calibrates to room noise for 2 s, then uses an energy (RMS) threshold to find speech.
- Produces a **partial** transcription about every `chunk_s` (default 1 s) while you speak, and a **final** one after `silence_s` (0.6 s) of silence or 8 s of speech.
- **Adaptive throttle:** if a partial transcription took X s, the next one waits at least 2X. On a slow CPU this stops the audio queue from backing up.
- Whisper silence hallucinations are filtered (`no_speech_prob`), and blips shorter than 0.25 s are skipped.

## API (for the web UI / Figma screens)
| Screen | Endpoints |
|---|---|
| Live session | `WS /ws` (events `partial`, `final`, `command`, `rejected`, `state`, `level`, `error`), `POST /api/session/start · pause · resume · stop · action` |
| Home / Setup | `GET /api/status` (model, microphones, session), `POST /api/model/load` |
| Mic checker | `GET /api/microphones?refresh=` (input names of the default host API, without Windows' "Sound Mapper" entries; saved one, `selected_missing`; refresh re-scans PortAudio and is refused with 409 while a mic is open; check and session starts re-scan on their own), `POST /api/mic/check` `{"device_name"}` (409 during a session, 404 unknown mic, restarts a running check), `POST /api/mic/check/test` (one test phrase; 409 without a check or while a test runs), `POST /api/mic/check/stop` (no body needed, works with `navigator.sendBeacon`; waits for a check that is starting). `WS /ws` events `mic_check` (running/stopped), `mic_level` (`rms`, `verdict` calibrating/silent/quiet/good/no_signal), `mic_test` (`stage` loading/calibrating/listening/result, `text`, `action`, `ok`; an empty result has `reason` silence/unrecognized/no_signal) |
| Naskah | `GET/POST /api/scripts`, `GET/PUT/DELETE /api/scripts/{id}` (`vocab` is added to the Whisper prompt) |
| Riwayat | `GET /api/sessions`, `GET /api/sessions/{id}` (duration, voice/manual commands, latency P50/P95, RTF, events) |
| Review | `GET/POST /api/feedback` (participant code U1…, 1–5 ratings, open answers) |
| Pengaturan | `GET/PUT /api/settings` (`model` tiny/base/small/medium, `language` id/en/"" = auto, `chunk_s`, `silence_s`, `jump_mode` number/arrows, `device_name` ("" = system default), `wake_word` true/false) |

Only text is stored (`data/nex.db`). Audio is never saved by the app.

## Evaluation (`eval/`)
```bash
python eval/record.py eval/prompts.txt --speaker U1 --condition baseline --seconds 3
# for the no-command talk line: read for ~2 minutes and record it with --seconds 130
python eval/add_noise.py eval/data/manifest.csv classroom_noise.wav --snr 20 10 5     # experiment E1
python eval/run_eval.py eval/data/manifest.csv --model tiny --language id
```
`run_eval.py` replays each clip through the **same** streaming code on a simulated real-time clock. The latency it reports therefore includes any backlog caused by partial transcriptions. Per condition it gives WER (with S/D/I/N), command accuracy, false triggers per 10 min of talk, latency P50/P95 and RTF. It writes a per-clip CSV for the error-analysis table. Recordings and results are git-ignored so that participants' voices stay local.

### Pipeline check (synthetic, not report data)
Machine: Intel i7-8700 (6 cores), CPU only, int8. Clips: 7 commands and 2 talks generated with Windows text-to-speech (English voice), `language=id`.

| model | command accuracy | false triggers | command latency P50 | RTF on 28 s talk |
|---|---|---|---|---|
| tiny | 7/7 | 0 | 1.14 s | 0.53 |
| base | 7/7 | 0 | 1.79 s | 1.15 |
| small | 7/7 | 0 | 4.59 s | 1.41 |

On this CPU only `tiny` stays real-time, so it is the default (change it in Pengaturan). With `language=id`, base and small *translated* English speech into Indonesian. Run `language` id vs. auto as an experiment. **These synthetic numbers only show that the pipeline works. The report must use recordings of real users (brief §21.6).**

## Tests
```bash
python -m pytest tests     # all should pass: parser, undo, wake word + explanation phrases, segmenter + 8 s cut, API, live page, full voice session with a fake mic, desktop app helpers
```
See `REPORT.md` for requirements, progress, and what the team still has to do.

See `NEX_Step_by_Step_Guide.md` for the full project plan (report structure, user testing, AI usage log).
