<#
.SYNOPSIS
  STOKORA STEP 12 — Unified Isolated Academic Demonstration Orchestrator (PowerShell 5.1+)
.DESCRIPTION
  Manages the isolated synthetic STOKORA demonstration stack (project: stokora-step12-demo).
  NEVER touches canonical stokora-local, protected volumes, or unrelated Docker projects.
  Enforces fail-closed startup configuration validation and hard-blocks security-ineligible profiles.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("validate", "start", "status", "logs", "refresh-reporting", "backup", "stop", "recover")]
    [string]$Action,
    [string]$Profile = "",
    [string]$EnvFile = "$env:TEMP\stokora-step12-demo.env",
    [string]$DataDir = "C:/Users/omar/Documents/STOKORA/docs/evidence/step-09/data"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $RepoRoot "infra\compose\step12-demo.yml"
$Project = "stokora-step12-demo"
$BlockedProfiles = @("airflow", "superset", "prometheus", "grafana", "monitoring", "orchestration", "bi")

if ($Profile -and ($BlockedProfiles -contains $Profile.ToLower())) {
    Write-Error "[SECURITY BLOCK] Profile '$Profile' is BLOCKED under the zero-CRITICAL/zero-HIGH supply-chain policy (STEP 12A). Refusing to launch unqualified image."
    exit 2
}

function Ensure-EphemeralEnv {
    if (-not (Test-Path $EnvFile)) {
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        function New-Hex([int]$bytes) {
            $buf = New-Object byte[] $bytes
            $rng.GetBytes($buf)
            return ([System.BitConverter]::ToString($buf) -replace '-', '').ToLower()
        }
        $demoUsers = '[{"username":"analyst_a","password":"' + (New-Hex 8) + '","tenant_id":"SIM_A","roles":["analyst"],"sites":[],"datasets":[]},{"username":"approver_a","password":"' + (New-Hex 8) + '","tenant_id":"SIM_A","roles":["approver"],"sites":[],"datasets":[]},{"username":"analyst_b","password":"' + (New-Hex 8) + '","tenant_id":"SIM_B","roles":["analyst"],"sites":[],"datasets":[]},{"username":"approver_b","password":"' + (New-Hex 8) + '","tenant_id":"SIM_B","roles":["approver"],"sites":[],"datasets":[]}]'
        @(
            "STOKORA_DEMO_DB_ADMIN_PW=$(New-Hex 16)"
            "STOKORA_DEMO_DB_APP_PW=$(New-Hex 16)"
            "STOKORA_DEMO_JWT_SECRET=$(New-Hex 32)"
            "STOKORA_DEMO_USERS_JSON=$demoUsers"
            "STOKORA_DEMO_DATA_DIR=$DataDir"
        ) | Set-Content -Path $EnvFile -Encoding ASCII
        Write-Host "[STOKORA] Generated ephemeral runtime env at $EnvFile (outside Git)"
    }
}

function Test-AuthConfig {
    $envMap = @{}
    Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
    if (-not $envMap["STOKORA_DEMO_JWT_SECRET"] -or $envMap["STOKORA_DEMO_JWT_SECRET"].Length -lt 32) {
        throw "AUTH_CONFIG_INVALID: STOKORA_DEMO_JWT_SECRET must be >= 32 characters"
    }
    if (-not $envMap["STOKORA_DEMO_USERS_JSON"]) {
        throw "AUTH_CONFIG_INVALID: STOKORA_DEMO_USERS_JSON missing"
    }
    $users = $envMap["STOKORA_DEMO_USERS_JSON"] | ConvertFrom-Json
    if (-not $users -or $users.Count -lt 2) {
        throw "AUTH_CONFIG_INVALID: STOKORA_DEMO_USERS_JSON must define at least 2 synthetic users"
    }
    $hasAnalyst = $false; $hasApprover = $false
    foreach ($u in $users) {
        if (-not $u.username -or -not $u.password -or -not $u.tenant_id -or $null -eq $u.sites -or $null -eq $u.datasets) {
            throw "AUTH_CONFIG_INVALID: Demo user record missing required fields (username, password, tenant_id, sites, datasets)"
        }
        if ($u.roles -contains "analyst") { $hasAnalyst = $true }
        if ($u.roles -contains "approver") { $hasApprover = $true }
    }
    if (-not ($hasAnalyst -and $hasApprover)) {
        throw "AUTH_CONFIG_INVALID: STOKORA_DEMO_USERS_JSON must include both analyst and approver roles"
    }
    $composeText = Get-Content $ComposeFile -Raw
    if ($composeText -notmatch 'STOKORA_DEMO_AUTH_ENABLED:\s*"true"' -or $composeText -notmatch 'STOKORA_API_INTERNAL_URL:') {
        throw "AUTH_CONFIG_INVALID: Compose file missing STOKORA_DEMO_AUTH_ENABLED or STOKORA_API_INTERNAL_URL"
    }
    if (-not (Test-Path $DataDir)) {
        throw "DATA_CONFIG_INVALID: Committed synthetic data directory not found at $DataDir"
    }
    Write-Host "[PASS] Startup auth & data config validated (users=$($users.Count), analyst+approver present, STOKORA_DEMO_AUTH_ENABLED=true, STOKORA_API_INTERNAL_URL set)"
}

switch ($Action) {
    "validate" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile config --quiet
        Write-Host "[PASS] Compose configuration valid. Eligible images: stokora-postgres:sec01-cycle05-f1, stokora-api:step11-s1, stokora-web:step10-s1"
        Write-Host "[INFO] Optional Airflow/Superset/Prometheus/Grafana profiles remain SECURITY-BLOCKED under zero-CRITICAL/zero-HIGH policy."
    }
    "start" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile up -d --wait
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile ps
        Write-Host "[READY] Isolated STOKORA academic UI available at http://127.0.0.1:3012"
    }
    "status" {
        Ensure-EphemeralEnv
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile ps
    }
    "logs" {
        Ensure-EphemeralEnv
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile logs --tail 60
    }
    "refresh-reporting" {
        Ensure-EphemeralEnv
        $envMap = @{}
        Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
        docker run --rm --entrypoint python --network "${Project}_step12-demo-net" `
            -v "${RepoRoot}\pipelines:/app/pipelines:ro" `
            -v "${DataDir}:/data:ro" `
            -e "STOKORA_REPORTING_DB_HOST=demo-postgres" `
            -e "STOKORA_REPORTING_DB_PORT=5432" `
            -e "STOKORA_REPORTING_DB_NAME=stokora_reporting" `
            -e "STOKORA_REPORTING_DB_USER=stokora_reporting_writer" `
            -e "STOKORA_REPORTING_DB_PASSWORD=$($envMap['STOKORA_DEMO_DB_APP_PW'])" `
            -e "STOKORA_DECISION_DB_HOST=demo-postgres" `
            -e "STOKORA_DECISION_DB_PORT=5432" `
            -e "STOKORA_DECISION_DB_NAME=stokora_step09" `
            -e "STOKORA_DECISION_DB_USER=stokora_api_user" `
            -e "STOKORA_DECISION_DB_PASSWORD=$($envMap['STOKORA_DEMO_DB_APP_PW'])" `
            -e "STOKORA_GOLD_ROOT=/data/business_gold" `
            -e "STOKORA_FORECAST_ROOT=/data/forecasts" `
            stokora-api:step11-s1 /app/pipelines/reporting/project_to_postgres.py
    }
    "backup" {
        $backupPath = Join-Path $env:TEMP "stokora_step09_backup.sql"
        docker exec stokora-step12-postgres /usr/pgsql-16/bin/pg_dump -h /tmp -U stokora_admin -d stokora_step09 > $backupPath
        Write-Host "[BACKUP] Saved disposable logical dump to $backupPath ($((Get-Item $backupPath).Length) bytes)"
    }
    "recover" {
        Ensure-EphemeralEnv
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile restart demo-api
        docker compose --env-file $EnvFile -p $Project -f $ComposeFile up -d --wait
    }
    "stop" {
        if (Test-Path $EnvFile) {
            docker compose --env-file $EnvFile -p $Project -f $ComposeFile down -v
        }
        Write-Host "[STOPPED] Disposable stack $Project removed cleanly. Canonical stokora-local untouched."
    }
}
