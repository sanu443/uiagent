# Builds the release folder (uiagent.exe, uiagent-studio.exe, _internal\) from the pushed commit, zips it as uiagent.zip,
# tests exactly the staged files (the black-box suite and the release tests, from a clean folder) and only then puts them on
# GitHub as the rolling release `test-latest`, with uiagent-tests.zip, AGENT_MANUAL.md and SHA256SUMS.txt. The work PC
# downloads them by fixed URLs (AGENT_MANUAL.md, GET IT and RELEASE TESTS) and unpacks the zip into a folder of its own:
#   https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.zip
# Run at home after `git push`. Usage:
#   .\publish-release.ps1 [-Tag test-latest] [-SkipTests] [-AllowUnpushed] [-StageOnly] [-SkipGate] [-Llm]
#                         [-RequiredApps notepad-plus-plus,eclipse]
# -StageOnly builds, stages .release\, runs the gate and stops there: nothing is published (it implies -AllowUnpushed).
# -SkipTests skips the unit tests; -SkipGate skips the suite and the release tests (only with -StageOnly: never published).
# -Llm runs the LLM group with a real LLM (it costs the plan); without it the group runs on fakes (no LLM).
# The gate (release-gate.ps1) closed: .release\ is removed, nothing is staged. Close Notepad++, Notepad and Eclipse first:
# the release tests skip an app the user has open, and a required app skipped closes the gate.
# Needs: gh signed in with push rights to the repo. Background: docs/release.md.
param([string]$Tag = "test-latest", [switch]$SkipTests, [switch]$AllowUnpushed, [switch]$StageOnly, [switch]$SkipGate,
      [switch]$Llm, [string[]]$RequiredApps = @("notepad-plus-plus", "eclipse"))
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$git = @("-c", "safe.directory=$($PSScriptRoot -replace '\\', '/')")
$repo = "sanu443/uiagent"
if ($SkipGate -and -not $StageOnly) { throw "-SkipGate only with -StageOnly: a release is published only after the gate" }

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
    & py -3 tests/parallel.py -n 10 tests/unit -q --deselect tests/unit/test_mcp.py::test_stdio_server_process_handshake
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
# release tests, the manual, checksums of all of them.
$stage = Join-Path $PSScriptRoot ".release"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $stage | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem       # not Compress-Archive: a module PS 7's path can hide
[IO.Compression.ZipFile]::CreateFromDirectory($build, (Join-Path $stage "uiagent.zip"))
& "$PSScriptRoot\build-release-tests.ps1" -Out (Join-Path $stage "uiagent-tests.zip") | Out-Null
Copy-Item (Join-Path $PSScriptRoot "AGENT_MANUAL.md") $stage
$sums = Get-ChildItem $stage -File | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)" }
$sums | Set-Content -Encoding ascii (Join-Path $stage "SHA256SUMS.txt")

# 5. The gate: the staged files, copied to a clean folder and unpacked as the work PC does (RELEASE TESTS in the manual),
# pass the release tests and the black-box suite; release-gate.ps1 decides from their two reports. Closed: nothing staged.
if (-not $SkipGate) {
    $check = Join-Path $PSScriptRoot ("dist\release-check\" + (Get-Date).ToString("yyyyMMdd-HHmmss"))
    New-Item -ItemType Directory -Force $check | Out-Null
    Copy-Item (Join-Path $stage "*") $check
    foreach ($line in Get-Content (Join-Path $check "SHA256SUMS.txt")) {
        $hash, $name = $line -split "\s+", 2
        if ((Get-FileHash (Join-Path $check $name) -Algorithm SHA256).Hash.ToLower() -ne $hash) { throw "$name differs from SHA256SUMS.txt" }
    }
    & "$env:SystemRoot\System32\tar.exe" -xf (Join-Path $check "uiagent.zip") -C $check     # Windows' tar (Git's can't read a zip)
    Expand-Archive -Force (Join-Path $check "uiagent-tests.zip") $check
    $tested = Join-Path $check "uiagent.exe"
    $testedVersion = (& $tested --version) -join ""
    if ($testedVersion -ne $version) { throw "the unpacked uiagent.exe says '$testedVersion', the build '$version'" }

    Write-Host "Release tests on the staged files ($check)"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $check "uiagent-tests\run-tests.ps1") -Out (Join-Path $check "release-tests")
    Write-Host "Black-box suite on the staged build"
    $llmOption = if ($Llm) { "--llm" } else { "--llm-fake" }
    & py -3 tests/parallel.py -n 4 tests/blackbox -q -p no:cacheprovider --exe $tested --report (Join-Path $check "suite.json") $llmOption
    & "$PSScriptRoot\release-gate.ps1" -Suite (Join-Path $check "suite.json") -ReleaseTests (Join-Path $check "release-tests\report.json") `
        -Version $version -RequiredApps $RequiredApps | Tee-Object -Variable gate
    if ($LASTEXITCODE) {
        Remove-Item $stage -Recurse -Force
        throw "the gate is closed: nothing staged, nothing published. Reports and logs: $check"
    }
    $llmLine = @($gate | Where-Object { "$_" -like "LLM group:*" })[0]
    # Keep the reports (and the release tests' logs); drop the copy of the build.
    Remove-Item (Join-Path $check "_internal"), (Join-Path $check "release-tests\work") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $check "*.exe"), (Join-Path $check "*.zip") -Force -ErrorAction SilentlyContinue
} else {
    $llmLine = "LLM group: not run on this build (-SkipGate: neither the suite nor the release tests ran)"
}
if ($StageOnly) {
    Get-ChildItem $stage -File | ForEach-Object { "{0,-22} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }
    Write-Host $llmLine
    if ($SkipGate) { Write-Host "Staged $version in $stage, NOT gated (-SkipGate): never publish these files" }
    else { Write-Host "Staged $version in $stage, gate open (-StageOnly: nothing published)" }
    return
}

# 6. Replace the rolling release: the tag moves to this commit, the download URLs stay the same.
& gh release delete $Tag --repo $repo --yes --cleanup-tag 2>$null
$notes = "Rolling test build of $short ($version).`n`nGate: the black-box suite and the release tests passed on these files. $llmLine`n`nDownload on the work PC: see AGENT_MANUAL.md, sections GET IT and RELEASE TESTS."
& gh release create $Tag --repo $repo --target $sha --prerelease --title "test-latest ($short)" --notes $notes `
    (Get-ChildItem $stage -File).FullName
if ($LASTEXITCODE) { throw "gh release create failed" }

# 7. Download the zip back through its public URL, exactly as a PC will, and compare.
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
