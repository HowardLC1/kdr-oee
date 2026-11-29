# Runs all automated checks: backend tests, frontend typecheck/build, end-to-end jury script.
# Usage:  powershell -ExecutionPolicy Bypass -File .\check.ps1 [-SkipE2E]
param([switch]$SkipE2E)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

Push-Location (Join-Path $root "backend")
try {
    & .\.venv\Scripts\python.exe -m pytest
    if ($LASTEXITCODE -ne 0) { throw "pytest failed" }
} finally { Pop-Location }

Push-Location (Join-Path $root "frontend")
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "frontend build failed" }
    if (-not $SkipE2E) {
        # Playwright starts its own backend (temp SQLite) and Vite on ports 8777 / 5177, uses installed Chrome.
        npm run e2e
        if ($LASTEXITCODE -ne 0) { throw "e2e failed (report: frontend/e2e-report/index.html)" }
    }
} finally { Pop-Location }

Write-Host "All checks passed." -ForegroundColor Green
