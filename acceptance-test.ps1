# The acceptance test before a release (docs/release.md): a new Claude agent gets only uiagent.exe (with its _internal folder)
# and AGENT_MANUAL.md in an empty folder and does the whole flow on Notepad++ and Eclipse, in the background, through the
# engine's HTTP API as the manual describes (PowerShell), with one task on the command line and one over MCP.
# Prompt: docs/prompts/acceptance-test.md. It makes real LLM calls (the agent, and Studio's chats): only with the user's OK.
# Usage: .\acceptance-test.ps1 -Folder <new folder> [-Model sonnet] [-Port 8790]. Build first (build-exe.ps1). Exit 0: its report
# ends with ACCEPTANCE: PASSED. Next to the folder: <folder>.transcript.jsonl (everything it did) and <folder>.report.md.
param([Parameter(Mandatory)][string]$Folder, [string]$Model = "sonnet", [int]$Port = 8790,
      [string]$Exe = (Join-Path $PSScriptRoot "dist\uiagent\uiagent.exe"))
$ErrorActionPreference = "Stop"
$Folder = [IO.Path]::GetFullPath($Folder)
if (Test-Path $Folder) { throw "$Folder exists: the agent needs a new, empty folder" }
if (Get-Process "notepad++", "eclipse" -ErrorAction SilentlyContinue) { throw "close Notepad++ and Eclipse first" }
New-Item -ItemType Directory $Folder | Out-Null
Copy-Item $Exe (Join-Path $Folder "uiagent.exe")
Copy-Item (Join-Path (Split-Path $Exe) "_internal") $Folder -Recurse   # the folder build runs only with it (docs/release.md)
Copy-Item (Join-Path $PSScriptRoot "AGENT_MANUAL.md") $Folder

$text = Get-Content -Raw -Encoding utf8 (Join-Path $PSScriptRoot "docs\prompts\acceptance-test.md")
$prompt = [regex]::Match($text, '(?s)\n````\r?\n(.*?)\r?\n````').Groups[1].Value.Replace("{FOLDER}", $Folder)

# An environment made from nothing: no Python, no repo, no other tools on PATH; only Windows, PowerShell and the claude CLI.
# LOCALAPPDATA and USERPROFILE stay the user's (claude's sign-in); uiagent's own folders are inside the agent's folder.
$claude = (Get-Command claude).Source
$data = Join-Path $Folder "data"
$envs = @{
    PATH = (@("$env:SystemRoot\System32", $env:SystemRoot, "$env:SystemRoot\System32\WindowsPowerShell\v1.0",
              "$env:ProgramFiles\PowerShell\7", (Split-Path $claude)) -join ";")
    UIAGENT_STUDIO_DIR = "$data\studio"; UIAGENT_MODEL_DIR = "$data\models"; UIAGENT_DOCS_ROOT = "$data\docs"
    UIAGENT_MAP_DIR = "$data\maps"; UIAGENT_LOG = "$data\logs"; UIAGENT_STUDIO_PORT = "$Port"
    UIAGENT_DESKTOP = "uiagent-acceptance-$Port"
    CLAUDE_CODE_USE_POWERSHELL_TOOL = "1"; BASH_DEFAULT_TIMEOUT_MS = "600000"; BASH_MAX_TIMEOUT_MS = "900000"
}
foreach ($n in "SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
         "APPDATA", "LOCALAPPDATA", "ProgramData", "ALLUSERSPROFILE", "PUBLIC", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
         "CommonProgramFiles", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE") {
    $v = [Environment]::GetEnvironmentVariable($n); if ($v) { $envs[$n] = $v }
}
$mcp = @{ mcpServers = @{ uiagent = @{ type = "stdio"; command = "$Folder\uiagent.exe"; args = @("mcp", "--background") } } }
$config = "$Folder.mcp.json"
$mcp | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 $config

$p = [Diagnostics.ProcessStartInfo]::new($claude)
$p.WorkingDirectory = $Folder
$p.UseShellExecute = $false
$p.RedirectStandardInput = $p.RedirectStandardOutput = $true
$p.StandardOutputEncoding = $p.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
$p.Environment.Clear()
foreach ($k in $envs.Keys) { $p.Environment[$k] = $envs[$k] }
# An explicit allow list: PowerShell (the API is called from it, with the manual's helper in a file it writes), its MCP
# server, and files in this folder. Whatever else would ask is refused. The prompt forbids other programs; the transcript
# shows every command.
foreach ($a in "-p", "--model", $Model, "--restricted", "--permission-prompts", "none",
         "--tools", "PowerShell,Read,Write,Edit,Glob", "--strict-mcp-config", "--mcp-config", $config,
         "--allowedTools", "PowerShell,Read(./**),Write(./**),Edit(./**),mcp__uiagent",
         "--output-format", "stream-json", "--verbose") { $p.ArgumentList.Add($a) }
$run = [Diagnostics.Process]::Start($p)
$run.StandardInput.Write($prompt)
$run.StandardInput.Close()
$out = [IO.StreamWriter]::new("$Folder.transcript.jsonl", $false, [Text.UTF8Encoding]::new($false))
$report = ""
while ($null -ne ($line = $run.StandardOutput.ReadLine())) {
    $out.WriteLine($line); $out.Flush()
    if ($line.StartsWith('{"type":"result"') -or $line.Contains('"type":"result"')) {
        try { $e = $line | ConvertFrom-Json; if ($e.type -eq "result") { $report = [string]$e.result } } catch { }
    }
}
$run.WaitForExit()
$out.Close()
$report | Set-Content -Encoding utf8 "$Folder.report.md"
$report
if ($report -match '(?m)^\W*ACCEPTANCE: PASSED\W*$') { exit 0 } else { exit 1 }
