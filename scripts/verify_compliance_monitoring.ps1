$ErrorActionPreference = 'Stop'
$compose = @('compose', '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-monitoring.yml'))
$env:STOKORA_MONITORING_TEST_JWT = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$secDir = Join-Path ([System.IO.Path]::GetTempPath()) ("stokora-monitoring-sec-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $secDir -Force | Out-Null
$policyDir = Join-Path $secDir "policy"
New-Item -ItemType Directory -Path $policyDir -Force | Out-Null
$tokenFile = Join-Path $secDir "metrics_token"
function ConvertTo-B64Url([byte[]]$Bytes) { [Convert]::ToBase64String($Bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_') }
$now = [int][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$hdr = ConvertTo-B64Url ([Text.Encoding]::UTF8.GetBytes('{"alg":"HS256","typ":"JWT"}'))
$claimsObj = [ordered]@{ datasets = @('*'); exp = $now + 3600; iat = $now; products = @('*'); roles = @('operator'); sites = @('*'); sub = 'prometheus_scraper'; tenant_id = 'SIM_A' }
$pay = ConvertTo-B64Url ([Text.Encoding]::UTF8.GetBytes(($claimsObj | ConvertTo-Json -Compress)))
$hmac = New-Object System.Security.Cryptography.HMACSHA256 (,([Text.Encoding]::UTF8.GetBytes($env:STOKORA_MONITORING_TEST_JWT)))
$sig = ConvertTo-B64Url ($hmac.ComputeHash([Text.Encoding]::ASCII.GetBytes("$hdr.$pay")))
Set-Content -Path $tokenFile -Value "$hdr.$pay.$sig" -NoNewline -Encoding ASCII
$policyObj = @{ SIM_A = @{ prometheus_scraper = @{ enabled = $true; revoked_through = 0; roles = @('operator'); sites = @('*'); products = @('*'); datasets = @('*') } } }
ConvertTo-Json -InputObject $policyObj -Depth 5 | Set-Content -Path (Join-Path $policyDir "current.json") -Encoding ASCII
$env:STOKORA_MONITORING_POLICY_DIR = $policyDir
$env:STOKORA_MONITORING_TOKEN_FILE = $tokenFile

function Invoke-Compose([string[]]$Arguments) {
    $result = & docker @compose @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose command failed ($LASTEXITCODE): $($Arguments[0])"
    }
    $result
}

function Wait-Sample([string]$Query, [string]$Expected) {
    $deadline = [DateTime]::UtcNow.AddSeconds(50)
    do {
        $actual = & docker @compose exec -T prometheus /bin/promtool query instant http://127.0.0.1:9090 $Query 2>$null
        if ($LASTEXITCODE -eq 0 -and ($actual -match $Expected)) {
            $actual
            return
        }
        Start-Sleep -Seconds 2
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Missing expected sample for $Query. Last response: $actual"
}

if (Invoke-Compose @('ps', '-aq')) {
    throw 'The isolated compliance monitoring project already has containers.'
}
try {
    Invoke-Compose @('config', '--quiet')
    Invoke-Compose @('up', '-d', '--no-build', '--pull', 'never')
    Invoke-Compose @('exec', '-T', 'prometheus', '/bin/promtool', 'check', 'config',
        '/etc/prometheus/prometheus.yml')
    $up = "up{job='stokora_api'}"
    Wait-Sample $up '=> 1\s'
    $request = @'
import urllib.error
import urllib.request
for path, status in [("/health/live", 200), ("/health/ready", 503), ("/missing-acceptance-route", 404)]:
    try:
        response = urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.status == status, (path, response.status, status)
        print(path, response.status)
'@
    Invoke-Compose @('exec', '-T', 'api', 'python', '-c', $request)
    Wait-Sample 'sum(stokora_api_errors_total)' '=> 2\s'
    Wait-Sample 'sum(stokora_api_request_duration_seconds_count)' '=> 3\s'
    Wait-Sample "count(stokora_api_errors_total{route='__unmatched__'})" '=> 1\s'
    Wait-Sample 'absent(stokora_airflow_last_dag_success)' '=> 1\s'
    Invoke-Compose @('stop', 'api')
    Wait-Sample $up '=> 0\s'
    Wait-Sample "ALERTS{alertname='StokoraApiDown',alertstate='firing'}" '=> 1\s'
    Invoke-Compose @('start', 'api')
    Wait-Sample $up '=> 1\s'
    Wait-Sample "absent(ALERTS{alertname='StokoraApiDown',alertstate='firing'})" '=> 1\s'
} finally {
    Invoke-Compose @('down')
    Remove-Item Env:STOKORA_MONITORING_TEST_JWT,Env:STOKORA_MONITORING_POLICY_DIR,Env:STOKORA_MONITORING_TOKEN_FILE -ErrorAction SilentlyContinue
    if (Test-Path $secDir) { Remove-Item -Recurse -Force $secDir }
}
