# Compile the UIA bridge with the C# compiler that ships with .NET Framework 4 (no install, no admin).
param([string]$Out = "$PSScriptRoot\bridge.exe")
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
& "$fw\csc.exe" /nologo /optimize /out:"$Out" `
    /r:"$fw\WPF\UIAutomationClient.dll" /r:"$fw\WPF\UIAutomationTypes.dll" /r:"$fw\WPF\WindowsBase.dll" `
    /r:"$fw\System.Web.Extensions.dll" "$PSScriptRoot\bridge.cs"
exit $LASTEXITCODE
