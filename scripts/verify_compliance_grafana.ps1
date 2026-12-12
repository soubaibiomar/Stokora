param([Parameter(Mandatory)][string]$AirflowEvidenceDirectory)
$ErrorActionPreference = 'Stop'
$compose = @('compose', '-p', 'stokora-compliance-grafana',
    '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-monitoring.yml'),
    '-f', (Join-Path $PSScriptRoot '../infra/compose/compliance-grafana.yml'))
$env:STOKORA_AIRFLOW_EVIDENCE_DIR = (Resolve-Path -LiteralPath $AirflowEvidenceDirectory).Path
$env:STOKORA_GRAFANA_IMAGE = 'sha256:e9f47461bb35671eb945cbc5eddab69cc1010b666743bc1ccda0d23fa247dbf1'
$env:STOKORA_GRAFANA_PASSWORD = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$env:STOKORA_MONITORING_TEST_JWT = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$existing = docker @compose ps -aq
if ($LASTEXITCODE -ne 0 -or $existing) { throw 'Grafana acceptance requires an unused local project.' }
try {
    docker @compose up -d --no-build --pull never
    if ($LASTEXITCODE -ne 0) { throw 'Could not start monitoring project' }
    node (Join-Path $PSScriptRoot 'ui/grafana_compliance.mjs') @compose
    if ($LASTEXITCODE -ne 0) { throw 'Grafana acceptance failed' }
} finally {
    docker @compose down
    Remove-Item Env:STOKORA_GRAFANA_PASSWORD,Env:STOKORA_MONITORING_TEST_JWT
}
