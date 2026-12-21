param([Parameter(Mandatory)][string]$AirflowEvidenceDirectory)
$ErrorActionPreference = 'Stop'
$compose = @('compose', '-p', 'stokora-compliance-grafana',
    '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-monitoring.yml'),
    '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-grafana.yml'))
$env:STOKORA_AIRFLOW_EVIDENCE_DIR = (Resolve-Path -LiteralPath $AirflowEvidenceDirectory).Path
$env:STOKORA_GRAFANA_IMAGE = 'sha256:e9f47461bb35671eb945cbc5eddab69cc1010b666743bc1ccda0d23fa247dbf1'
$env:STOKORA_GRAFANA_PASSWORD = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$env:STOKORA_MONITORING_TEST_JWT = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$secDir = Join-Path ([System.IO.Path]::GetTempPath()) ("stokora-grafana-sec-" + [Guid]::NewGuid().ToString("N"))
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
$existing = docker @compose ps -aq
if ($LASTEXITCODE -ne 0 -or $existing) { throw 'Grafana acceptance requires an unused local project.' }
try {
    docker @compose up -d --no-build --pull never
    if ($LASTEXITCODE -ne 0) { throw 'Could not start monitoring project' }
    node (Join-Path $PSScriptRoot 'ui/grafana_compliance.mjs') @compose
    if ($LASTEXITCODE -ne 0) { throw 'Grafana acceptance failed' }
} finally {
    docker @compose down
    Remove-Item Env:STOKORA_GRAFANA_PASSWORD,Env:STOKORA_MONITORING_TEST_JWT,Env:STOKORA_MONITORING_POLICY_DIR,Env:STOKORA_MONITORING_TOKEN_FILE -ErrorAction SilentlyContinue
    if (Test-Path $secDir) { Remove-Item -Recurse -Force $secDir }
}
