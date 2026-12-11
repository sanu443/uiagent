# PROTOTYPE: compile the UIA bridge with the C# compiler that ships with .NET Framework 4 (no install).
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
& "$fw\csc.exe" /nologo /optimize /out:"$PSScriptRoot\bridge.exe" `
    /r:"$fw\WPF\UIAutomationClient.dll" /r:"$fw\WPF\UIAutomationTypes.dll" /r:"$fw\WPF\WindowsBase.dll" `
    /r:"$fw\System.Web.Extensions.dll" "$PSScriptRoot\bridge.cs"
