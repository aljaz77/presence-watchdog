# Start Presence Watchdog automatically when you sign in to Windows.
# Adds one shortcut to your own Startup folder. No administrator rights needed.
# Undo with uninstall-autostart.ps1.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $pythonw)) { throw 'Run scripts\setup.ps1 first.' }
if (-not (Test-Path (Join-Path $root 'data\owner_profile.bin'))) { throw 'Run scripts\enroll.bat first.' }

$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Presence Watchdog.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = '-m presence_watchdog run'
$shortcut.WorkingDirectory = $root
$shortcut.Description = 'Lock Windows when the owner is away'
$shortcut.Save()
Write-Host "Autostart added: $link"
