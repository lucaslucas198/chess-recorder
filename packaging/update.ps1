# Waits until the app is gone, however it was closed, and then runs the setup of the new version.
# The app starts this (chess_recorder/updates.py); it does what HELPER there does on a Mac.
param([int]$AppId, [string]$Folder, [string]$App, [string]$Setup)
$ErrorActionPreference = 'Stop'

function Stamp { if (Test-Path -LiteralPath $App) { $f = Get-Item -LiteralPath $App; "$($f.Length) $($f.LastWriteTimeUtc.Ticks)" } }
function Running { @(Get-Process | Where-Object { $_.Path -eq $App }) }

$was = Stamp
Wait-Process -Id $AppId -ErrorAction SilentlyContinue
$version = Join-Path $Folder 'version'
if (-not (Test-Path -LiteralPath $version)) { exit }
if ((Stamp) -ne $was) { exit }  # someone else has replaced the app meanwhile
$busy = Join-Path $Folder 'busy'
if (Test-Path -LiteralPath $busy) {
  if (Get-Process -Id ([int](Get-Content -LiteralPath $busy)) -ErrorAction SilentlyContinue) { exit }
}
Set-Content -LiteralPath $busy -Value $PID
Add-Content -LiteralPath (Join-Path $Folder 'tries') -Value (Get-Content -LiteralPath $version)
$reopen = Join-Path $Folder 'reopen'
$open = Test-Path -LiteralPath $reopen
Remove-Item -LiteralPath $reopen -ErrorAction SilentlyContinue
try {
  $again = Running  # it was opened again meanwhile
  if ($again) { $open = $true; $again | Stop-Process -Force; $again | Wait-Process -Timeout 10 }
  $log = Join-Path $Folder 'log.txt'
  $done = Start-Process -FilePath $Setup -Wait -PassThru -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$log`""
  Add-Content -LiteralPath (Join-Path $Folder 'ended') -Value $done.ExitCode
} finally {
  Remove-Item -LiteralPath $busy -ErrorAction SilentlyContinue
  if ($open) { Start-Process -FilePath $App }
}
