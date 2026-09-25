<#
  Single-process mode: the backend serves the built frontend (frontend\dist) and the API on one port.
  Usage:  .\scripts\start.ps1 [-Port 8010]      then open http://127.0.0.1:<Port>
#>
param([int]$Port = 8010)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$Root\frontend\dist\index.html")) { Push-Location "$Root\frontend"; & npm run build; Pop-Location }
if (Test-Path "$Root\.tools\pgsql\bin\pg_ctl.exe") { & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\db.ps1" start }
Write-Host "ANATOVA on http://127.0.0.1:$Port" -ForegroundColor Green
Set-Location "$Root\backend"
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $Port
