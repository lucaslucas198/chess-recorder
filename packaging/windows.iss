; Makes the Windows download. Used by packaging/build_windows.ps1.
[Setup]
AppId={{7B0C0E53-3C1B-4B7E-9C54-6E1D2A6F8C19}
AppName=Chess Recorder
AppVersion={#Version}
AppVerName=Chess Recorder {#Version}
AppPublisherURL=https://github.com/lucaslucas198/chess-recorder
VersionInfoVersion={#Version}
DefaultDirName={autopf}\Chess Recorder
; For this user only, so that Windows never asks for an administrator, now or at an update.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
CloseApplications=force
RestartApplications=no
WizardStyle=modern
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Chess Recorder.exe
UninstallDisplayName=Chess Recorder
Compression=lzma2/max
SolidCompression=yes
SourceDir=.
OutputDir=..
OutputBaseFilename=Chess-Recorder-Windows

[Files]
Source: "..\dist\Chess Recorder\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Chess Recorder"; Filename: "{app}\Chess Recorder.exe"; AppUserModelID: "io.github.lucaslucas198.chess-recorder"
Name: "{autodesktop}\Chess Recorder"; Filename: "{app}\Chess Recorder.exe"; AppUserModelID: "io.github.lucaslucas198.chess-recorder"

[Run]
Filename: "{app}\Chess Recorder.exe"; Description: "Open Chess Recorder"; Flags: nowait postinstall skipifsilent
