<#
The release tests: test a downloaded uiagent.exe on the apps of this PC (Notepad++, Windows Notepad, Eclipse) and write one
report. Black box, through the interfaces AGENT_MANUAL.md documents: the engine's HTTP API (Invoke-WebRequest) for Studio's
functions and the apps, the MCP server, and a few commands (--version, engine start, the witness `tree --watch`, cleanup). No
Python, no repo, no admin rights. Windows PowerShell 5.1 and PowerShell 7. The agent that runs it reads GUIDE.md next to this file; the developer reads docs/release-tests.md in the repo.

  powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1 [-App all|notepad++|notepad|eclipse]
      [-Exe PATH] [-NotepadPlusPlus PATH] [-Notepad PATH] [-Eclipse PATH] [-Out DIR] [-Commit HASH] [-Break] [-Keep]

Exit 0: every test of every app found passed. 1: a test failed, or no app could be tested. 2: it could not start (no exe,
a wrong option). The report: <Out>\report.md and report.json.

Isolation: everything runs on a hidden desktop of its own, from a copy of the exe, with uiagent's data, logs and maps in
<Out>\work, and an engine of its own (its data folder, a free port); Notepad++ gets its own settings folder, Eclipse a new workspace and configuration folder. An app the user has
open is not touched (skipped). Settings folders that an app writes to whatever its options say are copied first and put
back after it closed. At the end every process this run started is ended, also after a failure.
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "notepad++", "notepad", "eclipse")][string]$App = "all",
    [string]$Exe,
    [string]$NotepadPlusPlus,
    [string]$Notepad,
    [string]$Eclipse,
    [string]$Out,
    [string]$Commit,
    [switch]$Break,         # a deliberately broken expectation: the run must fail (proves the tests can fail)
    [switch]$Keep           # keep the work folder (app settings, workspaces) also when everything passed
)
$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
if (-not $Here) {                                       # run as a script block (GUIDE.md, when scripts may not run)
    $Here = (Get-Location).Path
    if (Test-Path -LiteralPath (Join-Path $Here "uiagent-tests")) { $Here = Join-Path $Here "uiagent-tests" }
}
$RunStart = Get-Date
if ($PSVersionTable.PSVersion.Major -lt 6) {
    # Started from PowerShell 7, Windows PowerShell inherits PS 7's module path and then can't load its own modules
    # (Get-CimInstance ...). This process only: its own default path.
    $env:PSModulePath = (@("$([Environment]::GetFolderPath('MyDocuments'))\WindowsPowerShell\Modules",
        "$env:ProgramFiles\WindowsPowerShell\Modules", "$env:SystemRoot\System32\WindowsPowerShell\v1.0\Modules") -join ";")
}
$Utf8 = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $Utf8 } catch { }

# ---------------------------------------------------------------- small helpers

function Say([string]$text) { Write-Host $text }

function Quote-Arg([string]$a) {
    # One argument for a Windows command line (the rules of CommandLineToArgvW).
    if ($a -ne "" -and $a -notmatch '[\s"]') { return $a }
    $b = $a -replace '(\\*)"', '$1$1\"'
    $b = $b -replace '(\\+)$', '$1$1'
    return '"' + $b + '"'
}

function Join-Args([string[]]$list) { return (($list | ForEach-Object { Quote-Arg $_ }) -join " ") }

function Read-Shared([string]$path) {
    # A file another process still writes (the witness's output).
    if (-not (Test-Path -LiteralPath $path)) { return "" }
    $fs = New-Object System.IO.FileStream($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try { $r = New-Object System.IO.StreamReader($fs, $Utf8); return $r.ReadToEnd() } finally { $fs.Dispose() }
}

$script:Jss = $null
function Parse-Json([string]$text) {
    # Dictionaries on both PowerShells (5.1's ConvertFrom-Json stops at 2 MB and gives objects, not dictionaries).
    if ($PSVersionTable.PSVersion.Major -ge 6) { return ($text | ConvertFrom-Json -AsHashtable -Depth 1000) }
    if (-not $script:Jss) {
        Add-Type -AssemblyName System.Web.Extensions
        $script:Jss = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        $script:Jss.MaxJsonLength = [int]::MaxValue
        $script:Jss.RecursionLimit = 100000
    }
    return $script:Jss.DeserializeObject($text)
}

function Get-Field($d, [string]$key) {
    if ($null -eq $d) { return $null }
    if ($d -is [System.Collections.IDictionary]) { return $d[$key] }
    return $null
}

function Get-Elements($tree) {
    # Every element of one tree line, flat, in UI Automation's order.
    $all = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Generic.Stack[object]
    $wins = @(Get-Field $tree "windows")
    for ($i = $wins.Count - 1; $i -ge 0; $i--) { $stack.Push($wins[$i]) }
    while ($stack.Count) {
        $e = $stack.Pop()
        $all.Add($e)
        $kids = @(Get-Field $e "children")
        for ($i = $kids.Count - 1; $i -ge 0; $i--) { $stack.Push($kids[$i]) }
    }
    return , $all
}

function Read-Witness([string]$path) {
    # The witness's lines: @{ trees = parsed tree lines; end = the end line or $null; bad = lines that were not JSON }.
    $trees = New-Object System.Collections.Generic.List[object]
    $end = $null; $bad = 0
    foreach ($line in ((Read-Shared $path) -split "`r?`n")) {
        if (-not $line.Trim()) { continue }
        try { $o = Parse-Json $line } catch { $bad++; continue }
        $ev = Get-Field $o "event"
        if ($ev -eq "tree") { $trees.Add($o) } elseif ($ev -eq "end") { $end = $o } else { $bad++ }
    }
    return @{ trees = $trees; end = $end; bad = $bad }
}

# ---------------------------------------------------------------- privacy: what may go into the report

$script:Known = New-Object System.Collections.Generic.List[string]     # texts this run typed or named: they may be shown
function Hide-Private([string]$s) {
    if ($null -eq $s) { return $null }
    $pairs = @(
        @($script:OutDir, "<results>"),
        @($script:RealLocal, "%LOCALAPPDATA%"), @($script:RealAppData, "%APPDATA%"), @($script:RealTemp, "%TEMP%"),
        @($script:RealProfile, "%USERPROFILE%")
    )
    foreach ($p in $pairs) {
        if (-not $p[0]) { continue }
        foreach ($form in @($p[0], ($p[0] -replace '\\', '/'), ($p[0] -replace '\\', '\\'))) {
            $s = [regex]::Replace($s, [regex]::Escape($form), $p[1], "IgnoreCase")
        }
    }
    foreach ($n in @($env:USERNAME, $env:COMPUTERNAME, $env:USERDOMAIN)) {
        if ($n -and $n.Length -ge 3) { $s = [regex]::Replace($s, "(?<![A-Za-z0-9])" + [regex]::Escape($n) + "(?![A-Za-z0-9])", "<name>", "IgnoreCase") }
    }
    if ($s.Length -gt 600) { $s = $s.Substring(0, 600) + " ..." }
    return $s
}

function Show-Text($s) {
    # A text read from an app: shown only when this run put it there, else only its length (no document text in the report).
    if ($null -eq $s) { return "(none)" }
    $s = [string]$s
    if ($s -eq "") { return "''" }
    foreach ($k in $script:Known) { if ($k -and $s.Contains($k)) { return "'" + $s + "'" } }
    return "(other text, $($s.Length) characters)"
}

# ---------------------------------------------------------------- the report

$script:Tests = New-Object System.Collections.ArrayList
$script:Apps = New-Object System.Collections.ArrayList

function Add-Result([string]$app, [string]$id, [string]$name, [string]$result, [double]$seconds,
                    [string]$expected = "", [string]$found = "", [string]$log = "", [string]$note = "") {
    $t = [ordered]@{ app = $app; id = $id; name = $name; result = $result; seconds = [math]::Round($seconds, 1)
                     expected = (Hide-Private $expected); found = (Hide-Private $found); log = (Hide-Private $log)
                     note = (Hide-Private $note) }
    [void]$script:Tests.Add($t)
    $mark = $result.ToUpper()
    Say ("  {0,-7} {1}  ({2:n1} s)" -f $mark, $name, $seconds)
    if ($result -eq "failed") {
        Say "          expected: $($t.expected)"
        Say "          found:    $($t.found)"
        if ($t.log) { Say "          log:      $($t.log)" }
    }
}

class Fail : System.Exception {
    [string]$Expected; [string]$Found
    Fail([string]$e, [string]$f) : base("$e / $f") { $this.Expected = $e; $this.Found = $f }
}

function Check([bool]$ok, [string]$expected, [string]$found) { if (-not $ok) { throw [Fail]::new($expected, $found) } }

function Run-Test([string]$tApp, [string]$tId, [string]$tName, [scriptblock]$tBody, [string]$tLog = "") {
    # One test: the body throws [Fail] (or anything) to fail; it returns a note to pass. (The parameters have names that
    # the bodies don't use: a body sees the caller's variables.)
    $t0 = Get-Date
    $script:CurrentLog = $tLog
    try {
        $tNote = & $tBody
        Add-Result $tApp $tId $tName "passed" ((Get-Date) - $t0).TotalSeconds -note ([string]($tNote | Select-Object -Last 1)) -log ""
        return $true
    } catch {
        $x = $_.Exception
        if ($x -is [Fail]) { $e = $x.Expected; $f = $x.Found }
        else { $e = "the test runs to its end"; $f = "$($x.GetType().Name): $($x.Message) (line $($_.InvocationInfo.ScriptLineNumber))" }
        Add-Result $tApp $tId $tName "failed" ((Get-Date) - $t0).TotalSeconds $e $f $script:CurrentLog
        return $false
    }
}

function Rel([string]$path) { return $path.Replace($script:OutDir + "\", "") }

# ---------------------------------------------------------------- running the exe

function Invoke-U([string[]]$argv, [int]$timeout = 120, [string]$stdin = $null) {
    # Run the exe and wait: @{ code; out; err; timedOut }. A command that hangs is ended with its children.
    $psi = New-Object System.Diagnostics.ProcessStartInfo($script:U, (Join-Args $argv))
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    $psi.StandardOutputEncoding = $Utf8; $psi.StandardErrorEncoding = $Utf8
    $psi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    Remember-Pid $p.Id
    if ($stdin) { $p.StandardInput.Write($stdin) }
    $p.StandardInput.Close()
    $o = $p.StandardOutput.ReadToEndAsync(); $e = $p.StandardError.ReadToEndAsync()
    $done = $p.WaitForExit($timeout * 1000)
    if (-not $done) { Stop-Tree $p.Id; $p.WaitForExit(5000) | Out-Null }
    else { $p.WaitForExit() }
    $o.Wait(5000) | Out-Null; $e.Wait(5000) | Out-Null
    $r = @{ code = $(if ($done) { $p.ExitCode } else { -1 }); out = [string]$o.Result; err = [string]$e.Result; timedOut = -not $done }
    $script:Transcript.Add("> uiagent.exe " + (Join-Args $argv) + "`n" + "exit " + $r.code + "`n" + $r.out + $r.err)
    return $r
}

function Start-U([string[]]$argv, [string]$stdout) {
    # Start the exe and go on (the witness): its output goes to a file.
    $p = Start-Process -FilePath $script:U -ArgumentList (Join-Args $argv) -NoNewWindow -PassThru `
        -RedirectStandardOutput $stdout -RedirectStandardError ($stdout + ".err")
    Remember-Pid $p.Id
    return $p
}

function Start-Witness([string[]]$which, [string]$file, [int]$wait = 60, [int]$seconds = 900, [double]$interval = 0.5) {
    # A second, read-only uiagent process that prints the app's tree each time it changes (`tree --watch`).
    # Each read keeps the app's own UI thread busy (a file dialog about 1 s), so it pauses $interval between two.
    $pause = $interval.ToString([Globalization.CultureInfo]::InvariantCulture)
    return Start-U (@("tree") + $which + @("--background", "--watch", "--wait", "$wait", "--seconds", "$seconds", "--interval", $pause)) $file
}

function Wait-Stage($a, $stage, [scriptblock]$lastTree, [int]$seconds = 10) {
    # Let an observer see the last state before the app is closed. It only waits: Assert-Seen judges what was seen.
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        $t = & $lastTree
        if ($t -and (Test-Stage $a $stage $t (Get-Elements $t))) { return }
        Start-Sleep -Milliseconds 100
    }
}

function Last-Tree([string]$path) {
    # The newest whole line of a witness's file.
    $text = Read-Shared $path
    $to = $text.LastIndexOf("`n")
    if ($to -lt 1) { return $null }
    $from = $text.LastIndexOf("`n", $to - 1) + 1
    return (Parse-Json $text.Substring($from, $to - $from))
}

function Stop-Witness($w, [int]$seconds = 20) {
    # It ends by itself when the app closes; else it is ended.
    if (-not $w) { return }
    if (-not $w.WaitForExit($seconds * 1000)) { Stop-Tree $w.Id }
}

# ---------------------------------------------------------------- the engine's HTTP API (AGENT_MANUAL.md: THE CONTRACT)

$script:Url = $null         # the engine's url, once `engine start` answered
if ($PSVersionTable.PSVersion.Major -lt 6) {
    # Windows PowerShell: this process talks to 127.0.0.1 directly, never through a proxy the PC may set.
    [System.Net.WebRequest]::DefaultWebProxy = New-Object System.Net.WebProxy
}

function Api([string]$method, [string]$path, $body = $null, [int]$timeout = 300) {
    # One request: @{ status; data (the JSON answer as dictionaries, or $null); text }. A change carries X-Studio: 1
    # (the contract). Invoke-WebRequest, not Invoke-RestMethod: Windows PowerShell's JSON reader stops at 2 MB (a tree of
    # Eclipse is bigger), so Parse-Json reads the text. An error status is an answer too (its JSON body); no engine throws.
    $a = @{ Method = $method; Uri = $script:Url + $path; Headers = @{ "X-Studio" = "1" }; UseBasicParsing = $true
            TimeoutSec = $timeout }
    if ($null -ne $body) {
        $a.ContentType = "application/json; charset=utf-8"
        $a.Body = $Utf8.GetBytes((ConvertTo-Json $body -Depth 20 -Compress))
    }
    if ($PSVersionTable.PSVersion.Major -ge 6) { $a.NoProxy = $true }
    $t0 = Get-Date
    try {
        $resp = Invoke-WebRequest @a
        $status = [int]$resp.StatusCode
        $text = [string]$resp.Content
    } catch {
        $r = $_.Exception.Response
        if ($null -eq $r) { throw }
        $status = [int]$r.StatusCode
        $text = [string]$_.ErrorDetails.Message
    }
    $data = $null
    if ($text -and $text.TrimStart().StartsWith("{")) { try { $data = Parse-Json $text } catch { } }
    $shown = $text; if ($shown.Length -gt 2000) { $shown = $shown.Substring(0, 2000) + " ..." }
    $script:Transcript.Add("> $method $path" + $(if ($null -ne $body) { " " + (ConvertTo-Json $body -Depth 20 -Compress) } else { "" }) +
                           "`n" + "status $status in $([math]::Round(((Get-Date) - $t0).TotalSeconds, 2)) s`n" + $shown)
    return @{ status = $status; data = $data; text = $text }
}

function Api-Ok([string]$method, [string]$path, $body = $null, [int]$timeout = 300) {
    # A request that must answer 200: its JSON, else the test fails with the answer.
    $r = Api $method $path $body $timeout
    Check ($r.status -eq 200) "$method $path answers 200" "status $($r.status): $(Hide-Private $r.text)"
    return $r.data
}

function Read-Events([string]$text) {
    # An event stream's events (frames `data: {JSON}`), as dictionaries.
    $list = New-Object System.Collections.Generic.List[object]
    foreach ($line in ($text -split "`r?`n")) {
        if ($line.StartsWith("data: ")) { try { $list.Add((Parse-Json $line.Substring(6))) } catch { } }
    }
    return , $list
}

function Start-Operation([string]$path, $body) {
    # A long operation (THE CONTRACT): started with wait = false, its id at once.
    $body["wait"] = $false
    $o = Api-Ok "POST" $path $body 600
    Check ([bool](Get-Field $o "id")) "$path answers the operation's id" (Hide-Private (ConvertTo-Json $o -Compress -Depth 5))
    return [string](Get-Field $o "id")
}

function Wait-Operation([string]$id, [int]$timeout = 900) {
    # Its events from the first, read once it ended (the request stays open until then), and its final state.
    $r = Api "GET" "/api/operations/$id/events?after=0" $null $timeout
    Check ($r.status -eq 200) "the events of operation $id" "status $($r.status): $(Hide-Private $r.text)"
    $op = Api-Ok "GET" "/api/operations/$id"
    return @{ events = (Read-Events $r.text); op = $op; state = (Get-Field $op "state"); result = (Get-Field $op "result") }
}

function Start-Engine {
    # The engine of this run's data folder, on this run's hidden desktop (THE ENGINE: FIND OR START IT).
    $r = Invoke-U @("engine", "start", "--background", "--json") 180
    Check ($r.code -eq 0) "engine start --background --json exits 0" "exit $($r.code): $($r.err.Trim()) $($r.out.Trim())"
    $at = $r.out.IndexOf("{")
    Check ($at -ge 0) "it prints the engine as JSON" (Hide-Private $r.out)
    $info = Parse-Json $r.out.Substring($at)
    Check ([string](Get-Field $info "url") -match '^http://127\.0\.0\.1:\d+$') "it names its url on 127.0.0.1" (Hide-Private $r.out)
    Check ((Get-Field $info "desktop") -eq $env:UIAGENT_DESKTOP) "it runs on this run's hidden desktop ($env:UIAGENT_DESKTOP)" "desktop $(Get-Field $info 'desktop')"
    Remember-Pid ([int](Get-Field $info "pid"))
    $script:Url = [string](Get-Field $info "url")
    $e = Api-Ok "GET" "/api/engine"
    Check ((Get-Field $e "api") -eq 1) "GET /api/engine says api 1 (the contract's version)" "api $(Get-Field $e 'api')"
    return "pid $(Get-Field $info 'pid'), api $(Get-Field $e 'api')"
}

function Stop-Engine {
    if (-not $script:Url) { return }
    try { Api "POST" "/api/engine/stop" @{ force = $true } 60 | Out-Null } catch { }
    $script:Url = $null
}

function Start-Watch($which) {
    # The witness through the engine (Reads and the tree): POST /api/read/tree/watch, a long operation that has a `tree`
    # event each time the app's tree changes and ends with `done {reason}` when the app closes.
    $b = @{ background = $true; seconds = 900; interval = 0.5 }
    foreach ($k in $which.Keys) { $b[$k] = $which[$k] }
    return Start-Operation "/api/read/tree/watch" $b
}

function Wait-FirstTree([string]$id, [int]$seconds = 20) {
    # Until the watch has its first tree: the state before the first step.
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        if ((Api "GET" "/api/operations/$id/events?after=0&follow=0" $null 30).text -match '"type":\s*"tree"') { return }
        Start-Sleep -Milliseconds 50
    }
    throw [Fail]::new("the watch's first tree within $seconds s", "none")
}

function Last-Watched([string]$id) {
    # The newest tree of a watch that goes on.
    $now = (Api "GET" "/api/operations/$id/events?after=0&follow=0" $null 60).data
    $last = $null
    foreach ($x in @(Get-Field $now "events")) { $ev = Get-Field $x "event"; if ((Get-Field $ev "type") -eq "tree") { $last = $ev } }
    return $last
}

function Read-Watch([string]$id, [string]$file) {
    # The watch's trees, in the shape of Read-Witness; its events are written to $file (they stay on this PC).
    $w = Wait-Operation $id 120
    $trees = New-Object System.Collections.Generic.List[object]
    $end = $null; $lines = New-Object System.Collections.Generic.List[string]
    foreach ($ev in $w.events) {
        $t = Get-Field $ev "type"
        if ($t -eq "tree") { $trees.Add($ev) } elseif ($t -eq "done") { $end = $ev }
        $lines.Add((ConvertTo-Json $ev -Depth 100 -Compress))
    }
    [IO.File]::WriteAllLines($file, $lines, $Utf8)
    return @{ trees = $trees; end = $end; bad = 0 }
}

# ---------------------------------------------------------------- processes: only ours, all of ours

$script:Ours = @{}          # pids this run started or was told about (the apps' pids from uiagent)

function Get-Procs {
    $me = (Get-Process -Id $PID).SessionId
    return @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CreationDate, ExecutablePath, Name, SessionId |
             Where-Object { $_.SessionId -eq $me })
}

function Remember-Pid([int]$id) {
    # A pid is this run's only together with its start time: an ended process's pid can be given to another one.
    try { $script:Ours[$id] = (Get-Process -Id $id -ErrorAction Stop).StartTime } catch { }
}

function Same-Start($a, $b) { return $a -and $b -and [math]::Abs(($a - $b).TotalSeconds) -lt 1 }

function Find-Ours {
    # Processes of this run: in this session, started after it began, and either known (same pid and start time), or from our
    # copy of the exe, or started by one of those after it (a child starts after its parent; an older one only has its pid).
    $since = $RunStart.AddSeconds(-1)
    $young = @(Get-Procs | Where-Object { $_.CreationDate -and $_.CreationDate -ge $since -and $_.ProcessId -ne $PID })
    $mine = @{}
    foreach ($p in $young) {
        $id = [int]$p.ProcessId
        if (($script:Ours.ContainsKey($id) -and (Same-Start $script:Ours[$id] $p.CreationDate)) -or
            ($p.ExecutablePath -and $p.ExecutablePath -eq $script:U)) { $mine[$id] = $p }
    }
    do {
        $more = $false
        foreach ($p in $young) {
            $parent = [int]$p.ParentProcessId
            if (-not $mine.ContainsKey([int]$p.ProcessId) -and $mine.ContainsKey($parent) -and
                $p.CreationDate -ge $mine[$parent].CreationDate) { $mine[[int]$p.ProcessId] = $p; $more = $true }
        }
    } while ($more)
    return @($mine.Values)
}

function Stop-Tree([int]$id) {
    # One process this run started, and what it started after it.
    $all = Get-Procs
    $top = @($all | Where-Object { $_.ProcessId -eq $id })
    if (-not $top.Count) { return }
    $kill = @($top[0]); $i = 0
    while ($i -lt $kill.Count) {
        $k = $kill[$i]
        $kill += @($all | Where-Object { $_.ParentProcessId -eq $k.ProcessId -and $_.CreationDate -ge $k.CreationDate })
        $i++
    }
    foreach ($k in $kill) { Stop-Process -Id ([int]$k.ProcessId) -Force -ErrorAction SilentlyContinue }
}

function Stop-Ours([string]$processName = "") {
    # End this run's processes (all, or only those of one program), children first.
    foreach ($round in 1..3) {
        $left = @(Find-Ours | Where-Object { -not $processName -or $_.Name -eq $processName })
        if (-not $left.Count) { return }
        $ended = @(foreach ($p in $left) { Get-Process -Id ([int]$p.ProcessId) -ErrorAction SilentlyContinue })
        foreach ($p in $left) { Stop-Process -Id ([int]$p.ProcessId) -Force -ErrorAction SilentlyContinue }
        foreach ($p in $ended) { try { $p.WaitForExit(3000) | Out-Null } catch { } }
    }
}

function Close-App($a, [string]$session = "", [int]$seconds = -1) {
    # Close what this run started of one app: the session, then the app. It is asked first, and ended when it is still open
    # after $seconds (default: the app's closeSeconds; 0 where the test leaves unsaved text, since the app then asks "Save?"
    # and nobody answers). What uiagent has no record of (Windows 11's Notepad, started through a stub) is ended at once.
    if ($seconds -lt 0) { $seconds = $a.closeSeconds }
    if ($session -and $script:Url) { Api "DELETE" "/api/sessions/$session" $null 60 | Out-Null }
    if ($script:Url) {
        try {
            # every window on this run's own hidden desktop is this run's
            $w = Get-Field (Api "POST" "/api/read/windows" @{ background = $true; timeout = 30 } 60).data "result"
            foreach ($x in @($w)) { if ((Get-Field $x "process") -eq $a.process) { Remember-Pid ([int](Get-Field $x "pid")) } }
            $bg = (Api "GET" "/api/background" $null 30).data
            $pids = @(@(Get-Field $bg "apps") | Where-Object { (Get-Field $_ "process") -eq $a.process } | ForEach-Object { [int](Get-Field $_ "pid") })
            if ($pids.Count) { Api "POST" "/api/background/close" @{ pids = $pids; force = $true; timeout = $seconds } ($seconds + 60) | Out-Null }
        } catch { $script:Transcript.Add("closing through the API: $($_.Exception.Message)") }
    } else { Invoke-U @("background", "close", "--force", "--timeout", "$seconds") ($seconds + 30) | Out-Null }
    Stop-Ours $a.process
}

# ---------------------------------------------------------------- the user's folders an app writes to anyway

function Get-Sha256([string]$path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $fs = [IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try { return (($sha.ComputeHash($fs) | ForEach-Object { $_.ToString("x2") }) -join "") } finally { $fs.Dispose(); $sha.Dispose() }
}

function List-Files([string]$dir, [bool]$hash) {
    $m = @{}
    if (-not (Test-Path -LiteralPath $dir)) { return $m }
    foreach ($f in @(Get-ChildItem -LiteralPath $dir -Recurse -File -Force -ErrorAction SilentlyContinue)) {
        $k = $f.FullName.Substring($dir.Length)
        if ($hash) {
            try { $h = Get-Sha256 $f.FullName } catch { $h = "locked" }
            $m[$k] = "$($f.Length)|$h"
        } else { $m[$k] = "$($f.Length)|$($f.LastWriteTimeUtc.Ticks)" }
    }
    return $m
}

function Diff-Files($a, $b) {
    $d = @()
    foreach ($k in $a.Keys) { if (-not $b.ContainsKey($k)) { $d += "-$k" } elseif ($a[$k] -ne $b[$k]) { $d += "~$k" } }
    foreach ($k in $b.Keys) { if (-not $a.ContainsKey($k)) { $d += "+$k" } }
    return , $d
}

function Save-Guards($a) {
    # Before an app runs: copy the folders it may write to (restore = $true) or just list them (restore = $false).
    $i = 0
    foreach ($g in $a.guards) {
        $i++
        $g.before = List-Files $g.dir $g.restore
        if ($g.restore -and (Test-Path -LiteralPath $g.dir)) {
            $g.copy = Join-Path $script:Work "guard-$($a.id)-$i"
            New-Item -ItemType Directory -Force $g.copy | Out-Null
            Copy-Item -LiteralPath $g.dir -Destination $g.copy -Recurse -Force
            $g.copy = Join-Path $g.copy (Split-Path $g.dir -Leaf)
        }
    }
}

function Restore-Guards($a) {
    # After the app ended: put back what it changed there. Returns what was changed and what is still different.
    $changed = @(); $still = @()
    foreach ($g in $a.guards) {
        if ($null -eq $g.before) { continue }
        $now = List-Files $g.dir $g.restore
        $d = Diff-Files $g.before $now
        if (-not $d.Count) { continue }
        $changed += @($d | ForEach-Object { "$($g.label): $($_.Substring(1)) ($(@{'+'='new';'-'='removed';'~'='changed'}[$_.Substring(0,1)]))" })
        if ($g.restore -and $g.copy) {
            foreach ($x in $d) {
                $rel = $x.Substring(1); $target = $g.dir + $rel
                if ($x[0] -eq "+") { Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue }
                else { New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
                       Copy-Item -LiteralPath ($g.copy + $rel) -Destination $target -Force }
            }
            $d = Diff-Files $g.before (List-Files $g.dir $true)
        }
        $still += @($d | ForEach-Object { "$($g.label): $($_.Substring(1))" })
    }
    return @{ changed = $changed; still = $still }
}

# ---------------------------------------------------------------- the apps

function Find-Exe([string]$given, [string]$leaf, [string[]]$candidates, [string[]]$searchDirs) {
    if ($given) { if (Test-Path -LiteralPath $given -PathType Leaf) { return (Resolve-Path -LiteralPath $given).Path } else { return $null } }
    foreach ($c in $candidates) { if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) { return $c } }
    foreach ($hive in "HKCU:", "HKLM:") {
        $k = "$hive\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\$leaf"
        try { $v = (Get-ItemProperty -LiteralPath $k -ErrorAction Stop).'(default)'; if ($v -and (Test-Path -LiteralPath $v.Trim('"'))) { return $v.Trim('"') } } catch { }
    }
    $cmd = Get-Command $leaf -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    # Start menu shortcuts
    try {
        $sh = New-Object -ComObject WScript.Shell
        foreach ($root in "$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$script:RealAppData\Microsoft\Windows\Start Menu\Programs") {
            foreach ($l in @(Get-ChildItem -LiteralPath $root -Recurse -Filter *.lnk -ErrorAction SilentlyContinue)) {
                $t = $sh.CreateShortcut($l.FullName).TargetPath
                if ($t -and (Split-Path $t -Leaf) -eq $leaf -and (Test-Path -LiteralPath $t)) { return $t }
            }
        }
    } catch { }
    foreach ($d in $searchDirs) {
        if (-not (Test-Path -LiteralPath $d)) { continue }
        $hit = Get-ChildItem -LiteralPath $d -Recurse -Depth 4 -Filter $leaf -File -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

function Open-ByUser([string]$processName) {
    # Is the program open on the user's own desktop? (uiagent's `windows` without --background looks there.)
    $r = Invoke-U @("windows") 60
    foreach ($line in ($r.out -split "`r?`n")) { if ($line -match ("^" + [regex]::Escape($processName) + "\s+pid=")) { return $true } }
    return $false
}

function New-Apps {
    $profile = $script:RealProfile
    $npp = @{ id = "notepad-plus-plus"; title = "Notepad++"; process = "notepad++.exe"; window = " - Notepad\+\+"
              editor = 'pane[class="Scintilla"]'; editorClass = "Scintilla"; content = "name"
              newTab = @(); saveOpen = @(@{ action = "menu"; value = "File > Save As..." }); dialog = "Save As"
              menu = "File"; menuHas = "Save As..."; closeSeconds = 20; kind = "editor"; write = "type" }
    $npp.exe = Find-Exe $NotepadPlusPlus "notepad++.exe" @("$env:ProgramFiles\Notepad++\notepad++.exe",
        "${env:ProgramFiles(x86)}\Notepad++\notepad++.exe", "$script:RealLocal\Programs\Notepad++\notepad++.exe") @()
    $npp.guards = @(@{ label = "Notepad++ settings (%APPDATA%\Notepad++)"; dir = "$script:RealAppData\Notepad++"; restore = $true })

    $pad = @{ id = "notepad"; title = "Windows Notepad"; process = "Notepad.exe"; window = " - Notepad$"; closeSeconds = 10
              kind = "editor"; single = $true }
    $pad.exe = Find-Exe $Notepad "notepad.exe" @("$env:SystemRoot\System32\notepad.exe") @()
    $pkg = "$script:RealLocal\Packages\Microsoft.WindowsNotepad_8wekyb3d8bbwe"
    $pad.guards = @(@{ label = "Notepad's open tabs (its LocalState)"; dir = "$pkg\LocalState"; restore = $true },
                    @{ label = "Notepad's settings"; dir = "$pkg\Settings"; restore = $true })
    Set-NotepadFlavor $pad (Test-Path -LiteralPath $pkg)

    $ecl = @{ id = "eclipse"; title = "Eclipse"; process = "eclipse.exe"; window = "Eclipse"; closeSeconds = 60; kind = "eclipse" }
    $ecl.exe = Find-Exe $Eclipse "eclipse.exe" @("C:\eclipse\eclipse.exe", "$env:ProgramFiles\eclipse\eclipse.exe",
        "$profile\eclipse\eclipse.exe", "$profile\tools\eclipse\eclipse.exe", "C:\tools\eclipse\eclipse.exe") `
        @("$profile\eclipse", "C:\eclipse", "$env:ProgramFiles\Eclipse Foundation", "C:\tools")
    $ecl.guards = @(@{ label = "Eclipse's user folder (~\.eclipse)"; dir = "$profile\.eclipse"; restore = $true })
    if ($ecl.exe) {
        $ecl.guards += @{ label = "Eclipse's own settings (configuration\.settings next to eclipse.exe)"
                          dir = (Join-Path (Split-Path $ecl.exe) "configuration\.settings"); restore = $false }
    }
    $list = @($npp, $pad, $ecl)
    if ($App -ne "all") { $list = @($list | Where-Object { $_.id -eq $App -or ($App -eq "notepad++" -and $_.id -eq "notepad-plus-plus") }) }
    return $list
}

function Set-NotepadFlavor($a, [bool]$modern) {
    # Windows 11's Notepad (WinUI, tabs, its own menu bar) or the classic one (Win32 Edit, native menu bar).
    $a.modern = $modern
    $a.write = "set_value"
    if ($modern) {
        $a.editor = 'document "Text editor"'; $a.editorClass = "RichEditD2DPT"; $a.content = "value"
        # For about 0.5 s after a new tab the tree still shows the old tab's editor, and text typed then goes there: pause.
        $a.newTab = @(@{ action = "click"; target = 'button#AddButton' }, @{ wait = 'tabitem[name^="Untitled"]' }, @{ pause = 2 })
        $a.saveOpen = @(@{ action = "click"; target = 'menuitem#File' }, @{ action = "click"; target = 'menuitem "Save as"' })
        $a.dialog = "Save as"; $a.menu = $null
    } else {
        $a.editor = 'edit[class="Edit"]'; $a.editorClass = "Edit"; $a.content = "value"
        $a.newTab = @(); $a.saveOpen = @(@{ action = "menu"; value = "File > Save As..." })
        $a.dialog = "Save As"; $a.menu = "File"; $a.menuHas = "Save As..."
    }
}

function Write-AppFiles($a) {
    # The app's folder in this run's workspace: app.json and profile.json (how a second, separate copy starts).
    $dir = Join-Path $script:Ws "apps\$($a.id)"
    New-Item -ItemType Directory -Force $dir | Out-Null
    $appJson = [ordered]@{ id = $a.id; name = $a.title; exe = $a.exe; process = $a.process; window = $a.window }
    [IO.File]::WriteAllText("$dir\app.json", ($appJson | ConvertTo-Json), $Utf8)
    $own = Join-Path $script:Work "$($a.id)-own"
    if ($a.id -eq "notepad-plus-plus") {
        New-Item -ItemType Directory -Force "$own\settings" | Out-Null
        [IO.File]::WriteAllText("$own\settings\config.xml",
            '<NotepadPlus><GUIConfigs><GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>', $Utf8)
        $prof = @{ new_instance = @('${app_exe}', "-multiInst", "-nosession", "-settingsDir=$own\settings") }
    } elseif ($a.id -eq "eclipse") {
        $a.workspace = "$own\workspace"
        $prof = @{ new_instance = @('${app_exe}', "-data", $a.workspace, "-configuration", "$own\configuration", "-nosplash") }
    } else { $prof = @{ new_instance = @('${app_exe}') } }
    [IO.File]::WriteAllText("$dir\profile.json", ($prof | ConvertTo-Json), $Utf8)
    New-Item -ItemType Directory -Force "$own\files" | Out-Null
    $a.files = "$own\files"
}

function Register-App($a) {
    # Studio's "add an app" through the API, with this folder as its App Model folder (profile.json and the Scripts live
    # there), and "explore this app first?" answered no.
    Run-Test $a.id "$($a.id)/register" "$($a.title): registered through the API, with its profile and no Exploration" {
        $dir = Join-Path $script:Ws "apps\$($a.id)"
        $got = Api-Ok "POST" "/api/apps" ([ordered]@{ id = $a.id; name = $a.title; exe = $a.exe; process = $a.process
                                                      window = $a.window; model_dir = $dir })
        Api-Ok "POST" "/api/apps/$($a.id)/explore-first" @{ answer = "no" } | Out-Null
        "app $(Get-Field $got 'id')"
    } | Out-Null
}

function Write-Script($a, [string]$name, $script) {
    $dir = Join-Path $script:Ws "apps\$($a.id)\scripts\$name"
    New-Item -ItemType Directory -Force $dir | Out-Null
    [IO.File]::WriteAllText("$dir\script.json", ($script | ConvertTo-Json -Depth 10), $Utf8)
}

# ---------------------------------------------------------------- what the witness must have seen

function Editor-Content($a, $els) {
    # The text in the app's editor (its name in Notepad++, its value elsewhere); $null when there is none.
    foreach ($e in $els) {
        if ((Get-Field $e "class") -eq $a.editorClass) { return [string](Get-Field $e $a.content) }
    }
    return $null
}

function Window-Names($tree) { return @(@(Get-Field $tree "windows") | ForEach-Object { [string](Get-Field $_ "name") }) }

function Describe-Last($a, $w) {
    if (-not $w.trees.Count) { return "the witness printed no tree (its end line: $(if ($w.end) { ConvertTo-Json $w.end -Compress } else { 'none' }))" }
    $last = $w.trees[$w.trees.Count - 1]
    $els = Get-Elements $last
    $wins = (Window-Names $last | ForEach-Object { Show-Text $_ }) -join ", "
    if ($a.kind -eq "editor") { return "last of $($w.trees.Count) trees: editor shows $(Show-Text (Editor-Content $a $els)); windows: $wins" }
    return "last of $($w.trees.Count) trees: windows: $wins"
}

function Test-Stage($a, $s, $t, $els) {
    # Does one tree show this stage? Kinds: editor (its text), saved (a title with the file's name, no '*'), menubar,
    # window (a window of that name), created (a tree item of that name, and no window 'New Project').
    switch ($s.kind) {
        "editor"  { return (Editor-Content $a $els) -eq $s.text }
        "saved"   { return @(Window-Names $t | Where-Object { $_ -notmatch '^\*' -and $_.Contains($s.text) }).Count -gt 0 }
        "menubar" { return @($els | Where-Object { (Get-Field $_ "role") -eq "menubar" }).Count -gt 0 }
        "window"  { return @($els | Where-Object { (Get-Field $_ "role") -eq "window" -and (Get-Field $_ "name") -eq $s.text }).Count -gt 0 }
        "created" { return @($els | Where-Object { (Get-Field $_ "role") -eq "treeitem" -and (Get-Field $_ "name") -eq $s.text }).Count -gt 0 -and
                           @($els | Where-Object { (Get-Field $_ "role") -eq "window" -and (Get-Field $_ "name") -eq "New Project" }).Count -eq 0 }
    }
    throw "unknown stage $($s.kind)"
}

function Assert-Seen($a, $w, [object[]]$stages) {
    # Each stage must hold in some tree, in this order (a stage may hold in the same tree as the one before).
    $i = 0; $at = @()
    $n = 0
    foreach ($t in $w.trees) {
        $n++
        $els = $null
        while ($i -lt $stages.Count) {
            if ($null -eq $els) { $els = Get-Elements $t }
            if (-not (Test-Stage $a $stages[$i] $t $els)) { break }
            $at += "$($stages[$i].say) (tree $n)"
            $i++
        }
        if ($i -ge $stages.Count) { break }
    }
    $seen = if ($at.Count) { "seen: " + ($at -join "; then ") + ". " } else { "" }
    Check ($i -ge $stages.Count) ("the witness sees, in order: " + (($stages | ForEach-Object { $_.say }) -join "; then ")) `
        ($seen + "never: $($stages[[math]::Min($i, $stages.Count - 1)].say). " + (Describe-Last $a $w))
    return ($at -join "; then ")
}

function Stage-Editor($a, [string]$say, [string]$text) { return @{ kind = "editor"; say = $say; text = $text } }

function Stage-Saved($a, [string]$file) {
    $script:Known.Add([IO.Path]::GetFileName($file))       # a title with it may be shown; Hide-Private hides its folder
    return @{ kind = "saved"; text = [IO.Path]::GetFileNameWithoutExtension($file)
              say = "a window titled with the saved file's name ($([IO.Path]::GetFileName($file)))" }
}

function Check-File([string]$path, [string]$text) {
    Check (Test-Path -LiteralPath $path) "the file $(Split-Path $path -Leaf) on disk" "no such file"
    $got = [IO.File]::ReadAllText($path).TrimEnd("`r", "`n")
    Check ($got -eq $text) "the file holds '$text'" "it holds $(Show-Text $got)"
}

# ---------------------------------------------------------------- the editor tests (Notepad++, Notepad)

function Call-Tool([string]$session, [string]$tool, $arguments, [int]$timeout = 90) {
    # One MCP tool in a session through the engine (Sessions): it must work, and a check in it must hold.
    $r = Api "POST" "/api/sessions/$session/call/$tool" @{ args = $arguments; timeout = $timeout } ($timeout + 30)
    $d = $r.data
    $res = Get-Field $d "result"
    $okRes = -not ($res -is [System.Collections.IDictionary] -and @($res.Keys) -contains "ok" -and -not $res["ok"])
    Check ($r.status -eq 200 -and (Get-Field $d "ok") -eq $true -and $okRes) `
        "POST /api/sessions/$session/call/$tool $(ConvertTo-Json $arguments -Compress -Depth 5) works" "status $($r.status): $(Hide-Private $r.text)"
    return $res
}

function Call-Steps($a, [string]$session, [string]$text, [string]$file) {
    # Type and save, one tool call per step, in one session.
    $steps = @($a.newTab) + @(@{ action = "type"; target = $a.editor; value = $text }) + @($a.saveOpen) + @(
        @{ wait = "window `"$($a.dialog)`"" },
        @{ action = "set_value"; target = "window `"$($a.dialog)`" >> combobox `"File name:`" >> edit"; value = ""; quiet = $true },
        @{ action = "type"; target = "window `"$($a.dialog)`" >> combobox `"File name:`" >> edit"; value = $file; quiet = $true },
        @{ action = "click"; target = "window `"$($a.dialog)`" >> button `"Save`"" },
        @{ wait = "window `"$($a.dialog)`""; state = "gone" })
    foreach ($s in $steps) {
        if ($s.ContainsKey("pause")) { Start-Sleep -Seconds $s.pause; continue }
        if ($s.ContainsKey("wait")) {
            $w = [ordered]@{ target = $s.wait; timeout = 20 }
            if ($s.ContainsKey("state")) { $w.state = $s.state }
            Call-Tool $session "ui_wait" $w | Out-Null
        } else {
            $x = [ordered]@{ action = $s.action }
            if ($s.ContainsKey("target")) { $x.target = $s.target }
            if ($s.ContainsKey("value")) { $x.value = $s.value }
            if ($s.ContainsKey("quiet")) { $x.changes = $false }    # no change report: a file dialog's tree is slow to read
            Call-Tool $session "ui_act" $x | Out-Null
        }
    }
}

function Read-App([string]$what, $app, $arguments = $null, [int]$timeout = 90) {
    # A read through the engine (Reads and the tree), answered by a warm read session on the hidden desktop: its result.
    $b = @{ background = $true; timeout = $timeout }
    foreach ($k in $app.Keys) { $b[$k] = $app[$k] }
    if ($null -ne $arguments) { $b.args = $arguments }
    $r = Api "POST" "/api/read/$what" $b ($timeout + 30)
    Check ($r.status -eq 200 -and (Get-Field $r.data "ok") -eq $true) "POST /api/read/$what answers ok" "status $($r.status): $(Hide-Private $r.text)"
    return (Get-Field $r.data "result")
}

function Run-Steps($a, [string]$sid, $values) {
    # The Studio Script's published revision run as an Operator runs it (Parameters and runs), in a second copy of the
    # app on the hidden desktop: its events and final state.
    $op = Start-Operation "/api/apps/$($a.id)/scripts/$sid/run" ([ordered]@{ published = $true; values = $values; new_instance = $true })
    return (Wait-Operation $op 900)
}

function Step-Lines($w) {
    # The step events of a run, as text for a failure: "ok Name" / "FAILED Name (expected ..., found ...)".
    return ((@($w.events | Where-Object { (Get-Field $_ "type") -eq "step" }) | ForEach-Object {
        $n = [string](Get-Field $_ "text"); if (-not $n) { $n = [string](Get-Field $_ "name") }
        if (Get-Field $_ "ok") { "ok $n" } else { "FAILED $n (expected $(Get-Field $_ 'expected'), found $(Show-Text (Get-Field $_ 'found')))" }
    }) -join " | ")
}

function Script-Steps($a, [bool]$broken) {
    $steps = @()
    foreach ($s in $a.newTab) {
        if ($s.ContainsKey("pause")) { continue }               # the Script writes with set_value, which the Runner repeats
        if ($s.ContainsKey("wait")) { $steps += @{ do = "wait"; target = $s.wait } }
        else { $steps += @{ do = $s.action; target = $s.target; say = "Open a new tab" } }
    }
    $steps += @{ do = "wait"; target = $a.editor; say = "Wait for the editor" }
    # The app is up at once, and the witness must see it empty before the text is in it: a step that waits 1 s for nothing.
    if (-not $broken) { $steps += @{ do = "click"; target = 'button "uiagent release test: no such button"'; optional = $true
                                     timeout = 1; say = "Let the witness see the empty editor" } }
    # Windows 11 Notepad shows the old tab's editor for a moment after a new tab: a value written then is lost. `set_value`
    # reads it back and writes again (the Runner), so the Script uses it there; Notepad++'s editor takes only `type`.
    $steps += @{ do = $a.write; target = $a.editor; value = '${text}'; say = 'Write ${text}' }
    $check = @{ do = "expect"; target = $a.editor; say = "Check that the editor holds the text" }
    $want = '${text}'
    if ($broken) { $want = '${text} (never typed)'; $check.say = "Check the text (deliberately wrong)"; $check.timeout = 1 }
    $check[$a.content] = $want
    $steps += $check
    foreach ($s in $a.saveOpen) {
        if ($s.action -eq "menu") { $steps += @{ do = "menu"; value = $s.value; say = "Open Save As" } }
        else { $steps += @{ do = $s.action; target = $s.target } }
    }
    $f = "window `"$($a.dialog)`" >> combobox `"File name:`" >> edit"
    $steps += @(@{ do = "wait"; target = "window `"$($a.dialog)`""; timeout = 20 },
                @{ do = "set_value"; target = $f; value = "" },
                @{ do = "type"; target = $f; value = '${path}'; say = 'Type the file name' },
                @{ do = "click"; target = "window `"$($a.dialog)`" >> button `"Save`""; say = "Save" },
                @{ do = "wait"; target = "window `"$($a.dialog)`""; state = "gone"; timeout = 20 })
    return [ordered]@{
        title = $(if ($broken) { "Type, check wrongly, save (must fail)" } else { "Type a text and save it" })
        group = "Release tests"; app = @{ process = $a.process; window = $a.window }
        params = @(@{ name = "text"; label = "Text"; default = "x"; required = $true },
                   @{ name = "path"; label = "Save as"; default = "x"; required = $true })
        steps = $steps
        postcondition = @(@{ target = "window `"$($a.dialog)`""; state = "gone" })
    }
}

function Test-Editor($a) {
    $id = $a.id
    $session = "rt-$id-$PID"
    $text = "uiagent release test $($id) $(Get-Random -Minimum 1000 -Maximum 9999)"
    $script:Known.Add($text)

    # 1. Start it in a session, read it with every read. 2. Type and save by tool calls, watched by the engine's tree watch.
    $script:pidOf = 0
    $started = Run-Test $id "$id/read" "$($a.title): started in a session; windows, snapshot, find, describe, menu, tree through the API" {
        $r = Api "POST" "/api/sessions/$session/start" @{ args = [ordered]@{ app = $a.id; new_instance = $true; explore = $false }
                                                         background = $true; timeout = 120 } 180
        Check ($r.status -eq 200 -and (Get-Field $r.data "ok") -eq $true) "POST /api/sessions/$session/start answers ok" "status $($r.status): $(Hide-Private $r.text)"
        $appPid = [int](Get-Field (Get-Field $r.data "session") "app_pid")
        if (-not $appPid) { $appPid = [int](Get-Field (Get-Field $r.data "result") "pid") }
        Check ($appPid -gt 0) "the session names the app's pid" (Hide-Private $r.text)
        $script:pidOf = $appPid
        Remember-Pid $appPid
        $p = "$appPid"
        $tree = Read-App "tree" @{ pid = $appPid; wait_window = 20 }
        $els = Get-Elements $tree
        if ($a.id -eq "notepad") {           # which Notepad this is, from what it shows
            $modern = @($els | Where-Object { (Get-Field $_ "class") -eq "RichEditD2DPT" }).Count -gt 0
            if ($modern -ne $a.modern) { Set-NotepadFlavor $a $modern }
        }
        Check ((Get-Field $tree "elements") -gt 0 -and $els.Count -eq (Get-Field $tree "elements")) "tree: one element per count in 'elements'" "elements=$(Get-Field $tree 'elements'), listed $($els.Count)"
        Check ($null -ne (Editor-Content $a $els)) "tree shows the editor (class $($a.editorClass))" (Describe-Last $a @{ trees = @($tree); end = $null })
        $w = Read-App "windows" @{}
        $listed = @(@($w) | Where-Object { [int](Get-Field $_ "pid") -eq $appPid }).Count -gt 0 -or (ConvertTo-Json $w -Compress -Depth 5) -match ('"pid":\s*' + $p + '\b')
        Check $listed "windows lists pid $p" (Hide-Private (ConvertTo-Json $w -Compress -Depth 4))
        $proc = @{ process = $a.process }
        $s = [string](Get-Field (Read-App "snapshot" $proc @{ interactive = $false }) "snapshot")
        Check ($s.Contains($a.editorClass) -or $s.Contains("document")) "snapshot shows the editor" "$($s.Length) characters without it"
        Read-App "find" $proc @{ selector = $a.editor } | Out-Null
        $d = Read-App "describe" $proc @{ selector = $a.editor }
        Check ((ConvertTo-Json $d -Compress -Depth 5).Contains("selector")) "describe '$($a.editor)' gives its selector" "it doesn't"
        if ($a.menu) {
            $mn = ConvertTo-Json (Read-App "menu" $proc @{ path = $a.menu }) -Compress -Depth 8
            Check ($mn.Contains($a.menuHas)) "menu $($a.menu) lists '$($a.menuHas)'" "it doesn't"
        }
        "pid $p; $($els.Count) elements; Notepad flavor: $(if ($a.id -eq 'notepad') { if ($a.modern) { 'Windows 11' } else { 'classic' } } else { 'n/a' })"
    } ""

    if ($started) {
        $file = Join-Path $a.files "by-call.txt"
        $wf = Join-Path $script:Witness "$id-call.jsonl"
        Run-Test $id "$id/call" "$($a.title): type and save by tool calls in the session; the tree watch and the file confirm it" {
            $watch = Start-Watch @{ pid = $script:pidOf }
            Wait-FirstTree $watch                                   # the state before the first step
            Call-Steps $a $session $text $file
            Wait-Stage $a (Stage-Saved $a $file) { Last-Watched $watch }
            Close-App $a $session
            $w = Read-Watch $watch $wf
            $seen = Assert-Seen $a $w @((Stage-Editor $a "the editor holds the typed text" $text), (Stage-Saved $a $file))
            Check ($w.end -and (Get-Field $w.end "reason") -eq "closed") "the watch ends with reason 'closed' when the app is closed" ("its end: " + $(if ($w.end) { ConvertTo-Json $w.end -Compress } else { "none" }))
            Check-File $file $text
            $seen
        } (Rel $wf) | Out-Null
    }
    Close-App $a $session

    # 3. Studio's Script: saved and published through the API, run as an Operator runs it; the witness started before the app.
    $file = Join-Path $a.files "by-script.txt"
    $wf = Join-Path $script:Witness "$id-script.jsonl"
    Run-Test $id "$id/script" "$($a.title): a Studio Script saved, published and run through the API types and saves; the witness and the file confirm each step" {
        $made = Api-Ok "POST" "/api/apps/$($a.id)/scripts" @{ script = (Script-Steps $a $false) }
        $sid = [string](Get-Field $made "id")
        Api-Ok "POST" "/api/apps/$($a.id)/scripts/$sid/publish" @{} | Out-Null
        $wit = Start-Witness @("--process", $a.process) $wf 90
        try {
            $run = Run-Steps $a $sid ([ordered]@{ text = $text; path = $file })
            $done = @($run.events | Where-Object { (Get-Field $_ "type") -eq "done" })
            Check ($run.state -eq "done" -and $done.Count -eq 1 -and (Get-Field $done[0] "ok") -eq $true) "the run ends with done, ok" ("state $($run.state); steps: " + (Step-Lines $run))
            Wait-Stage $a (Stage-Saved $a $file) { Last-Tree $wf }
        } finally { Close-App $a; Stop-Witness $wit }
        $w = Read-Witness $wf
        $want = $text; if ($Break) { $want = "$text (broken on purpose by -Break)" }
        $seen = Assert-Seen $a $w @(
            (Stage-Editor $a "the editor is empty" ""),
            (Stage-Editor $a "the editor holds the typed text" $want),
            (Stage-Saved $a $file))
        Check-File $file $text
        $seen
    } (Rel $wf) | Out-Null
    Close-App $a

    # 4. A Script file with a wrong check, run by the engine (Script files: POST /api/runs, `test`): it must fail at that
    # step, and nothing after it may run.
    $file2 = Join-Path $a.files "never-saved.txt"
    Write-Script $a "broken" (Script-Steps $a $true)
    $wf = Join-Path $script:Witness "$id-broken.jsonl"
    $log = Join-Path $script:Logs "$id-broken.log"
    Run-Test $id "$id/must-fail" "$($a.title): a Script file with a wrong check fails at that step, and stops there" {
        $wit = Start-Witness @("--process", $a.process) $wf 90
        try {
            $op = Start-Operation "/api/runs" ([ordered]@{ command = "test"; target = "$($a.id)/broken"; start = $true
                new_instance = $true; background = $true; params = [ordered]@{ text = $text; path = $file2 }; log = $log
                goal = "release test, must fail" })
            $run = Wait-Operation $op 600
            $lines = (@($run.events | Where-Object { (Get-Field $_ "type") -eq "line" }) | ForEach-Object { [string](Get-Field $_ "text") }) -join "`n"
            [IO.File]::WriteAllText("$log.out.txt", $lines, $Utf8)
            $steps = @($run.events | Where-Object { (Get-Field $_ "type") -eq "step" })
            $fail = @($steps | Where-Object { -not (Get-Field $_ "ok") })
            Check ((Get-Field $run.result "code") -eq 1) "the run's code is 1 (a step failed)" "code $(Get-Field $run.result 'code'), state $($run.state)"
            Check ($fail.Count -eq 1 -and ([string](Get-Field $fail[0] "name")).Contains("deliberately wrong")) "the one failed step is 'Check the text (deliberately wrong)'" ("failed steps: " + (($fail | ForEach-Object { Get-Field $_ "name" }) -join " | "))
            Check ($steps.Count -and (Get-Field $steps[$steps.Count - 1] "index") -eq (Get-Field $fail[0] "index") -and $lines -notmatch '::step ok [0-9.]+ Save') "no step after it ran" "a later step ran"
        } finally { Close-App $a "" 0; Stop-Witness $wit }
        $w = Read-Witness $wf
        $seen = Assert-Seen $a $w @((Stage-Editor $a "the editor holds the typed text (what the app really shows)" $text))
        Check (-not (Test-Path -LiteralPath $file2)) "no file saved" "the file exists"
        $seen
    } (Rel $log) | Out-Null
    Close-App $a

    # 5. The MCP server: an agent's way in.
    $log = Join-Path $script:Logs "$id-mcp.jsonl"
    Run-Test $id "$id/mcp" "$($a.title): the MCP server starts the app, types, reads it back; the engine's tree read confirms" {
        Test-Mcp $a $text $log
    } (Rel $log) | Out-Null
    Close-App $a "" 0
}

function Test-Mcp($a, [string]$text, [string]$log) {
    # Windows PowerShell's Process writes the console's input encoding's preamble (a UTF-8 BOM under code page 65001) to a
    # redirected stdin at once; the server would read it as a broken first message. A BOM-less input encoding avoids it.
    try { [Console]::InputEncoding = $Utf8 } catch { }
    $psi = New-Object System.Diagnostics.ProcessStartInfo($script:U, "mcp --background")
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = $Utf8; $psi.StandardErrorEncoding = $Utf8
    $p = [System.Diagnostics.Process]::Start($psi)
    Remember-Pid $p.Id
    $errTask = $p.StandardError.ReadToEndAsync()
    $in = New-Object System.IO.StreamWriter($p.StandardInput.BaseStream, $Utf8)
    $in.AutoFlush = $true
    $lines = New-Object System.Collections.Generic.List[string]
    $script:mcpId = 0
    $send = {
        param([string]$method, $params, [int]$timeout = 120, [bool]$notify = $false)
        $msg = [ordered]@{ jsonrpc = "2.0"; method = $method }
        if (-not $notify) { $script:mcpId++; $msg.id = $script:mcpId }
        if ($null -ne $params) { $msg.params = $params }
        $json = $msg | ConvertTo-Json -Depth 10 -Compress
        $lines.Add("> $json"); $in.WriteLine($json)
        if ($notify) { return $null }
        $end = (Get-Date).AddSeconds($timeout)
        while ((Get-Date) -lt $end) {
            $task = $p.StandardOutput.ReadLineAsync()
            if (-not $task.Wait([int][math]::Max(1000, ($end - (Get-Date)).TotalMilliseconds))) { break }
            $line = $task.Result
            if ($null -eq $line) { break }
            $lines.Add("< $line")
            $o = Parse-Json $line
            if ((Get-Field $o "id") -eq $script:mcpId) { return $o }
        }
        throw [Fail]::new("an answer to $method within $timeout s", "none (the server " + $(if ($p.HasExited) { "ended, exit $($p.ExitCode)" } else { "is silent" }) + ")")
    }
    $tool = {
        param([string]$name, $arguments, [int]$timeout = 120)
        $o = & $send "tools/call" ([ordered]@{ name = $name; arguments = $arguments }) $timeout
        $res = Get-Field $o "result"
        $txt = (@(Get-Field $res "content") | ForEach-Object { Get-Field $_ "text" }) -join "`n"
        Check ($res -and -not (Get-Field $res "isError")) "$name succeeds" (Hide-Private $txt)
        return $txt
    }
    try {
        $init = & $send "initialize" ([ordered]@{ protocolVersion = "2025-06-18"; capabilities = @{}; clientInfo = @{ name = "uiagent-release-tests"; version = "1" } })
        Check ($null -ne (Get-Field (Get-Field $init "result") "serverInfo")) "initialize answers with serverInfo" "no serverInfo"
        & $send "notifications/initialized" $null 5 $true | Out-Null
        $list = & $send "tools/list" @{}
        $names = @(@(Get-Field (Get-Field $list "result") "tools") | ForEach-Object { Get-Field $_ "name" })
        foreach ($need in "ui_start", "ui_snapshot", "ui_find", "ui_act", "ui_read", "ui_wait") {
            Check ($names -contains $need) "tools/list has $need" ("tools: " + ($names -join ", "))
        }
        $started = & $tool "ui_start" ([ordered]@{ app = $a.id; new_instance = $true; explore = $false }) 120
        $m = [regex]::Match($started, '"pid":\s*(\d+)')
        Check $m.Success "ui_start names the pid" $started
        $appPid = [int]$m.Groups[1].Value
        Remember-Pid $appPid
        foreach ($s in $a.newTab) {
            if ($s.ContainsKey("pause")) { Start-Sleep -Seconds $s.pause; continue }
            if ($s.ContainsKey("wait")) { & $tool "ui_wait" ([ordered]@{ target = $s.wait; timeout = 20 }) | Out-Null }
            else { & $tool "ui_act" ([ordered]@{ action = $s.action; target = $s.target }) | Out-Null }
        }
        & $tool "ui_act" ([ordered]@{ action = "type"; target = $a.editor; value = $text }) | Out-Null
        $snap = & $tool "ui_snapshot" ([ordered]@{})
        Check ($snap.Contains($text)) "ui_snapshot shows the typed text" "it doesn't"
        $w = @{ trees = @(Read-App "tree" @{ pid = $appPid }); end = $null }
        $seen = Assert-Seen $a $w @((Stage-Editor $a "the editor holds the text typed over MCP" $text))
        $in.Close()
        Check ($p.WaitForExit(20000)) "the MCP server ends when its input closes" "it still runs after 20 s"
        return "$($names.Count) tools; $seen"
    } finally {
        try { $in.Close() } catch { }
        if (-not $p.HasExited) { Stop-Tree $p.Id }
        $errTask.Wait(3000) | Out-Null
        [IO.File]::WriteAllLines($log, $lines, $Utf8)
    }
}

# ---------------------------------------------------------------- Eclipse

function Test-Eclipse($a) {
    $id = $a.id
    $name = "RtProject$(Get-Random -Minimum 100 -Maximum 999)"
    $script:Known.Add($name)
    $scr = [ordered]@{
        title = "Create a general project"; group = "Release tests"
        app = @{ window = "Eclipse"; process = "eclipse.exe" }
        params = @(@{ name = "name"; label = "Project name"; default = "Demo"; required = $true })
        steps = @(
            @{ do = "menu"; value = "Help > Welcome"; say = "Show the Welcome page, open or not" },
            @{ do = "wait"; target = 'tabitem "Welcome"'; timeout = 60 },
            @{ do = "context_menu"; target = 'tabitem "Welcome"'; value = "Close"; say = "Close the Welcome page" },
            @{ do = "wait"; target = 'tabitem "Welcome"'; state = "gone" },
            @{ do = "menu"; value = "Window > Show View > Project Explorer"; say = "Show the Project Explorer" },
            @{ do = "menu"; value = "File > New > Project..."; say = "Open the New Project wizard" },
            @{ do = "wait"; target = 'window "New Project"'; timeout = 30 },
            @{ do = "expand"; target = 'window "New Project" >> treeitem "General"' },
            @{ do = "select"; target = 'window "New Project" >> treeitem "Project"'
               expect = @(@{ target = 'window "New Project" >> button "Next"'; state = "enabled" }) },
            @{ do = "click"; target = 'window "New Project" >> button "Next"' },
            @{ do = "set_value"; target = 'window "New Project" >> edit "Project name:"'; value = '${name}'
               expect = @(@{ target = 'window "New Project" >> button "Finish"'; state = "enabled" }) },
            @{ do = "click"; target = 'window "New Project" >> button "Finish"'; say = "Finish" },
            @{ do = "wait"; target = 'window "New Project"'; state = "gone"; timeout = 60 })
        postcondition = @(@{ target = 'tab "Project Explorer" >> treeitem "${name}"'; state = "exists" })
    }
    Write-Script $a "new-project" $scr
    $wf = Join-Path $script:Witness "$id-project.jsonl"
    $log = Join-Path $script:Logs "$id-project.log"
    Run-Test $id "$id/project" "Eclipse: a Script file run by the engine creates a project in a new workspace; the witness and the files confirm it" {
        $wit = Start-Witness @("--process", $a.process) $wf 300 1800 1
        $op = Start-Operation "/api/runs" ([ordered]@{ command = "test"; target = "eclipse/new-project"; start = $true
            new_instance = $true; background = $true; params = [ordered]@{ name = $name }; log = $log; goal = "release test" })
        $run = Wait-Operation $op 900
        $lines = (@($run.events | Where-Object { (Get-Field $_ "type") -eq "line" }) | ForEach-Object { [string](Get-Field $_ "text") }) -join "`n"
        [IO.File]::WriteAllText("$log.out.txt", $lines, $Utf8)
        Check ((Get-Field $run.result "code") -eq 0 -and $lines -match '::done PASSED') "the run's code is 0, with ::done PASSED" ("code $(Get-Field $run.result 'code'): " + (($lines -split "`n" | Where-Object { $_ -match '^::(step fail|expected|found|done|error)' }) -join " | "))
        # Read the app the run left open: a read through the engine on a big app.
        Read-App "find" @{ process = $a.process } @{ selector = "treeitem `"$name`"" } 120 | Out-Null
        Close-App $a
        Stop-Witness $wit 30
        $w = Read-Witness $wf
        $want = $name; if ($Break) { $want = "$name-broken-on-purpose" }
        $seen = Assert-Seen $a $w @(
            @{ kind = "menubar"; say = "the workbench with a menu bar" },
            @{ kind = "window"; text = "New Project"; say = "the window 'New Project'" },
            @{ kind = "created"; text = $want; say = "the project '$want' in the Project Explorer, the wizard closed" })
        Check ($w.end -and (Get-Field $w.end "reason") -eq "closed") "the witness ends with reason 'closed'" ("end line: " + $(if ($w.end) { ConvertTo-Json $w.end -Compress } else { "none" }))
        $proj = Join-Path $a.workspace "$name\.project"
        Check (Test-Path -LiteralPath $proj) "the workspace holds $name\.project" "no such file"
        Check ([IO.File]::ReadAllText($proj).Contains("<name>$name</name>")) ".project names the project" "it doesn't"
        $seen
    } (Rel $log) | Out-Null
    Close-App $a
}

# ---------------------------------------------------------------- the run

function Write-Report([string]$result, [string]$version, [string]$sha) {
    $finished = Get-Date
    $rep = [ordered]@{
        result = $result; version = $version; exe_sha256 = $sha
        started = $RunStart.ToString("o"); seconds = [math]::Round(($finished - $RunStart).TotalSeconds)
        powershell = $PSVersionTable.PSVersion.ToString(); windows = [Environment]::OSVersion.Version.ToString()
        broken_on_purpose = [bool]$Break
        apps = @($script:Apps); tests = @($script:Tests)
        passed = @($script:Tests | Where-Object { $_.result -eq "passed" }).Count
        failed = @($script:Tests | Where-Object { $_.result -eq "failed" }).Count
    }
    [IO.File]::WriteAllText((Join-Path $script:OutDir "report.json"), ($rep | ConvertTo-Json -Depth 6), $Utf8)
    $md = New-Object System.Collections.Generic.List[string]
    $md.Add("# uiagent release tests: $result")
    $md.Add("")
    $md.Add("- Exe: $version")
    $md.Add("- SHA-256: $sha")
    $md.Add("- Took: $($rep.seconds) s; PowerShell $($rep.powershell); Windows $($rep.windows)")
    if ($Break) { $md.Add("- Run with -Break: one expectation per app was wrong on purpose, so this run must fail") }
    $md.Add("- Passed: $($rep.passed), failed: $($rep.failed)")
    $md.Add("")
    $md.Add("## Apps")
    $md.Add("")
    $md.Add("| App | Status | Why |")
    $md.Add("|---|---|---|")
    foreach ($x in $script:Apps) { $md.Add("| $($x.app) | $($x.status) | $($x.reason) |") }
    $md.Add("")
    $md.Add("## Tests")
    $md.Add("")
    $md.Add("| Result | Test | Seconds |")
    $md.Add("|---|---|---|")
    foreach ($t in $script:Tests) { $md.Add("| $($t.result.ToUpper()) | $($t.name) | $($t.seconds) |") }
    $bad = @($script:Tests | Where-Object { $_.result -eq "failed" })
    if ($bad.Count) {
        $md.Add("")
        $md.Add("## Failures")
        foreach ($t in $bad) {
            $md.Add("")
            $md.Add("### $($t.id)")
            $md.Add("")
            $md.Add("- Expected: $($t.expected)")
            $md.Add("- Found: $($t.found)")
            if ($t.log) { $md.Add("- Log on this PC: $($t.log) (in the results folder; don't send it, it may hold this PC's paths)") }
        }
    }
    [IO.File]::WriteAllLines((Join-Path $script:OutDir "report.md"), $md, $Utf8)
}

# Where things are (the user's real folders, before this run moves uiagent's own)
$script:RealProfile = $env:USERPROFILE
$script:RealLocal = $env:LOCALAPPDATA
$script:RealAppData = $env:APPDATA
$script:RealTemp = [IO.Path]::GetTempPath().TrimEnd("\")

if (-not $Exe) {
    foreach ($c in (Join-Path $Here "uiagent.exe"), (Join-Path (Split-Path $Here) "uiagent.exe")) { if (Test-Path -LiteralPath $c) { $Exe = $c; break } }
}
if (-not $Exe -or -not (Test-Path -LiteralPath $Exe -PathType Leaf)) {
    Write-Host "uiagent.exe not found next to this folder or in it; give it with -Exe PATH"
    exit 2
}
$Exe = (Resolve-Path -LiteralPath $Exe).Path
if (-not $Out) { $Out = Join-Path (Split-Path $Here) ("uiagent-test-results\" + $RunStart.ToString("yyyyMMdd-HHmmss")) }
New-Item -ItemType Directory -Force $Out | Out-Null
$script:OutDir = (Resolve-Path -LiteralPath $Out).Path
$script:Work = Join-Path $script:OutDir "work"
$script:Logs = Join-Path $script:OutDir "logs"
$script:Witness = Join-Path $script:OutDir "witness"
$script:Ws = Join-Path $script:Work "workspace"
foreach ($d in $script:Work, $script:Logs, $script:Witness, $script:Ws) { New-Item -ItemType Directory -Force $d | Out-Null }
$script:Transcript = New-Object System.Collections.Generic.List[string]

# A copy of the exe: every process from this file is this run's, and nothing else uses it. The release is a folder build:
# uiagent.exe runs only with its _internal folder beside it, so that is copied too.
$script:U = Join-Path $script:Work "uiagent.exe"
Copy-Item -LiteralPath $Exe -Destination $script:U -Force
$internal = Join-Path (Split-Path $Exe) "_internal"
if (Test-Path -LiteralPath $internal -PathType Container) {
    Copy-Item -LiteralPath $internal -Destination (Join-Path $script:Work "_internal") -Recurse -Force
}
$sha = Get-Sha256 $script:U

# This process's environment, which every command inherits: uiagent's folders in this run's work folder, its own hidden
# desktop and port, no variable of the user's uiagent setup (but the PC's input policy cap).
$saved = @{}
Get-ChildItem env: | ForEach-Object { $saved[$_.Name] = $_.Value }
foreach ($v in @(Get-ChildItem env: | Where-Object { $_.Name -like "UIAGENT_*" -and $_.Name -ne "UIAGENT_MAX_POLICY" })) {
    Remove-Item "env:$($v.Name)"
}
$data = Join-Path $script:Work "data"
$env:UIAGENT_STUDIO_DIR = "$data\studio"; $env:UIAGENT_MODEL_DIR = "$data\models"; $env:UIAGENT_DOCS_ROOT = "$data\docs"
$env:UIAGENT_MAP_DIR = "$data\maps"; $env:UIAGENT_LOG = "$data\runlogs"; $env:UIAGENT_STUDIO_PORT = "0"; $env:UIAGENT_LEARN = "0"
$env:UIAGENT_DESKTOP = "uiagent-release-tests-$PID"; $env:UIAGENT_WORKSPACE = $script:Ws
$env:LOCALAPPDATA = "$data\localappdata"
New-Item -ItemType Directory -Force $env:LOCALAPPDATA | Out-Null

$exitCode = 1
try {
    Say "uiagent release tests"
    Say "  exe:     $Exe"
    Say "  results: $($script:OutDir)"
    Say ""
    $version = ""
    Run-Test "uiagent" "version" "uiagent.exe --version names the commit it was built from" {
        $r = Invoke-U @("--version") 60
        $script:version = $r.out.Trim()
        Check ($r.code -eq 0 -and $script:version -match '^uiagent [0-9a-f]{7,} ') "exit 0 and 'uiagent <commit> <subject> ...'" "exit $($r.code): $($r.out.Trim()) $($r.err.Trim())"
        if ($Commit) { Check ($script:version.Contains($Commit.Substring(0, [math]::Min(7, $Commit.Length)))) "commit $Commit" $script:version }
        $script:version
    } | Out-Null
    $version = $script:version

    $appList = New-Apps
    $tested = 0; $todo = @()
    foreach ($a in $appList) {
        $why = ""
        if (-not $a.exe) { $why = "not found on this PC (give its path: see GUIDE.md)"; $say = "not found on this PC" }
        else {
            $busy = Open-ByUser $a.process
            if (-not $busy -and $a.ContainsKey("single") -and @(Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($a.process)) -ErrorAction SilentlyContinue).Count) { $busy = $true }
            if ($busy) { $why = "the user has it open; it is not touched (close it to test it)"; $say = "open on the user's desktop: not touched" }
        }
        if ($why) {
            [void]$script:Apps.Add([ordered]@{ app = $a.id; status = "skipped"; reason = $why })
            Say "$($a.title): SKIPPED $say"
            continue
        }
        $tested++; $todo += $a
        [void]$script:Apps.Add([ordered]@{ app = $a.id; status = "tested"; reason = "" })
    }
    if ($tested) {
        Run-Test "uiagent" "engine" "the engine starts from the copy on this run's hidden desktop and answers its API (api 1)" { Start-Engine } | Out-Null
        try {
            foreach ($a in $todo) { Write-AppFiles $a; Save-Guards $a; Register-App $a }
            foreach ($a in $todo) {
                Say ""
                Say "$($a.title)"
                try {
                    if ($a.kind -eq "editor") { Test-Editor $a } else { Test-Eclipse $a }
                } catch {
                    Add-Result $a.id "$($a.id)/run" "$($a.title): the tests run to their end" "failed" 0 "no error" "$($_.Exception.Message) (line $($_.InvocationInfo.ScriptLineNumber))"
                } finally { Close-App $a }
            }
        } finally {
            # Every process of this run is ended first, then the folders are put back: nothing can write there again.
            Stop-Engine
            Stop-Ours
            Say ""
            foreach ($a in $todo) {
                $g = Restore-Guards $a
                Run-Test $a.id "$($a.id)/user-files" "$($a.title): the user's settings and documents are as before" {
                    Check ($g.still.Count -eq 0) "the user's folders as before the test" ("still different: " + ($g.still -join "; "))
                    if ($g.changed.Count) { "the app wrote there and it was put back: " + ($g.changed -join "; ") } else { "untouched" }
                } | Out-Null
            }
        }
    }
    Say ""
    if (-not $tested) {
        Add-Result "uiagent" "apps" "at least one app could be tested" "failed" 0 "Notepad++, Windows Notepad or Eclipse, installed and not open" (($script:Apps | ForEach-Object { "$($_.app): $($_.reason)" }) -join "; ")
    }
} catch {
    Add-Result "uiagent" "run" "the release tests run to their end" "failed" 0 "no error" "$($_.Exception.Message) (line $($_.InvocationInfo.ScriptLineNumber))"
} finally {
    # Whatever happened: end every process of this run, then check that none is left.
    if ($script:Url) { try { Invoke-U @("background", "close", "--force", "--timeout", "20") 60 | Out-Null } catch { } }
    Stop-Engine
    Stop-Ours
    $left = @(Find-Ours)
    Add-Result "uiagent" "no-leftovers" "no process of this run is left" $(if ($left.Count) { "failed" } else { "passed" }) 0 `
        "none" (($left | ForEach-Object { "$($_.Name) (pid $($_.ProcessId))" }) -join ", ")
    foreach ($k in @(Get-ChildItem env: | ForEach-Object { $_.Name })) { if (-not $saved.ContainsKey($k)) { Remove-Item "env:$k" -ErrorAction SilentlyContinue } }
    foreach ($k in $saved.Keys) { Set-Item "env:$k" $saved[$k] }
    [IO.File]::WriteAllLines((Join-Path $script:Logs "commands.txt"), $script:Transcript, $Utf8)

    $failed = @($script:Tests | Where-Object { $_.result -eq "failed" }).Count
    $result = if ($failed) { "FAILED" } else { "PASSED" }
    Write-Report $result $version $sha
    if (-not $failed) {
        $exitCode = 0
        if (-not $Keep) { Remove-Item -LiteralPath $script:Work -Recurse -Force -ErrorAction SilentlyContinue }
    }
    Say "RELEASE TESTS: $result ($(@($script:Tests | Where-Object { $_.result -eq 'passed' }).Count) passed, $failed failed)"
    Say "report: $(Join-Path $script:OutDir 'report.md')"
}
exit $exitCode
