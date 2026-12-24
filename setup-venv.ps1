# Create .venv and install full dev dependencies (PySide desktop + backend + proxy)
$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BasePython = "python"
if (Get-Command py -ErrorAction SilentlyContinue) { $BasePython = "py" }
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Req = Join-Path $ProjectRoot "requirements.txt"

if (-not (Test-Path $Req)) {
    Write-Error "requirements.txt not found: $Req"
    exit 1
}

Write-Host "Using interpreter: $BasePython"
& $BasePython -m venv (Join-Path $ProjectRoot ".venv")
if (-not (Test-Path $VenvPython)) {
    Write-Error "venv creation failed, missing: $VenvPython"
    exit 1
}

& $VenvPython -m pip install --upgrade pip setuptools wheel
& $VenvPython -m pip install -r $Req

Write-Host "Done. Activate: .\.venv\Scripts\Activate.ps1"
Write-Host "local:        python local/run.py"
Write-Host "melina:       python melina/run.py"
Write-Host "app:          python app/run.py"
Write-Host "net_backend:  python net_backend/run.py"
