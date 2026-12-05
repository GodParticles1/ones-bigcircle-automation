#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$dir = Join-Path $PSScriptRoot '../connection_diagnostic'
$common = Join-Path $dir 'Common.ps1'
if (-not (Test-Path -LiteralPath $common -PathType Leaf)) {
    $common = Join-Path $dir '../../release/root-cause-fresh-install/Common.ps1'
}
. $common
. (Join-Path $dir 'RelayConnectionReport.ps1')

$now = [DateTimeOffset]::UtcNow
$install = [pscustomobject]@{
    Root=(Get-Item -LiteralPath $PSScriptRoot).FullName
    Config=[pscustomobject]@{port=31012}
    Manifest=[pscustomobject]@{sourceHead=('1' * 40)}
}
$version = [pscustomobject]@{
    packageVersion='0.1.0'; bridgeVersion='0.5.17'; relayVersion='0.3.8'
    operatorRelease='HOLD_WRITER_FIX'
}
$probe = [pscustomobject]@{
    ok=$true; service='ones-local-relay'; version='0.3.8'; pid=4321; bind='127.0.0.1:31012'
}
$executor = [pscustomobject]@{
    executorId='synthetic'; extensionVersion='0.5.17'; onesTabCount=1
    capabilities=@('RELAY_PING','ONES_FIELD_READ','ONES_INVENTORY_READ')
    lastSeenAt=$now.AddSeconds(-25)
}
$stats = [pscustomobject]@{ok=$true; version='0.3.8'; executors=@($executor)}
$calls = [Collections.Generic.List[string]]::new()
function Read-FiJson($Path) { return $version }
function Get-FiOwnedProcess($Installation) {
    return [pscustomobject]@{Id=4321; StartTime=$now.AddSeconds(-10).UtcDateTime}
}
function Get-FiToken([string]$Root) { return 'synthetic-only' }
function Invoke-RestMethod {
    param($Method, $Uri, $TimeoutSec, $MaximumRedirection, $NoProxy, $Headers)
    if ($Method -ne 'GET' -or $MaximumRedirection -ne 0 -or -not $NoProxy -or
        $Uri -notmatch '^http://127\.0\.0\.1:31012/(health|v1/stats)$') { throw 'Unexpected request' }
    $calls.Add($Uri)
    if ($Uri.EndsWith('/health')) {
        if ($Headers) { throw 'Unexpected authentication on health' }
        return $probe
    }
    if ($Headers['X-Relay-Token'] -ne 'synthetic-only') { throw 'Missing synthetic auth' }
    return $stats
}
$stale = Get-FiRelayDiagnostic $install
if ($stale.relayStatus -ne 'HEALTHY' -or $stale.freshExecutorCount -ne 0 -or
    $stale.previousProcessHeartbeatCount -ne 1 -or $stale.executorStatus -ne 'NO_CURRENT_HEARTBEAT') {
    throw 'Previous process heartbeat was not excluded'
}
$executor.lastSeenAt = $now
$fresh = Get-FiRelayDiagnostic $install
if ($fresh.executorStatus -ne 'CURRENT_READ_ONLY_HEARTBEAT' -or $fresh.freshExecutorCount -ne 1 -or
    $fresh.readOnlyPairingBlocker -ne 'BLOCKED_NO_TRUSTED_ISSUER') { throw 'Unexpected current status' }
$probe.bind = '127.0.0.1:31011'
$wrong = Get-FiRelayDiagnostic $install
if ($wrong.relayStatus -ne 'RELAY_IDENTITY_MISMATCH' -or $calls.Count -ne 5 -or
    -not $calls[-1].EndsWith('/health')) { throw 'Cross-port identity was not rejected before authenticated status' }
'DESKTOP_CONNECTION_REPORT_SYNTHETIC_PASS'
