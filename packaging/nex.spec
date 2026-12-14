# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for NEX, shared by the Mac build (packaging/build_mac.sh) and the Windows build.
# Run from the repo root: pyinstaller packaging/nex.spec --noconfirm
import platform
import re
import subprocess
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

ROOT = Path(SPECPATH).resolve().parent  # SPECPATH is packaging/
PKG = ROOT / "packaging"
VERSION = re.search(r'^__version__ = "([^"]+)"', (ROOT / "nex" / "__init__.py").read_text(), re.M).group(1)

MODEL_DIR = PKG / "models" / "tiny"
MODEL_FILES = ("model.bin", "config.json", "vocabulary.txt", "tokenizer.json")  # nex.paths.bundled_model_dir
missing = [f for f in MODEL_FILES if not (MODEL_DIR / f).is_file()]
if missing:
    raise SystemExit(f"nex.spec: {MODEL_DIR} lacks {', '.join(missing)}; run packaging/fetch_model.py first")

datas = [(str(ROOT / "frontend"), "frontend")]
# Only the four model files, not the .cache/ folder huggingface_hub leaves next to them.
datas += [(str(MODEL_DIR / f), "models/tiny") for f in MODEL_FILES]
datas += collect_data_files("faster_whisper")  # faster_whisper/assets
binaries = collect_dynamic_libs("ctranslate2")  # ctranslate2/.dylibs (Mac), its DLLs (Windows)
binaries += collect_dynamic_libs("_sounddevice_data")  # sounddevice's bundled PortAudio
hiddenimports = ["_sounddevice_data"]

if IS_WIN:
    hiddenimports += ["webview.platforms.edgechromium", "webview.platforms.winforms", "clr"]
    for pkg in ("pythonnet", "clr_loader"):
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h

# Not used at run time. av: nex.desktop installs a stub (the app passes numpy audio to faster-whisper).
# onnxruntime: only faster-whisper's VAD filter needs it, and NEX doesn't use the VAD filter.
# hf_xet (~9 MB): huggingface_hub's faster download path. The bundle carries no hf_xet package metadata, so
# huggingface_hub already treats it as missing and downloads larger models over plain HTTP.
excludes = ["onnxruntime", "sympy", "mpmath", "av", "pytest", "PyObjCTest", "pip", "setuptools", "pygments",
            "tkinter", "jiwer", "rapidfuzz", "hf_xet"]

a = Analysis(
    [str(PKG / "nex_main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
if IS_MAC:  # the sounddevice hook collects the whole portaudio-binaries folder, Windows DLLs included
    a.datas = [d for d in a.datas if not (d[0].startswith("_sounddevice_data") and d[0].endswith(".dll"))]
pyz = PYZ(a.pure)


def _windows_version_file():
    """Write the Windows version resource (product NEX, __version__) and return its path."""
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple((int(n) for n in re.findall(r"\d+", VERSION.split("-")[0])[:4]))
    nums += (0,) * (4 - len(nums))
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "NEX"),
                StringStruct("FileDescription", "NEX"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "NEX"),
                StringStruct("OriginalFilename", "NEX.exe"),
                StringStruct("ProductName", "NEX"),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )
    path = Path(workpath) / "nex_version_info.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(info), encoding="utf-8")
    return str(path)


exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir
    name="NEX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=IS_MAC,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,  # build_mac.sh signs; a codesign_identity here would turn on the hardened runtime
    entitlements_file=None,
    icon=str(PKG / ("NEX.ico" if IS_WIN else "NEX.icns")),
    version=_windows_version_file() if IS_WIN else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=IS_MAC,
    upx=False,
    upx_exclude=[],
    name="NEX",
)


def _macos_minos(path):
    """The minimum macOS (LC_BUILD_VERSION minos, or the older LC_VERSION_MIN_MACOSX) of path's host-arch slice."""
    out = subprocess.run(["otool", "-arch", platform.machine(), "-l", str(path)],
                         check=True, capture_output=True, text=True).stdout
    found, cmd = [], None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "cmd":
            cmd = parts[1]
        elif len(parts) == 2 and ((cmd == "LC_BUILD_VERSION" and parts[0] == "minos")
                                  or (cmd == "LC_VERSION_MIN_MACOSX" and parts[0] == "version")):
            found.append(tuple(int(n) for n in parts[1].split(".")))
    if not found:
        raise SystemExit(f"nex.spec: no minimum macOS version in {path}")
    return max(found)


if IS_MAC:
    # LSMinimumSystemVersion: the higher minos of the launcher (PyInstaller's bootloader, which becomes
    # Contents/MacOS/NEX) and the Python library it bundles, never the build machine's macOS. build_mac.sh
    # re-reads both from the built app and fails on a mismatch. See packaging/README.md.
    _bootloader = exe.exefiles[0][1]
    MIN_MACOS = ".".join(str(n) for n in max(_macos_minos(_bootloader), _macos_minos(exe.python_lib)))
    print(f"nex.spec: LSMinimumSystemVersion {MIN_MACOS} (from {_bootloader} and {exe.python_lib})")

    app = BUNDLE(
        coll,
        name="NEX.app",
        icon=str(PKG / "NEX.icns"),
        bundle_identifier="com.nexspeech.nex",
        version=VERSION,
        info_plist={
            "CFBundleName": "NEX",
            "CFBundleDisplayName": "NEX",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSMicrophoneUsageDescription": "NEX mendengarkan perintah suara Anda untuk mengganti slide. "
                                            "Suara diproses di laptop ini dan tidak disimpan.",
            "LSMinimumSystemVersion": MIN_MACOS,
            "NSHighResolutionCapable": True,
        },
    )
