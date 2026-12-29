# Removes the installed app the way Windows' own settings do. Games and settings must stay.
$ErrorActionPreference = 'Stop'
$folder = "$env:LOCALAPPDATA\Programs\Chess Recorder"
New-Item -ItemType Directory -Force "$env:APPDATA\Chess Recorder\games" | Out-Null
Set-Content "$env:APPDATA\Chess Recorder\games\mine.pgn" '1. e4 e5'
Get-Process 'Chess Recorder' -ErrorAction SilentlyContinue | Stop-Process -Force
$entry = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' | Where-Object DisplayName -eq 'Chess Recorder'
Start-Process $entry.UninstallString.Trim('"') '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait
Start-Sleep 5
if (Test-Path "$folder\Chess Recorder.exe") { throw 'The app is still there' }
if (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Chess Recorder.lnk") { throw 'The shortcut is still there' }
if (-not (Test-Path "$env:APPDATA\Chess Recorder\games\mine.pgn")) { throw 'The games are gone' }
if (Test-Path $folder) { Get-ChildItem $folder -Recurse | Select-Object -First 9 FullName }
'Removing it works.'
