<#
.SYNOPSIS
    Run the Postman collection with Newman against an ISOLATED test server (M8 P1 step 8).

.DESCRIPTION
    1. Refuses to start when anything already accepts connections on the API or fake-LLM
       port (127.0.0.1), so it can never test a server it did not start. Nothing is started,
       stopped or changed in that case.
    2. Creates a scratch database: a SQLite file under .tmp\postman_run\<run>\ (default), or
       a scratch database on the throwaway PostgreSQL cluster at 127.0.0.1:55432 (-Database postgres;
       the cluster must already be running). Any other database is refused, so the default
       DATABASE_URL (localhost:5432) is never touched.
    3. Migrates it to head, passing the scratch URL to Alembic explicitly.
    4. Starts the TEST-ONLY fake LLM (scripts\fake_llm_server.py) and the API (uvicorn) on
       127.0.0.1 with a random JWT secret, waits for /api/v1/health, then verifies that both
       processes this run started are alive and are the only listeners on their ports.
    5. Runs Newman 6.2.1 through npx (npm cache inside .tmp; no package.json, no project
       dependency), then redacts generated passwords, tokens and Authorization values from
       the saved JSON report.
    6. Stops only the processes this run started and drops the PostgreSQL scratch database.
       Exit code = Newman's (1 when a safeguard fails).

    Dot-sourcing the script (". .\scripts\run_postman.ps1") only defines its functions; the
    tests use this to check the safeguards without starting a run.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\run_postman.ps1
    powershell -ExecutionPolicy Bypass -File scripts\run_postman.ps1 -Database postgres
#>
[CmdletBinding()]
param(
    [ValidateSet('sqlite', 'postgres')]
    [string]$Database = 'sqlite',
    [int]$ApiPort = 8765,
    [int]$LlmPort = 8766
)

$ErrorActionPreference = 'Stop'

# --- safeguards (also used by backend/tests/unit/test_run_postman_safeguards.py) ----------

function Test-LoopbackPortInUse {
    <# True when something accepts TCP connections on 127.0.0.1:$Port (or listens there). #>
    param([Parameter(Mandatory)][int]$Port)
    $listening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalAddress -in @('127.0.0.1', '0.0.0.0', '::', '::1') })
    if ($listening.Count -gt 0) { return $true }
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $connect = $client.ConnectAsync('127.0.0.1', $Port)
        return ($connect.Wait(500) -and $client.Connected)
    } catch {
        return $false
    } finally {
        $client.Dispose()
    }
}

function Assert-PortsFree {
    <# Throws, naming the port and its owner, when a port is already in use. Changes nothing. #>
    param([Parameter(Mandatory)][int[]]$Ports)
    foreach ($port in $Ports) {
        if ($port -eq 5432) { throw 'Port 5432 is reserved for the default database; choose another port.' }
        if (Test-LoopbackPortInUse -Port $port) {
            $owners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
                Select-Object -ExpandProperty OwningProcess -Unique)
            $who = if ($owners.Count) { " (owning PID: $($owners -join ', '))" } else { '' }
            throw "Port $port on 127.0.0.1 is already in use$who. Refusing to run: nothing was started, stopped or changed. Free the port or pass -ApiPort/-LlmPort."
        }
    }
}

function Get-ProcessTreeIds {
    <# $RootId and all its descendants (the venv python.exe is a launcher with a child). #>
    param([Parameter(Mandatory)][int]$RootId)
    $ids = New-Object System.Collections.Generic.List[int]
    $queue = New-Object System.Collections.Generic.Queue[int]
    $queue.Enqueue($RootId)
    while ($queue.Count -gt 0) {
        $id = $queue.Dequeue()
        if ($ids.Contains($id)) { continue }
        $ids.Add($id)
        foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" -ErrorAction SilentlyContinue)) {
            $queue.Enqueue([int]$child.ProcessId)
        }
    }
    return , $ids.ToArray()
}

function Assert-OwnServer {
    <#
    Throws unless the process this run started is alive AND every listener on $Port belongs to
    it (or its child). A healthy HTTP answer alone is not proof: another server could answer.
    #>
    param(
        [Parameter(Mandatory)][System.Diagnostics.Process]$Process,
        [Parameter(Mandatory)][int]$Port,
        [Parameter(Mandatory)][string]$Label
    )
    $Process.Refresh()
    if ($Process.HasExited) {
        throw "$Label process started by this run (PID $($Process.Id)) has exited; refusing to continue."
    }
    $owners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique)
    if ($owners.Count -eq 0) {
        throw "$Label is not listening on port $Port; refusing to continue."
    }
    $tree = Get-ProcessTreeIds -RootId $Process.Id
    $foreign = @($owners | Where-Object { $tree -notcontains [int]$_ })
    if ($foreign.Count -gt 0) {
        throw "Port $Port is also held by PID(s) $($foreign -join ', ') not started by this run; refusing to test a server this run does not own."
    }
}

$RedactorSource = @'
"""Redact generated credentials from a Newman JSON report, then verify (exit 2 if any remain)."""
import json
import re
import sys

MASK = "[REDACTED]"
JWT = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
SECRET_KEY = re.compile(r"token|password|secret", re.IGNORECASE)


def secret_values(report):
    found = set()
    for scope in ("environment", "globals"):
        for var in (report.get(scope) or {}).get("values") or []:
            if isinstance(var, dict) and SECRET_KEY.search(str(var.get("key", ""))):
                if isinstance(var.get("value"), str) and var["value"]:
                    found.add(var["value"])

    def headers(node):
        if isinstance(node, dict):
            value = node.get("value")
            if str(node.get("key", "")).lower() == "authorization" and isinstance(value, str):
                if "{{" not in value:
                    found.add(value.split(" ", 1)[-1])
            for child in node.values():
                headers(child)
        elif isinstance(node, list):
            for child in node:
                headers(child)

    headers(report)
    return {s for s in found if len(s) >= 6}


def scrub(text, secrets):
    for value in sorted(secrets, key=len, reverse=True):
        text = text.replace(value, MASK)
    return JWT.sub(MASK, text)


def redact(node, secrets):
    if isinstance(node, dict):
        if node.get("type") == "Buffer" and isinstance(node.get("data"), list):
            try:
                text = bytes(node["data"]).decode("utf-8")
            except (ValueError, TypeError, UnicodeDecodeError):
                return node
            cleaned = scrub(text, secrets)
            if cleaned != text:
                node["data"] = list(cleaned.encode("utf-8"))
            return node
        key = str(node.get("key", ""))
        value = node.get("value")
        if isinstance(value, str) and value and "{{" not in value:
            if key.lower() == "authorization" or SECRET_KEY.search(key):
                node["value"] = MASK
        for name in list(node):
            node[name] = redact(node[name], secrets)
        return node
    if isinstance(node, list):
        return [redact(item, secrets) for item in node]
    if isinstance(node, str):
        return scrub(node, secrets)
    return node


def leaks(report, secrets):
    texts = [json.dumps(report)]

    def buffers(node):
        if isinstance(node, dict):
            if node.get("type") == "Buffer" and isinstance(node.get("data"), list):
                try:
                    texts.append(bytes(node["data"]).decode("utf-8"))
                except (ValueError, TypeError, UnicodeDecodeError):
                    pass
            for child in node.values():
                buffers(child)
        elif isinstance(node, list):
            for child in node:
                buffers(child)

    buffers(report)
    found = [s for s in secrets if any(s in t for t in texts)]
    found += [m for t in texts for m in JWT.findall(t)]
    return found


def main():
    path = sys.argv[1]
    with open(path, encoding="utf-8") as handle:
        report = json.load(handle)
    secrets = secret_values(report)
    report = redact(report, secrets)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    remaining = leaks(report, secrets)
    if remaining:
        print(f"redaction FAILED: {len(remaining)} value(s) remain in {path}")
        sys.exit(2)
    print(f"report redacted: {len(secrets)} generated secret value(s) removed from {path}")


main()
'@

function Invoke-ReportRedaction {
    <# Redacts the saved report in place and verifies it; throws when anything remains. #>
    param(
        [Parameter(Mandatory)][string]$ReportPath,
        [Parameter(Mandatory)][string]$Python,
        [Parameter(Mandatory)][string]$WorkDir
    )
    $helper = Join-Path $WorkDir 'redact_report.py'
    Set-Content -Path $helper -Value $RedactorSource -Encoding ascii
    & $Python $helper $ReportPath | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Report redaction failed for $ReportPath" }
}

# --- the run ----------------------------------------------------------------------------

function Invoke-PostmanRun {
    $Root = Split-Path -Parent $PSScriptRoot
    $Python = Join-Path $Root '.venv\Scripts\python.exe'
    $Collection = Join-Path $Root 'docs\postman\AI_Business_Risk_M8.postman_collection.json'
    $Environment = Join-Path $Root 'docs\postman\AI_Business_Risk_M8.postman_environment.json'

    # Before anything else: never test (or start beside) a server this run does not own.
    Assert-PortsFree -Ports @($ApiPort, $LlmPort)
    Write-Host "Ports $ApiPort and $LlmPort on 127.0.0.1 are free."

    $Stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $RunDir = Join-Path $Root (".tmp\postman_run\{0}_{1}" -f $Stamp, $Database)
    New-Item -ItemType Directory -Force -Path $RunDir | Out-Null

    # --- scratch database ---------------------------------------------------------------
    $PgDb = $null
    if ($Database -eq 'sqlite') {
        $DbFile = (Join-Path $RunDir 'abr_postman.db') -replace '\\', '/'
        $DatabaseUrl = "sqlite:///$DbFile"
        $TmpRoot = ((Join-Path $Root '.tmp') -replace '\\', '/')
        if (-not $DbFile.StartsWith($TmpRoot)) { throw "Refusing a SQLite file outside .tmp: $DbFile" }
    } else {
        $PgDb = 'abr_postman_' + $Stamp
        $DatabaseUrl = "postgresql+psycopg://abr_test@127.0.0.1:55432/$PgDb"
    }
    if ($DatabaseUrl -notmatch '^sqlite:///' -and $DatabaseUrl -notmatch '^postgresql\+psycopg://abr_test@127\.0\.0\.1:55432/abr_postman_') {
        throw "Refusing database URL: $DatabaseUrl"
    }

    $PgAdmin = @'
import sys, psycopg
action, name = sys.argv[1], sys.argv[2]
assert name.startswith("abr_postman_")
conn = psycopg.connect(host="127.0.0.1", port=55432, user="abr_test", dbname="postgres",
                       autocommit=True, connect_timeout=5)
if action == "create":
    conn.execute(f'DROP DATABASE IF EXISTS "{name}"')
    conn.execute(f'CREATE DATABASE "{name}"')
else:
    conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
conn.close()
'@
    $PgAdminFile = Join-Path $RunDir 'pg_admin.py'
    Set-Content -Path $PgAdminFile -Value $PgAdmin -Encoding ascii

    $Migrate = @'
import sys
from alembic import command
from alembic.config import Config
cfg = Config("alembic.ini")
cfg.set_main_option("sqlalchemy.url", sys.argv[1])
command.upgrade(cfg, "head")
'@
    $MigrateFile = Join-Path $RunDir 'migrate.py'
    Set-Content -Path $MigrateFile -Value $Migrate -Encoding ascii

    # --- environment for the child processes (this PowerShell session only) ------------
    $env:DATABASE_URL = $DatabaseUrl
    $env:JWT_SECRET_KEY = (& $Python -c "import secrets; print(secrets.token_urlsafe(48))").Trim()
    $env:PASSWORD_SCRYPT_LOG_N = '10'
    $env:LLM_PROVIDER = 'ollama'
    $env:OLLAMA_BASE_URL = "http://127.0.0.1:$LlmPort"
    foreach ($name in @('GLM_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY', 'ANTHROPIC_API_KEY')) {
        Remove-Item -Path "Env:$name" -ErrorAction SilentlyContinue
    }
    $env:MPLBACKEND = 'Agg'
    $env:npm_config_cache = Join-Path $Root '.tmp\npm-cache'
    $env:npm_config_update_notifier = 'false'
    $env:npm_config_fund = 'false'

    $Llm = $null
    $Api = $null
    $ExitCode = 1
    $Report = Join-Path $RunDir 'newman.json'
    Push-Location $Root
    try {
        # External output goes to the host, never into this function's return value.
        if ($PgDb) {
            & $Python $PgAdminFile create $PgDb | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Cannot create the scratch database: is the throwaway cluster running on 127.0.0.1:55432?' }
        }
        & $Python $MigrateFile $DatabaseUrl | Out-Host  # Alembic logs to stderr (not redirected)
        if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }

        $Llm = Start-Process -FilePath $Python -ArgumentList @('scripts\fake_llm_server.py', '--port', "$LlmPort") `
            -WorkingDirectory $Root -PassThru -NoNewWindow `
            -RedirectStandardOutput (Join-Path $RunDir 'fake_llm.out') -RedirectStandardError (Join-Path $RunDir 'fake_llm.err')
        $Api = Start-Process -FilePath $Python `
            -ArgumentList @('-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', "$ApiPort") `
            -WorkingDirectory $Root -PassThru -NoNewWindow `
            -RedirectStandardOutput (Join-Path $RunDir 'api.out') -RedirectStandardError (Join-Path $RunDir 'api.err')

        $BaseUrl = "http://127.0.0.1:$ApiPort"
        $ready = $false
        for ($i = 0; $i -lt 120 -and -not $ready; $i++) {
            Start-Sleep -Milliseconds 500
            $Api.Refresh()
            $Llm.Refresh()
            if ($Api.HasExited) { throw "API (uvicorn) process started by this run (PID $($Api.Id)) exited during startup; see $RunDir" }
            if ($Llm.HasExited) { throw "Fake LLM process started by this run (PID $($Llm.Id)) exited during startup; see $RunDir" }
            try {
                $health = Invoke-RestMethod -Uri "$BaseUrl/api/v1/health" -TimeoutSec 2
                $ready = ($health.status -eq 'ok' -and $health.llm -eq 'configured')
            } catch { $ready = $false }
        }
        if (-not $ready) { throw "The API did not become healthy; see $RunDir\api.err" }
        # A healthy answer is not proof of identity: check the exact processes and listeners.
        Assert-OwnServer -Process $Api -Port $ApiPort -Label 'API (uvicorn)'
        Assert-OwnServer -Process $Llm -Port $LlmPort -Label 'Fake LLM'
        Write-Host "Verified: this run's API (PID $($Api.Id)) and fake LLM (PID $($Llm.Id)) own ports $ApiPort and $LlmPort."

        & npx.cmd --yes newman@6.2.1 run $Collection -e $Environment `
            --env-var "base_url=$BaseUrl" `
            --reporters cli,json --reporter-json-export $Report `
            --color off --disable-unicode | Out-Host
        $ExitCode = $LASTEXITCODE
        if (Test-Path $Report) {
            Invoke-ReportRedaction -ReportPath $Report -Python $Python -WorkDir $RunDir
        }
    } catch {
        Write-Host "ERROR: $($_.Exception.Message)"
        $ExitCode = 1
    } finally {
        # Stop only what this run started (killing the launcher also ends its child).
        foreach ($proc in @($Api, $Llm)) {
            if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
        }
        if ($PgDb) { & $Python $PgAdminFile drop $PgDb | Out-Host }
        Pop-Location
    }
    Write-Host "Newman exit code: $ExitCode (run directory: $RunDir)"
    return $ExitCode
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        $code = Invoke-PostmanRun
    } catch {
        Write-Host "ERROR: $($_.Exception.Message)"
        $code = 1
    }
    exit $code
}
