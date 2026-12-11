<#
.SYNOPSIS
  Compatibility wrapper delegating to the authoritative scripts/stokora.ps1 CLI.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Action,
    [string]$Profile = "",
    [string]$EnvFile = "$env:TEMP\stokora-step12-demo.env",
    [string]$DataDir = (Join-Path $env:USERPROFILE "Documents/STOKORA/docs/evidence/step-09/data")
)
$target = Join-Path $PSScriptRoot "stokora.ps1"
& $target -Action $Action -Profile $Profile -EnvFile $EnvFile -DataDir $DataDir
exit $LASTEXITCODE
