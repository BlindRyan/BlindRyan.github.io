; Windows installer for AV Utility (Inno Setup). Installs for the current user,
; so it doesn't ask for an administrator password.
#ifndef AppVersion
  #define AppVersion "1.3"
#endif

[Setup]
AppId={{6E0B7C52-3E0B-4E57-9C55-A0C7B1D2E3F4}
AppName=AV Utility
AppVersion={#AppVersion}
AppVerName=AV Utility {#AppVersion}
AppPublisher=BlindRyan
AppPublisherURL=https://blindryan.github.io/av-utility.html
DefaultDirName={autopf}\AV Utility
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=out
OutputBaseFilename=AV-Utility-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\AV Utility.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=classic
CloseApplications=yes

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the &desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\AV Utility\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\AV Utility"; Filename: "{app}\AV Utility.exe"
Name: "{autodesktop}\AV Utility"; Filename: "{app}\AV Utility.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AV Utility.exe"; Description: "&Open AV Utility now"; Flags: nowait postinstall skipifsilent
