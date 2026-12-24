# Create .venv-dogwatch (CUDA torch + ultralytics + opencv) for dog_watch training / inference
param(
    [string]$Cuda = "cu128"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BasePython = "python"
if (Get-Command py -ErrorAction SilentlyContinue) { $BasePython = "py" }
$VenvDir = Join-Path $ProjectRoot ".venv-dogwatch"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$Req = Join-Path $ProjectRoot "requirements\dogwatch.txt"

if (-not (Test-Path $VenvPython)) {
    & $BasePython -m venv $VenvDir
}
if (-not (Test-Path $VenvPython)) {
    Write-Error "venv creation failed, missing: $VenvPython"
    exit 1
}

& $VenvPython -m pip install --upgrade pip setuptools wheel
& $VenvPython -m pip install torch torchvision --index-url "https://download.pytorch.org/whl/$Cuda"
& $VenvPython -m pip install -r $Req
& $VenvPython -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())"

Write-Host "Done. Usage (from backend/):"
Write-Host "  ..\.venv-dogwatch\Scripts\python.exe -m app.dog_watch.probe --source <rtsp-or-file>"
