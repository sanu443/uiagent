# Packs the release tests (release-tests\) into uiagent-tests.zip: one folder `uiagent-tests\` with run-tests.ps1 and GUIDE.md.
# The release (publish-release.ps1) puts it next to uiagent.exe and AGENT_MANUAL.md. Background: docs/release-tests.md.
# Usage: .\build-release-tests.ps1 [-Out dist\uiagent-tests.zip]. Prints the zip's path.
param([string]$Out = (Join-Path $PSScriptRoot "dist\uiagent-tests.zip"))
$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "release-tests"
$files = "run-tests.ps1", "GUIDE.md"
$stage = Join-Path ([IO.Path]::GetTempPath()) ("uiagent-tests-" + [guid]::NewGuid().ToString("N"))
$dir = Join-Path $stage "uiagent-tests"
New-Item -ItemType Directory -Force $dir | Out-Null
try {
    foreach ($f in $files) { Copy-Item -LiteralPath (Join-Path $src $f) -Destination $dir }
    $Out = [IO.Path]::GetFullPath($Out)
    New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
    if (Test-Path -LiteralPath $Out) { Remove-Item -LiteralPath $Out -Force }
    Add-Type -AssemblyName System.IO.Compression.FileSystem       # not Compress-Archive: a module PS 7's path can hide
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $Out)
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
}
$Out
