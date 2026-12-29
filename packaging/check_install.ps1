# Installs what build_windows.ps1 made the way the README says, twice, and checks it.
$ErrorActionPreference = 'Stop'
$app = "$env:LOCALAPPDATA\Programs\Chess Recorder\Chess Recorder.exe"
$said = "$env:APPDATA\Chess Recorder\self-test.txt"
function SelfTest($program) {
  Remove-Item $said -ErrorAction SilentlyContinue
  $run = Start-Process $program '--self-test' -PassThru
  if (-not $run.WaitForExit(120000)) { $run | Stop-Process -Force; throw 'The self-test hangs' }
  Get-Content $said
  if ($run.ExitCode -ne 0) { throw "The self-test failed: $($run.ExitCode)" }
}
$env:CHESS_RECORDER_URL = 'file:///' + (Get-Location).Path.Replace('\', '/')
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1   # the old PowerShell every Windows has
Start-Sleep 8
if (-not (Get-Process 'Chess Recorder' -ErrorAction SilentlyContinue)) { throw 'It did not open' }
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1   # over the one that runs
Start-Sleep 8
$running = @(Get-Process 'Chess Recorder' -ErrorAction SilentlyContinue)
if ($running.Count -ne 1) { throw "Running after the second time: $($running.Count)" }
$running | Stop-Process -Force
Start-Sleep 2
if (Get-Process 'stockfish*' -ErrorAction SilentlyContinue) { throw 'Stockfish was left behind' }
foreach ($place in "$env:APPDATA\Microsoft\Windows\Start Menu\Programs", [Environment]::GetFolderPath('Desktop')) {
  if (-not (Test-Path "$place\Chess Recorder.lnk")) { throw "No shortcut in $place" }
}
SelfTest $app
# A user name with letters that old Windows programs trip over.
$odd = Join-Path $env:RUNNER_TEMP ('J' + [char]0xF3 + 'zef ' + [char]0x674E)
Copy-Item (Split-Path $app) $odd -Recurse
SelfTest "$odd\Chess Recorder.exe"
Remove-Item $odd -Recurse -Force
'The install works.'
