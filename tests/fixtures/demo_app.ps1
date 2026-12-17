# Small classic Win32/WinForms app used as a deterministic test target.
# Runs on stock Windows PowerShell 5.1 (.NET Framework): no install needed.
# It has a native menu bar (MainMenu -> HMENU), labelled inputs, a checkbox, a combo,
# a list, a status label, a password field, a long text and a modal dialog, i.e. the shapes classic apps are made of.
# -HangAfter N: after N seconds its UI thread blocks for two minutes in a handler (a hung app, for UIA's timeouts).
# -Items N: N rows in the list (a big tree).
# -BusyClick N: a button "Flash" whose click handler blocks the UI thread for N seconds (a flash run synchronously), then
#   sets the status to "Flashed K" (K = presses so far).
# -StartPage: like vFlash's start page, a panel with texts that have a click handler (Disguised controls): "Open ..." (the
#   status says "Opened K") and "About ..." (the modal dialog), and a plain caption "Recent projects"; and a menu bar the
#   app draws itself (MenuStrip) instead of the native one, with an item "About..." that opens the modal dialog.
# -Late N: controls that react N seconds (a fraction is fine) after the press, the app staying responsive: "Load" enables
#   the button "Go" and the menu item Tools > Run, both disabled until then (status "Went K" / "Ran K"); "Late dialog"
#   opens the About dialog; "Next" turns the wizard's page: label "Page 1" to "Page 2", with the same field "Answer" on both, and
#   the page being left takes what its field holds at that moment ("page 1 got X" in the list, "default" for the next).
param([string]$Title = "uiagent demo", [int]$HangAfter = 0, [int]$Items = 0, [int]$BusyClick = 0, [switch]$StartPage,
      [double]$Late = 0)

Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = $Title
$form.Width = 520; $form.Height = 420
$form.StartPosition = "Manual"; $form.Left = 40; $form.Top = 40

$lblName = New-Object System.Windows.Forms.Label
$lblName.Text = "Project name:"; $lblName.Left = 12; $lblName.Top = 16; $lblName.AutoSize = $true
$txtName = New-Object System.Windows.Forms.TextBox
$txtName.Name = "projectName"; $txtName.Left = 120; $txtName.Top = 12; $txtName.Width = 250

$lblKind = New-Object System.Windows.Forms.Label
$lblKind.Text = "Kind:"; $lblKind.Left = 12; $lblKind.Top = 50; $lblKind.AutoSize = $true
$cmbKind = New-Object System.Windows.Forms.ComboBox
$cmbKind.Name = "kind"; $cmbKind.Left = 120; $cmbKind.Top = 46; $cmbKind.Width = 150
$cmbKind.DropDownStyle = "DropDownList"
[void]$cmbKind.Items.AddRange(@("Library", "Application", "Plugin"))
$cmbKind.SelectedIndex = 0

$chk = New-Object System.Windows.Forms.CheckBox
$chk.Name = "createTests"; $chk.Text = "Create tests"; $chk.Left = 120; $chk.Top = 80; $chk.AutoSize = $true

$lst = New-Object System.Windows.Forms.ListBox
$lst.Name = "projects"; $lst.Left = 12; $lst.Top = 150; $lst.Width = 480; $lst.Height = 120
if ($Items -gt 0) { [void]$lst.Items.AddRange([object[]](1..$Items | ForEach-Object { "Row $_" })) }

$btnAdd = New-Object System.Windows.Forms.Button
$btnAdd.Name = "add"; $btnAdd.Text = "Add"; $btnAdd.Left = 120; $btnAdd.Top = 110; $btnAdd.Enabled = $false

$btnAbout = New-Object System.Windows.Forms.Button
$btnAbout.Name = "aboutButton"; $btnAbout.Text = "About..."; $btnAbout.Left = 210; $btnAbout.Top = 110

$status = New-Object System.Windows.Forms.Label
$status.Name = "status"; $status.Text = "Ready"; $status.Left = 12; $status.Top = 285; $status.Width = 480

# A password field, and a text longer than an outline line shows.
$lblPassword = New-Object System.Windows.Forms.Label
$lblPassword.Text = "Password:"; $lblPassword.Left = 12; $lblPassword.Top = 314; $lblPassword.AutoSize = $true
$txtPassword = New-Object System.Windows.Forms.TextBox
$txtPassword.Name = "password"; $txtPassword.Left = 120; $txtPassword.Top = 310; $txtPassword.Width = 150
$txtPassword.UseSystemPasswordChar = $true; $txtPassword.Text = "demo-secret-4711"
$lblNote = New-Object System.Windows.Forms.Label
$lblNote.Name = "note"; $lblNote.Left = 290; $lblNote.Top = 310; $lblNote.Width = 200; $lblNote.Height = 40
$lblNote.Text = "A long note: " + ("0123456789" * 12) + " end"

$txtName.Add_TextChanged({ $btnAdd.Enabled = ($txtName.Text.Trim().Length -gt 0) })
$doAdd = {
    $item = "{0} ({1}{2})" -f $txtName.Text, $cmbKind.SelectedItem, ($(if ($chk.Checked) { ", tests" } else { "" }))
    [void]$lst.Items.Add($item)
    $status.Text = "Added " + $txtName.Text
    $txtName.Text = ""
}
$btnAdd.Add_Click($doAdd)
$showAbout = {
    $dlg = New-Object System.Windows.Forms.Form
    $dlg.Text = "About demo"; $dlg.Width = 300; $dlg.Height = 160
    $dlg.StartPosition = "CenterParent"
    $msg = New-Object System.Windows.Forms.Label
    $msg.Text = "uiagent demo 1.0"; $msg.Left = 20; $msg.Top = 20; $msg.AutoSize = $true
    $ok = New-Object System.Windows.Forms.Button
    $ok.Text = "OK"; $ok.Name = "ok"; $ok.Left = 100; $ok.Top = 70
    $ok.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $dlg.Controls.AddRange(@($msg, $ok)); $dlg.AcceptButton = $ok
    [void]$dlg.ShowDialog($form)
    $status.Text = "About closed"
}
$btnAbout.Add_Click($showAbout)

# Classic native menu bar (HMENU), like old Win32 / MFC apps.
$menu = New-Object System.Windows.Forms.MainMenu
$mFile = $menu.MenuItems.Add("&File")
$mNew = $mFile.MenuItems.Add("&New")
[void]$mNew.MenuItems.Add("&Project", { $txtName.Text = "FromMenu"; $status.Text = "New project from menu" })
[void]$mFile.MenuItems.Add("-")
[void]$mFile.MenuItems.Add("&Clear list", { $lst.Items.Clear(); $status.Text = "List cleared" })
$mDisabled = $mFile.MenuItems.Add("&Disabled item"); $mDisabled.Enabled = $false
[void]$mFile.MenuItems.Add("E&xit", { $form.Close() })
$mHelp = $menu.MenuItems.Add("&Help")
[void]$mHelp.MenuItems.Add("&About...", $showAbout)
$form.Menu = $menu

$form.Controls.AddRange(@($lblName, $txtName, $lblKind, $cmbKind, $chk, $btnAdd, $btnAbout, $lst, $status,
    $lblPassword, $txtPassword, $lblNote))
if ($BusyClick -gt 0) {
    $script:flashes = 0
    $btnFlash = New-Object System.Windows.Forms.Button
    $btnFlash.Name = "flash"; $btnFlash.Text = "Flash"; $btnFlash.Left = 300; $btnFlash.Top = 110
    $btnFlash.Add_Click({
        $status.Text = "Flashing..."
        [System.Threading.Thread]::Sleep($BusyClick * 1000)
        $script:flashes++
        $status.Text = "Flashed $($script:flashes)"
    })
    $form.Controls.Add($btnFlash)
}
if ($StartPage) {
    $script:opened = 0
    $start = New-Object System.Windows.Forms.Panel
    $start.Name = "startPage"; $start.Left = 12; $start.Top = 350; $start.Width = 480; $start.Height = 60
    $caption = New-Object System.Windows.Forms.Label
    $caption.Name = "recent"; $caption.Text = "Recent projects"; $caption.Left = 8; $caption.Top = 6; $caption.AutoSize = $true
    $open = New-Object System.Windows.Forms.Label
    $open.Name = "openProject"; $open.Text = "Open ..."; $open.Left = 8; $open.Top = 32; $open.AutoSize = $true
    $open.Add_Click({ $script:opened++; $status.Text = "Opened $($script:opened)" })
    $about = New-Object System.Windows.Forms.Label
    $about.Name = "aboutText"; $about.Text = "About ..."; $about.Left = 120; $about.Top = 32; $about.AutoSize = $true
    $about.Add_Click($showAbout)
    $start.Controls.AddRange(@($caption, $open, $about))
    $form.Controls.Add($start)
    $form.Height = 480
    $form.Menu = $null
    $strip = New-Object System.Windows.Forms.MenuStrip
    $strip.Name = "drawnMenu"
    $dFile = New-Object System.Windows.Forms.ToolStripMenuItem "&File"
    [void]$dFile.DropDownItems.Add("&Open project", $null, { $status.Text = "Opened from the menu bar" })
    [void]$dFile.DropDownItems.Add("&About...", $null, $showAbout)
    [void]$strip.Items.Add($dFile)
    $form.Controls.Add($strip); $form.MainMenuStrip = $strip
}
if ($Late -gt 0) {
    $script:went = 0; $script:ran = 0; $script:page = 1
    function Start-Later([scriptblock]$Do) {
        $t = New-Object System.Windows.Forms.Timer
        $t.Interval = [int]($Late * 1000); $t.Tag = $Do
        $t.Add_Tick({ param($sender) $sender.Stop(); & $sender.Tag })
        $t.Start()
    }
    function New-LateButton([string]$Name, [string]$Text, [int]$Left, [int]$Width) {
        $b = New-Object System.Windows.Forms.Button
        $b.Name = $Name; $b.Text = $Text; $b.Left = $Left; $b.Top = 420; $b.Width = $Width
        $form.Controls.Add($b); $b
    }
    $form.Height = 540
    $btnLoad = New-LateButton "load" "Load" 12 60
    $btnGo = New-LateButton "go" "Go" 80 60
    $btnLate = New-LateButton "lateDialog" "Late dialog" 148 90
    $btnNext = New-LateButton "next" "Next" 430 60
    $btnGo.Enabled = $false
    $btnGo.Add_Click({ $script:went++; $status.Text = "Went $($script:went)" })
    $mTools = $menu.MenuItems.Add("&Tools")
    $mRun = $mTools.MenuItems.Add("&Run", { $script:ran++; $status.Text = "Ran $($script:ran)" }); $mRun.Enabled = $false
    $btnLoad.Add_Click({ Start-Later { $btnGo.Enabled = $true; $mRun.Enabled = $true } })
    $btnLate.Add_Click({ Start-Later $showAbout })
    $lblPage = New-Object System.Windows.Forms.Label
    $lblPage.Name = "page"; $lblPage.Text = "Page 1"; $lblPage.Left = 250; $lblPage.Top = 424; $lblPage.Width = 50
    $txtAnswer = New-Object System.Windows.Forms.TextBox
    $txtAnswer.Name = "answer"; $txtAnswer.AccessibleName = "Answer"; $txtAnswer.Text = "default"
    $txtAnswer.Left = 304; $txtAnswer.Top = 420; $txtAnswer.Width = 118
    $form.Controls.AddRange(@($lblPage, $txtAnswer))
    $btnNext.Add_Click({ Start-Later {
        [void]$lst.Items.Add("page $($script:page) got $($txtAnswer.Text)")
        $script:page++; $lblPage.Text = "Page $($script:page)"; $txtAnswer.Text = "default"
    } })
}
if ($HangAfter -gt 0) {
    $hang = New-Object System.Windows.Forms.Timer
    $hang.Interval = $HangAfter * 1000
    $hang.Add_Tick({ $hang.Stop(); [System.Threading.Thread]::Sleep(120000) })
    $hang.Start()
}
[System.Windows.Forms.Application]::Run($form)
