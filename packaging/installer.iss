; MagnetStudio – Windows installer (Inno Setup 6). Built by the CI workflow after PyInstaller:
;   iscc /DMyAppVersion=1.0.0b1 /DMyNumVersion=1.0.0.1 packaging\installer.iss
;   → dist\MagnetStudio-Setup-Windows.exe
;
; - Per user, no administrator rights: %LOCALAPPDATA%\Programs\MagnetStudio (an event laptop / a work PC
;   where installing "for all users" is blocked still works). "Install for all users" is offered as an option.
; - Hebrew wizard (English if the system asks for it). Start menu + desktop shortcuts, "Apps & features" entry.
; - Installing a newer version over an older one: closes MagnetStudio if it is running, replaces the program
;   files (the old _internal folder is removed first – no stale library from the previous version).
; - The user's data – settings, frames, fonts, print history, logs – lives elsewhere
;   (%LOCALAPPDATA%\MagnetStudio, paths.py) and is never touched by installing, upgrading or uninstalling.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef MyNumVersion
  #define MyNumVersion "0.0.0.0"
#endif

[Setup]
AppId={{6F1C2B7E-4A0D-4C55-9E2B-8D3A51F0C7A4}
AppName=MagnetStudio
AppVersion={#MyAppVersion}
AppVerName=MagnetStudio {#MyAppVersion}
AppPublisher=Gpzboy – Shahar Levi Gonen
VersionInfoVersion={#MyNumVersion}
VersionInfoProductVersion={#MyNumVersion}
VersionInfoDescription=MagnetStudio installer
DefaultDirName={autopf}\MagnetStudio
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=MagnetStudio-Setup-Windows
SetupIconFile=icons\MagnetStudio.ico
UninstallDisplayIcon={app}\MagnetStudio.exe
UninstallDisplayName=MagnetStudio
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "hebrew"; MessagesFile: "compiler:Languages\Hebrew.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; a previous version's libraries – the new ones are copied below
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\MagnetStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\MagnetStudio"; Filename: "{app}\MagnetStudio.exe"
Name: "{autodesktop}\MagnetStudio"; Filename: "{app}\MagnetStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MagnetStudio.exe"; Description: "{cm:LaunchProgram,MagnetStudio}"; Flags: nowait postinstall skipifsilent
