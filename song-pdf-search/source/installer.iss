; Windows installer for Song PDF Search (Inno Setup). Installs for the current user,
; so it doesn't ask for an administrator password.
#ifndef AppVersion
  #define AppVersion "1.0"
#endif

[Setup]
AppId={{B41D7F0E-52C6-4B8A-9E37-5D20C8A1F6B3}
AppName=Song PDF Search
AppVersion={#AppVersion}
AppVerName=Song PDF Search {#AppVersion}
AppPublisher=BlindRyan
AppPublisherURL=https://blindryan.github.io
DefaultDirName={autopf}\Song PDF Search
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=out
OutputBaseFilename=Song-PDF-Search-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Song PDF Search.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=classic
CloseApplications=yes

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the &desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Song PDF Search\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Song PDF Search"; Filename: "{app}\Song PDF Search.exe"
Name: "{autodesktop}\Song PDF Search"; Filename: "{app}\Song PDF Search.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Song PDF Search.exe"; Description: "&Open Song PDF Search now"; Flags: nowait postinstall skipifsilent
