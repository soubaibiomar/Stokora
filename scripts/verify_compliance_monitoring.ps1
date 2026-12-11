$ErrorActionPreference = 'Stop'
$compose = @('compose', '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-monitoring.yml'))
$env:STOKORA_MONITORING_TEST_JWT = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))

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
    Remove-Item Env:STOKORA_MONITORING_TEST_JWT
}
