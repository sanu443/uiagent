# Builds dist\uiagent.exe: uiagent, Studio and pywinauto in one file, no Python needed on the target PC.
# PyInstaller lives only in .build-venv (a build tool, not a uiagent dependency). Usage: .\build-exe.ps1 [-Python 3.15]
param([string]$Python = "3.15")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".build-venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
    & py "-$Python" -m venv $venv
    if ($LASTEXITCODE) { throw "creating .build-venv failed" }
}
& $py -m pip install --quiet --upgrade pip pyinstaller "pywinauto>=0.6.8"
if ($LASTEXITCODE) { throw "pip install failed" }

# The UIA bridge ships inside the exe already built (it is compiled with csc.exe on first use otherwise).
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File uiagent\explore\uia_bridge\build.ps1
if ($LASTEXITCODE -or -not (Test-Path uiagent\explore\uia_bridge\bridge.exe)) { throw "building bridge.exe failed" }

$entry = Join-Path $venv "uiagent_entry.py"
"import sys`nfrom uiagent.__main__ import main`nsys.exit(main())" | Set-Content -Encoding utf8 $entry

& $py -m PyInstaller --noconfirm --clean --onefile --console --name uiagent `
    --paths $PSScriptRoot `
    --collect-submodules uiagent --collect-submodules pywinauto --collect-submodules comtypes `
    --add-data "$PSScriptRoot\uiagent\studio\static;uiagent\studio\static" `
    --add-data "$PSScriptRoot\uiagent\studio\sample;uiagent\studio\sample" `
    --add-data "$PSScriptRoot\uiagent\explore\uia_bridge;uiagent\explore\uia_bridge" `
    --specpath build --workpath build\pyinstaller --distpath dist `
    $entry
if ($LASTEXITCODE) { throw "PyInstaller failed" }
Write-Host "Built $(Join-Path $PSScriptRoot 'dist\uiagent.exe')"
