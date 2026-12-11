<#
Build NEX for Windows: dist\NEX (PyInstaller) and dist\NEX-<version>-windows-setup.exe (Inno Setup).

    pwsh packaging\build_windows.ps1                    # version = __version__ in nex\__init__.py
    pwsh packaging\build_windows.ps1 -Version 0.3.0-rc1 # installer version (CI passes the tag without its "v")

Needs: Python 3.10 as `python` on PATH, Visual Studio C++ build tools (PyInstaller's bootloader is compiled),
Inno Setup 6 (ISCC.exe), and the internet (pip, the model download).
PowerShell does not stop on a failing native command by itself, so each one runs through Invoke-Checked.
#>
param([string]$Version = "")

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Higher than the Mac limit (170 MB): on Windows ctranslate2.dll alone is 65 MB (its CUDA kernels are built in),
# and the app carries .NET (pythonnet) and the WebView2 DLLs. The first real build was 223 MB.
$LimitMB = 240
$Dist = Join-Path $Root 'dist\NEX'
$Exe = Join-Path $Dist 'NEX.exe'

function Step($msg) { Write-Host "`n==> $msg" }
function Die($msg) { Write-Host "`nbuild_windows: ERROR: $msg" -ForegroundColor Red; exit 1 }

# Run a native command and stop if it exits non-zero ($ErrorActionPreference does not cover native commands).
function Invoke-Checked {
    param([string]$What, [scriptblock]$Cmd)
    & $Cmd
    if ($LASTEXITCODE -ne 0) { Die "$What failed (exit code $LASTEXITCODE)" }
}

$initPy = Get-Content -Raw (Join-Path $Root 'nex\__init__.py')
if ($initPy -notmatch '(?m)^__version__ = "([^"]+)"') { Die 'could not read __version__ from nex\__init__.py' }
if (-not $Version) { $Version = $Matches[1] }
$Installer = Join-Path $Root "dist\NEX-$Version-windows-setup.exe"
Write-Host "Building NEX $Version -> $Installer"

# 1. A clean build venv, then PyInstaller compiled from source (PYINSTALLER_COMPILE_BOOTLOADER=1).
Step '1/9 PyInstaller from source (build\venv)'
if (Test-Path 'build\venv') { Remove-Item -Recurse -Force 'build\venv' }
Invoke-Checked 'python -m venv' { python -m venv build\venv }
$Py = Join-Path $Root 'build\venv\Scripts\python.exe'
$env:PYINSTALLER_COMPILE_BOOTLOADER = '1'
Invoke-Checked 'pip install pyinstaller (from source)' {
    & $Py -m pip install --disable-pip-version-check -c packaging\constraints.txt --no-binary pyinstaller pyinstaller
}
Invoke-Checked 'pyinstaller --version' { & $Py -m PyInstaller --version }

# 2. Runtime dependencies only, pinned by packaging\constraints.txt (the versions of the tested Mac build; the
#    Windows-only ones, pythonnet and its dependencies, are not pinned there).
Step '2/9 Runtime dependencies'
Invoke-Checked 'pip install -r requirements.txt' {
    & $Py -m pip install --disable-pip-version-check -c packaging\constraints.txt -r requirements.txt
}

# 3. The bundled model.
Step '3/9 Model (packaging\models\tiny)'
Invoke-Checked 'fetch_model.py' { & $Py packaging\fetch_model.py }

# 4. The icon: the logo padded to a white square, at the usual Windows sizes. Pillow is installed only here.
Step '4/9 Icon (packaging\NEX.ico)'
Invoke-Checked 'pip install pillow' { & $Py -m pip install --disable-pip-version-check pillow }
$iconScript = @'
from PIL import Image

logo = Image.open("frontend/logo.png").convert("RGBA")
side = int(max(logo.size) * 1.1)
square = Image.new("RGBA", (side, side), (255, 255, 255, 255))
square.paste(logo, ((side - logo.width) // 2, (side - logo.height) // 2), logo)
square = square.resize((256, 256), Image.LANCZOS)
square.save("packaging/NEX.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("packaging/NEX.ico")
'@
Invoke-Checked 'make NEX.ico' { $iconScript | & $Py - }
Invoke-Checked 'uninstall pillow' { & $Py -m pip uninstall -y pillow }
if (-not (Test-Path 'packaging\NEX.ico')) { Die 'packaging\NEX.ico was not created' }

# 5. PyInstaller.
Step '5/9 PyInstaller'
if (Test-Path 'dist\NEX') { Remove-Item -Recurse -Force 'dist\NEX' }
Invoke-Checked 'PyInstaller' { & $Py -m PyInstaller packaging\nex.spec --noconfirm --clean }
if (-not (Test-Path $Exe)) { Die "PyInstaller did not produce $Exe" }

# 6. The WebView2 / pythonnet pieces must be inside the bundle, or the window cannot open on a clean PC. All of them.
Step '6/9 Bundled native libraries'
$required = @('Python.Runtime.dll', 'Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll',
              'WebView2Loader.dll')
$bundled = @(Get-ChildItem -Path $Dist -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object Name)
$missing = @($required | Where-Object { $_ -notin $bundled })
if ($missing.Count -gt 0) { Die "missing under ${Dist}: $($missing -join ', ')" }
Write-Host "found $($required -join ', ')"

# 7. Smoke test. NEX.exe is a windowed program: Start-Process -Wait is what makes PowerShell wait for it.
#    --smoke uses a fresh %TEMP%\nex-smoke-* folder (never %APPDATA%\NEX), deleted on success and kept on failure.
Step '7/9 Smoke test'
$p = Start-Process -FilePath $Exe -ArgumentList '--smoke' -Wait -PassThru -NoNewWindow
if ($p.ExitCode -ne 0) {
    $smokeDir = Get-ChildItem -Path $env:TEMP -Directory -Filter 'nex-smoke-*' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($smokeDir) {
        $log = Join-Path $smokeDir.FullName 'logs\nex.log'
        if (Test-Path $log) { Write-Host "--- $log (last 40 lines) ---"; Get-Content $log -Tail 40 }
    }
    Die "NEX.exe --smoke failed (exit code $($p.ExitCode))"
}
Write-Host 'smoke: ok'

# 8. Size.
Step '8/9 Size'
$bytes = (Get-ChildItem -Path $Dist -Recurse -File | Measure-Object -Property Length -Sum).Sum
$sizeMB = [math]::Ceiling($bytes / 1MB)
Write-Host 'Largest files:'
Get-ChildItem -Path $Dist -Recurse -File | Sort-Object Length -Descending | Select-Object -First 10 |
    ForEach-Object { Write-Host ('{0,6:N1} MB  {1}' -f ($_.Length / 1MB), $_.FullName.Substring($Dist.Length + 1)) }
if ($sizeMB -gt $LimitMB) { Die "$Dist is $sizeMB MB, over the $LimitMB MB limit" }
Write-Host "$sizeMB MB <= $LimitMB MB: ok"

# 9. The installer.
Step '9/9 Installer (Inno Setup)'
$cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
$iscc = if ($cmd) { $cmd.Source } else { $null }
if (-not $iscc) {
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) { Die 'ISCC.exe (Inno Setup 6) not found. Install it: choco install innosetup -y' }
Invoke-Checked 'ISCC' { & $iscc "/DAppVersion=$Version" packaging\nex.iss }
if (-not (Test-Path $Installer)) { Die "Inno Setup did not produce $Installer" }

Write-Host "`nDone: $Installer ($sizeMB MB app)"
