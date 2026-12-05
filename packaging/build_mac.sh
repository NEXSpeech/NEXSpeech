#!/usr/bin/env bash
# Build NEX.app, sign it with the "NEX Self-Signed" certificate, smoke-test it, and make NEX-<version>-mac.dmg.
#
#   bash packaging/build_mac.sh              # a release build (needs the certificate; see packaging/README.md)
#   NEX_ADHOC=1 bash packaging/build_mac.sh  # TEST ONLY: ad-hoc signature, dmg named ...-UNSIGNED-TEST.dmg
#
# Needs: the dev venv .venv (with requirements-dev.txt) for the tests, and the internet (pip, the model download).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CERT="NEX Self-Signed"
LIMIT_MB=170
APP="dist/NEX.app"
ADHOC="${NEX_ADHOC:-0}"
ARCH="$(uname -m)"

step() { printf '\n==> %s\n' "$*"; }
die() { printf '\nbuild_mac: ERROR: %s\n' "$*" >&2; exit 1; }

# The higher minimum macOS (LC_BUILD_VERSION minos, or LC_VERSION_MIN_MACOSX) of the host-arch slice of each file.
minos() {
    local f
    for f in "$@"; do
        otool -arch "$ARCH" -l "$f" | awk '
            $1 == "cmd" { cmd = $2 }
            (cmd == "LC_BUILD_VERSION" && $1 == "minos") || (cmd == "LC_VERSION_MIN_MACOSX" && $1 == "version") { print $2 }'
    done | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1
}

[[ "$(uname -s)" == "Darwin" ]] || die "build_mac.sh runs on macOS only."
VERSION="$(sed -nE 's/^__version__ = "([^"]+)".*/\1/p' nex/__init__.py)"
[[ -n "$VERSION" ]] || die "could not read __version__ from nex/__init__.py"

if [[ "$ADHOC" == "1" ]]; then
    DMG="dist/NEX-$VERSION-mac-UNSIGNED-TEST.dmg"
    cat >&2 <<'EOF'

!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
!!  NEX_ADHOC=1: TEST BUILD ONLY. The app gets an AD-HOC signature, not "NEX Self-Signed".  !!
!!  Its identity changes on every build, so macOS forgets its Microphone and Accessibility  !!
!!  permissions. NEVER give this dmg to anyone.                                             !!
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
EOF
else
    DMG="dist/NEX-$VERSION-mac.dmg"
fi
echo "Building NEX $VERSION ($ARCH) -> $DMG"

# 1. The signing certificate.
step "1/11 Signing certificate"
if [[ "$ADHOC" == "1" ]]; then
    echo "SKIPPED (NEX_ADHOC=1)"
elif ! security find-certificate -c "$CERT" >/dev/null 2>&1; then
    die "the \"$CERT\" certificate is not in your keychain.
  Create it once in Keychain Access (Certificate Assistant > Create a Certificate..., Name \"$CERT\",
  Identity Type \"Self-Signed Root\", Certificate Type \"Code Signing\"), or import the team's .p12.
  Full steps: packaging/README.md. Only the person who makes Mac releases needs it."
else
    echo "found \"$CERT\""
fi

# 2. A clean build venv with runtime dependencies only, from the same base Python as the dev venv, pinned by
#    packaging/constraints.txt.
step "2/11 Clean build venv (build/venv)"
[[ -x .venv/bin/python ]] || die "no dev venv at .venv. Create it: python3.10 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt"
BASE_PY="$(.venv/bin/python -c 'import sys; print(sys.base_prefix)')/bin/python3"
[[ -x "$BASE_PY" ]] || die "base interpreter not found: $BASE_PY"
echo "base interpreter: $BASE_PY ($("$BASE_PY" --version))"
rm -rf build/venv
"$BASE_PY" -m venv build/venv
PY="$ROOT/build/venv/bin/python"
"$PY" -m pip install --quiet --disable-pip-version-check -c packaging/constraints.txt -r requirements.txt pyinstaller
"$PY" -m PyInstaller --version | sed 's/^/pyinstaller /'

# 3. Tests, in the dev venv (it has requirements-dev.txt).
step "3/11 Tests"
.venv/bin/python -m pytest -q

# 4. The bundled model.
step "4/11 Model (packaging/models/tiny)"
"$PY" packaging/fetch_model.py

# 5. The icon: the logo padded to a white square, at every iconset size.
step "5/11 Icon (packaging/NEX.icns)"
ICONSET="build/NEX.iconset"
rm -rf "$ICONSET" build/icon-square.png
mkdir -p "$ICONSET"
SIDE="$(sips -g pixelWidth -g pixelHeight frontend/logo.png | awk '/pixel(Width|Height)/ { if ($2 > m) m = $2 } END { print int(m * 1.1) }')"
sips --padToHeightWidth "$SIDE" "$SIDE" --padColor FFFFFF frontend/logo.png --out build/icon-square.png >/dev/null
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" build/icon-square.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) build/icon-square.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o packaging/NEX.icns
echo "packaging/NEX.icns"

# 6. PyInstaller.
step "6/11 PyInstaller"
rm -rf "$APP" dist/NEX
"$PY" -m PyInstaller packaging/nex.spec --noconfirm --clean
[[ -x "$APP/Contents/MacOS/NEX" ]] || die "PyInstaller did not produce $APP"

# LSMinimumSystemVersion must match the built launcher and the bundled Python library (see packaging/README.md).
PLIST="$APP/Contents/Info.plist"
PYLIB="$APP/Contents/Frameworks/Python"
[[ -f "$PYLIB" ]] || PYLIB="$(find "$APP/Contents" -name Python -type f -print -quit)"
[[ -n "$PYLIB" && -f "$PYLIB" ]] || die "bundled Python library not found in $APP"
WANT_MIN="$(minos "$APP/Contents/MacOS/NEX" "$PYLIB")"
HAVE_MIN="$(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$PLIST")"
[[ -n "$WANT_MIN" && "$WANT_MIN" == "$HAVE_MIN" ]] \
    || die "LSMinimumSystemVersion is '$HAVE_MIN' but the built launcher/Python need '$WANT_MIN'"
echo "LSMinimumSystemVersion $HAVE_MIN (matches minos of Contents/MacOS/NEX and ${PYLIB#"$APP/"})"

# 7. Sign the finished bundle (PyInstaller only ad-hoc signs). No --options runtime: the hardened runtime breaks
#    with a self-signed certificate.
step "7/11 Code signing"
if [[ "$ADHOC" == "1" ]]; then
    codesign --force --deep -s - "$APP"
else
    codesign --force --deep -s "$CERT" "$APP"
fi
codesign --verify --deep --strict "$APP"
echo "codesign --verify --deep --strict: ok"
if [[ "$ADHOC" == "1" ]]; then
    echo "certificate leaf requirement check SKIPPED (NEX_ADHOC=1)"
else
    REQ="$(codesign -d -r- "$APP" 2>&1)"
    grep -q "certificate leaf" <<<"$REQ" \
        || die "the signature has no 'certificate leaf' requirement, so macOS would not keep permissions across updates:
$REQ"
    echo "designated requirement pins the certificate leaf: ok"
fi

# 8. Smoke test: start the bundled server headless, check it, load the bundled model offline.
step "8/11 Smoke test"
"$APP/Contents/MacOS/NEX" --smoke

# 9. Size.
step "9/11 Size"
du -sh "$APP"
SIZE_MB="$(du -sm "$APP" | cut -f1)"
(( SIZE_MB <= LIMIT_MB )) || die "$APP is $SIZE_MB MB, over the $LIMIT_MB MB limit"
echo "$SIZE_MB MB <= $LIMIT_MB MB: ok"

# 10. The dmg: NEX.app plus an Applications link, for drag-to-install.
step "10/11 dmg"
STAGE="build/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/NEX.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -volname NEX -srcfolder "$STAGE" -format UDZO -ov "$DMG"
rm -rf "$STAGE"
du -sh "$DMG"

# 11. Check the dmg: mount it read-only, check its contents, and smoke-test the copy inside it.
step "11/11 dmg check"
MNT="$(mktemp -d "${TMPDIR:-/tmp}/nex-dmg.XXXXXX")"
detach() { hdiutil detach "$MNT" -quiet 2>/dev/null || hdiutil detach "$MNT" -force -quiet 2>/dev/null || true; rmdir "$MNT" 2>/dev/null || true; }
trap detach EXIT
hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$MNT" "$DMG" >/dev/null
[[ -d "$MNT/NEX.app" ]] || die "the dmg has no NEX.app"
[[ -L "$MNT/Applications" && "$(readlink "$MNT/Applications")" == "/Applications" ]] \
    || die "the dmg has no Applications link"
echo "dmg contains NEX.app and Applications -> /Applications"
codesign --verify --deep --strict "$MNT/NEX.app"
"$MNT/NEX.app/Contents/MacOS/NEX" --smoke
detach
trap - EXIT

printf '\nDone: %s (%s MB app)\n' "$DMG" "$SIZE_MB"
if [[ "$ADHOC" == "1" ]]; then
    echo "REMINDER: NEX_ADHOC=1 test build, ad-hoc signed. Not for release." >&2
fi
