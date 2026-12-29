# Installs or updates Chess Recorder on Windows: downloads the app, puts it in place for this
# user and opens it. Saved games and settings stay.
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'  # the bar makes old versions of PowerShell crawl
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
  $file = 'Chess-Recorder-Windows.exe'
  $from = 'https://github.com/lucaslucas198/chess-recorder/releases/latest/download'
  if ($env:CHESS_RECORDER_URL) { $from = $env:CHESS_RECORDER_URL }
  if (-not [Environment]::Is64BitOperatingSystem -or [Environment]::OSVersion.Version.Build -lt 17763) {
    Write-Host 'Chess Recorder needs 64-bit Windows 10 (version 1809) or newer.'; return
  }
  $setup = Join-Path ([IO.Path]::GetTempPath()) $file
  Write-Host 'Downloading Chess Recorder...'
  try { (New-Object Net.WebClient).DownloadFile("$from/$file", $setup) }
  catch { Write-Host "The download failed. Check your internet and run the same line again. ($_)"; return }
  Write-Host 'Installing...'
  $done = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
  Remove-Item -LiteralPath $setup -ErrorAction SilentlyContinue
  if ($done.ExitCode -ne 0) { Write-Host "It could not be installed (code $($done.ExitCode))."; return }
  $app = Join-Path $env:LOCALAPPDATA 'Programs\Chess Recorder\Chess Recorder.exe'
  Write-Host 'Done. You find Chess Recorder in the Start menu and on the desktop.'
  if ($env:CHESS_RECORDER_OPEN -ne 'no') { Start-Process -FilePath $app }
}
