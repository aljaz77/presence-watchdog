# Build or repair the project environment. Safe to run again.
# Needs Python 3.12. Packages already installed for Python 3.12 are reused;
# anything missing is downloaded from PyPI.
# Run it again if you move the project folder.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root '.venv'
$python = Join-Path $venv 'Scripts\python.exe'

if (-not (Test-Path $python)) {
    py -3.12 -m venv --system-site-packages $venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the environment. Is Python 3.12 installed?' }
}

& $python -m pip install --disable-pip-version-check --only-binary=:all: -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Package installation failed.' }

# Make "python -m presence_watchdog" work without installing the package.
$pth = Join-Path $venv 'Lib\site-packages\presence_watchdog_src.pth'
[IO.File]::WriteAllText($pth, (Join-Path $root 'src'), (New-Object Text.UTF8Encoding($false)))

# Verify the model files (see models\MODELS.md).
$models = @{
    'face_detection_yunet_2023mar.onnx'   = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
    'face_recognition_sface_2021dec.onnx' = '0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79'
    'object_detection_nanodet_2022nov.onnx' = '4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186'
}
foreach ($name in $models.Keys) {
    $path = Join-Path $root "models\$name"
    if (-not (Test-Path $path)) { throw "Missing model: $path (see models\MODELS.md)" }
    if ((Get-FileHash $path -Algorithm SHA256).Hash -ne $models[$name]) { throw "Checksum mismatch: $path" }
}
Write-Host 'Setup OK.'
