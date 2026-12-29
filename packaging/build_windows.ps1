# Builds the Windows download, Chess-Recorder-Windows.exe, in the main folder.
# Needs requirements.txt, pyinstaller, pillow, Inno Setup 6, and Stockfish in engine/ (init/setup.py).
param([string]$Version = '')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
if (-not $Version) { $Version = [regex]::Match((Get-Content chess_recorder/__init__.py -Raw), '__version__ = "(.+?)"').Groups[1].Value }

pyinstaller --noconfirm --log-level WARN packaging/windows.spec
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$app = 'dist/Chess Recorder'
foreach ($library in 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll') {  # not every Windows has them
  if (-not (Get-ChildItem $app -Recurse -Filter $library)) { throw "$library is missing" }
}
$stockfish = Get-ChildItem engine -Recurse -Filter 'stockfish*.exe' | Select-Object -First 1
New-Item -ItemType Directory -Force "$app/_internal/engine" | Out-Null
Copy-Item $stockfish.FullName "$app/_internal/engine/stockfish.exe"

$inno = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
& $inno /Qp "/DVersion=$Version" packaging/windows.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
Get-Item Chess-Recorder-Windows.exe | Format-List Name, Length
