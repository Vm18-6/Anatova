<#
  ANATOVA 2.0 - local PostgreSQL manager (portable PostgreSQL, no admin rights, no Docker).
  Usage:  .\scripts\db.ps1 init | start | stop | status | psql
  Data:   .data\pg      Port: 5433 (override with $env:ANATOVA_PG_PORT)
  If you already run your own PostgreSQL, skip this script and set DATABASE_URL in .env.
#>
param([Parameter(Position = 0)][ValidateSet("init", "start", "stop", "status", "psql")][string]$Action = "status")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Bin = Join-Path $Root ".tools\pgsql\bin"
$Data = Join-Path $Root ".data\pg"
$Port = if ($env:ANATOVA_PG_PORT) { $env:ANATOVA_PG_PORT } else { "5433" }
$Log = Join-Path $Root ".data\pg.log"
$DbName = "anatova"; $DbUser = "anatova"; $DbPass = "anatova"

if (-not (Test-Path (Join-Path $Bin "pg_ctl.exe"))) {
    Write-Error "Portable PostgreSQL not found at $Bin. Run scripts\setup.ps1 (downloads it) or install PostgreSQL yourself."
}

function Start-Db {
    $args2 = @("-D", "`"$Data`"", "-l", "`"$Log`"", "-o", "`"-p $Port -c listen_addresses=127.0.0.1`"", "-w", "start")
    Start-Process -FilePath "$Bin\pg_ctl.exe" -ArgumentList $args2 -WindowStyle Hidden -Wait
}
function Is-Running { & "$Bin\pg_ctl.exe" -D $Data status *> $null; return ($LASTEXITCODE -eq 0) }

switch ($Action) {
    "init" {
        if (-not (Test-Path (Join-Path $Data "PG_VERSION"))) {
            New-Item -ItemType Directory -Force -Path $Data | Out-Null
            $pw = New-TemporaryFile
            Set-Content -Path $pw -Value "postgres-local-superuser" -NoNewline
            & "$Bin\initdb.exe" -D $Data -U postgres --pwfile=$pw -A scram-sha-256 -E UTF8 --locale=C
            Remove-Item $pw -Force
            if ($LASTEXITCODE -ne 0) { throw "initdb failed" }
        }
        if (-not (Is-Running)) { Start-Db }
        $env:PGPASSWORD = "postgres-local-superuser"
        $exists = & "$Bin\psql.exe" -h 127.0.0.1 -p $Port -U postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='$DbUser'"
        if (-not $exists) { & "$Bin\psql.exe" -h 127.0.0.1 -p $Port -U postgres -c "CREATE ROLE $DbUser LOGIN PASSWORD '$DbPass'" | Out-Null }
        $dbex = & "$Bin\psql.exe" -h 127.0.0.1 -p $Port -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DbName'"
        if (-not $dbex) { & "$Bin\psql.exe" -h 127.0.0.1 -p $Port -U postgres -c "CREATE DATABASE $DbName OWNER $DbUser ENCODING 'UTF8' TEMPLATE template0" | Out-Null }
        Write-Host "PostgreSQL ready: postgresql+psycopg://${DbUser}:${DbPass}@localhost:${Port}/${DbName}"
    }
    "start" {
        if (Is-Running) { Write-Host "PostgreSQL already running on port $Port" }
        else { Start-Db; Write-Host "PostgreSQL started on port $Port" }
    }
    "stop" { if (Is-Running) { & "$Bin\pg_ctl.exe" -D $Data -m fast stop } else { Write-Host "PostgreSQL not running" } }
    "status" { if (Is-Running) { Write-Host "PostgreSQL running (port $Port)" } else { Write-Host "PostgreSQL stopped" } }
    "psql" { $env:PGPASSWORD = $DbPass; & "$Bin\psql.exe" -h 127.0.0.1 -p $Port -U $DbUser -d $DbName }
}

