# Building NEX for Mac

`packaging/build_mac.sh` builds `dist/NEX.app` and `dist/NEX-<version>-mac.dmg` on a Mac:

```bash
bash packaging/build_mac.sh
```

It runs, in order: the certificate check, a clean build venv (`build/venv`, runtime dependencies + PyInstaller only),
the tests (in the dev venv `.venv`), the model download (`packaging/fetch_model.py`), the icon, PyInstaller
(`packaging/nex.spec`), signing and signature checks, the smoke test (`NEX.app/Contents/MacOS/NEX --smoke`), the size
limit (170 MB for `NEX.app`), the dmg, and finally a check of the dmg (mounted read-only, smoke-tested from inside it).

The smoke test runs the bundled app headless: the token cookie, the UI page, the Host guard, an import of pywebview's
native window backend (no window opens), and an offline load of the bundled model. It uses a fresh temporary app data
folder (lock, database, logs), so it works while NEX is open and never touches your own NEX data. The folder is
deleted when the smoke test passes and kept (path printed) when it fails.

Dependency versions for release builds are pinned in `packaging/constraints.txt` (both build scripts install with
`-c packaging/constraints.txt`). Its header says how to regenerate it.

Needs: macOS, the dev venv `.venv` with `requirements-dev.txt` installed, and the internet (pip and the one-time model
download from Hugging Face). `build/`, `dist/`, `packaging/models/` and the generated `packaging/NEX.icns` are
gitignored.

**One person makes all Mac releases**, on the Mac that holds the `NEX Self-Signed` certificate. Mac builds are local,
not on GitHub, because the certificate can't go into the repo's secrets.

## The `NEX Self-Signed` certificate (once)

macOS remembers Microphone and Accessibility permissions per code signature. A stable certificate means testers allow
NEX once. Ad-hoc signatures change on every build, so every update would make testers allow everything again.

Create it once, on the Mac that makes releases:

1. Open **Keychain Access**.
2. Menu **Keychain Access → Certificate Assistant → Create a Certificate…**
3. Name: `NEX Self-Signed` (exactly). Identity Type: **Self-Signed Root**. Certificate Type: **Code Signing**.
4. Tick **Let me override defaults** and click **Continue**. Set **Validity Period (days)** to a long time, e.g.
   `3650` (10 years) or more. The default is only 365 days, and an expired certificate has to be replaced by a new
   one: a new certificate is a new identity to macOS, so every tester would have to allow Microphone and
   Accessibility again. Keep clicking **Continue** through the remaining pages with their defaults (the Code Signing
   extensions are already set by the Certificate Type).
5. Click **Create**, then **Done**. It lands in the `login` keychain.

Check:

- `security find-certificate -c "NEX Self-Signed"` prints the certificate.
- `security find-identity -p codesigning` lists `NEX Self-Signed` under "Matching identities" (certificate plus
  private key). Don't add `-v`: it shows only identities macOS trusts, and a self-signed certificate isn't trusted,
  so it would be missing from that list even when it works for signing.

The first time `codesign` uses the key (the first release build), macOS asks for your login keychain password so
`codesign` can use the private key "NEX Self-Signed". Enter it and click **Always Allow**, or the prompt comes back on
every build (and a build left unattended waits at it).

### Back it up

Export it with its private key to a password-protected `.p12` and keep it **outside the repo** (a password manager or
an encrypted drive):

1. In Keychain Access, select the `login` keychain → **My Certificates**.
2. Right-click `NEX Self-Signed` → **Export "NEX Self-Signed"…** → format **Personal Information Exchange (.p12)**.
3. Set a strong password and store the password separately from the file.

Never commit the `.p12` or its password. If the certificate is lost, NEX gets a new identity and every tester has to
allow Microphone and Accessibility again. To build on another Mac, import the `.p12` there (double-click it).

The build signs with `codesign --force --deep -s "NEX Self-Signed"` **without** `--options runtime` (the hardened
runtime doesn't work with a self-signed certificate), checks `codesign --verify --deep --strict`, and fails unless
`codesign -d -r-` shows a `certificate leaf` requirement (the part that keeps permissions across updates).

## Test builds without the certificate: `NEX_ADHOC=1`

```bash
NEX_ADHOC=1 bash packaging/build_mac.sh
```

For checking the build only. It prints a warning, skips the certificate check, signs ad-hoc (`codesign -s -`), still
runs `codesign --verify --deep --strict` but skips the `certificate leaf` check, and names the dmg
`NEX-<version>-mac-UNSIGNED-TEST.dmg`. **Never hand that dmg to anyone**: macOS forgets its permissions on every build.
Without `NEX_ADHOC=1`, a missing certificate stops the build with instructions.

## Minimum macOS (`LSMinimumSystemVersion`)

`LSMinimumSystemVersion` is **11.0**. `nex.spec` doesn't hard-code it: it reads the `minos` (`LC_BUILD_VERSION`) of
the host-architecture slice of PyInstaller's launcher (which becomes `Contents/MacOS/NEX`) and of the bundled
`Python` library with `otool -l`, and takes the higher one. `build_mac.sh` reads the same two values again from the
built app and fails if `Info.plist` doesn't match.

For the current toolchain (python.org Python 3.10.9 universal2, PyInstaller 6.22.3, built on Apple Silicon) both are
`11.0` for arm64, which is also the earliest macOS that runs on Apple Silicon. The bundled `ctranslate2` and PortAudio
libraries also say `11.0` for arm64.

**NEX has only been tested on macOS 26.** 11.0 is what the binaries declare, not a tested version.

**Architecture:** the app is built for the build Mac's architecture only. Built on Apple Silicon, it's arm64 and
won't run on Intel Macs.

## Manual checks before a release (from Finder, by a person)

These need Finder and real permission prompts, so they aren't scripted:

1. **Install:** open the dmg, drag NEX to Applications, open it, and go through System Settings → Privacy & Security →
   **Open Anyway**. The microphone prompt shows the Indonesian text and the Accessibility banner appears. After
   allowing Accessibility and reopening, starting a session brings up macOS's Input Monitoring dialog (or, after a
   Deny, NEX's Input Monitoring banner). After allowing it and reopening, a real PowerPoint or Google Slides session
   changes slides by voice, and pressing the arrow keys yourself moves NEX's slide count too. With Wi-Fi off, NEX
   still starts and loads `tiny` quickly.
2. **Update:** bump `__version__` (e.g. `0.3.0` → `0.3.1`), rebuild, install over the old app, and check that
   Microphone, Accessibility and Input Monitoring are still granted without re-adding NEX. Then set `__version__` back.

### Do permissions survive an update?

**Not verified yet.** The update check above hasn't been run with the real `NEX Self-Signed` certificate. Until it
passes, don't tell testers that permissions survive updates. Record the result here (date, macOS version, both NEX
versions).
