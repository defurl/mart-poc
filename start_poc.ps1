# Z-Mart Demo POC launcher (PowerShell). Usage:  powershell -ExecutionPolicy Bypass -File start_poc.ps1
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Port = 8795
$Url = "http://127.0.0.1:$Port/#overview"
$env:PYTHONIOENCODING = 'utf-8'

Set-Location -Path $Root

if (-not (Test-Path (Join-Path $Root 'data\store.db'))) {
    Write-Host 'data\store.db not found - seeding synthetic data...' -ForegroundColor Yellow
    python seed_data.py
    if ($LASTEXITCODE -ne 0) { Write-Host 'Seeding failed.' -ForegroundColor Red; exit 1 }
}

Write-Host ''
Write-Host "  Z-Mart Demo POC dashboard -> $Url" -ForegroundColor Cyan
Write-Host '  Press Ctrl+C in this window to stop the server.' -ForegroundColor DarkGray
Write-Host ''

# Open the browser shortly after the server starts.
Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 2; Start-Process $u } -ArgumentList $Url | Out-Null

python web_server.py --port $Port
