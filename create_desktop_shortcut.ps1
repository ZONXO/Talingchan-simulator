$ErrorActionPreference = "Stop"

$ProjectRoot = $PSScriptRoot
$TargetBat = Join-Path $ProjectRoot "start_app.bat"
if (-not (Test-Path $TargetBat)) {
    throw "Cannot find $TargetBat"
}

$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopPath "BOT TCG Deck Manager.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $TargetBat
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,13"
$Shortcut.Description = "Battle of Talingchan (BOT TCG) Deck Manager"
$Shortcut.Save()

Write-Host "Created shortcut: $ShortcutPath"
