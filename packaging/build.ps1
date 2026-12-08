# Builds packaging\Output\NetScreen-Setup-<version>.exe
#
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-Version 1.0.0] [-WithDemos]
#
# Needs: .venv with app\requirements.txt and pyinstaller, Inno Setup 6, app\model\model.joblib.
# -WithDemos puts the .pcapng files of data\raw into the installer for the Demo tab.
param(
    [string]$Version = "1.0.0",
    [switch]$WithDemos
)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 (ISCC.exe) not found." }

& $python -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $here "dist") --workpath (Join-Path $here "build") `
    (Join-Path $here "netscreen.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$isccArgs = @("/DAppVersion=$Version")
if ($WithDemos) { $isccArgs += "/DWithDemos" }
& $iscc @isccArgs (Join-Path $here "netscreen.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed." }

Get-Item (Join-Path $here "Output\NetScreen-Setup-$Version.exe")
