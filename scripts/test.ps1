<#
  Runs the test suites.
    .\scripts\test.ps1                 backend (hermetic, no network) + frontend unit tests + type-check/build
    .\scripts\test.ps1 -Live           also the real-API tests (needs provider keys in .env; uses PubMed / Europe PMC)
    .\scripts\test.ps1 -E2E            also Playwright browser tests (needs the stack running: .\scripts\dev.ps1)
    .\scripts\test.ps1 -Eval           also the AI evaluation harness (real model + retrieval; writes backend\eval\reports)
#>
param([switch]$Live, [switch]$E2E, [switch]$Eval)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$py = "$Root\backend\.venv\Scripts\python.exe"
$fail = @()
function Run($name, $dir, $exe, $args2, $envs = @{}) {
    Write-Host "`n==> $name" -ForegroundColor Cyan
    Push-Location $dir
    $old = @{}; foreach ($k in $envs.Keys) { $old[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $envs[$k]) }
    & $exe @args2
    if ($LASTEXITCODE -ne 0) { $script:fail += $name }
    foreach ($k in $envs.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k]) }
    Pop-Location
}

Run "backend tests (hermetic)" "$Root\backend" $py @("-m", "pytest", "-q")
Run "frontend unit tests" "$Root\frontend" "npm.cmd" @("test")
Run "frontend type-check + production build" "$Root\frontend" "npm.cmd" @("run", "build")
if ($Live) { Run "backend LIVE tests (real APIs)" "$Root\backend" $py @("-m", "pytest", "-q", "-m", "live") @{ ANATOVA_LIVE = "1" } }
if ($E2E)  { Run "browser e2e (Playwright)" "$Root\frontend" "npm.cmd" @("run", "e2e") }
if ($Eval) { Run "AI evaluation harness" "$Root\backend" $py @("-m", "eval.run") }

if ($fail.Count) { Write-Host "`nFAILED: $($fail -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nAll requested suites passed." -ForegroundColor Green
