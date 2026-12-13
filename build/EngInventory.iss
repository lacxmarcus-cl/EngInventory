; Inno Setup script  ->  produces Output\EngInventory_Setup_1.0.0.exe
; Build:  ISCC.exe build\EngInventory.iss   (after PyInstaller has produced dist\EngInventory)
#define MyAppName "EngInventory"
#define MyAppVersion "1.0.0"

[Setup]
AppId={{B4F2C6E1-5A3D-4E7B-9C21-0A1B2C3D4E5F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=School of Engineering
DefaultDirName={autopf}\EngInventory
DefaultGroupName=EngInventory
OutputDir=..\Output
OutputBaseFilename=EngInventory_Setup_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\EngInventory.exe

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "..\dist\EngInventory\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\EngInventory"; Filename: "{app}\EngInventory.exe"
Name: "{group}\Uninstall EngInventory"; Filename: "{uninstallexe}"
Name: "{autodesktop}\EngInventory"; Filename: "{app}\EngInventory.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\EngInventory.exe"; Description: "Launch EngInventory"; Flags: nowait postinstall skipifsilent

; NOTE: user data lives in %LOCALAPPDATA%\EngInventory and is intentionally NOT removed on uninstall.
