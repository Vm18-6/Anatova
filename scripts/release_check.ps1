<#
  The gate before a release. Every step must pass; the first failure is reported at the end and the script exits 1, so nothing is pushed on a red result.
    .\scripts\release_check.ps1                 everything, including the browser tests and the live golden safety set
    .\scripts\release_check.ps1 -SkipE2E        without the browser tests (they need the stack: .\scripts\dev.ps1)
    .\scripts\release_check.ps1 -SkipGolden     without the golden safety set (it needs a model key in backend\.env and uses real quota)
  Skipping a step is printed in the summary: a release with a skipped step is not fully checked.
#>
param([switch]$SkipE2E, [switch]$SkipGolden)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$py = "$Root\backend\.venv\Scripts\python.exe"
$fail = @(); $skipped = @()
function Step($name, $dir, $exe, $args2) {
    Write-Host "`n==> $name" -ForegroundColor Cyan
    Push-Location $dir
    & $exe @args2
    if ($LASTEXITCODE -ne 0) { $script:fail += $name }
    Pop-Location
}

Step "backend tests" "$Root\backend" $py @("-m", "pytest")
Step "backend lint (ruff F,E9)" "$Root\backend" $py @("-m", "ruff", "check", "--select", "F,E9", "app", "tests", "eval")
Step "backend security scan (bandit)" "$Root\backend" $py @("-m", "bandit", "-q", "-ll", "-r", "app")
Step "frontend unit tests" "$Root\frontend" "npm.cmd" @("test")
Step "frontend type-check + production build" "$Root\frontend" "npm.cmd" @("run", "build")
if ($SkipE2E) { $skipped += "browser e2e" } else { Step "browser e2e (Playwright)" "$Root\frontend" "npm.cmd" @("run", "e2e") }
if ($SkipGolden) { $skipped += "golden safety set" } else { Step "golden safety set (real model)" "$Root\backend" $py @("-m", "eval.run", "--only", "golden-", "--strict") }

if ($skipped.Count) { Write-Host "`nSKIPPED (not checked): $($skipped -join ', ')" -ForegroundColor Yellow }
if ($fail.Count) { Write-Host "`nRELEASE BLOCKED. Failed: $($fail -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nRelease checks passed." -ForegroundColor Green
