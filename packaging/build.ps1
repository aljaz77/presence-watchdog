# Builds the release files into dist\:
#   PresenceWatchdog-<version>-setup.exe     installer (per user, no admin)
#   PresenceWatchdog-<version>-portable.zip  unzip and run, keeps data next to it
#   SHA256SUMS.txt
#
# Needs: .venv from scripts\setup.ps1, the three models in models\, PyInstaller
# (pip install pyinstaller) and Inno Setup 6 (only for the installer).
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
param(
    [switch]$SkipTests,     # e.g. when the desktop is locked (one test needs it unlocked)
    [switch]$NoInstaller    # portable zip only
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Run scripts\setup.ps1 first." }

$version = (& $python -c "import presence_watchdog; print(presence_watchdog.__version__)").Trim()
Write-Host "Presence Watchdog $version"

if (-not $SkipTests) {
    & $python -m unittest discover -s tests
    if ($LASTEXITCODE) { throw "Tests failed; nothing was built." }
}

$build = Join-Path $root "build"
$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force $build, $dist | Out-Null

# Windows version resource for both .exe files.
$numbers = (($version -split '[.]') + @("0", "0", "0", "0"))[0..3] -join ", "
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($numbers), prodvers=($numbers)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('ProductName', 'Presence Watchdog'),
      StringStruct('FileDescription', 'Presence Watchdog'),
      StringStruct('FileVersion', '$version'),
      StringStruct('ProductVersion', '$version'),
      StringStruct('CompanyName', 'aljaz77'),
      StringStruct('LegalCopyright', 'GPL-3.0-or-later'),
      StringStruct('OriginalFilename', 'PresenceWatchdog.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content (Join-Path $build "version_info.txt") -Encoding utf8

& $python packaging\make_icon.py
& $python -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $build "pyinstaller") --workpath (Join-Path $build "work") `
    packaging\presence_watchdog.spec
if ($LASTEXITCODE) { throw "PyInstaller failed." }
$app = Join-Path $build "pyinstaller\Presence Watchdog"

# Licences: this program, then everything bundled with it.
Copy-Item LICENSE, THIRD-PARTY-NOTICES.md, README.md, CHANGELOG.md $app
$licences = Join-Path $app "licenses"
New-Item -ItemType Directory -Force $licences | Out-Null
$python312 = & $python -c "import sys; print(sys.base_prefix)"
Copy-Item (Join-Path $python312 "LICENSE.txt") (Join-Path $licences "Python.txt")
$sources = & $python -c @"
import importlib.metadata as m
for name in ['opencv-python', 'numpy', 'pywin32', 'pyinstaller', 'winrt-runtime']:
    d = m.distribution(name)
    for f in d.files or []:
        s = str(f).replace('\\', '/')
        if '.dist-info/' in s and any(k in s.upper() for k in ('LICEN', 'COPYING')):
            print(name + '|' + str(d.locate_file(f)))
"@
foreach ($line in $sources) {
    $name, $path = $line -split '\|', 2
    $relative = (Split-Path $path -Leaf)
    $target = Join-Path $licences "$name"
    New-Item -ItemType Directory -Force $target | Out-Null
    $unique = Join-Path $target $relative
    $n = 1
    while (Test-Path $unique) { $unique = Join-Path $target ("{0}-{1}" -f $n, $relative); $n++ }
    Copy-Item $path $unique
}
Copy-Item models\MODELS.md (Join-Path $licences "face-models.md")

# Portable zip: same files plus portable.txt, which keeps data next to the .exe.
$zip = Join-Path $dist "PresenceWatchdog-$version-portable.zip"
$stage = Join-Path $build "portable"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item $app $stage -Recurse
"Settings, face profile and logs are kept in this folder (data\, config.toml).`r`nDelete this file to keep them in %LOCALAPPDATA%\Presence Watchdog instead." |
    Set-Content (Join-Path $stage "Presence Watchdog\portable.txt") -Encoding utf8
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $stage "Presence Watchdog") -DestinationPath $zip
Write-Host "Portable: $zip"

if (-not $NoInstaller) {
    $iscc = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 not found; use -NoInstaller or install it." }
    # Written to a temp folder first: Windows' Controlled folder access can stop
    # Inno Setup from writing below Documents.
    $setup = "PresenceWatchdog-$version-setup.exe"
    $setupOut = Join-Path ([IO.Path]::GetTempPath()) "presence-watchdog-setup"
    & $iscc /Q "/O$setupOut" "/DAppVersion=$version" "/DSourceDir=$app" packaging\installer.iss
    if ($LASTEXITCODE) { throw "Inno Setup failed." }
    Move-Item -Force (Join-Path $setupOut $setup) (Join-Path $dist $setup)
    Write-Host "Installer: $(Join-Path $dist $setup)"
}

$sums = Get-ChildItem $dist -File -Filter "PresenceWatchdog-$version-*" |
    ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name }
$sums | Set-Content (Join-Path $dist "SHA256SUMS.txt") -Encoding ascii
$sums
