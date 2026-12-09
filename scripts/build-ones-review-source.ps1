#requires -Version 5.1
param(
    [Parameter(Mandatory=$true)][string]$OutputDir,
    [string]$Python='python'
)
$ErrorActionPreference = 'Stop'
$source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$head = (& git -C $source rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $head -notmatch '^[a-f0-9]{40}$') {
    throw 'SOURCE_HEAD_UNAVAILABLE'
}
$changes = & git -C $source status --porcelain
if ($LASTEXITCODE -ne 0 -or $changes) { throw 'CLEAN_SOURCE_REQUIRED' }
$target = [IO.Path]::GetFullPath($OutputDir)
if (Test-Path -LiteralPath $target) { throw 'OUTPUT_DIRECTORY_ALREADY_EXISTS' }
New-Item -ItemType Directory -Path $target | Out-Null

& $Python -B (Join-Path $PSScriptRoot 'build-history-connection-review.py') --output (Join-Path $target 'workbench')
if ($LASTEXITCODE -ne 0) { throw 'WORKBENCH_BUILD_FAILED' }
& (Join-Path $PSScriptRoot 'build-root-cause-fresh-install.ps1') -OutputDir (Join-Path $target 'windows-runtime')
[ordered]@{
    sourceHead = $head
    workbench = 'workbench/Open-ONES-History.cmd'
    installer = 'windows-runtime'
    operatorRelease = 'HOLD_WRITER_FIX'
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'SOURCE-BUILD.json') -Encoding utf8
