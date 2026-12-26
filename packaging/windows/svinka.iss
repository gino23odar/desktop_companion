[Setup]
AppId=SvinkaCompanionDesktop
AppName=Svinka Companion
AppVersion=1.0.0-rc.1
SetupIconFile=..\..\build\svinka.ico
DefaultDirName={localappdata}\Programs\Svinka Companion
DefaultGroupName=Svinka Companion
PrivilegesRequired=lowest
OutputDir=..\..\dist\installer
OutputBaseFilename=SvinkaCompanion-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\SvinkaCompanion.exe

[Files]
Source: "..\..\dist\SvinkaCompanion\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Svinka Companion"; Filename: "{app}\SvinkaCompanion.exe"
Name: "{group}\Uninstall Svinka Companion"; Filename: "{uninstallexe}"

[Registry]
; Remove only this app's login entry on uninstall; never enable it here.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "SvinkaCompanion"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\SvinkaCompanion.exe"; Description: "Launch Svinka Companion"; Flags: nowait postinstall skipifsilent unchecked
