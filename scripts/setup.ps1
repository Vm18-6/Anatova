<#
  ANATOVA 2.0 - one-time setup (Windows PowerShell 5.1+ / PowerShell 7).
  Creates the Python venv, installs backend + frontend dependencies, prepares .env, starts a portable
  PostgreSQL (downloaded on first run unless you pass -SkipPostgres), applies migrations and seeds reference content.

  Usage:  .\scripts\setup.ps1 [-SkipPostgres] [-Demo]
    -SkipPostgres  use your own PostgreSQL: set DATABASE_URL in .env first
    -Demo          also create development demo accounts (free@/pro@/premium@anatova.local)
#>
param([switch]$SkipPostgres, [switch]$Demo)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$PgUrl = "https://get.enterprisedb.com/postgresql/postgresql-16.9-1-windows-x64-binaries.zip"

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }

Step "Checking prerequisites"
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { throw "Python 3.12+ is required (https://www.python.org/downloads/)." }
$pyver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$pyver -lt [version]"3.12") { throw "Python 3.12+ required, found $pyver." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 20+ is required (https://nodejs.org/)." }
Write-Host "Python $pyver, Node $(node --version)"

Step "Backend virtual environment"
if (-not (Test-Path "backend\.venv\Scripts\python.exe")) { & python -m venv backend\.venv }
& backend\.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& backend\.venv\Scripts\python.exe -m pip install --quiet -r backend\requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Step "Frontend dependencies"
Push-Location frontend
& npm ci --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
Pop-Location

Step "Environment file"
if (-not (Test-Path ".env")) {
    $secret = & backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
    $adminPw = & backend\.venv\Scripts\python.exe -c "import secrets,string; a=string.ascii_letters+string.digits; print(''.join(secrets.choice(a) for _ in range(16))+'-Aa1')"
    $text = Get-Content .env.example -Raw
    $text = $text -replace "(?m)^SECRET_KEY=.*$", "SECRET_KEY=$secret"
    $text = $text -replace "(?m)^ADMIN_EMAIL=.*$", "ADMIN_EMAIL=admin@anatova.local"
    $text = $text -replace "(?m)^ADMIN_PASSWORD=.*$", "ADMIN_PASSWORD=$adminPw"
    [System.IO.File]::WriteAllText((Join-Path $Root ".env"), $text, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Created .env with a random SECRET_KEY and administrator account admin@anatova.local."
    Write-Host "The generated administrator password is stored in .env (ADMIN_PASSWORD). Add your AI provider key(s) there." -ForegroundColor Yellow
} else { Write-Host ".env already exists - left untouched." }

if (-not $SkipPostgres) {
    Step "Portable PostgreSQL 16"
    if (-not (Test-Path ".tools\pgsql\bin\pg_ctl.exe")) {
        New-Item -ItemType Directory -Force .tools | Out-Null
        $zip = Join-Path $Root ".tools\pg.zip"
        Write-Host "Downloading PostgreSQL binaries (~330 MB)..."
        Invoke-WebRequest -Uri $PgUrl -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath .tools -Force
        Remove-Item $zip -Force
    }
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\db.ps1" init
}

Step "Database migrations and reference content"
Push-Location backend
& .\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "alembic upgrade failed" }
$seedArgs = @("-m", "app.seed"); if ($Demo) { $seedArgs += "--demo" }
& .\.venv\Scripts\python.exe @seedArgs
Pop-Location

Step "Frontend production build"
Push-Location frontend; & npm run build; Pop-Location

Write-Host "`nSetup complete. Start the application with:  .\scripts\dev.ps1   (development)  or  .\scripts\start.ps1  (single process)" -ForegroundColor Green
