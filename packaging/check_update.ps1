# Lets the installed app update itself to pretend versions, on a test computer.
# Usage: packaging/check_update.ps1   (after build_windows.ps1 and installing what it made)
$ErrorActionPreference = 'Stop'
$file = 'Chess-Recorder-Windows.exe'
$app = "$env:LOCALAPPDATA\Programs\Chess Recorder\Chess Recorder.exe"
$home2 = "$env:APPDATA\Chess Recorder"
$work = Join-Path $env:RUNNER_TEMP 'pretend'
$inno = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
function Version { (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' | Where-Object DisplayName -eq 'Chess Recorder').DisplayVersion }
function Running { @(Get-Process 'Chess Recorder' -ErrorAction SilentlyContinue) }
function Until($seconds, [scriptblock]$what) { foreach ($i in 1..($seconds * 2)) { if (& $what) { return $true }; Start-Sleep -Milliseconds 500 }; $false }

function Round($version, $close, $open) {
  Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory $work | Out-Null
  & $inno /Qp "/DVersion=$version" "/O$work" packaging/windows.iss
  $path = (Join-Path $work $file).Replace('\', '/')
  $sum = (Get-FileHash $path -Algorithm SHA256).Hash.ToLower()
  @{ tag_name = "v$version"; assets = @(@{ name = $file; browser_download_url = "file:///$path"; digest = "sha256:$sum" }) } |
    ConvertTo-Json -Depth 4 | Set-Content -Encoding ascii (Join-Path $work 'latest')
  $env:CHESS_RECORDER_LATEST = 'file:///' + (Join-Path $work 'latest').Replace('\', '/')
  "before: $(Version)"
  if (-not (Running)) { Start-Process $app }
  $note = "$home2\update\version"  # it may still hold the one before
  if (-not (Until 90 { (Test-Path $note) -and (Get-Content $note) -eq $version })) { throw 'It never fetched the new version' }
  Start-Sleep 4
  if ($open) { New-Item "$home2\update\reopen" -ItemType File | Out-Null }
  if ($close -eq 'kill') { Running | Stop-Process -Force } else { Running | ForEach-Object { $_.CloseMainWindow() } | Out-Null }
  if (-not (Until 20 { -not (Running) -or (Version) -eq $version })) { throw 'It did not close' }
  $there = Until 120 { (Version) -eq $version -and -not (Test-Path "$home2\update\busy") }
  Get-ChildItem "$home2\update" | Format-Table Name, Length | Out-String
  "after: $(Version)"
  if (-not $there) { Get-Content "$home2\update\log.txt" -Tail 40; throw 'The new version was not put in place' }
  Start-Sleep 5
  if ([bool](Running) -ne $open) { throw "open again: wanted $open, running: $([bool](Running))" }
}
New-Item -ItemType Directory -Force "$home2\data" | Out-Null
Running | Stop-Process -Force
Round '99.0' 'close' $false
Round '99.1' 'kill' $true
Running | Stop-Process -Force
Remove-Item "$home2\update" -Recurse -Force
'The update works.'
