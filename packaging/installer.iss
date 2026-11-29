; Inno Setup 6 script for the Presence Watchdog installer.
; Built by packaging\build.ps1, which passes AppVersion and SourceDir:
;   ISCC.exe /DAppVersion=0.4.0 /DSourceDir=...\build\Presence Watchdog installer.iss
;
; Per-user install: no administrator rights, nothing outside the user's profile.
; Start with Windows is NOT set up here; it is a switch in the app, after training.

#ifndef AppVersion
  #error AppVersion is not defined (run packaging\build.ps1)
#endif
#ifndef SourceDir
  #error SourceDir is not defined (run packaging\build.ps1)
#endif

#define AppName "Presence Watchdog"
#define AppExe "PresenceWatchdog.exe"

[Setup]
AppId={{6F1E2A51-3C7B-4E2D-9C1A-5B7D2E8F4A10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=aljaz77
AppPublisherURL=https://github.com/aljaz77/presence-watchdog
AppSupportURL=https://github.com/aljaz77/presence-watchdog/issues
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
; Asks to close a running watchdog or app first (rule: stopping protection is the
; owner's step, with the Windows Hello check).
; /DNoAppMutex is only for test builds of the installer itself (see TESTING.md).
#ifndef NoAppMutex
AppMutex=Local\PresenceWatchdog.Instance,Local\PresenceWatchdog.Gui
#endif
CloseApplications=no
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=PresenceWatchdog-{#AppVersion}-setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Same file name the app uses for its own shortcut switches (startup.py).
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Shortcuts the app may have made (start with Windows, desktop, Start menu) would
  point at a removed program. Delete only those that point into this install:
  a copy run from source may own a shortcut with the same name. }
procedure DeleteOwnShortcut(Path: String);
var
  Shell, Link: Variant;
  Target: String;
begin
  if not FileExists(Path) then
    exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Link := Shell.CreateShortcut(Path);
    Target := Link.TargetPath;
  except
    exit;
  end;
  if Pos(Lowercase(AddBackslash(ExpandConstant('{app}'))), Lowercase(Target)) = 1 then
    DeleteFile(Path);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    DeleteOwnShortcut(ExpandConstant('{userstartup}\{#AppName}.lnk'));
    DeleteOwnShortcut(ExpandConstant('{userdesktop}\{#AppName}.lnk'));
    DeleteOwnShortcut(ExpandConstant('{userprograms}\{#AppName}.lnk'));
  end;
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
  begin
    Data := ExpandConstant('{localappdata}\{#AppName}');
    if DirExists(Data) then
      if MsgBox('Also delete your face profile, settings and logs?' + #13#10#13#10 +
                Data + #13#10#13#10 +
                'Choose No to keep them for a later reinstall.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Data, True, True, True);
  end;
end;
