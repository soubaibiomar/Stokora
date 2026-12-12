param([string]$EvidenceDirectory)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$image = 'sha256:e2ed51a4374f5cab370f1eeb49507c3d7deae4cc6eb53aa647bc0e8c2cfdae70'
$run = @'
airflow=/opt/airflow-runtime/bin/airflow
dag=/app/infra/airflow/dags/stokora_synthetic_publication.py
"$airflow" db migrate
"$airflow" dags test stokora_synthetic_publication 2025-01-01T00:00:00Z -f "$dag"
"$airflow" dags test stokora_synthetic_publication 2025-01-02T00:00:00Z -f "$dag"
printf '\n--- DENIED WORKSPACE TEST ---\n'
if STOKORA_AIRFLOW_SYNTHETIC_WORKSPACE=/workspace-denied "$airflow" dags test stokora_synthetic_publication 2025-01-03T00:00:00Z -f "$dag"; then
    echo "Expected the unapproved workspace to fail" >&2
    exit 1
fi
'@
$runArgs = @(
    'run', '--rm', '--network', 'none', '--hostname', 'localhost', '--read-only',
    '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--cpus', '2',
    '--memory', '3000m', '--pids-limit', '512', '--tmpfs', '/tmp:rw,exec,size=768m',
    '--mount', "type=bind,source=$root,target=/app,readonly", '-w', '/tmp',
    '-e', 'HOME=/tmp', '-e', 'AIRFLOW_HOME=/tmp/airflow',
    '-e', 'AIRFLOW__CORE__LOAD_EXAMPLES=false', '-e', 'AIRFLOW__CORE__DAGS_FOLDER=/app/infra/airflow/dags',
    '-e', 'AIRFLOW__LOGGING__BASE_LOG_FOLDER=/tmp/airflow/logs',
    '-e', 'SPARK_LOCAL_IP=127.0.0.1', '-e', 'PYTHONDONTWRITEBYTECODE=1',
    '-e', 'STOKORA_AIRFLOW_SYNTHETIC_WORKSPACE=/tmp/stokora-workflow'
)
if ($EvidenceDirectory) {
    $EvidenceDirectory = (Resolve-Path -LiteralPath $EvidenceDirectory).Path
    if (Get-ChildItem -LiteralPath $EvidenceDirectory -Force) {
        throw 'Airflow acceptance requires an empty evidence directory.'
    }
    $runArgs += @('--mount', "type=bind,source=$EvidenceDirectory,target=/tmp/stokora-workflow")
}
$revision = git -C $root rev-parse HEAD
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$runArgs += @('-e', "STOKORA_EXECUTION_REVISION=$revision", '--entrypoint', '/bin/sh', $image, '-ec', $run)
& docker @runArgs
exit $LASTEXITCODE
