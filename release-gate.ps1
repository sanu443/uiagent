<#
The release gate: may this build be published? Reads the two reports of the build that publish-release.ps1 staged and
tested: the black-box suite's JSON (`pytest tests/blackbox --report FILE`) and the release tests' report.json
(release-tests/run-tests.ps1). Prints what it found and one last line, GATE: OPEN or GATE: CLOSED. Guide: docs/release.md,
"The gate".

  .\release-gate.ps1 -Suite FILE -ReleaseTests FILE -Version LINE [-RequiredApps notepad-plus-plus,eclipse]

Open only when: both reports exist and name this build (-Version: `uiagent.exe --version`'s line); no suite test failed;
no suite test outside the LLM group was skipped (a skip there means an app or tool was missing); the release tests
PASSED and tested every required app. The LLM group runs only when asked (--llm, or --llm-fake: fakes, no LLM): the gate
says how it ran on this build and never closes for a skip there. Exit 0 open, 1 closed.
#>
param([Parameter(Mandatory)][string]$Suite, [Parameter(Mandatory)][string]$ReleaseTests, [Parameter(Mandatory)][string]$Version,
      [string[]]$RequiredApps = @("notepad-plus-plus", "eclipse"))
$ErrorActionPreference = "Stop"
$RequiredApps = @($RequiredApps | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$closed = New-Object System.Collections.Generic.List[string]

function Read-Report([string]$path, [string]$what) {
    if (-not (Test-Path -LiteralPath $path)) { $closed.Add("$what`: no report at $path"); return $null }
    try { return ([IO.File]::ReadAllText($path, [Text.Encoding]::UTF8).TrimStart([char]0xFEFF) | ConvertFrom-Json) }
    catch { $closed.Add("$what`: the report $path is not JSON ($($_.Exception.Message))"); return $null }
}

$s = Read-Report $Suite "black-box suite"
$r = Read-Report $ReleaseTests "release tests"
$llmLine = "LLM group: unknown (no suite report)"

if ($s) {
    if ($s.version -ne $Version) { $closed.Add("black-box suite: it tested '$($s.version)', not this build '$Version'") }
    $tests = @($s.tests)
    foreach ($t in $tests) {
        if ($t.outcome -eq "failed") { $closed.Add("black-box suite: FAILED $($t.test): $($t.reason)") }
        elseif ($t.outcome -eq "skipped" -and -not $t.llm) { $closed.Add("black-box suite: SKIPPED $($t.test): $($t.reason)") }
    }
    if (-not $tests.Count) { $closed.Add("black-box suite: no test ran") }
    Write-Host ("black-box suite: {0} passed, {1} failed, {2} skipped" -f $s.passed, $s.failed, $s.skipped)
    $llm = @($tests | Where-Object { $_.llm -and $_.outcome -ne "skipped" })
    $counts = "{0} passed, {1} failed" -f @($llm | Where-Object { $_.outcome -eq "passed" }).Count, @($llm | Where-Object { $_.outcome -eq "failed" }).Count
    switch ($s.llm.mode) {
        "real" {
            $calls = 0
            foreach ($try in @($s.llm.tries)) { foreach ($p in $try.calls.PSObject.Properties) { $calls += [int]$p.Value } }
            $llmLine = "LLM group: with a real LLM on this build: $counts; $calls real LLM calls"
        }
        "fake" { $llmLine = "LLM group: on fakes (no LLM) on this build: $counts; with a real LLM: not run on this build" }
        default { $llmLine = "LLM group: not run on this build (neither --llm nor --llm-fake)" }
    }
}

if ($r) {
    if ($r.version -ne $Version) { $closed.Add("release tests: they tested '$($r.version)', not this build '$Version'") }
    Write-Host ("release tests: {0} ({1} passed, {2} failed)" -f $r.result, $r.passed, $r.failed)
    if ($r.result -ne "PASSED") { $closed.Add("release tests: $($r.result)") }
    foreach ($a in @($r.apps)) {
        Write-Host ("  {0}: {1} {2}" -f $a.app, $a.status, $a.reason)
        if ($RequiredApps -contains $a.app -and $a.status -ne "tested") { $closed.Add("release tests: the required app $($a.app) was $($a.status): $($a.reason)") }
    }
    foreach ($need in $RequiredApps) {
        if (-not @(@($r.apps) | Where-Object { $_.app -eq $need }).Count) { $closed.Add("release tests: the required app $need is not in the report") }
    }
}

Write-Host $llmLine
foreach ($c in $closed) { Write-Host "  - $c" }
if ($closed.Count) { Write-Host "GATE: CLOSED ($($closed.Count) reasons)"; exit 1 }
Write-Host "GATE: OPEN"
exit 0
