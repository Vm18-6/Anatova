<#
  Development mode: PostgreSQL + backend (auto-reload) + Vite dev server (proxying /api).
  Usage:  .\scripts\dev.ps1 [-ApiPort 8010] [-WebPort 5174]
  Open http://127.0.0.1:<WebPort>.   Ctrl+C stops the backend and the frontend.
#>
param([int]$ApiPort = 8010, [int]$WebPort = 5174)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (Test-Path (Join-Path $Root ".tools\pgsql\bin\pg_ctl.exe")) { & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\db.ps1" start }
$env:ANATOVA_BACKEND = "http://127.0.0.1:$ApiPort"

$api = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$Root\backend" -FilePath "$Root\backend\.venv\Scripts\python.exe" `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$ApiPort", "--reload")
$web = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$Root\frontend" -FilePath "npm.cmd" `
    -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$WebPort", "--strictPort")
Write-Host "Backend  http://127.0.0.1:$ApiPort/docs`nFrontend http://127.0.0.1:$WebPort" -ForegroundColor Green
try { Wait-Process -Id $api.Id, $web.Id -ErrorAction SilentlyContinue }
finally { foreach ($p in @($api, $web)) { if ($p -and -not $p.HasExited) { & taskkill /PID $p.Id /T /F | Out-Null } } }
