<#
.SYNOPSIS
    Starts (or stops) the AI Business Risk demo: backend and frontend against the DISPOSABLE SQLite
    database. It never runs a migration and never touches PostgreSQL.

.DESCRIPTION
    Start:  .\scripts\start_demo.ps1
    Stop:   .\scripts\start_demo.ps1 -Stop

    What it does, in order (and it stops at the first problem, changing nothing further):
      1. Checks the virtual environment, the built frontend and the demo database file exist.
      2. Points DATABASE_URL at the SQLite file for THIS run only (your .env is not edited).
      3. Refuses to start unless that database is at the latest migration (0006). It only reads it.
      4. Refuses to start when the backend or frontend port is already in use.
      5. Starts the backend (uvicorn) and the frontend (vite preview, serving the built app), both
         hidden, with logs in .tmp\demo\, then checks /api/v1/health directly and through the proxy.

    JWT_SECRET_KEY and the optional LLM settings still come from .env.
#>
[CmdletBinding()]
param(
    [switch]$Stop,
    [string]$DatabaseFile = ".tmp\demo\abr_demo.db",
    [int]$ApiPort = 8000,
    [int]$WebPort = 4173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Vite = Join-Path $Root "frontend\node_modules\vite\bin\vite.js"
$Dist = Join-Path $Root "frontend\dist\index.html"
$RunDir = Join-Path $Root ".tmp\demo"
$PidFile = Join-Path $RunDir "pids.txt"

function Fail([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Stop-Tree([int]$ProcessId) {
    # /T also ends child processes: the venv's python.exe is a launcher that starts the real one.
    & taskkill.exe /PID $ProcessId /T /F | Out-Null
}

function Get-OwnProcess([string]$Role, [int]$ProcessId) {
    $marker = if ($Role -eq "backend") { "uvicorn" } else { "vite" }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if ($proc -and $proc.CommandLine -match $marker) { return $proc }
    return $null
}

# ---------------------------------------------------------------------------------------- stop
if ($Stop) {
    if (-not (Test-Path $PidFile)) { Write-Host "Nothing to stop: no PID file at $PidFile"; exit 0 }
    foreach ($line in Get-Content $PidFile) {
        $role, $id = $line -split "\s+"
        $proc = Get-OwnProcess $role ([int]$id)
        if ($proc) {
            Stop-Tree $proc.ProcessId
            Write-Host "Stopped $role (PID $($proc.ProcessId))"
        } else {
            Write-Host "$role (PID $id) is not running (or the PID was reused): left alone"
        }
    }
    Remove-Item $PidFile
    exit 0
}

# ---------------------------------------------------------------------------------------- checks
if (-not (Test-Path $Python)) { Fail "virtual environment not found at $Python (see docs\STARTUP_GUIDE_WINDOWS.md)" }
if (-not (Test-Path $Vite)) { Fail "frontend dependencies not installed ($Vite missing). Run: cd frontend; npm install" }
if (-not (Test-Path $Dist)) { Fail "frontend build not found ($Dist missing). Run: cd frontend; npm run build" }
if (-not (Test-Path (Join-Path $Root ".env"))) { Fail ".env not found: it supplies JWT_SECRET_KEY (copy .env.example and set it)" }

$Db = if ([System.IO.Path]::IsPathRooted($DatabaseFile)) { $DatabaseFile } else { Join-Path $Root $DatabaseFile }
if (-not (Test-Path $Db)) {
    Fail "demo database not found: $Db. This script never creates or migrates a database (see the startup guide)."
}
if (Test-Path $PidFile) { Fail "$PidFile exists: the demo may already be running. Run .\scripts\start_demo.ps1 -Stop first." }

# DATABASE_URL for this run only; the process environment overrides .env.
$env:DATABASE_URL = "sqlite:///" + ($Db -replace "\\", "/")
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:ABR_BACKEND_URL = "http://127.0.0.1:$ApiPort"

$dialect = & $Python -c "from backend.core.config import get_settings; print(get_settings().database_url.split(':')[0])"
if ($dialect.Trim() -ne "sqlite") { Fail "DATABASE_URL did not resolve to SQLite (got '$dialect'). Nothing was started." }

$readRevision = "import sqlite3,sys,pathlib; c=sqlite3.connect(pathlib.Path(sys.argv[1]).as_uri()+'?mode=ro', uri=True); print(c.execute('select version_num from alembic_version').fetchone()[0])"
$revision = & $Python -c $readRevision $Db
if ($revision.Trim() -ne "0006") { Fail "demo database is at revision '$revision', expected 0006. Nothing was started." }

foreach ($port in @($ApiPort, $WebPort)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        Fail "port $port is already in use. Stop the program using it, or run -Stop if it is this demo."
    }
}

# ---------------------------------------------------------------------------------------- start
Write-Host "Database: SQLite $Db (revision $($revision.Trim()))"
$backend = Start-Process -FilePath $Python `
    -ArgumentList @("-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "$ApiPort") `
    -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $RunDir "backend.out.log") `
    -RedirectStandardError (Join-Path $RunDir "backend.err.log")

$health = $null
for ($i = 0; $i -lt 40 -and -not $health; $i++) {
    Start-Sleep -Seconds 1
    if ($backend.HasExited) { Fail "backend exited during start-up; see $RunDir\backend.err.log" }
    try { $health = Invoke-RestMethod -Uri "http://127.0.0.1:$ApiPort/api/v1/health" -TimeoutSec 3 } catch { $health = $null }
}
if (-not $health) { Stop-Tree $backend.Id; Fail "backend did not become healthy in 40 s; see $RunDir\backend.err.log" }
Write-Host ("Backend  : http://127.0.0.1:$ApiPort  health=" + ($health | ConvertTo-Json -Compress))

$node = (Get-Command node -ErrorAction Stop).Source
# Vite exits as soon as its stdin closes, which is the case for a hidden background process.
# CI=true switches that behaviour off so the preview server keeps running.
$env:CI = "true"
$frontend = Start-Process -FilePath $node `
    -ArgumentList @("`"$Vite`"", "preview", "--host", "127.0.0.1", "--port", "$WebPort", "--strictPort", "--configLoader", "runner") `
    -WorkingDirectory (Join-Path $Root "frontend") -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $RunDir "frontend.out.log") `
    -RedirectStandardError (Join-Path $RunDir "frontend.err.log")

$page = $null
for ($i = 0; $i -lt 30 -and -not $page; $i++) {
    Start-Sleep -Seconds 1
    if ($frontend.HasExited) { Stop-Tree $backend.Id; Fail "frontend exited during start-up; see $RunDir\frontend.err.log" }
    try { $page = Invoke-WebRequest -Uri "http://127.0.0.1:$WebPort/" -UseBasicParsing -TimeoutSec 3 } catch { $page = $null }
}
if (-not $page) {
    Stop-Tree $frontend.Id; Stop-Tree $backend.Id
    Fail "frontend did not respond in 30 s; see $RunDir\frontend.err.log"
}
$proxied = Invoke-RestMethod -Uri "http://127.0.0.1:$WebPort/api/v1/health" -TimeoutSec 5
if ($proxied.status -ne "ok") { Fail "the frontend's /api proxy did not reach the backend" }

"backend $($backend.Id)", "frontend $($frontend.Id)" | Set-Content -Path $PidFile -Encoding ascii
Write-Host "Frontend : http://localhost:$WebPort  (proxy to backend OK)"
Write-Host "Running. Stop with: .\scripts\start_demo.ps1 -Stop"
