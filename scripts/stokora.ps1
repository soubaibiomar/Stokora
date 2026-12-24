<#
.SYNOPSIS
  STOKORA — Authoritative Unified Docker Compose Management CLI (PowerShell 5.1 & 7+)
.DESCRIPTION
  Manages the single consolidated STOKORA Compose project (`name: stokora`, file `infra/compose/stokora.yml`).
  Default containers: stokora-postgres, stokora-api, stokora-web (http://127.0.0.1:3012).
  Enforces strict $LASTEXITCODE checking after every Docker call, fail-closed auth validation,
  persistent data preservation across stop/restart, and hard security blocking of unqualified profiles.
#>
param(
    [Parameter(Mandatory = $false)]
    [ValidateSet("validate", "start", "stop", "restart", "status", "logs", "cleanup", "refresh-reporting", "backup", "recover")]
    [string]$Action = "status",
    [string]$Profile = "",
    [string]$EnvFile = "$env:TEMP\stokora-step12-demo.env",
    [string]$PolicyDir = "$env:TEMP\stokora-step12-policy",
    [string]$DataDir = (Join-Path $env:USERPROFILE "Documents/STOKORA/docs/evidence/step-09/data"),
    [string]$FrnServingDir = (Join-Path $env:USERPROFILE "Documents/STOKORA/docs/evidence/frn-real-data-execution/serving")
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $RepoRoot "infra\compose\stokora.yml"
$Project = "stokora"
$BlockedProfiles = @(
    "airflow", "blocked-airflow",
    "superset", "blocked-superset",
    "prometheus", "blocked-prometheus",
    "grafana", "blocked-grafana",
    "monitoring", "orchestration", "bi"
)

# One-shot jobs run only on the qualified API runtime (0 CRITICAL / 0 HIGH), addressed by its exact image ID.
$QualifiedApiImage = "stokora-api:rd2-sec01-d2"
$QualifiedApiImageId = "sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6"

function Assert-QualifiedImage {
    param([string]$Image, [string]$ExpectedId)
    $actual = (& docker image inspect $Image --format "{{.Id}}" 2>$null)
    if ($LASTEXITCODE -ne 0 -or "$actual".Trim() -ne $ExpectedId) {
        Write-Host "[SECURITY BLOCK] '$Image' is missing or is not the qualified image $ExpectedId (found: '$actual'). Refusing to run an unqualified runtime." -ForegroundColor Red
        exit 2
    }
}

if ($Profile -and ($BlockedProfiles -contains $Profile.ToLower())) {
    Write-Host "[SECURITY BLOCK] Profile '$Profile' is BLOCKED under the zero-CRITICAL/zero-HIGH supply-chain policy. Refusing to launch unqualified image." -ForegroundColor Red
    exit 2
}

function Invoke-DockerStrict {
    param([string[]]$DockerArgs, [string]$StepName)
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] Docker step '$StepName' failed with exit code $LASTEXITCODE." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

function Ensure-EphemeralEnv {
    if (-not (Test-Path $EnvFile)) {
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        function New-Hex([int]$bytes) {
            $buf = New-Object byte[] $bytes
            $rng.GetBytes($buf)
            return ([System.BitConverter]::ToString($buf) -replace '-', '').ToLower()
        }
        $demoUsers = foreach ($tenant in "SIM_A", "SIM_B") {
            $suffix = $tenant.Substring($tenant.Length - 1).ToLowerInvariant()
            foreach ($role in "analyst", "approver") {
                @{
                    username = "${role}_${suffix}"
                    password = New-Hex 8
                    tenant_id = $tenant
                    roles = @($role)
                    sites = @("*")
                    datasets = @("*")
                    products = @("*")
                }
            }
        }
        $demoUsersJson = ConvertTo-Json -InputObject @($demoUsers) -Depth 3 -Compress
        @(
            "STOKORA_DEMO_DB_ADMIN_PW=$(New-Hex 16)"
            "STOKORA_DEMO_DB_API_PW=$(New-Hex 16)"
            "STOKORA_DEMO_DB_REPORTING_WRITER_PW=$(New-Hex 16)"
            "STOKORA_DEMO_DB_SUPERSET_A_PW=$(New-Hex 16)"
            "STOKORA_DEMO_DB_SUPERSET_B_PW=$(New-Hex 16)"
            "STOKORA_DEMO_JWT_SECRET=$(New-Hex 32)"
            "STOKORA_DEMO_USERS_JSON=$demoUsersJson"
            "STOKORA_DEMO_DATA_DIR=$DataDir"
            "STOKORA_FRN_SERVING_HOST_DIR=$FrnServingDir"
            "STOKORA_POLICY_DIR=$PolicyDir"
        ) | Set-Content -Path $EnvFile -Encoding ASCII
        Write-Host "[STOKORA] Generated ephemeral runtime env at $EnvFile (outside Git)"
    }
    # Published FreshRetailNet-LT serving snapshots (read-only mount of the API); not a secret.
    if (-not (Select-String -Path $EnvFile -Pattern '^STOKORA_FRN_SERVING_HOST_DIR=' -Quiet)) {
        Add-Content -Path $EnvFile -Value "STOKORA_FRN_SERVING_HOST_DIR=$FrnServingDir" -Encoding ASCII
        Write-Host "[STOKORA] Added STOKORA_FRN_SERVING_HOST_DIR to $EnvFile"
    }
    if (-not (Select-String -Path $EnvFile -Pattern '^STOKORA_POLICY_DIR=' -Quiet)) {
        Add-Content -Path $EnvFile -Value "STOKORA_POLICY_DIR=$PolicyDir" -Encoding ASCII
        Write-Host "[STOKORA] Added STOKORA_POLICY_DIR to $EnvFile"
    }
    $envMap = @{}
    Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
    $resolvedPolicyDir = $envMap["STOKORA_POLICY_DIR"]
    if (-not (Test-Path $resolvedPolicyDir)) {
        New-Item -ItemType Directory -Path $resolvedPolicyDir -Force | Out-Null
    }
    $policyPath = Join-Path $resolvedPolicyDir "current.json"
    if (-not (Test-Path $policyPath)) {
        $users = $envMap["STOKORA_DEMO_USERS_JSON"] | ConvertFrom-Json
        $policyDoc = @{}
        foreach ($u in $users) {
            if (-not $policyDoc.ContainsKey($u.tenant_id)) {
                $policyDoc[$u.tenant_id] = @{}
            }
            $policyDoc[$u.tenant_id][$u.username] = @{
                enabled = $true
                revoked_through = 0
                roles = @($u.roles)
                sites = @($u.sites)
                products = @($u.products)
                datasets = @($u.datasets)
            }
        }
        ConvertTo-Json -InputObject $policyDoc -Depth 5 | Set-Content -Path $policyPath -Encoding ASCII
        Write-Host "[STOKORA] Generated ephemeral authorization policy at $policyPath (outside Git)"
    }
}

function Test-AuthConfig {
    $envMap = @{}
    Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
    $dbVars = @(
        "STOKORA_DEMO_DB_ADMIN_PW",
        "STOKORA_DEMO_DB_API_PW",
        "STOKORA_DEMO_DB_REPORTING_WRITER_PW",
        "STOKORA_DEMO_DB_SUPERSET_A_PW",
        "STOKORA_DEMO_DB_SUPERSET_B_PW"
    )
    $dbPasswords = @()
    foreach ($varName in $dbVars) {
        $val = $envMap[$varName]
        if (-not $val -or $val.Length -lt 16) {
            throw "AUTH_CONFIG_INVALID: $varName must be set and >= 16 characters"
        }
        $dbPasswords += $val
    }
    if (($dbPasswords | Select-Object -Unique).Count -ne $dbVars.Count) {
        throw "AUTH_CONFIG_INVALID: DB role passwords must be distinct across admin, api, reporting_writer, superset_a, and superset_b"
    }
    $resolvedPolicyDir = $envMap["STOKORA_POLICY_DIR"]
    if (-not $resolvedPolicyDir -or -not (Test-Path (Join-Path $resolvedPolicyDir "current.json"))) {
        throw "AUTH_CONFIG_INVALID: STOKORA_POLICY_DIR/current.json missing"
    }
    $null = (Get-Content (Join-Path $resolvedPolicyDir "current.json") -Raw | ConvertFrom-Json)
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
        if ($null -eq $u.products) {
            Write-Warning "A demo account is missing its product grant and will have no product access."
        }
    }
    if (-not ($hasAnalyst -and $hasApprover)) {
        throw "AUTH_CONFIG_INVALID: STOKORA_DEMO_USERS_JSON must include both analyst and approver roles"
    }
    $composeText = Get-Content $ComposeFile -Raw
    if ($composeText -notmatch 'STOKORA_DEMO_AUTH_ENABLED:\s*"true"' -or $composeText -notmatch 'STOKORA_API_INTERNAL_URL:\s*http://api:8000') {
        throw "AUTH_CONFIG_INVALID: Compose file missing STOKORA_DEMO_AUTH_ENABLED or STOKORA_API_INTERNAL_URL"
    }
    if ($composeText -notmatch 'STOKORA_AUTHORIZATION_FILE:\s*/policy/current\.json') {
        throw "AUTH_CONFIG_INVALID: Compose file missing default STOKORA_AUTHORIZATION_FILE"
    }
    if ($composeText -notmatch 'STOKORA_COOKIE_SECURE:\s*"\$\{STOKORA_COOKIE_SECURE:-true\}"') {
        throw "AUTH_CONFIG_INVALID: Compose file missing fail-closed STOKORA_COOKIE_SECURE default"
    }
    if (-not (Test-Path $DataDir)) {
        throw "DATA_CONFIG_INVALID: Committed synthetic data directory not found at $DataDir"
    }
    Write-Host "[PASS] Startup auth & data config validated (users=$($users.Count), distinct DB roles, policy file present, STOKORA_COOKIE_SECURE default=true)"
}

function Assert-LiveReadiness {
    param([int]$TimeoutSeconds = 90)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $required = @("stokora-postgres", "stokora-api", "stokora-web")
    while ((Get-Date) -lt $deadline) {
        $allHealthy = $true
        foreach ($c in $required) {
            $st = & docker inspect --format "{{.State.Health.Status}}" $c 2>$null
            if ($LASTEXITCODE -ne 0 -or $st -ne "healthy") {
                $allHealthy = $false
                break
            }
        }
        if ($allHealthy) {
            try {
                $resp = Invoke-WebRequest -Uri "http://127.0.0.1:3012/connexion" -UseBasicParsing -TimeoutSec 5
                if ($resp.StatusCode -eq 200) {
                    Write-Host "[READY] Consolidated STOKORA application healthy and verified at http://127.0.0.1:3012" -ForegroundColor Green
                    return
                }
            } catch {
                # keep waiting until deadline
            }
        }
        Start-Sleep -Seconds 2
    }
    Write-Host "[FAIL] Readiness deadline (${TimeoutSeconds}s) exceeded; one or more services are not healthy." -ForegroundColor Red
    exit 1
}

$composeBase = @("compose", "--env-file", $EnvFile, "-p", $Project, "-f", $ComposeFile)
if ($Profile) {
    $composeBase += @("--profile", $Profile)
}

switch ($Action) {
    "validate" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        Invoke-DockerStrict -DockerArgs ($composeBase + @("config", "--quiet")) -StepName "compose config"
        Write-Host "[PASS] Compose project 'stokora' valid (eligible core: stokora-postgres, stokora-api, stokora-web)."
        Write-Host "[INFO] Legacy Airflow/Superset/Prometheus/Grafana profiles remain BLOCKED; use isolated compliance overlays for qualified Airflow/Prometheus/Grafana."
    }
    "start" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        Invoke-DockerStrict -DockerArgs ($composeBase + @("up", "-d", "--wait", "--wait-timeout", "180")) -StepName "compose up"
        Invoke-DockerStrict -DockerArgs ($composeBase + @("ps")) -StepName "compose ps"
        Assert-LiveReadiness -TimeoutSeconds 90
    }
    "stop" {
        Ensure-EphemeralEnv
        Invoke-DockerStrict -DockerArgs ($composeBase + @("stop")) -StepName "compose stop"
        Write-Host "[STOPPED] STOKORA containers stopped cleanly. Persistent volume stokora_app_pgdata preserved."
    }
    "restart" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        Invoke-DockerStrict -DockerArgs ($composeBase + @("restart")) -StepName "compose restart"
        # Includes the API startup warmup, bounded at 90 s.
        Assert-LiveReadiness -TimeoutSeconds 180
    }
    "status" {
        Ensure-EphemeralEnv
        Invoke-DockerStrict -DockerArgs ($composeBase + @("ps")) -StepName "compose ps"
    }
    "logs" {
        Ensure-EphemeralEnv
        Invoke-DockerStrict -DockerArgs ($composeBase + @("logs", "--tail", "60")) -StepName "compose logs"
    }
    "recover" {
        Ensure-EphemeralEnv
        Test-AuthConfig
        Invoke-DockerStrict -DockerArgs ($composeBase + @("restart", "api")) -StepName "restart api"
        # Includes the API startup warmup, bounded at 90 s.
        Assert-LiveReadiness -TimeoutSeconds 180
    }
    "refresh-reporting" {
        Ensure-EphemeralEnv
        $envMap = @{}
        Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
        Assert-QualifiedImage -Image $QualifiedApiImage -ExpectedId $QualifiedApiImageId
        Invoke-DockerStrict -StepName "refresh-reporting" -DockerArgs @(
            "run", "--rm", "--entrypoint", "python", "--network", "stokora_stokora-net",
            "--user", "1002:1002", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=512m",
            "-e", "HOME=/tmp", "-e", "JAVA_TOOL_OPTIONS=-Djava.io.tmpdir=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-v", "${RepoRoot}:/app:ro",
            "-v", "${DataDir}:/data:ro",
            "-e", "STOKORA_REPORTING_DB_HOST=postgres",
            "-e", "STOKORA_REPORTING_DB_PORT=5432",
            "-e", "STOKORA_REPORTING_DB_NAME=stokora_reporting",
            "-e", "STOKORA_REPORTING_DB_USER=stokora_reporting_writer",
            "-e", "STOKORA_REPORTING_DB_PASSWORD=$($envMap['STOKORA_DEMO_DB_REPORTING_WRITER_PW'])",
            "-e", "STOKORA_DECISION_DB_HOST=postgres",
            "-e", "STOKORA_DECISION_DB_PORT=5432",
            "-e", "STOKORA_DECISION_DB_NAME=stokora_step09",
            "-e", "STOKORA_DECISION_DB_USER=stokora_api_user",
            "-e", "STOKORA_DECISION_DB_PASSWORD=$($envMap['STOKORA_DEMO_DB_API_PW'])",
            "-e", "STOKORA_GOLD_ROOT=/data/business_gold",
            "-e", "STOKORA_FORECAST_ROOT=/data/forecasts",
            $QualifiedApiImageId, "/app/pipelines/reporting/project_to_postgres.py"
        )
    }
    "backup" {
        Ensure-EphemeralEnv
        $envMap = @{}
        Get-Content $EnvFile | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { $envMap[$matches[1]] = $matches[2] } }
        $backupPath = Join-Path $env:TEMP "stokora_step09_backup.sql"
        $partialPath = "$backupPath.partial"
        # Copy the raw bytes of pg_dump: ">" would decode and re-encode them, as UTF-16 under Windows PowerShell 5.1.
        $dump = New-Object System.Diagnostics.ProcessStartInfo
        $dump.FileName = "docker"
        $dump.Arguments = "exec -e PGPASSWORD stokora-postgres /usr/pgsql-16/bin/pg_dump -h /tmp -U stokora_admin -d stokora_step09 --encoding=UTF8"
        $dump.EnvironmentVariables["PGPASSWORD"] = $envMap['STOKORA_DEMO_DB_ADMIN_PW']
        $dump.UseShellExecute = $false
        $dump.RedirectStandardOutput = $true
        $file = [System.IO.File]::Create($partialPath)
        try {
            $process = [System.Diagnostics.Process]::Start($dump)
            $process.StandardOutput.BaseStream.CopyTo($file)
            $process.WaitForExit()
        } finally {
            $file.Dispose()
        }
        if ($process.ExitCode -ne 0) {
            Remove-Item $partialPath
            Write-Host "[FAIL] pg_dump failed with exit code $($process.ExitCode)." -ForegroundColor Red
            exit $process.ExitCode
        }
        Move-Item $partialPath $backupPath -Force
        Write-Host "[BACKUP] Saved logical dump to $backupPath ($((Get-Item $backupPath).Length) bytes)"
    }
    "cleanup" {
        Ensure-EphemeralEnv
        Invoke-DockerStrict -DockerArgs ($composeBase + @("down")) -StepName "compose down (preserving named volumes)"
        Write-Host "[CLEANUP] Removed STOKORA containers and bridge network. Named volumes (including stokora_app_pgdata and protected historical volumes) preserved."
    }
}
