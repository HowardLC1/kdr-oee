# Starts backend (FastAPI :8000) and frontend (Vite :5173) for local demo.
# Usage:  powershell -ExecutionPolicy Bypass -File .\run.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Creating Python venv..."
    python -m venv (Join-Path $backend ".venv")
    & $python -m pip install --upgrade pip
    & $python -m pip install -r (Join-Path $backend "requirements.txt")
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Installing frontend packages..."
    Push-Location $frontend; npm ci; Pop-Location
}

if (-not $env:OEE_DEMO_MODE) { $env:OEE_DEMO_MODE = "true" }

Write-Host "Backend  -> http://127.0.0.1:8000/docs"
Start-Process -FilePath $python -WorkingDirectory $backend `
    -ArgumentList "-m", "uvicorn", "--factory", "app.main:create_app", "--host", "127.0.0.1", "--port", "8000", "--reload"

Write-Host "Frontend -> http://localhost:5173"
Push-Location $frontend
try { npm run dev } finally { Pop-Location }
