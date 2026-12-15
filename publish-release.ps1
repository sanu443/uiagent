# Builds uiagent.exe from the pushed commit and puts it on GitHub as the rolling release `test-latest`, with
# AGENT_MANUAL.md and SHA256SUMS.txt. The work PC downloads them by fixed URLs (AGENT_MANUAL.md, "Get it"):
#   https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.exe
# Run at home after `git push`. Usage: .\publish-release.ps1 [-Tag test-latest] [-SkipTests] [-AllowUnpushed]
# Needs: gh signed in with push rights to the repo. Background: docs/release.md.
param([string]$Tag = "test-latest", [switch]$SkipTests, [switch]$AllowUnpushed)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$git = @("-c", "safe.directory=$($PSScriptRoot -replace '\\', '/')")
$repo = "sanu443/uiagent"

# 1. The release must be a commit everyone can see: clean tree, HEAD pushed to origin.
& git @git fetch --quiet origin
$sha = (& git @git rev-parse HEAD).Trim()
$short = (& git @git rev-parse --short HEAD).Trim()
if (-not $AllowUnpushed) {
    if (& git @git status --porcelain) { throw "uncommitted changes: commit and push first (or -AllowUnpushed)" }
    $branch = (& git @git rev-parse --abbrev-ref HEAD).Trim()
    $remote = (& git @git rev-parse "origin/$branch" 2>$null)
    if ("$remote".Trim() -ne $sha) { throw "HEAD $short is not pushed to origin/${branch}: git push first (or -AllowUnpushed)" }
}

# 2. Unit tests (no GUI). The stdio handshake test lists real windows, which a remote session may not have.
if (-not $SkipTests) {
    & py -3 -m pytest tests/unit -q --deselect tests/unit/test_mcp.py::test_stdio_server_process_handshake
    if ($LASTEXITCODE) { throw "unit tests failed" }
}

# 3. Build, then check the exe runs and says which commit it is.
& "$PSScriptRoot\build-exe.ps1"
$exe = Join-Path $PSScriptRoot "dist\uiagent.exe"
$version = (& $exe --version) -join ""
if ($LASTEXITCODE -or $version -notmatch [regex]::Escape($short)) { throw "uiagent.exe --version says '$version', expected $short" }
& $exe report --help | Out-Null
if ($LASTEXITCODE) { throw "uiagent.exe report --help failed" }

# 4. Stage the assets: exe, manual, checksums.
$stage = Join-Path $PSScriptRoot ".release"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $stage | Out-Null
Copy-Item $exe, (Join-Path $PSScriptRoot "AGENT_MANUAL.md") $stage
$sums = Get-ChildItem $stage -File | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)" }
$sums | Set-Content -Encoding ascii (Join-Path $stage "SHA256SUMS.txt")

# 5. Replace the rolling release: the tag moves to this commit, the download URLs stay the same.
& gh release delete $Tag --repo $repo --yes --cleanup-tag 2>$null
$notes = "Rolling test build of $short ($version).`n`nDownload on the work PC: see AGENT_MANUAL.md, section GET IT."
& gh release create $Tag --repo $repo --target $sha --prerelease --title "test-latest ($short)" --notes $notes `
    (Get-ChildItem $stage -File).FullName
if ($LASTEXITCODE) { throw "gh release create failed" }

# 6. Download the exe back through the public URL, exactly as the work PC will, and compare.
$check = Join-Path $env:TEMP "uiagent-release-check.exe"
for ($i = 1; $i -le 5; $i++) {
    & curl.exe -fsSL -o $check "https://github.com/$repo/releases/download/$Tag/uiagent.exe"
    if (-not $LASTEXITCODE) { break }
    Start-Sleep -Seconds (3 * $i)
}
if ((Get-FileHash $check).Hash -ne (Get-FileHash $exe).Hash) { throw "the downloaded exe differs from the built one" }
Remove-Item $check
Write-Host "Published $Tag = $version"
Write-Host "https://github.com/$repo/releases/tag/$Tag"
