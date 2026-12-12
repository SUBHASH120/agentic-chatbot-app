$ErrorActionPreference = "Stop"

Set-Location (Split-Path -Parent $PSScriptRoot)

Write-Host "==> Running Python tests" -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) {
    throw "Tests failed. Fix failures before pushing."
}

Write-Host "==> Building Docker image" -ForegroundColor Cyan
docker build -t agentic-chatbot:pre-push .
if ($LASTEXITCODE -ne 0) {
    throw "Docker build failed. Fix the build before pushing."
}

Write-Host "Pre-push validation passed." -ForegroundColor Green
Write-Host "You may now run: git push origin main"
