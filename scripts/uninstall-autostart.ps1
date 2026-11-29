# Remove the sign-in shortcut created by install-autostart.ps1.
$ErrorActionPreference = 'Stop'
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Presence Watchdog.lnk'
if (Test-Path $link) {
    Remove-Item $link
    Write-Host 'Autostart removed.'
} else {
    Write-Host 'Autostart was not installed.'
}
