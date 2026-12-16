# Builds the release folder (uiagent.exe, uiagent-studio.exe, _internal\) from the pushed commit, zips it as uiagent.zip
# and puts it on GitHub as the rolling release `test-latest`, with AGENT_MANUAL.md and SHA256SUMS.txt. The work PC downloads
# the zip and the manual by fixed URLs (AGENT_MANUAL.md, GET IT) and unpacks the zip into a folder of its own:
#   https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.zip
# Run at home after `git push`. Usage: .\publish-release.ps1 [-Tag test-latest] [-SkipTests] [-AllowUnpushed] [-StageOnly]
# -StageOnly builds, checks and stages .release\ and stops there: nothing is published (it implies -AllowUnpushed).
# Needs: gh signed in with push rights to the repo. Background: docs/release.md.
param([string]$Tag = "test-latest", [switch]$SkipTests, [switch]$AllowUnpushed, [switch]$StageOnly)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$git = @("-c", "safe.directory=$($PSScriptRoot -replace '\\', '/')")
$repo = "sanu443/uiagent"

# 1. The release must be a commit everyone can see: clean tree, HEAD pushed to origin.
& git @git fetch --quiet origin
$sha = (& git @git rev-parse HEAD).Trim()
$short = (& git @git rev-parse --short HEAD).Trim()
if (-not ($AllowUnpushed -or $StageOnly)) {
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

# 3. Build, then check both exes run and say which commit they are, and which exe: the same line but `exe` / `studio exe`.
& "$PSScriptRoot\build-exe.ps1"
$build = Join-Path $PSScriptRoot "dist\uiagent"
$exe = Join-Path $build "uiagent.exe"
$studio = Join-Path $build "uiagent-studio.exe"
$version = (& $exe --version) -join ""
if ($LASTEXITCODE -or $version -notmatch [regex]::Escape($short)) { throw "uiagent.exe --version says '$version', expected $short" }
$studioVersion = (& $studio --version | Out-String).Trim()      # a window program: PowerShell waits only when piped
if ($studioVersion -ne ($version -replace '\(exe, built ', '(studio exe, built ')) {
    throw "uiagent-studio.exe --version says '$studioVersion', expected the line of uiagent.exe ('$version') with 'studio exe'"
}
& $exe report --help | Out-Null
if ($LASTEXITCODE) { throw "uiagent.exe report --help failed" }

# 4. Stage the assets: the build folder as one zip (its files at the top: unpacked into a folder, uiagent.exe is in it), the
# manual, checksums of all of them.
$stage = Join-Path $PSScriptRoot ".release"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $stage | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem       # not Compress-Archive: a module PS 7's path can hide
[IO.Compression.ZipFile]::CreateFromDirectory($build, (Join-Path $stage "uiagent.zip"))
# Ticket 11 (exe-blackbox-tests): the release tests, uiagent-tests.zip (built by ticket 12's script), join the assets here,
# and the suite runs on the staged files before step 5.
Copy-Item (Join-Path $PSScriptRoot "AGENT_MANUAL.md") $stage
$sums = Get-ChildItem $stage -File | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)" }
$sums | Set-Content -Encoding ascii (Join-Path $stage "SHA256SUMS.txt")
if ($StageOnly) {
    Get-ChildItem $stage -File | ForEach-Object { "{0,-22} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }
    Write-Host "Staged $version in $stage (-StageOnly: nothing published)"
    return
}

# 5. Replace the rolling release: the tag moves to this commit, the download URLs stay the same.
& gh release delete $Tag --repo $repo --yes --cleanup-tag 2>$null
$notes = "Rolling test build of $short ($version).`n`nDownload on the work PC: see AGENT_MANUAL.md, section GET IT."
& gh release create $Tag --repo $repo --target $sha --prerelease --title "test-latest ($short)" --notes $notes `
    (Get-ChildItem $stage -File).FullName
if ($LASTEXITCODE) { throw "gh release create failed" }

# 6. Download the zip back through its public URL, exactly as a PC will, and compare.
foreach ($built in @((Join-Path $stage "uiagent.zip"))) {
    $name = Split-Path $built -Leaf
    $check = Join-Path $env:TEMP "uiagent-release-check-$name"
    for ($i = 1; $i -le 5; $i++) {
        & curl.exe -fsSL -o $check "https://github.com/$repo/releases/download/$Tag/$name"
        if (-not $LASTEXITCODE) { break }
        Start-Sleep -Seconds (3 * $i)
    }
    if ((Get-FileHash $check).Hash -ne (Get-FileHash $built).Hash) { throw "the downloaded $name differs from the built one" }
    Remove-Item $check
}
Write-Host "Published $Tag = $version"
Write-Host "https://github.com/$repo/releases/tag/$Tag"
