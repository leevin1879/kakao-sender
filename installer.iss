; Inno Setup script for Kakao Sender (per-user installer, no UAC).
; Wraps the PyInstaller onefile dist\KakaoSender.exe into KakaoSenderSetup.exe.
; Build: "C:\Users\User\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer.iss
; Version is passed by build script:  ISCC /DAppVer=1.0.51 installer.iss

#ifndef AppVer
  #define AppVer "1.0.79"
#endif

[Setup]
; Fixed AppId so upgrades/uninstall are tracked consistently across versions.
AppId={{7F1C4E4D-2A3B-4C9E-9E2A-1879CAFE0051}
AppName=Kakao Sender
AppVersion={#AppVer}
AppVerName=Kakao Sender {#AppVer}
AppPublisher=일팔칠구강남에이아이스쿨주식회사
AppPublisherURL=https://members.1879.co.kr
AppSupportURL=https://members.1879.co.kr
AppUpdatesURL=https://members.1879.co.kr/kakao-sender
VersionInfoVersion={#AppVer}.0
VersionInfoCompany=일팔칠구강남에이아이스쿨주식회사
VersionInfoDescription=1879 Kakao Sender Setup
VersionInfoCopyright=Copyright (C) 2026 일팔칠구강남에이아이스쿨주식회사
DefaultDirName={localappdata}\Programs\KakaoSender
DisableProgramGroupPage=yes
DisableDirPage=yes
; Per-user install: no admin/UAC prompt, and the app can self-update (OTA) in place.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist_installer
OutputBaseFilename=KakaoSenderSetup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\KakaoSender.exe
UninstallDisplayName=Kakao Sender
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "dist\KakaoSender.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "certs\1879_CodeSign.cer"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Kakao Sender"; Filename: "{app}\KakaoSender.exe"
Name: "{autodesktop}\Kakao Sender"; Filename: "{app}\KakaoSender.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KakaoSender"; ValueData: """{app}\KakaoSender.exe"" --autostart"; Flags: uninsdeletevalue

[Run]
Filename: "{sys}\certutil.exe"; Parameters: "-user -f -addstore TrustedPublisher ""{app}\1879_CodeSign.cer"""; Flags: runhidden waituntilterminated; StatusMsg: "Registering publisher certificate..."
Filename: "{sys}\schtasks.exe"; Parameters: "/Create /F /SC MINUTE /MO 10 /TN ""KakaoSenderWatchdog"" /TR ""\""{app}\KakaoSender.exe\"" --autostart"""; Flags: runhidden waituntilterminated; StatusMsg: "Registering background auto-recovery..."
Filename: "{app}\KakaoSender.exe"; Description: "Launch Kakao Sender"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""KakaoSenderWatchdog"""; Flags: runhidden waituntilterminated; RunOnceId: "DelWatchdogTask"

[UninstallDelete]
; Remove the self-update backup left next to the exe, if any.
Type: files; Name: "{app}\KakaoSender.backup.exe"

[Code]
function InitializeSetup(): Boolean;
var
  ErrorCode: Integer;
begin
  // Kill KakaoSender if running when setup starts
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im KakaoSender.exe', '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
  Sleep(300);
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ErrorCode: Integer;
begin
  // Kill KakaoSender again right before files are copied to guarantee file is unlocked
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im KakaoSender.exe', '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
  Sleep(300);
  Result := '';
end;
