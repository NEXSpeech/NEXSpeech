; Inno Setup 6 script for NEX. Build: ISCC.exe /DAppVersion=0.3.0 packaging\nex.iss  (packaging\build_windows.ps1 does it)
; Expects dist\NEX (PyInstaller COLLECT name "NEX" in packaging\nex.spec) and writes dist\NEX-<version>-windows-setup.exe.
#ifndef AppVersion
  #error Pass the version: ISCC.exe /DAppVersion=0.3.0 packaging\nex.iss
#endif

[Setup]
AppName=NEX
AppVersion={#AppVersion}
AppPublisher=NEX
; A fixed id so a newer installer upgrades the installed copy instead of installing a second one.
AppId={{B6D0C3A2-5F1E-4C7B-9A38-2E4D7F0A91C5}
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\NEX
DefaultGroupName=NEX
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\NEX.exe
UninstallDisplayName=NEX
SetupIconFile=NEX.ico
; Paths in this script are relative to this file (packaging\), so the repo root is one level up.
OutputDir=..\dist
OutputBaseFilename=NEX-{#AppVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Buat ikon di Desktop"; GroupDescription: "Ikon tambahan:"; Flags: unchecked

[Files]
Source: "..\dist\NEX\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\NEX"; Filename: "{app}\NEX.exe"
Name: "{autodesktop}\NEX"; Filename: "{app}\NEX.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NEX.exe"; Description: "Jalankan NEX"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2KeyWow = 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Url = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

var
  DownloadPage: TDownloadWizardPage;

function PvIsInstalled(Root: Integer; const Key: String): Boolean;
var
  Pv: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Pv) and (Pv <> '') and (Pv <> '0.0.0.0');
end;

function WebView2Installed: Boolean;
begin
  Result := PvIsInstalled(HKCU, WebView2Key)
         or PvIsInstalled(HKLM, WebView2KeyWow)
         or PvIsInstalled(HKLM, WebView2Key);
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), SetupMessage(msgPreparingDesc), nil);
end;

{ Installs Microsoft's Evergreen Bootstrapper when WebView2 is missing. A failure here never fails the install:
  without WebView2, NEX shows a Windows message box at start-up ("NEX gagal memulai...", with the log path) instead
  of its window (nex/desktop.py treats a missing WebView2 runtime as a start-up failure). }
procedure InstallWebView2;
var
  Setup: String;
  ResultCode: Integer;
begin
  if WebView2Installed then
    Exit;
  DownloadPage.Clear;
  DownloadPage.Add(WebView2Url, 'MicrosoftEdgeWebview2Setup.exe', '');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
      Setup := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
      if not Exec(Setup, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
        Log('WebView2 bootstrapper did not start');
    except
      Log('WebView2 download failed: ' + GetExceptionMessage);
    end;
  finally
    DownloadPage.Hide;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    InstallWebView2;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('Hapus juga data NEX (naskah, riwayat sesi, pengaturan)?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{userappdata}\NEX'), True, True, True);
  end;
end;
