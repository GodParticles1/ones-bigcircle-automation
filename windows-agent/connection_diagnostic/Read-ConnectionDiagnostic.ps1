#requires -Version 7.0
param(
    [Parameter(Mandatory=$true)][string]$InstallRoot,
    [Parameter(Mandatory=$true)][ValidateRange(1024,65535)][int]$ExpectedPort
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$common = Join-Path $PSScriptRoot 'Common.ps1'
if (-not (Test-Path -LiteralPath $common -PathType Leaf)) {
    $common = Join-Path $PSScriptRoot '../../release/root-cause-fresh-install/Common.ps1'
}
. $common
. (Join-Path $PSScriptRoot 'RelayConnectionReport.ps1')
$installation = Get-FiInstallation $InstallRoot
if ($installation.Config.port -ne $ExpectedPort) { exit 3 }
Get-FiRelayDiagnostic $installation | ConvertTo-Json
